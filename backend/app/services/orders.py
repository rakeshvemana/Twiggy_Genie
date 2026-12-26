"""Preview, approval, placement, tracking and cancellation.

An order exists only if `place` finds a live confirmation id whose preview still matches the cart,
the catalogue, the profile and the total exactly. The language model has no say in any of it.
"""

from __future__ import annotations

import uuid
from collections import Counter
from collections.abc import Sequence
from datetime import datetime, timedelta
from enum import Enum, auto

from sqlalchemy import or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ConflictError, NotFoundError, PolicyError
from app.core.security import confirmation_hash, new_confirmation_id
from app.guardrails.food import Stated
from app.models import (
    Approval,
    Cart,
    Order,
    OrderEvent,
    OrderItem,
    OrderPreview,
    Profile,
    Restaurant,
)
from app.models.enums import ApprovalKind, CartStatus, OrderStatus
from app.schemas.commerce import (
    ApprovalResponse,
    LineItem,
    OrderResponse,
    PlaceOrderResponse,
    PreviewResponse,
    StatusEvent,
)
from app.services.carts import Quote, quote_cart
from app.services.context import ServiceContext
from app.services.delivery import (
    CANCELLABLE,
    delivery_address,
    delivery_point,
    demo_note,
    order_timeline,
)
from app.services.queries import invalidate_previews, load_profile, lock_active_cart


class Channel(Enum):
    """How the request arrived. Set by the adapter from the verified token, never by the caller."""

    USER = auto()  # the user's own click in the web app
    EXTERNAL_AGENT = auto()  # an MCP client; we cannot see whether a human approved
    GENIE = auto()  # our agent; the user's approval must be on record


class OrderService:
    def __init__(self, context: ServiceContext) -> None:
        self._context = context

    # ------------------------------------------------------------------ preview
    async def preview(
        self, user_id: uuid.UUID, channel: Channel, stated: Stated | None = None
    ) -> PreviewResponse:
        """Price the cart, re-check every rule and issue a single-use confirmation id."""
        now = self._context.clock()
        async with self._context.sessions.begin() as session:
            cart = await lock_active_cart(session, user_id)
            profile = await load_profile(session, user_id)
            quote = await self._orderable_quote(session, cart, profile, stated)
            if cart is None:
                raise _empty_cart()
            if quote.spending.exceeds_default_budget and channel is Channel.EXTERNAL_AGENT:
                raise _over_budget(quote, "The user can raise their budget in the Twiggy web app.")

            await invalidate_previews(session, cart.id, now)
            confirmation_id = new_confirmation_id()
            lat, lng = delivery_point(profile)
            preview = OrderPreview(
                id=uuid.uuid4(),
                user_id=user_id,
                cart_id=cart.id,
                cart_version=cart.version,
                confirmation_hash=confirmation_hash(confirmation_id),
                items=_snapshot(quote),
                total=quote.total,
                effective_budget=quote.spending.effective_budget,
                requires_budget_override=quote.spending.exceeds_default_budget,
                requires_high_value=quote.spending.is_high_value,
                delivery_address=delivery_address(profile),
                delivery_lat=lat,
                delivery_lng=lng,
                eta_minutes=quote.eta_minutes,
                created_at=now,
                expires_at=now + timedelta(seconds=self._context.settings.confirmation_ttl_seconds),
            )
            session.add(preview)
            return PreviewResponse(
                preview_id=preview.id,
                confirmation_id=confirmation_id,
                expires_at=preview.expires_at,
                restaurant_name=quote.restaurant.name,
                items=[LineItem.model_validate(item) for item in preview.items],
                total=preview.total,
                delivery_address=preview.delivery_address,
                eta_minutes=preview.eta_minutes,
                effective_budget=preview.effective_budget,
                needs_budget_override=preview.requires_budget_override,
                needs_high_value_confirmation=preview.requires_high_value,
                message="Nothing is ordered yet. Show this to the user and place the order only "
                "after they say yes.",
            )

    async def _orderable_quote(
        self,
        session: AsyncSession,
        cart: Cart | None,
        profile: Profile,
        stated: Stated | None = None,
    ) -> Quote:
        """Everything that no approval can override."""
        quote = await quote_cart(session, self._context, cart, profile, stated) if cart else None
        if quote is None:
            raise _empty_cart()
        if not quote.accepting_orders:
            raise PolicyError(
                f"{quote.restaurant.name} is not taking orders for this address",
                code="restaurant_closed",
            )
        if blocked := [line for line in quote.lines if line.problems]:
            raise PolicyError(
                "The cart has dishes this user must not be served",
                code="dish_not_allowed",
                details=[
                    {"dish_id": line.dish_id, "name": line.name, "problems": line.problems}
                    for line in blocked
                ],
            )
        if quote.spending.exceeds_order_budget:
            raise _over_budget(
                quote,
                "The user set this limit for this order. Only they can raise it, in the cart.",
            )
        return quote

    # ------------------------------------------------------------------ approval
    async def approve(
        self, user_id: uuid.UUID, preview_id: uuid.UUID, kind: ApprovalKind
    ) -> ApprovalResponse:
        """Record the user's own decision. Adapters must refuse agent tokens before this."""
        async with self._context.sessions.begin() as session:
            preview = await session.scalar(
                select(OrderPreview).where(
                    OrderPreview.id == preview_id, OrderPreview.user_id == user_id
                )
            )
            if preview is None:
                raise NotFoundError("No such preview")
            self._check_live(preview)
            needed = {
                ApprovalKind.ORDER: True,
                ApprovalKind.BUDGET_OVERRIDE: preview.requires_budget_override,
                ApprovalKind.HIGH_VALUE: preview.requires_high_value,
            }
            if not needed[kind]:
                raise ConflictError(f"This order does not need {kind} approval")
            await session.execute(
                insert(Approval)
                .values(
                    preview_id=preview_id,
                    kind=kind,
                    user_id=user_id,
                    created_at=self._context.clock(),
                )
                .on_conflict_do_nothing()
            )
            approved = await _approvals(session, preview_id)
            return ApprovalResponse(preview_id=preview_id, approved=sorted(approved))

    async def approved(self, user_id: uuid.UUID, preview_id: uuid.UUID) -> set[ApprovalKind]:
        """What this user has approved so far for one preview."""
        async with self._context.sessions() as session:
            kinds = await session.scalars(
                select(Approval.kind).where(
                    Approval.preview_id == preview_id, Approval.user_id == user_id
                )
            )
            return {ApprovalKind(kind) for kind in kinds}

    def _check_live(self, preview: OrderPreview) -> None:
        if preview.consumed_at is not None:
            raise ConflictError(
                "This confirmation was already used. Track the existing order instead.",
                code="confirmation_used",
            )
        if preview.invalidated_at is not None:
            raise ConflictError(
                "The cart or profile changed after this preview. Preview the order again.",
                code="confirmation_outdated",
            )
        if self._context.clock() >= preview.expires_at:
            raise ConflictError(
                "This confirmation has expired. Preview the order again.",
                code="confirmation_expired",
            )

    # ------------------------------------------------------------------ placement
    async def place(
        self, user_id: uuid.UUID, confirmation_id: str, channel: Channel
    ) -> PlaceOrderResponse:
        now = self._context.clock()
        digest = confirmation_hash(confirmation_id)
        async with self._context.sessions.begin() as session:
            # The cart lock serialises placement with every other change to the same cart.
            cart = await lock_active_cart(session, user_id)
            preview = await session.scalar(
                select(OrderPreview)
                .where(
                    OrderPreview.user_id == user_id,
                    or_(
                        OrderPreview.confirmation_hash == digest,
                        OrderPreview.high_value_hash == digest,
                    ),
                )
                .with_for_update()
            )
            if preview is None:
                raise PolicyError(
                    "Unknown confirmation id. Call preview_order first and use the id it returns.",
                    code="confirmation_invalid",
                )
            self._check_live(preview)
            profile = await load_profile(session, user_id)
            quote = await self._orderable_quote(session, cart, profile)
            if cart is None or not _still_matches(preview, cart, profile, quote):
                raise ConflictError(
                    "Something changed after this preview. Preview the order again.",
                    code="confirmation_outdated",
                )

            approved = await _approvals(session, preview.id)
            second_id_used = preview.high_value_hash == digest
            missing = _missing_approvals(preview, approved, channel, second_id_used)
            if missing == {ApprovalKind.HIGH_VALUE} and channel is not Channel.GENIE:
                second_id = new_confirmation_id()
                preview.high_value_hash = confirmation_hash(second_id)
                limit = self._context.settings.high_value_order_threshold
                return PlaceOrderResponse(
                    status="confirmation_required",
                    confirmation_id=second_id,
                    message=f"NOT ordered yet. The total is Rs {preview.total}, above Rs {limit}. "
                    "Ask the user to confirm this amount once more, then call place_order with "
                    "this new confirmation id.",
                )
            if missing:
                raise PolicyError(
                    "The user has not approved this order yet",
                    code="approval_required",
                    details=[{"missing": sorted(missing)}],
                )

            order = await self._create_order(session, cart, preview, quote, now)
            return PlaceOrderResponse(
                status="placed",
                order=await self._response(session, order),
                message="The order is placed.",
            )

    async def _create_order(
        self,
        session: AsyncSession,
        cart: Cart,
        preview: OrderPreview,
        quote: Quote,
        now: datetime,
    ) -> Order:
        preview.consumed_at = now
        cart.status = CartStatus.ORDERED
        order = Order(
            id=uuid.uuid4(),
            user_id=preview.user_id,
            restaurant_id=quote.restaurant.id,
            cart_id=cart.id,
            preview_id=preview.id,
            status=OrderStatus.PLACED,
            total=preview.total,
            delivery_address=preview.delivery_address,
            delivery_lat=preview.delivery_lat,
            delivery_lng=preview.delivery_lng,
            prep_minutes=quote.prep_minutes,
            eta_minutes=quote.eta_minutes,
            placed_at=now,
        )
        session.add(order)
        await session.flush()
        # The user and their friends may have chosen the same dish: the kitchen gets one line.
        quantities = Counter[str]()
        for line in quote.lines:
            quantities[line.dish_id] += line.quantity
        session.add_all(
            OrderItem(
                order_id=order.id,
                dish_id=line.dish_id,
                dish_name=line.name,
                unit_price=line.unit_price,
                quantity=quantities[line.dish_id],
            )
            for line in {line.dish_id: line for line in quote.lines}.values()
        )
        session.add(OrderEvent(order_id=order.id, status=OrderStatus.PLACED, occurred_at=now))
        await session.flush()
        return order

    # ------------------------------------------------------------------ after placement
    async def track(self, user_id: uuid.UUID, order_id: uuid.UUID | None = None) -> OrderResponse:
        """One order, or the latest when no id is given."""
        async with self._context.sessions.begin() as session:
            order = await self._advanced_order(session, user_id, order_id)
            return await self._response(session, order)

    async def cancel(self, user_id: uuid.UUID, order_id: uuid.UUID) -> OrderResponse:
        """Allowed until the kitchen starts. Cancelling twice is harmless."""
        async with self._context.sessions.begin() as session:
            order = await self._advanced_order(session, user_id, order_id)
            status = OrderStatus(order.status)
            if status in CANCELLABLE:
                order.status = OrderStatus.CANCELLED
                session.add(
                    OrderEvent(
                        order_id=order.id,
                        status=OrderStatus.CANCELLED,
                        occurred_at=self._context.clock(),
                    )
                )
                await session.flush()
            elif status is not OrderStatus.CANCELLED:
                raise ConflictError(
                    f"The order is {status} and can no longer be cancelled",
                    code="cannot_cancel",
                )
            return await self._response(session, order)

    async def recent(self, user_id: uuid.UUID, limit: int = 20) -> list[OrderResponse]:
        async with self._context.sessions.begin() as session:
            ids = await session.scalars(
                select(Order.id)
                .where(Order.user_id == user_id)
                .order_by(Order.placed_at.desc())
                .limit(limit)
            )
            return [
                await self._response(session, await self._advanced_order(session, user_id, id_))
                for id_ in ids.all()
            ]

    async def _advanced_order(
        self, session: AsyncSession, user_id: uuid.UUID, order_id: uuid.UUID | None
    ) -> Order:
        """Lock the order and bring its status up to date from the stored times.

        Nothing runs in the background, so a sleeping or restarted server never stalls an order.
        """
        query = select(Order).where(Order.user_id == user_id)
        if order_id is not None:
            query = query.where(Order.id == order_id)
        order = await session.scalar(
            query.order_by(Order.placed_at.desc()).limit(1).with_for_update()
        )
        if order is None:
            raise NotFoundError("No such order" if order_id else "This user has no orders yet")
        if order.status == OrderStatus.CANCELLED:
            return order
        timeline = self._timeline(order)
        reached = [(status, at) for status, at in timeline if at <= self._context.clock()]
        if reached and order.status != reached[-1][0]:
            order.status = reached[-1][0]
            await session.execute(
                insert(OrderEvent)
                .values(
                    [
                        {"order_id": order.id, "status": status, "occurred_at": at}
                        for status, at in reached
                    ]
                )
                .on_conflict_do_nothing()
            )
            await session.flush()
        return order

    def _timeline(self, order: Order) -> list[tuple[OrderStatus, datetime]]:
        speed = self._context.settings.simulator_speed
        return order_timeline(order.placed_at, order.prep_minutes, order.eta_minutes, speed)

    async def _response(self, session: AsyncSession, order: Order) -> OrderResponse:
        restaurant = await session.get_one(Restaurant, order.restaurant_id)
        items = await session.scalars(
            select(OrderItem).where(OrderItem.order_id == order.id).order_by(OrderItem.dish_id)
        )
        events = await session.scalars(
            select(OrderEvent)
            .where(OrderEvent.order_id == order.id)
            .order_by(OrderEvent.occurred_at)
        )
        return OrderResponse(
            order_id=order.id,
            status=OrderStatus(order.status),
            restaurant_name=restaurant.name,
            items=[
                LineItem(
                    dish_id=item.dish_id,
                    name=item.dish_name,
                    quantity=item.quantity,
                    unit_price=item.unit_price,
                    line_total=item.unit_price * item.quantity,
                )
                for item in items
            ],
            total=order.total,
            delivery_address=order.delivery_address,
            placed_at=order.placed_at,
            estimated_delivery_at=self._timeline(order)[-1][1],
            can_cancel=order.status in CANCELLABLE,
            note=demo_note(self._context.settings.simulator_speed),
            history=[
                StatusEvent(status=OrderStatus(event.status), at=event.occurred_at)
                for event in events
            ],
        )


# ---------------------------------------------------------------------- helpers
def _snapshot(quote: Quote) -> list[dict[str, object]]:
    return [line.model_dump(include=set(LineItem.model_fields)) for line in quote.lines]


def _still_matches(preview: OrderPreview, cart: Cart, profile: Profile, quote: Quote) -> bool:
    """Compare what the user saw with what would be ordered now."""
    return (
        preview.cart_id == cart.id
        and preview.cart_version == cart.version
        and preview.items == _snapshot(quote)
        and preview.total == quote.total
        and preview.eta_minutes == quote.eta_minutes
        and preview.effective_budget == quote.spending.effective_budget
        and preview.requires_budget_override == quote.spending.exceeds_default_budget
        and preview.requires_high_value == quote.spending.is_high_value
        and preview.delivery_address == delivery_address(profile)
        and (preview.delivery_lat, preview.delivery_lng) == delivery_point(profile)
    )


async def _approvals(session: AsyncSession, preview_id: uuid.UUID) -> set[ApprovalKind]:
    kinds: Sequence[str] = (
        await session.scalars(select(Approval.kind).where(Approval.preview_id == preview_id))
    ).all()
    return {ApprovalKind(kind) for kind in kinds}


def _missing_approvals(
    preview: OrderPreview, approved: set[ApprovalKind], channel: Channel, second_id_used: bool
) -> set[ApprovalKind]:
    """A budget override and a Genie order always need an approval the user recorded.

    The second confirmation id only ever stands in for the high-value approval, and never for
    Genie, whose user can be asked directly.
    """
    required = set()
    if channel is Channel.GENIE:
        required.add(ApprovalKind.ORDER)
    if preview.requires_budget_override:
        required.add(ApprovalKind.BUDGET_OVERRIDE)
    if preview.requires_high_value and not (second_id_used and channel is not Channel.GENIE):
        required.add(ApprovalKind.HIGH_VALUE)
    return required - approved


def _empty_cart() -> PolicyError:
    return PolicyError("The cart is empty", code="cart_empty")


def _over_budget(quote: Quote, hint: str) -> PolicyError:
    budget = quote.spending.effective_budget
    return PolicyError(
        f"The total of Rs {quote.total} is over the budget of Rs {budget}. {hint}",
        code="over_budget",
        details=[{"total": quote.total, "budget": budget}],
    )

"""Group orders: a shared link lets friends add dishes to the host's cart.

A friend proves who they are with a random token and can only change their own dishes. Every dish is
checked against that friend's diet and allergens when it is added, and again in `quote_cart` at each
preview and at placement. Only the host can order, and only the host pays.
"""

from __future__ import annotations

import hashlib
import secrets
import uuid
from datetime import timedelta

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ConflictError, NotFoundError, PolicyError, UnauthorizedError
from app.guardrails.availability import accepts_orders
from app.guardrails.food import dish_problems
from app.models import Cart, CartItem, Dish, GroupGuest, GroupItem, GroupOrder, Order, Restaurant
from app.models.enums import CartStatus
from app.models.group import MAX_GUESTS
from app.schemas.group import (
    GroupInfo,
    GroupState,
    GuestLine,
    GuestMenu,
    GuestView,
    HostGroup,
    HostGuest,
    JoinGroupRequest,
)
from app.services.carts import get_or_create_cart
from app.services.catalogue import CatalogueService
from app.services.context import ServiceContext
from app.services.orders import OrderService
from app.services.queries import cart_changed, load_profile, lock_active_cart

GROUP_LIFETIME = timedelta(hours=3)


class GroupService:
    def __init__(
        self, context: ServiceContext, catalogue: CatalogueService, orders: OrderService
    ) -> None:
        self._context = context
        self._catalogue = catalogue
        self._orders = orders

    # ------------------------------------------------------------------ the host
    async def start(self, user_id: uuid.UUID, restaurant_id: str | None) -> HostGroup:
        """Starting again returns the same link, for longer."""
        expires_at = self._context.clock() + GROUP_LIFETIME
        async with self._context.sessions.begin() as session:
            cart = await get_or_create_cart(session, user_id)
            group = await _group_of(session, cart)
            if group is not None:
                group.expires_at = expires_at
                return await self._host_view(session, group)
            chosen = cart.restaurant_id or restaurant_id
            restaurant = await session.get(Restaurant, chosen) if chosen else None
            if restaurant is None:
                raise NotFoundError("Choose a restaurant for the group first")
            profile = await load_profile(session, user_id)
            if restaurant.city != profile.city:
                raise PolicyError(
                    f"{restaurant.name} does not deliver to {profile.city}",
                    code="outside_delivery_area",
                )
            self._check_open(restaurant)
            cart.restaurant_id = restaurant.id
            await session.flush()
            group = GroupOrder(
                id=uuid.uuid4(),
                cart_id=cart.id,
                restaurant_id=restaurant.id,
                locked=False,
                expires_at=expires_at,
            )
            session.add(group)
            await session.flush()
            return await self._host_view(session, group)

    async def current(self, user_id: uuid.UUID) -> HostGroup | None:
        async with self._context.sessions() as session:
            cart = await session.scalar(
                select(Cart).where(Cart.user_id == user_id, Cart.status == CartStatus.ACTIVE)
            )
            group = await _group_of(session, cart) if cart else None
            return await self._host_view(session, group) if group else None

    async def lock(self, user_id: uuid.UUID, locked: bool) -> HostGroup:
        """While locked, friends can look but not change anything."""
        async with self._context.sessions.begin() as session:
            _, group = await self._host_group(session, user_id)
            group.locked = locked
            await session.flush()
            return await self._host_view(session, group)

    async def end(self, user_id: uuid.UUID) -> None:
        """Ends the link and takes the friends' dishes out of the cart."""
        async with self._context.sessions.begin() as session:
            cart, group = await self._host_group(session, user_id)
            await session.delete(group)
            await session.flush()
            if not await session.scalar(
                select(CartItem.dish_id).where(CartItem.cart_id == cart.id).limit(1)
            ):
                cart.restaurant_id = None
            await cart_changed(session, cart, self._context.clock())

    async def remove_guest(self, user_id: uuid.UUID, guest_id: uuid.UUID) -> HostGroup:
        async with self._context.sessions.begin() as session:
            cart, group = await self._host_group(session, user_id)
            removed = await session.execute(
                delete(GroupGuest)
                .where(GroupGuest.id == guest_id, GroupGuest.group_id == group.id)
                .returning(GroupGuest.id)
            )
            if removed.first() is None:
                raise NotFoundError("That friend is not in this group")
            await cart_changed(session, cart, self._context.clock())
            return await self._host_view(session, group)

    # ------------------------------------------------------------------ a friend
    async def info(self, group_id: uuid.UUID) -> GroupInfo:
        async with self._context.sessions() as session:
            group, cart = await _open_link(session, group_id)
            restaurant = await session.get_one(Restaurant, group.restaurant_id)
            order_id = await self._order_id(session, cart)
            info = GroupInfo(
                restaurant_name=restaurant.name,
                city=restaurant.city,
                cuisine=restaurant.cuisine,
                state=self._state(group, cart),
            )
        if order_id is not None:
            info.order_status = (await self._orders.track(cart.user_id, order_id)).status
        return info

    async def join(self, group_id: uuid.UUID, request: JoinGroupRequest) -> str:
        """Returns the friend's token. Only its hash is stored."""
        token = secrets.token_urlsafe(32)
        async with self._context.sessions.begin() as session:
            _, group = await self._changeable(session, group_id)
            taken = set(
                await session.scalars(
                    select(GroupGuest.number).where(GroupGuest.group_id == group.id)
                )
            )
            number = next((n for n in range(1, MAX_GUESTS + 1) if n not in taken), None)
            if number is None:
                raise ConflictError(f"This group is full ({MAX_GUESTS} friends)", code="group_full")
            session.add(
                GroupGuest(
                    id=uuid.uuid4(),
                    group_id=group.id,
                    number=number,
                    name=request.name,
                    diet=request.diet,
                    allergens=request.allergens,
                    token_hash=_hash(token),
                )
            )
        return token

    async def view(self, group_id: uuid.UUID, token: str | None) -> GuestView:
        info = await self.info(group_id)
        async with self._context.sessions() as session:
            guest = await _guest(session, group_id, token)
            lines = (await _lines(session, group_id)).get(guest.id, [])
            return GuestView(**info.model_dump(), name=guest.name, items=lines, total=_total(lines))

    async def menu(self, group_id: uuid.UUID, token: str | None) -> GuestMenu:
        """The menu, marking what this friend must not order and why."""
        async with self._context.sessions() as session:
            guest = await _guest(session, group_id, token)
            group, cart = await _open_link(session, group_id)
            profile = await load_profile(session, cart.user_id)
            restaurant = await session.get_one(Restaurant, group.restaurant_id)
            return GuestMenu(
                dishes=await self._catalogue.marked_dishes(session, profile, restaurant, guest)
            )

    async def set_quantity(
        self, group_id: uuid.UUID, token: str | None, dish_id: str, quantity: int
    ) -> GuestView:
        async with self._context.sessions.begin() as session:
            cart, group = await self._changeable(session, group_id)
            guest = await _guest(session, group_id, token)
            item = await session.get(GroupItem, (guest.id, dish_id))
            if quantity == 0:
                if item is not None:
                    await session.delete(item)
            else:
                if item is None or quantity > item.quantity:
                    await self._check_orderable(session, group, guest, dish_id)
                if item is None:
                    item = GroupItem(
                        guest_id=guest.id,
                        dish_id=dish_id,
                        group_id=group.id,
                        restaurant_id=group.restaurant_id,
                        quantity=quantity,
                    )
                    session.add(item)
                item.quantity = quantity
            await cart_changed(session, cart, self._context.clock())
        return await self.view(group_id, token)

    # ------------------------------------------------------------------ internals
    async def _check_orderable(
        self, session: AsyncSession, group: GroupOrder, guest: GroupGuest, dish_id: str
    ) -> None:
        dish = await session.get(Dish, dish_id)
        if dish is None or dish.restaurant_id != group.restaurant_id:
            raise NotFoundError("That dish is not on this menu")
        self._check_open(await session.get_one(Restaurant, group.restaurant_id))
        if problems := dish_problems(guest, dish):
            raise PolicyError(
                f"{dish.name} is not safe for {guest.name}: it {' and '.join(problems)}",
                code="dish_not_allowed",
            )

    def _check_open(self, restaurant: Restaurant) -> None:
        mode = self._context.settings.availability_mode
        if not accepts_orders(restaurant, mode, self._context.clock()):
            raise PolicyError(f"{restaurant.name} is closed", code="restaurant_closed")

    async def _host_group(
        self, session: AsyncSession, user_id: uuid.UUID
    ) -> tuple[Cart, GroupOrder]:
        cart = await lock_active_cart(session, user_id)
        group = await _group_of(session, cart) if cart else None
        if cart is None or group is None:
            raise NotFoundError("There is no group order")
        return cart, group

    async def _changeable(
        self, session: AsyncSession, group_id: uuid.UUID
    ) -> tuple[Cart, GroupOrder]:
        """Takes the cart's lock, so a change can never slip in while the host orders."""
        _, cart = await _open_link(session, group_id)
        locked = await lock_active_cart(session, cart.user_id)
        group = await session.get(GroupOrder, group_id, populate_existing=True)
        if group is None:
            raise _ended()
        if locked is None or locked.id != group.cart_id:
            raise ConflictError("This order was already placed", code="group_closed")
        state = self._state(group, locked)
        if state != "open":
            reason = "has expired" if state == "expired" else "is locked by the host"
            raise ConflictError(f"This group order {reason}", code="group_closed")
        return locked, group

    def _state(self, group: GroupOrder, cart: Cart) -> GroupState:
        if cart.status == CartStatus.ORDERED:
            return "ordered"
        if group.expires_at <= self._context.clock():
            return "expired"
        return "locked" if group.locked else "open"

    async def _order_id(self, session: AsyncSession, cart: Cart) -> uuid.UUID | None:
        return await session.scalar(select(Order.id).where(Order.cart_id == cart.id))

    async def _host_view(self, session: AsyncSession, group: GroupOrder) -> HostGroup:
        restaurant = await session.get_one(Restaurant, group.restaurant_id)
        guests = await session.scalars(
            select(GroupGuest).where(GroupGuest.group_id == group.id).order_by(GroupGuest.number)
        )
        lines = await _lines(session, group.id)
        return HostGroup(
            id=group.id,
            restaurant_id=restaurant.id,
            restaurant_name=restaurant.name,
            locked=group.locked,
            expires_at=group.expires_at,
            guests=[
                HostGuest(
                    id=guest.id,
                    number=guest.number,
                    name=guest.name,
                    items=lines.get(guest.id, []),
                    total=_total(lines.get(guest.id, [])),
                )
                for guest in guests
            ],
        )


# ---------------------------------------------------------------------- helpers
def _hash(token: str) -> bytes:
    return hashlib.sha256(token.encode()).digest()


def _total(lines: list[GuestLine]) -> int:
    return sum(line.line_total for line in lines)


def _ended() -> NotFoundError:
    return NotFoundError("This group order has ended", code="group_ended")


async def _group_of(session: AsyncSession, cart: Cart) -> GroupOrder | None:
    return await session.scalar(
        select(GroupOrder)
        .where(GroupOrder.cart_id == cart.id)
        .execution_options(populate_existing=True)
    )


async def _open_link(session: AsyncSession, group_id: uuid.UUID) -> tuple[GroupOrder, Cart]:
    row = (
        await session.execute(
            select(GroupOrder, Cart)
            .join(Cart, Cart.id == GroupOrder.cart_id)
            .where(GroupOrder.id == group_id)
        )
    ).first()
    if row is None:
        raise _ended()
    return row[0], row[1]


async def _guest(session: AsyncSession, group_id: uuid.UUID, token: str | None) -> GroupGuest:
    guest = await session.scalar(
        select(GroupGuest).where(
            GroupGuest.group_id == group_id, GroupGuest.token_hash == _hash(token or "")
        )
    )
    if guest is None:
        raise UnauthorizedError("Join this group order first", code="not_a_guest")
    return guest


async def _lines(session: AsyncSession, group_id: uuid.UUID) -> dict[uuid.UUID, list[GuestLine]]:
    rows = await session.execute(
        select(GroupItem, Dish, GroupGuest)
        .join(Dish, Dish.id == GroupItem.dish_id)
        .join(GroupGuest, GroupGuest.id == GroupItem.guest_id)
        .where(GroupItem.group_id == group_id)
        .order_by(GroupItem.added_at, Dish.id)
    )
    lines: dict[uuid.UUID, list[GuestLine]] = {}
    for item, dish, guest in rows:
        lines.setdefault(guest.id, []).append(
            GuestLine(
                dish_id=dish.id,
                name=dish.name,
                quantity=item.quantity,
                unit_price=dish.price,
                line_total=dish.price * item.quantity,
                guest=guest.number,
                problems=dish_problems(guest, dish),
            )
        )
    return lines

"""The user's single active cart, always from one restaurant."""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ConflictError, NotFoundError, PolicyError
from app.guardrails.availability import accepts_orders
from app.guardrails.food import Stated, dish_problems
from app.guardrails.spending import SpendingCheck, check_spending
from app.models import Cart, CartItem, Dish, Profile, Restaurant
from app.models.commerce import MAX_ITEM_QUANTITY
from app.models.enums import CartStatus, VegType
from app.schemas.commerce import AddItemRequest, CartLine, CartResponse, CartRestaurant
from app.services.context import ServiceContext
from app.services.delivery import distance_to, eta_minutes
from app.services.queries import invalidate_previews, load_profile, lock_active_cart


@dataclass(frozen=True)
class Quote:
    """A cart priced and checked against the database as it is right now."""

    restaurant: Restaurant
    accepting_orders: bool
    lines: list[CartLine]
    total: int
    prep_minutes: int
    eta_minutes: int
    spending: SpendingCheck


async def quote_cart(
    session: AsyncSession,
    context: ServiceContext,
    cart: Cart,
    profile: Profile,
    stated: Stated | None = None,
) -> Quote | None:
    """None when the cart is empty."""
    rows = (
        await session.execute(
            select(CartItem.quantity, Dish, Restaurant)
            .join(Dish, Dish.id == CartItem.dish_id)
            .join(Restaurant, Restaurant.id == CartItem.restaurant_id)
            .where(CartItem.cart_id == cart.id)
            .order_by(CartItem.added_at, Dish.id)
            .execution_options(populate_existing=True)
        )
    ).all()
    if not rows:
        return None
    restaurant: Restaurant = rows[0][2]
    lines = [
        CartLine(
            dish_id=dish.id,
            name=dish.name,
            quantity=quantity,
            unit_price=dish.price,
            line_total=dish.price * quantity,
            veg_type=VegType(dish.veg_type),
            spice_level=dish.spice_level,
            allergens=dish.allergens,
            problems=dish_problems(profile, dish, stated),
        )
        for quantity, dish, _ in rows
    ]
    total = sum(line.line_total for line in lines)
    settings = context.settings
    prep_times = [dish.prep_minutes for _, dish, _ in rows]
    return Quote(
        restaurant=restaurant,
        accepting_orders=restaurant.city == profile.city
        and accepts_orders(restaurant, settings.availability_mode, context.clock()),
        lines=lines,
        total=total,
        prep_minutes=max(prep_times),
        eta_minutes=eta_minutes(
            prep_times, distance_to(profile, restaurant), settings.delivery_speed_kmh
        ),
        spending=check_spending(
            total,
            default_budget=profile.default_budget,
            order_budget=cart.order_budget,
            high_value_above=settings.high_value_order_threshold,
        ),
    )


class CartService:
    def __init__(self, context: ServiceContext) -> None:
        self._context = context

    async def view(self, user_id: uuid.UUID) -> CartResponse:
        async with self._context.sessions() as session:
            profile = await load_profile(session, user_id)
            cart = await session.scalar(
                select(Cart).where(Cart.user_id == user_id, Cart.status == CartStatus.ACTIVE)
            )
            return await self._response(session, cart, profile)

    async def add(self, user_id: uuid.UUID, request: AddItemRequest) -> CartResponse:
        """Adds to the quantity already in the cart. Unsafe dishes are refused, never swapped."""
        async with self._context.sessions.begin() as session:
            cart = await self._get_or_create(session, user_id)
            profile = await load_profile(session, user_id)
            dish = await session.get(Dish, request.dish_id)
            if dish is None:
                raise NotFoundError(f"No dish has id {request.dish_id}")
            restaurant = await session.get_one(Restaurant, dish.restaurant_id)
            self._check_orderable(profile, restaurant, dish, request.stated)
            if cart.restaurant_id not in (None, restaurant.id):
                raise ConflictError(
                    "The cart already has dishes from another restaurant. Ask the user before "
                    "removing them.",
                    code="different_restaurant",
                    details=[{"cart_restaurant_id": cart.restaurant_id}],
                )
            cart.restaurant_id = restaurant.id
            await session.flush()
            item = await session.get(CartItem, (cart.id, dish.id))
            if item is None:
                item = CartItem(
                    cart_id=cart.id, dish_id=dish.id, restaurant_id=restaurant.id, quantity=0
                )
                session.add(item)
            item.quantity += request.quantity
            if item.quantity > MAX_ITEM_QUANTITY:
                raise PolicyError(
                    f"At most {MAX_ITEM_QUANTITY} of one dish per order", code="quantity_limit"
                )
            return await self._changed(session, cart, profile)

    async def set_quantity(self, user_id: uuid.UUID, dish_id: str, quantity: int) -> CartResponse:
        async with self._context.sessions.begin() as session:
            cart, item = await self._locked_item(session, user_id, dish_id)
            profile = await load_profile(session, user_id)
            if quantity > item.quantity:
                dish = await session.get_one(Dish, dish_id)
                restaurant = await session.get_one(Restaurant, dish.restaurant_id)
                self._check_orderable(profile, restaurant, dish)
            item.quantity = quantity
            return await self._changed(session, cart, profile)

    async def remove(self, user_id: uuid.UUID, dish_id: str) -> CartResponse:
        async with self._context.sessions.begin() as session:
            cart, item = await self._locked_item(session, user_id, dish_id)
            await session.delete(item)
            await session.flush()
            if not await session.scalar(
                select(CartItem.dish_id).where(CartItem.cart_id == cart.id).limit(1)
            ):
                cart.restaurant_id = None
            return await self._changed(session, cart, await load_profile(session, user_id))

    async def clear(self, user_id: uuid.UUID) -> CartResponse:
        """Empties the cart and forgets its order budget."""
        async with self._context.sessions.begin() as session:
            profile = await load_profile(session, user_id)
            cart = await lock_active_cart(session, user_id)
            if cart is None:
                return await self._response(session, None, profile)
            await session.execute(delete(CartItem).where(CartItem.cart_id == cart.id))
            cart.restaurant_id = None
            cart.order_budget = None
            return await self._changed(session, cart, profile)

    async def set_order_budget(
        self, user_id: uuid.UUID, amount: int | None, *, only_lower: bool = False
    ) -> CartResponse:
        """Strict limit for this order. Agents pass `only_lower`: raising it is the user's call."""
        async with self._context.sessions.begin() as session:
            cart = await self._get_or_create(session, user_id)
            profile = await load_profile(session, user_id)
            if only_lower and cart.order_budget is not None:
                amount = cart.order_budget if amount is None else min(amount, cart.order_budget)
            if amount == cart.order_budget:
                return await self._response(session, cart, profile)
            cart.order_budget = amount
            return await self._changed(session, cart, profile)

    # ------------------------------------------------------------------ internals
    async def _get_or_create(self, session: AsyncSession, user_id: uuid.UUID) -> Cart:
        await session.execute(
            insert(Cart).values(id=uuid.uuid4(), user_id=user_id).on_conflict_do_nothing()
        )
        cart = await lock_active_cart(session, user_id)
        if cart is None:  # ordered by a concurrent request between the two statements
            raise ConflictError("The cart changed at the same time. Try again.")
        return cart

    async def _locked_item(
        self, session: AsyncSession, user_id: uuid.UUID, dish_id: str
    ) -> tuple[Cart, CartItem]:
        cart = await lock_active_cart(session, user_id)
        item = await session.get(CartItem, (cart.id, dish_id)) if cart else None
        if cart is None or item is None:
            raise NotFoundError(f"Dish {dish_id} is not in the cart", code="not_in_cart")
        return cart, item

    def _check_orderable(
        self, profile: Profile, restaurant: Restaurant, dish: Dish, stated: Stated | None = None
    ) -> None:
        if restaurant.city != profile.city:
            raise PolicyError(
                f"{restaurant.name} is in {restaurant.city} and does not deliver to {profile.city}",
                code="outside_delivery_area",
            )
        mode = self._context.settings.availability_mode
        if not accepts_orders(restaurant, mode, self._context.clock()):
            raise PolicyError(f"{restaurant.name} is closed", code="restaurant_closed")
        if problems := dish_problems(profile, dish, stated):
            raise PolicyError(
                f"{dish.name} cannot be ordered for this user: it {' and '.join(problems)}",
                code="dish_not_allowed",
                details=[{"dish_id": dish.id, "problems": problems}],
            )

    async def _changed(self, session: AsyncSession, cart: Cart, profile: Profile) -> CartResponse:
        """Every change ends open previews: they no longer show what would be ordered."""
        cart.version += 1
        await session.flush()
        await invalidate_previews(session, cart.id, self._context.clock())
        return await self._response(session, cart, profile)

    async def _response(
        self, session: AsyncSession, cart: Cart | None, profile: Profile
    ) -> CartResponse:
        quote = await quote_cart(session, self._context, cart, profile) if cart else None
        if quote is None:
            spending = check_spending(
                0,
                default_budget=profile.default_budget,
                order_budget=cart.order_budget if cart else None,
                high_value_above=self._context.settings.high_value_order_threshold,
            )
            return CartResponse(
                restaurant=None,
                items=[],
                total=0,
                eta_minutes=None,
                effective_budget=spending.effective_budget,
                over_budget=False,
            )
        budget = quote.spending.effective_budget
        return CartResponse(
            restaurant=CartRestaurant(
                id=quote.restaurant.id,
                name=quote.restaurant.name,
                accepting_orders=quote.accepting_orders,
            ),
            items=quote.lines,
            total=quote.total,
            eta_minutes=quote.eta_minutes,
            effective_budget=budget,
            over_budget=budget is not None and quote.total > budget,
        )

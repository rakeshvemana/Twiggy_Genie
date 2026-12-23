"""Restaurant search and menus. Read-only."""

from __future__ import annotations

import re
import uuid
from collections import defaultdict

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import NotFoundError
from app.guardrails.availability import accepts_orders
from app.guardrails.food import Restrictions, dish_problems
from app.models import Dish, Profile, Restaurant
from app.models.enums import VegType
from app.schemas.commerce import (
    DishSummary,
    MenuDish,
    MenuResponse,
    RestaurantSummary,
    SearchFilters,
    SearchResponse,
    SearchResult,
)
from app.services.context import ServiceContext
from app.services.delivery import distance_to, eta_minutes
from app.services.queries import load_profile

DISHES_SHOWN = 5


def _words(value: str) -> list[str]:
    """Lower-case words without a plural "s", so "biryanis" finds "Biryani"."""
    words = re.findall(r"\w+", value.lower())
    return [word.removesuffix("s") if len(word) > 3 else word for word in words]


def matches_text(query: str, value: str) -> bool:
    haystack = value.lower()
    return all(word in haystack for word in _words(query))


def dish_matches(filters: SearchFilters, dish: Dish, eta: int) -> bool:
    return (
        (not filters.veg_only or dish.veg_type == VegType.VEG)
        and (filters.max_price is None or dish.price <= filters.max_price)
        and (filters.max_eta_minutes is None or eta <= filters.max_eta_minutes)
        and (filters.min_spice is None or dish.spice_level >= filters.min_spice)
        and (filters.max_spice is None or dish.spice_level <= filters.max_spice)
    )


class CatalogueService:
    def __init__(self, context: ServiceContext) -> None:
        self._context = context

    async def search(self, user_id: uuid.UUID, filters: SearchFilters) -> SearchResponse:
        """Open restaurants in the user's city that have a matching dish the user may eat."""
        async with self._context.sessions() as session:
            profile = await load_profile(session, user_id)
            rows = await session.execute(
                select(Restaurant, Dish)
                .join(Dish, Dish.restaurant_id == Restaurant.id)
                .where(Restaurant.city == profile.city, Restaurant.is_open)
            )
            menus: defaultdict[Restaurant, list[Dish]] = defaultdict(list)
            for restaurant, dish in rows:
                menus[restaurant].append(dish)

        results = []
        for restaurant, dishes in menus.items():
            summary = self._summary(profile, restaurant)
            if (
                not summary.accepting_orders
                or (filters.cuisine and not matches_text(filters.cuisine, restaurant.cuisine))
                or (filters.min_rating is not None and restaurant.rating < filters.min_rating)
            ):
                continue
            matching = []
            for dish in self._named_dishes(filters.query, restaurant, dishes):
                shown = self._dish(profile, restaurant, dish)
                if dish_matches(filters, dish, shown.eta_minutes) and not dish_problems(
                    profile, dish, filters.stated
                ):
                    matching.append(shown)
            if matching:
                matching.sort(key=lambda dish: (-dish.rating, dish.price, dish.id))
                results.append(
                    SearchResult(
                        **summary.model_dump(),
                        matching_dish_count=len(matching),
                        matching_dishes=matching[:DISHES_SHOWN],
                    )
                )
        results.sort(key=lambda found: (-found.rating, found.distance_km, found.id))
        message = (
            "Only open restaurants and dishes that fit the user's diet and allergens are shown."
        )
        if not results:
            message = (
                f"Nothing in {profile.city} matches these filters and the user's diet and "
                "allergens. Do not invent a dish, and do not loosen a limit the user gave without "
                "asking them."
            )
            if filters.query:
                message += (
                    " The query must be a name: if it was a description such as 'spicy', search "
                    "again without a query and with the same filters."
                )
        elif filters.query and not any(
            matches_text(filters.query, dish.name)
            for found in results
            for dish in found.matching_dishes
        ):
            message += (
                f" No available dish is named '{filters.query}': these restaurants match by their "
                "name or cuisine only. If the user wanted that dish, tell them and offer a choice."
            )
        return SearchResponse(
            city=profile.city,
            total_restaurants=len(results),
            restaurants=results[: filters.limit],
            message=message,
        )

    async def menu(self, user_id: uuid.UUID, restaurant_id: str) -> MenuResponse:
        """The full menu, marking what this user must not order and why."""
        async with self._context.sessions() as session:
            profile = await load_profile(session, user_id)
            restaurant = await session.get(Restaurant, restaurant_id)
            if restaurant is None:
                raise NotFoundError(f"No restaurant has id {restaurant_id}")
            return MenuResponse(
                restaurant=self._summary(profile, restaurant),
                delivers_to_user=restaurant.city == profile.city,
                dishes=await self.marked_dishes(session, profile, restaurant, profile),
            )

    async def marked_dishes(
        self,
        session: AsyncSession,
        profile: Profile,
        restaurant: Restaurant,
        eater: Restrictions,
    ) -> list[MenuDish]:
        """`profile` says where the food goes, `eater` whose diet and allergens count."""
        dishes = await session.scalars(
            select(Dish).where(Dish.restaurant_id == restaurant.id).order_by(Dish.id)
        )
        return [
            MenuDish(
                **self._dish(profile, restaurant, dish).model_dump(),
                allowed=not (problems := dish_problems(eater, dish)),
                problems=problems,
            )
            for dish in dishes
        ]

    @staticmethod
    def _named_dishes(query: str | None, restaurant: Restaurant, dishes: list[Dish]) -> list[Dish]:
        """Dishes with that name; failing that, the whole menu of a restaurant or cuisine."""
        if not query:
            return dishes
        named = [dish for dish in dishes if matches_text(query, dish.name)]
        if named:
            return named
        labels = (restaurant.name, restaurant.cuisine)
        return dishes if any(matches_text(query, label) for label in labels) else []

    def _summary(self, profile: Profile, restaurant: Restaurant) -> RestaurantSummary:
        return RestaurantSummary(
            id=restaurant.id,
            name=restaurant.name,
            city=restaurant.city,
            cuisine=restaurant.cuisine,
            rating=restaurant.rating,
            price_band=restaurant.price_band,
            open_hours=restaurant.open_hours,
            accepting_orders=accepts_orders(
                restaurant, self._context.settings.availability_mode, self._context.clock()
            ),
            distance_km=round(distance_to(profile, restaurant), 1),
        )

    def _dish(self, profile: Profile, restaurant: Restaurant, dish: Dish) -> DishSummary:
        return DishSummary(
            id=dish.id,
            name=dish.name,
            price=dish.price,
            veg_type=VegType(dish.veg_type),
            jain_friendly=dish.jain_friendly,
            spice_level=dish.spice_level,
            allergens=dish.allergens,
            rating=dish.rating,
            prep_minutes=dish.prep_minutes,
            eta_minutes=eta_minutes(
                [dish.prep_minutes],
                distance_to(profile, restaurant),
                self._context.settings.delivery_speed_kmh,
            ),
        )

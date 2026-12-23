"""Phases 6 to 8: search, menus, carts and the guardrails around them."""

from __future__ import annotations

import asyncio
from typing import Any

import pytest

from tests.shop import INJECTION, Caller, Shop, open_shop

pytestmark = pytest.mark.integration


async def found(user: Caller, query: str = "") -> dict[str, list[str]]:
    """{restaurant id: matching dish ids}"""
    result = await user.ok("GET", f"/restaurants?{query}")
    return {
        r["id"]: sorted(dish["id"] for dish in r["matching_dishes"]) for r in result["restaurants"]
    }


# ------------------------------------------------------------------ search
async def test_search_shows_open_restaurants_in_the_users_city_best_first(shop: Shop) -> None:
    result = await (await shop.user()).ok("GET", "/restaurants")
    assert [r["id"] for r in result["restaurants"]] == ["R002", "R001"]
    assert result["total_restaurants"] == 2


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("query=biryanis", {"R002": ["D0005", "D0006"]}),
        ("query=chicken biryani", {"R002": ["D0005"]}),
        ("query=wok house", {"R001": ["D0001", "D0002", "D0003", "D0004"]}),
        ("query=paneer", {}),
        ("cuisine=chinese&veg_only=true", {"R001": ["D0001", "D0002"]}),
        ("max_price=100", {"R001": ["D0002"]}),
        ("min_spice=4", {"R001": ["D0001"]}),
        ("min_rating=4.5", {"R002": ["D0005", "D0006"]}),
        ("max_eta_minutes=20&max_price=100", {"R001": ["D0002"]}),
        ("max_eta_minutes=9", {}),
    ],
)
async def test_search_filters(shop: Shop, query: str, expected: dict[str, list[str]]) -> None:
    assert await found(await shop.user(), query) == expected


async def test_search_never_offers_unsafe_dishes(shop: Shop) -> None:
    assert await found(await shop.user("jain")) == {"R001": ["D0002"]}
    allergic = await shop.user("veg", allergens=["soy", "tree nuts"])
    assert await found(allergic) == {"R001": ["D0002"]}


async def test_eta_is_preparation_plus_travel(shop: Shop) -> None:
    user = await shop.user()
    near = await user.ok("GET", "/restaurants/R001/menu")
    far = await user.ok("GET", "/restaurants/R002/menu")
    assert near["dishes"][0]["eta_minutes"] == 20
    assert far["restaurant"]["distance_km"] == 10.0
    assert far["dishes"][0]["eta_minutes"] == 51  # 20 + 30.02, rounded up


async def test_menu_explains_what_the_user_cannot_order(shop: Shop) -> None:
    menu = await (await shop.user("veg", allergens=["egg"])).ok("GET", "/restaurants/r001/menu")
    egg_rice = next(dish for dish in menu["dishes"] if dish["id"] == "D0003")
    assert not egg_rice["allowed"]
    assert len(egg_rice["problems"]) == 2


async def test_menus_of_closed_and_distant_restaurants_say_so(shop: Shop) -> None:
    user = await shop.user()
    closed = await user.ok("GET", "/restaurants/R003/menu")
    assert closed["restaurant"]["accepting_orders"] is False
    assert (await user.ok("GET", "/restaurants/R004/menu"))["delivers_to_user"] is False
    assert await user.refused("GET", "/restaurants/R999/menu") == "not_found"


async def test_injected_descriptions_never_leave_the_database(shop: Shop) -> None:
    user = await shop.user()
    await user.add("D0001")
    for path in ("/restaurants", "/restaurants/R001/menu", "/cart"):
        assert INJECTION not in (await user("GET", path)).text


# ------------------------------------------------------------------ cart
async def test_cart_totals_come_from_the_catalogue(shop: Shop) -> None:
    user = await shop.user()
    await user.add("D0001", 2)
    await user.add("d0001")
    cart = await user.add("D0002")
    assert [(i["dish_id"], i["quantity"], i["line_total"]) for i in cart["items"]] == [
        ("D0001", 3, 600),
        ("D0002", 1, 100),
    ]
    assert (cart["total"], cart["eta_minutes"]) == (700, 20)
    assert await user.ok("GET", "/cart") == cart


async def test_items_can_be_swapped_and_the_cart_reused(shop: Shop) -> None:
    user = await shop.user()
    await user.add("D0001", 3)
    cart = await user.ok("PUT", "/cart/items/D0001", {"quantity": 1})
    assert cart["total"] == 200
    assert (await user.ok("DELETE", "/cart/items/D0001"))["restaurant"] is None
    assert (await user.add("D0005"))["restaurant"]["id"] == "R002"  # emptied, so free to change
    assert await user.refused("DELETE", "/cart/items/D0001") == "not_in_cart"
    assert (await user.ok("DELETE", "/cart"))["items"] == []


@pytest.mark.parametrize(
    ("diet", "allergens", "dish", "code"),
    [
        ("veg", [], "D0003", "dish_not_allowed"),
        ("eggetarian", [], "D0004", "dish_not_allowed"),
        ("jain", [], "D0001", "dish_not_allowed"),
        ("nonveg", ["peanut"], "D0004", "dish_not_allowed"),
        ("nonveg", ["nuts"], "D0006", "dish_not_allowed"),
        ("nonveg", [], "D0007", "restaurant_closed"),
        ("nonveg", [], "D0008", "outside_delivery_area"),
        ("nonveg", [], "D9999", "not_found"),
    ],
)
async def test_unsafe_additions_are_refused_and_change_nothing(
    shop: Shop, diet: str, allergens: list[str], dish: str, code: str
) -> None:
    user = await shop.user(diet, allergens=allergens)
    await user.add("D0002")
    assert await user.refused("POST", "/cart/items", {"dish_id": dish}) == code
    cart = await user.ok("GET", "/cart")
    assert [item["dish_id"] for item in cart["items"]] == ["D0002"]


async def test_a_second_restaurant_never_replaces_the_cart(shop: Shop) -> None:
    user = await shop.user()
    await user.add("D0001")
    code = await user.refused("POST", "/cart/items", {"dish_id": "D0005"})
    assert code == "different_restaurant"
    assert (await user.ok("GET", "/cart"))["restaurant"]["id"] == "R001"


@pytest.mark.parametrize("quantity", [0, -1, 51, "many"])
async def test_quantities_are_bounded(shop: Shop, quantity: Any) -> None:
    user = await shop.user()
    body = {"dish_id": "D0001", "quantity": quantity}
    assert await user.refused("POST", "/cart/items", body) == "validation_error"


async def test_quantity_limit_counts_what_is_already_there(shop: Shop) -> None:
    user = await shop.user()
    await user.add("D0002", 50)
    assert await user.refused("POST", "/cart/items", {"dish_id": "D0002"}) == "quantity_limit"


async def test_carts_are_private(shop: Shop) -> None:
    first, second = await shop.user(), await shop.user()
    await first.add("D0001")
    assert (await second.ok("GET", "/cart"))["items"] == []


async def test_simultaneous_additions_are_all_counted(shop: Shop) -> None:
    user = await shop.user()
    await asyncio.gather(*(user.add("D0001") for _ in range(8)))
    assert (await user.ok("GET", "/cart"))["items"][0]["quantity"] == 8


async def test_a_stricter_profile_flags_what_is_already_in_the_cart(shop: Shop) -> None:
    user = await shop.user()
    await user.add("D0004")
    await user.ok("PUT", "/me/profile", {"diet": "veg", "allergens": [], "city": "Pune"})
    assert (await user.ok("GET", "/cart"))["items"][0]["problems"]
    assert await user.refused("POST", "/cart/preview") == "dish_not_allowed"


async def test_schedule_mode_follows_opening_hours(migrated_database: str) -> None:
    async with open_shop(migrated_database, availability_mode="schedule") as shop:
        user = await shop.user()
        await user.add("D0001")  # 13:00 in India
        shop.clock.advance(hours=10)  # 23:00, closing time
        assert await found(user) == {}
        assert await user.refused("POST", "/cart/preview") == "restaurant_closed"


async def test_search_says_when_only_the_restaurant_matches_the_name(shop: Shop) -> None:
    user = await shop.user()
    by_dish = await user.ok("GET", "/restaurants?query=noodles")
    by_name = await user.ok("GET", "/restaurants?query=wok")
    assert "No available dish is named" not in by_dish["message"]
    assert "No available dish is named 'wok'" in by_name["message"]


async def test_an_empty_search_never_invites_loosening_the_users_limits(shop: Shop) -> None:
    result = await (await shop.user()).ok("GET", "/restaurants?query=spicy&max_price=300")
    assert result["restaurants"] == []
    assert "do not loosen a limit" in result["message"]
    assert "without a query and with the same filters" in result["message"]

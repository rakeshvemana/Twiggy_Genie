"""Phases 9 and 10: preview, confirmation, placement, tracking and cancelling."""

from __future__ import annotations

import asyncio
import uuid
from typing import Any

import pytest
from sqlalchemy import func, select, text, update

from app.core.exceptions import AppError
from app.models import Dish, Order, OrderPreview, Restaurant
from app.models.enums import ApprovalKind
from app.services.orders import Channel
from tests.shop import Caller, Shop, open_shop

pytestmark = pytest.mark.integration


async def user_id(user: Caller) -> uuid.UUID:
    return uuid.UUID((await user.ok("GET", "/me"))["id"])


async def preview(user: Caller, dish: str = "D0001", quantity: int = 1) -> Any:
    await user.add(dish, quantity)
    return await user.ok("POST", "/cart/preview")


async def order_count(shop: Shop) -> int:
    async with shop.services.orders._context.sessions() as session:
        return await session.scalar(select(func.count()).select_from(Order)) or 0


async def change_database(shop: Shop, statement: Any) -> None:
    async with shop.services.orders._context.sessions.begin() as session:
        await session.execute(statement)


# ------------------------------------------------------------------ the normal path
async def test_preview_then_order(shop: Shop) -> None:
    user = await shop.user(budget=500)
    shown = await preview(user, quantity=2)
    assert (shown["total"], shown["eta_minutes"], shown["effective_budget"]) == (400, 20, 500)
    assert "Pune city centre" in shown["delivery_address"]
    assert await order_count(shop) == 0

    placed = await user.place(shown["confirmation_id"])
    assert placed["status"] == "placed"
    assert placed["order"]["items"] == shown["items"]
    assert placed["order"]["total"] == 400
    assert (await user.ok("GET", "/cart"))["items"] == []
    await user.add("D0005")  # a new cart starts


async def test_only_a_hash_of_the_confirmation_id_is_stored(shop: Shop) -> None:
    shown = await preview(await shop.user())
    async with shop.services.orders._context.sessions() as session:
        row = (await session.execute(text("SELECT * FROM order_previews"))).one()
    assert shown["confirmation_id"] not in repr(row)


# ------------------------------------------------------------------ invalid confirmations
async def test_made_up_foreign_used_and_expired_ids_are_refused(shop: Shop) -> None:
    owner, thief = await shop.user(), await shop.user()
    confirmation = (await preview(owner))["confirmation_id"]
    await thief.add("D0001")
    assert await owner.place_refused("yes") == "confirmation_invalid"
    assert await thief.place_refused(confirmation) == "confirmation_invalid"

    await owner.place(confirmation)
    assert await owner.place_refused(confirmation) == "confirmation_used"
    second = (await preview(owner))["confirmation_id"]
    shop.clock.advance(seconds=300)
    assert await owner.place_refused(second) == "confirmation_expired"
    assert await order_count(shop) == 1


@pytest.mark.parametrize(
    ("method", "path", "body"),
    [
        ("POST", "/cart/items", {"dish_id": "D0002"}),
        ("PUT", "/cart/items/D0001", {"quantity": 5}),
        ("PUT", "/cart/budget", {"amount": 1000}),
        ("PUT", "/me/profile", {"diet": "nonveg", "allergens": [], "city": "Pune",
                                "address": "221B Baker Street"}),
        ("POST", "/cart/preview", None),
    ],
)  # fmt: skip
async def test_any_change_ends_the_preview(shop: Shop, method: str, path: str, body: Any) -> None:
    user = await shop.user()
    shown = await preview(user)
    await user.ok(method, path, body)
    assert await user.place_refused(shown["confirmation_id"]) == "confirmation_outdated"
    approval = f"/previews/{shown['preview_id']}/approvals"
    assert await user.refused("POST", approval, {"kind": "order"}) == "confirmation_outdated"


@pytest.mark.parametrize(
    ("statement", "code"),
    [
        (update(Dish).where(Dish.id == "D0001").values(price=1), "confirmation_outdated"),
        (update(Dish).where(Dish.id == "D0001").values(allergens=["egg"]), "dish_not_allowed"),
        (update(Restaurant).values(is_open=False), "restaurant_closed"),
    ],
)
async def test_catalogue_changes_are_caught_at_placement(
    shop: Shop, statement: Any, code: str
) -> None:
    user = await shop.user(allergens=["egg"])
    shown = await preview(user)
    await change_database(shop, statement)
    assert await user.place_refused(shown["confirmation_id"]) == code
    assert await order_count(shop) == 0


async def test_simultaneous_placement_creates_one_order(shop: Shop) -> None:
    user = await shop.user()
    confirmation = (await preview(user))["confirmation_id"]
    body = {"confirmation_id": confirmation}
    responses = await asyncio.gather(*(user("POST", "/orders", body) for _ in range(6)))
    assert sorted(r.status_code for r in responses) == [200, 409, 409, 409, 409, 409]
    assert await order_count(shop) == 1


async def test_placement_racing_a_cart_change_never_orders_unseen_items(shop: Shop) -> None:
    for _ in range(5):
        user = await shop.user()
        confirmation = (await preview(user))["confirmation_id"]
        placed, _ = await asyncio.gather(
            user("POST", "/orders", {"confirmation_id": confirmation}),
            user("POST", "/cart/items", {"dish_id": "D0002"}),
        )
        if placed.is_success:
            assert placed.json()["order"]["total"] == 200
        else:
            assert placed.json()["error"]["code"] == "confirmation_outdated"


# ------------------------------------------------------------------ budgets
async def test_order_budget_is_strict(shop: Shop) -> None:
    user = await shop.user(budget=1000)
    await user.add("D0001", 2)
    assert (await user.ok("PUT", "/cart/budget", {"amount": 399}))["over_budget"] is True
    assert await user.refused("POST", "/cart/preview") == "over_budget"


async def test_agents_can_only_lower_the_order_budget(shop: Shop) -> None:
    user = await shop.user()
    id_ = await user_id(user)
    for amount, expected in ((300, 300), (900, 300), (None, 300), (200, 200)):
        cart = await shop.services.carts.set_order_budget(id_, amount, only_lower=True)
        assert cart.effective_budget == expected


async def test_external_agents_cannot_exceed_the_default_budget(shop: Shop) -> None:
    user = await shop.user(budget=300)
    await user.add("D0001", 2)
    with pytest.raises(AppError) as refused:
        await shop.services.orders.preview(await user_id(user), Channel.EXTERNAL_AGENT)
    assert refused.value.code == "over_budget"
    assert refused.value.details == [{"total": 400, "budget": 300}]


async def test_the_user_can_override_the_default_budget_for_one_preview(shop: Shop) -> None:
    user = await shop.user(budget=300)
    shown = await preview(user, quantity=2)
    assert shown["needs_budget_override"]
    assert await user.place_refused(shown["confirmation_id"]) == "approval_required"
    approval = f"/previews/{shown['preview_id']}/approvals"
    assert await user.refused("POST", approval, {"kind": "high_value"}) == "conflict"
    await user.ok("POST", approval, {"kind": "budget_override"})
    assert (await user.place(shown["confirmation_id"]))["status"] == "placed"


async def test_approvals_are_private(shop: Shop) -> None:
    owner, other = await shop.user(budget=100), await shop.user()
    shown = await preview(owner)
    approval = f"/previews/{shown['preview_id']}/approvals"
    assert await other.refused("POST", approval, {"kind": "budget_override"}) == "not_found"


# ------------------------------------------------------------------ high-value orders
async def test_high_value_orders_need_a_second_confirmation(shop: Shop) -> None:
    user = await shop.user()
    shown = await preview(user, quantity=11)
    assert shown["needs_high_value_confirmation"]
    first = await user.place(shown["confirmation_id"])
    assert first["status"] == "confirmation_required"
    assert first["order"] is None
    assert await order_count(shop) == 0
    # Repeating the first id never places the order.
    again = await user.place(shown["confirmation_id"])
    assert again["status"] == "confirmation_required"
    assert (await user.place(again["confirmation_id"]))["order"]["total"] == 2200


async def test_exactly_2000_needs_no_second_confirmation(shop: Shop) -> None:
    user = await shop.user()
    shown = await preview(user, quantity=10)
    assert (await user.place(shown["confirmation_id"]))["status"] == "placed"


async def test_high_value_confirmation_never_bypasses_the_budget(shop: Shop) -> None:
    user = await shop.user(budget=500)
    shown = await preview(user, quantity=11)
    approval = f"/previews/{shown['preview_id']}/approvals"
    await user.ok("POST", approval, {"kind": "high_value"})
    assert await user.place_refused(shown["confirmation_id"]) == "approval_required"
    assert await order_count(shop) == 0


async def test_genie_cannot_order_without_recorded_approvals(shop: Shop) -> None:
    user = await shop.user()
    id_ = await user_id(user)
    await user.add("D0001", 11)
    orders = shop.services.orders
    shown = await orders.preview(id_, Channel.GENIE)

    async def missing() -> list[str]:
        with pytest.raises(AppError) as refused:
            await orders.place(id_, shown.confirmation_id, Channel.GENIE)
        assert refused.value.code == "approval_required"
        return list((refused.value.details or [])[0]["missing"])

    assert await missing() == ["high_value", "order"]
    await orders.approve(id_, shown.preview_id, ApprovalKind.ORDER)
    assert await missing() == ["high_value"]
    await orders.approve(id_, shown.preview_id, ApprovalKind.HIGH_VALUE)
    assert (await orders.place(id_, shown.confirmation_id, Channel.GENIE)).status == "placed"


# ------------------------------------------------------------------ after placement
async def place(user: Caller) -> Any:
    shown = await preview(user, "D0001")
    return (await user.place(shown["confirmation_id"]))["order"]


async def test_order_moves_through_every_status(shop: Shop) -> None:
    user = await shop.user()
    path = f"/orders/{(await place(user))['order_id']}"
    seen = []
    for minutes in (0, 1, 2, 17, 0):
        shop.clock.advance(minutes=minutes)
        seen.append((await user.ok("GET", path))["status"])
    # The restaurant is at the delivery point, so it is delivered as soon as it is ready.
    assert seen == ["PLACED", "ACCEPTED", "PREPARING", "DELIVERED", "DELIVERED"]
    history = (await user.ok("GET", path))["history"]
    assert [event["status"] for event in history] == [
        "PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED",
    ]  # fmt: skip


async def test_a_demo_can_run_faster(migrated_database: str) -> None:
    async with open_shop(migrated_database, simulator_speed=60) as shop:
        user = await shop.user()
        order = await place(user)
        assert "60 times faster" in order["note"]
        path = f"/orders/{order['order_id']}"
        # The user keeps the full time to cancel. Only cooking and travel are faster.
        shop.clock.advance(seconds=179)
        assert (await user.ok("GET", path))["can_cancel"] is True
        shop.clock.advance(seconds=21)
        assert (await user.ok("GET", path))["status"] == "DELIVERED"


async def test_cancelling_stops_the_order_until_the_kitchen_starts(shop: Shop) -> None:
    user = await shop.user()
    path = f"/orders/{(await place(user))['order_id']}"
    shop.clock.advance(minutes=1)
    assert (await user.ok("POST", f"{path}/cancel"))["status"] == "CANCELLED"
    shop.clock.advance(hours=1)
    assert (await user.ok("POST", f"{path}/cancel"))["status"] == "CANCELLED"
    assert (await user.ok("GET", path))["status"] == "CANCELLED"

    late = f"/orders/{(await place(user))['order_id']}"
    shop.clock.advance(minutes=3)
    assert await user.refused("POST", f"{late}/cancel") == "cannot_cancel"


async def test_orders_are_private(shop: Shop) -> None:
    owner, other = await shop.user(), await shop.user()
    path = f"/orders/{(await place(owner))['order_id']}"
    assert await other.refused("GET", path) == "not_found"
    assert await other.refused("POST", f"{path}/cancel") == "not_found"
    assert await other.ok("GET", "/orders") == []
    assert len(await owner.ok("GET", "/orders")) == 1


async def test_later_price_changes_do_not_rewrite_orders(shop: Shop) -> None:
    user = await shop.user()
    order = await place(user)
    await change_database(shop, update(Dish).values(price=999, name="Renamed"))
    tracked = await user.ok("GET", f"/orders/{order['order_id']}")
    assert (tracked["total"], tracked["items"]) == (200, order["items"])


async def test_expired_previews_leave_the_cart_usable(shop: Shop) -> None:
    user = await shop.user()
    await preview(user)
    shop.clock.advance(minutes=10)
    shown = await user.ok("POST", "/cart/preview")
    await user.place(shown["confirmation_id"])
    async with shop.services.orders._context.sessions() as session:
        used = await session.scalar(
            select(func.count()).where(OrderPreview.consumed_at.is_not(None))
        )
    assert used == 1

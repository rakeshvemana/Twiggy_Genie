"""Group orders: friends add dishes through a link, each checked against their own limits."""

from __future__ import annotations

import asyncio
import uuid
from dataclasses import dataclass
from typing import Any

import pytest
from sqlalchemy import text

from app.core.security import Identity, create_token
from app.models.group import MAX_GUESTS
from tests.shop import Caller, Shop

pytestmark = pytest.mark.integration


@dataclass
class Friend:
    shop: Shop
    group_id: str
    token: str

    async def __call__(self, method: str, path: str, body: Any = None) -> Any:
        return await self.shop.client.request(
            method,
            f"/api/v1/groups/{self.group_id}{path}",
            json=body,
            headers={"Authorization": f"Bearer {self.token}"},
        )

    async def put(self, dish_id: str, quantity: int = 1) -> Any:
        response = await self("PUT", f"/items/{dish_id}", {"quantity": quantity})
        assert response.status_code == 200, response.text
        return response.json()

    async def refused(self, dish_id: str, quantity: int = 1) -> str:
        response = await self("PUT", f"/items/{dish_id}", {"quantity": quantity})
        assert response.is_client_error, response.text
        return str(response.json()["error"]["code"])


async def _join(shop: Shop, group_id: str, name: str = "Asha", **limits: Any) -> Friend:
    body = {"name": name, "diet": "nonveg", "allergens": [], **limits}
    response = await shop.client.post(f"/api/v1/groups/{group_id}/guests", json=body)
    assert response.status_code == 201, response.text
    return Friend(shop, group_id, response.json()["guest_token"])


async def _group(host: Caller, restaurant_id: str | None = "R001") -> str:
    return str((await host.ok("POST", "/cart/group", {"restaurant_id": restaurant_id}))["id"])


async def test_friends_dishes_are_in_the_order_the_host_places(shop: Shop) -> None:
    host = await shop.user("veg")
    await host.add("D0002")
    group_id = await _group(host, None)
    asha = await _join(shop, group_id)
    ravi = await _join(shop, group_id, "Ravi", diet="jain")
    await asha.put("D0004", 2)  # chicken: fine for her, never for the vegetarian host
    await ravi.put("D0002")

    group = await host.ok("GET", "/cart/group")
    assert [(guest["name"], guest["total"]) for guest in group["guests"]] == [
        ("Asha", 400),
        ("Ravi", 100),
    ]
    preview = await host.ok("POST", "/cart/preview")
    assert [(i["dish_id"], i["quantity"], i["guest"]) for i in preview["items"]] == [
        ("D0002", 1, None),
        ("D0004", 2, 1),
        ("D0002", 1, 2),
    ]
    assert preview["total"] == 600
    order = (await host.place(preview["confirmation_id"]))["order"]
    assert [(i["dish_id"], i["quantity"]) for i in order["items"]] == [("D0002", 2), ("D0004", 2)]
    assert order["total"] == 600

    view = (await asha("GET", "/me")).json()
    assert (view["state"], view["order_status"], view["total"]) == ("ordered", "PLACED", 400)
    assert await asha.refused("D0002") == "group_closed"
    assert await host.ok("GET", "/cart/group") is None


@pytest.mark.parametrize(
    ("limits", "dish_id"),
    [
        ({"allergens": ["peanut"]}, "D0004"),
        ({"diet": "veg"}, "D0004"),
        ({"diet": "veg"}, "D0003"),
        ({"diet": "jain"}, "D0001"),
        ({"allergens": ["soy"]}, "D0001"),
    ],
)
async def test_each_friend_is_protected(shop: Shop, limits: dict[str, Any], dish_id: str) -> None:
    host = await shop.user()  # the host eats everything, which must not matter
    friend = await _join(shop, await _group(host), **limits)
    assert await friend.refused(dish_id) == "dish_not_allowed"
    menu = {dish["id"]: dish for dish in (await friend("GET", "/menu")).json()["dishes"]}
    assert not menu[dish_id]["allowed"]
    assert menu["D0002"]["allowed"]
    assert set(menu) == {"D0001", "D0002", "D0003", "D0004"}


async def test_a_dish_that_becomes_unsafe_for_a_friend_blocks_the_order(shop: Shop) -> None:
    host = await shop.user()
    friend = await _join(shop, await _group(host), allergens=["peanut"])
    await friend.put("D0002")
    preview = await host.ok("POST", "/cart/preview")
    async with shop.app.state.engine.begin() as db:
        await db.execute(text("UPDATE dishes SET allergens = '{peanut}' WHERE id = 'D0002'"))
    assert await host.place_refused(preview["confirmation_id"]) == "dish_not_allowed"
    assert await host.refused("POST", "/cart/preview") == "dish_not_allowed"


async def test_a_change_by_a_friend_ends_the_hosts_confirmation(shop: Shop) -> None:
    host = await shop.user()
    friend = await _join(shop, await _group(host))
    await friend.put("D0002")
    preview = await host.ok("POST", "/cart/preview")
    await friend.put("D0002", 5)
    assert await host.place_refused(preview["confirmation_id"]) == "confirmation_outdated"


async def test_friends_count_towards_the_hosts_budget(shop: Shop) -> None:
    host = await shop.user(budget=300)
    friend = await _join(shop, await _group(host))
    await friend.put("D0004", 2)
    assert (await host.ok("GET", "/cart"))["over_budget"]
    preview = await host.ok("POST", "/cart/preview")
    assert preview["needs_budget_override"]
    assert await host.place_refused(preview["confirmation_id"]) == "approval_required"


async def test_the_link_shows_nothing_about_the_host(shop: Shop) -> None:
    host = await shop.user("jain", allergens=["egg"])
    group_id = await _group(host)
    info = (await shop.client.get(f"/api/v1/groups/{group_id}")).json()
    assert info == {
        "restaurant_name": "Wok House", "city": "Pune", "cuisine": "Chinese",
        "state": "open", "order_status": None,
    }  # fmt: skip


async def test_tokens_only_open_their_own_door(shop: Shop) -> None:
    host, other = await shop.user(), await shop.user()
    group_id, other_id = await _group(host), await _group(other)
    asha = await _join(shop, group_id)
    ravi = await _join(shop, group_id, "Ravi")
    await asha.put("D0002")
    assert (await ravi("GET", "/me")).json()["items"] == []
    for token in ("", "guess", host.token):
        assert await Friend(shop, group_id, token).refused("D0002") == "not_a_guest"
    assert await Friend(shop, other_id, asha.token).refused("D0002") == "not_a_guest"
    # A friend is not a user of the shop.
    assert await Caller(shop.client, asha.token).refused("GET", "/cart") == "invalid_token"
    missing = await shop.client.get(f"/api/v1/groups/{uuid.uuid4()}")
    assert missing.status_code == 404
    guest_id = (await host.ok("GET", "/cart/group"))["guests"][0]["id"]
    assert await other.refused("DELETE", f"/cart/group/guests/{guest_id}") == "not_found"


async def test_only_this_restaurants_menu_and_sane_quantities(shop: Shop) -> None:
    friend = await _join(shop, await _group(await shop.user()))
    assert await friend.refused("D0005") == "not_found"
    assert await friend.refused("D9999") == "not_found"
    assert (await friend("PUT", "/items/D0002", {"quantity": 11})).status_code == 422
    assert (await friend("PUT", "/items/D0002", {"quantity": -1})).status_code == 422
    assert (await friend.put("D0002", 3))["total"] == 300
    assert (await friend.put("D0002", 0))["items"] == []


async def test_locking_expiry_and_ending(shop: Shop) -> None:
    host = await shop.user()
    group_id = await _group(host)
    friend = await _join(shop, group_id)
    await friend.put("D0002")
    await host.ok("PUT", "/cart/group/lock", {"locked": True})
    assert await friend.refused("D0002", 0) == "group_closed"
    await host.ok("PUT", "/cart/group/lock", {"locked": False})
    await friend.put("D0002", 2)

    shop.clock.advance(hours=4)
    assert (await friend("GET", "/me")).json()["state"] == "expired"
    assert await friend.refused("D0002") == "group_closed"
    assert await _group(host) == group_id  # the same link, for longer
    await friend.put("D0002", 1)

    assert (await host("DELETE", "/cart/group")).status_code == 204
    assert await friend.refused("D0002") == "group_ended"
    cart = await host.ok("GET", "/cart")
    assert (cart["restaurant"], cart["items"]) == (None, [])
    await host.add("D0005")  # free to choose another restaurant again


async def test_removing_a_friend_removes_their_dishes(shop: Shop) -> None:
    host = await shop.user()
    friend = await _join(shop, await _group(host))
    await friend.put("D0002")
    guest_id = (await host.ok("GET", "/cart/group"))["guests"][0]["id"]
    assert (await host.ok("DELETE", f"/cart/group/guests/{guest_id}"))["guests"] == []
    assert (await host.ok("GET", "/cart"))["items"] == []
    assert await friend.refused("D0002") == "not_a_guest"


async def test_the_cart_keeps_the_groups_restaurant(shop: Shop) -> None:
    host = await shop.user()
    await host.add("D0002")
    friend = await _join(shop, await _group(host, None))
    await friend.put("D0001")
    await host.ok("DELETE", "/cart/items/D0002")
    assert await host.refused("POST", "/cart/items", {"dish_id": "D0005"}) == "different_restaurant"
    assert (await host.ok("DELETE", "/cart"))["items"] == []
    assert await friend.refused("D0001") == "group_ended"


async def test_a_group_needs_an_open_restaurant_in_the_users_city(shop: Shop) -> None:
    host = await shop.user()
    for restaurant_id, code in (
        (None, "not_found"),
        ("R999", "not_found"),
        ("R003", "restaurant_closed"),
        ("R004", "outside_delivery_area"),
    ):
        body = {"restaurant_id": restaurant_id}
        assert await host.refused("POST", "/cart/group", body) == code


async def test_a_group_has_room_for_ten_even_when_all_join_at_once(shop: Shop) -> None:
    group_id = await _group(await shop.user())
    body = {"name": "A friend", "diet": "veg", "allergens": []}
    answers = await asyncio.gather(
        *(
            shop.client.post(f"/api/v1/groups/{group_id}/guests", json=body)
            for _ in range(MAX_GUESTS + 3)
        )
    )
    assert sorted(answer.status_code for answer in answers) == [201] * MAX_GUESTS + [409] * 3


async def test_an_order_racing_with_a_friend_matches_what_was_confirmed(shop: Shop) -> None:
    host = await shop.user()
    friend = await _join(shop, await _group(host))
    await friend.put("D0002")
    preview = await host.ok("POST", "/cart/preview")
    placed, _ = await asyncio.gather(
        host("POST", "/orders", {"confirmation_id": preview["confirmation_id"]}),
        friend("PUT", "/items/D0002", {"quantity": 9}),
    )
    if placed.is_success:
        assert placed.json()["order"]["total"] == preview["total"]
    else:
        assert placed.json()["error"]["code"] == "confirmation_outdated"


async def test_names_are_checked(shop: Shop) -> None:
    group_id = await _group(await shop.user())
    for name in ("", "   ", "x" * 31):
        body = {"name": name, "diet": "veg", "allergens": []}
        response = await shop.client.post(f"/api/v1/groups/{group_id}/guests", json=body)
        assert response.status_code == 422


async def test_agents_cannot_manage_a_group(shop: Shop) -> None:
    host = await shop.user()
    account = await host.ok("GET", "/me")
    lifetime = shop.clock() - shop.clock().replace(minute=0)
    for kind in ({"is_agent": True}, {"is_assistant": True}):
        identity = Identity(uuid.UUID(account["id"]), **kind)
        token = create_token(shop.app.state.settings, identity, shop.clock(), lifetime)
        agent = Caller(shop.client, token)
        assert await agent.refused("POST", "/cart/group", {"restaurant_id": "R001"}) == "forbidden"

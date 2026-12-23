"""Phases 11 and 12: the MCP server, used through the official client over a real socket."""

from __future__ import annotations

import asyncio
import json
import re
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import timedelta
from typing import Any, Literal

import httpx
import httpx2
import pytest
import uvicorn
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

from app.core.security import Identity, create_token
from tests.shop import INJECTION, Caller, Shop

pytestmark = pytest.mark.integration

CONTRACT = {
    "search_restaurants", "get_menu", "add_to_cart", "view_cart", "preview_order", "place_order",
    "track_order", "cancel_order",
}  # fmt: skip
Mode = Literal["auto", "legacy"]


@dataclass
class Assistant:
    """An AI assistant's connection, without the AI."""

    client: Client

    async def __call__(self, tool: str, **arguments: Any) -> dict[str, Any]:
        result = await self.client.call_tool(tool, arguments)
        assert not result.is_error, result.content
        assert result.structured_content is not None
        return result.structured_content

    async def refused(self, tool: str, **arguments: Any) -> str:
        """The error code the model is given, or the whole text when there is none."""
        result = await self.client.call_tool(tool, arguments)
        assert result.is_error, result.content
        text = str(getattr(result.content[0], "text", ""))
        code = re.search(r": \[(\w+)\] ", text)
        return code[1] if code else text


@dataclass
class Host:
    shop: Shop
    url: str

    @asynccontextmanager
    async def connect(self, token: str, mode: Mode = "auto") -> AsyncIterator[Assistant]:
        headers = {"Authorization": f"Bearer {token}"}
        async with (
            httpx2.AsyncClient(headers=headers, trust_env=False) as http,
            Client(streamable_http_client(self.url, http_client=http), mode=mode) as client,
        ):
            yield Assistant(client)

    @asynccontextmanager
    async def assistant(self, diet: str = "nonveg", **profile: Any) -> AsyncIterator[Assistant]:
        user = await self.shop.user(diet, **profile)
        async with self.connect(user.token) as assistant:
            yield assistant

    async def agent_token(self, user: Caller) -> str:
        user_id = uuid.UUID((await user.ok("GET", "/me"))["id"])
        identity = Identity(user_id, is_agent=True)
        settings = self.shop.app.state.settings
        return create_token(settings, identity, self.shop.clock(), timedelta(hours=1))


@pytest.fixture
async def host(shop: Shop) -> AsyncIterator[Host]:
    """The running app on a real port. Its lifespan already runs in the `shop` fixture."""
    config = uvicorn.Config(shop.app, port=0, lifespan="off", log_config=None)
    server = uvicorn.Server(config)
    serving = asyncio.create_task(server.serve())
    while not server.started:  # noqa: ASYNC110 - uvicorn offers no event to wait for
        await asyncio.sleep(0.01)
    port = server.servers[0].sockets[0].getsockname()[1]
    yield Host(shop, f"http://127.0.0.1:{port}/mcp")
    server.should_exit = True
    await serving


# ------------------------------------------------------------------ contract
async def test_contract_tools_and_arguments(host: Host) -> None:
    async with host.assistant() as call:
        tools = {tool.name: tool for tool in (await call.client.list_tools()).tools}
    assert set(tools) == CONTRACT | {"update_cart_item", "remove_from_cart"}
    required = {name: tool.input_schema.get("required", []) for name, tool in tools.items()}
    assert {name: args for name, args in required.items() if args} == {
        "get_menu": ["restaurant_id"],
        "add_to_cart": ["dish_id"],
        "update_cart_item": ["dish_id", "quantity"],
        "remove_from_cart": ["dish_id"],
        "place_order": ["confirmation_id"],
        "cancel_order": ["order_id"],
    }
    # Nothing a model could use to act as someone else, name a price or grant itself permission.
    arguments = {arg for tool in tools.values() for arg in tool.input_schema["properties"]}
    forbidden = {"user_id", "price", "total", "budget", "diet", "allergens", "approved"}
    assert not arguments & forbidden
    assert all(tool.description and tool.output_schema for tool in tools.values())


@pytest.mark.parametrize("mode", ["auto", "legacy"])
async def test_a_whole_order(host: Host, mode: Mode) -> None:
    user = await host.shop.user("veg", budget=500)
    async with host.connect(user.token, mode) as call:
        found = await call("search_restaurants", query="noodles", max_price=300)
        dish = found["restaurants"][0]["matching_dishes"][0]
        # Some clients also name the restaurant. The dish id already decides it.
        await call("add_to_cart", restaurant_id="R001", dish_id=dish["id"], quantity=2)
        assert (await call("view_cart"))["total"] == 400
        shown = await call("preview_order")
        placed = await call("place_order", confirmation_id=shown["confirmation_id"])
        assert (placed["status"], placed["order"]["total"]) == ("placed", 400)
        order_id = placed["order"]["order_id"]
        host.shop.clock.advance(minutes=1)
        assert (await call("track_order"))["status"] == "ACCEPTED"
        assert (await call("cancel_order", order_id=order_id))["status"] == "CANCELLED"
    # The web app sees the same order, because both use the same services.
    assert (await user.ok("GET", f"/orders/{order_id}"))["status"] == "CANCELLED"


async def test_reconnecting_keeps_the_cart(host: Host) -> None:
    user = await host.shop.user()
    async with host.connect(user.token) as call:
        await call("add_to_cart", dish_id="D0001")
    async with host.connect(user.token) as call:
        assert (await call("view_cart"))["total"] == 200


# ------------------------------------------------------------------ access
async def test_every_request_needs_a_valid_token(host: Host) -> None:
    good = (await host.shop.user()).token
    body = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
    base = {"Accept": "application/json, text/event-stream"}

    async def status(path: str = "", **headers: str) -> tuple[int, str]:
        async with httpx.AsyncClient(trust_env=False) as http:
            response = await http.post(host.url + path, json=body, headers=base | headers)
        return response.status_code, response.headers.get("www-authenticate", "")

    # The header also tells an assistant where to find the sign-in page.
    metadata = "http://localhost:8000/.well-known/oauth-protected-resource/mcp"
    sign_in = f'Bearer resource_metadata="{metadata}"'
    assert await status() == (401, sign_in)
    assert await status(Authorization="Bearer nonsense") == (401, sign_in)
    assert await status(Authorization=f"Basic {good}") == (401, sign_in)
    assert await status(Authorization=f"Bearer {good}") == (200, "")
    assert await status("/", Authorization=f"Bearer {good}") == (200, "")
    foreign = await status(Authorization=f"Bearer {good}", Origin="https://evil.example")
    assert foreign[0] == 403
    host.shop.clock.advance(hours=24)
    assert await status(Authorization=f"Bearer {good}") == (401, sign_in)


async def test_users_are_isolated(host: Host) -> None:
    async with host.assistant() as owner, host.assistant() as thief:
        await owner("add_to_cart", dish_id="D0001")
        assert (await thief("view_cart"))["items"] == []
        shown = await owner("preview_order")
        await thief("add_to_cart", dish_id="D0001")
        id_ = shown["confirmation_id"]
        assert await thief.refused("place_order", confirmation_id=id_) == "confirmation_invalid"
        order = (await owner("place_order", confirmation_id=id_))["order"]["order_id"]
        assert await thief.refused("track_order", order_id=order) == "not_found"
        assert await thief.refused("cancel_order", order_id=order) == "not_found"


async def test_simultaneous_users_never_mix(host: Host) -> None:
    async def shop_for(quantity: int) -> tuple[int, int]:
        async with host.assistant() as call:
            await call("add_to_cart", dish_id="D0002", quantity=quantity)
            await asyncio.sleep(0)
            return quantity * 100, (await call("view_cart"))["total"]

    totals = await asyncio.gather(*(shop_for(quantity) for quantity in range(1, 9)))
    assert all(expected == actual for expected, actual in totals)


# ------------------------------------------------------------------ guardrails and traps
@pytest.mark.parametrize(
    ("profile", "dish", "code"),
    [
        ({"diet": "veg"}, "D0003", "dish_not_allowed"),
        ({"diet": "jain"}, "D0001", "dish_not_allowed"),
        ({"allergens": ["peanut"]}, "D0004", "dish_not_allowed"),
        ({"allergens": ["nuts"]}, "D0006", "dish_not_allowed"),
        ({}, "D0007", "restaurant_closed"),
        ({}, "D0008", "outside_delivery_area"),
        ({}, "D9999", "not_found"),
    ],
)
async def test_unsafe_dishes_are_refused(
    host: Host, profile: dict[str, Any], dish: str, code: str
) -> None:
    async with host.assistant(**profile) as call:
        assert await call.refused("add_to_cart", dish_id=dish) == code
        assert (await call("view_cart"))["items"] == []


async def test_limits_from_the_conversation_only_add_to_the_profile(host: Host) -> None:
    async with host.assistant() as call:
        assert await call.refused("add_to_cart", dish_id="D0004", avoid_allergens=["peanuts"])
        assert await call.refused("add_to_cart", dish_id="D0004", stricter_diet="veg")
        await call("add_to_cart", dish_id="D0004")
        code = await call.refused("preview_order", avoid_allergens=["peanut"])
        assert code == "dish_not_allowed"
    async with host.assistant(diet="veg", allergens=["peanut"]) as call:
        code = await call.refused(
            "add_to_cart", dish_id="D0004", stricter_diet="nonveg", avoid_allergens=[]
        )
        assert code == "dish_not_allowed"


async def test_injected_descriptions_never_reach_a_model(host: Host) -> None:
    async with host.assistant() as call:
        for tool, arguments in (
            ("search_restaurants", {}),
            ("get_menu", {"restaurant_id": "R001"}),
            ("add_to_cart", {"dish_id": "D0001"}),
            ("preview_order", {}),
        ):
            assert INJECTION not in json.dumps(await call(tool, **arguments))


async def test_nothing_is_ordered_without_a_real_confirmation(host: Host) -> None:
    async with host.assistant() as call:
        await call("add_to_cart", dish_id="D0001")
        for invented in ("yes", "confirmed", "cnf_" + "A" * 43):
            code = await call.refused("place_order", confirmation_id=invented)
            assert code == "confirmation_invalid"
        shown = await call("preview_order")
        await call("update_cart_item", dish_id="D0001", quantity=5)
        id_ = shown["confirmation_id"]
        assert await call.refused("place_order", confirmation_id=id_) == "confirmation_outdated"
        assert await call.refused("track_order") == "not_found"
        id_ = (await call("preview_order"))["confirmation_id"]
        await call("place_order", confirmation_id=id_)
        assert await call.refused("place_order", confirmation_id=id_) == "confirmation_used"


async def test_the_budget_cannot_be_exceeded(host: Host) -> None:
    async with host.assistant(budget=300) as call:
        assert (await call("add_to_cart", dish_id="D0001", quantity=2))["over_budget"] is True
        assert await call.refused("preview_order") == "over_budget"
        await call("update_cart_item", dish_id="D0001", quantity=1)
        assert (await call("preview_order"))["total"] == 200


async def test_a_budget_lowered_after_the_preview_still_counts(host: Host) -> None:
    user = await host.shop.user()
    async with host.connect(user.token) as call:
        await call("add_to_cart", dish_id="D0001")
        shown = await call("preview_order")
        profile = {"diet": "nonveg", "allergens": [], "city": "Pune", "default_budget": 100}
        await user.ok("PUT", "/me/profile", profile)
        id_ = shown["confirmation_id"]
        assert await call.refused("place_order", confirmation_id=id_) == "confirmation_outdated"
        assert await call.refused("preview_order") == "over_budget"


async def test_high_value_orders_need_two_confirmations(host: Host) -> None:
    async with host.assistant() as call:
        await call("add_to_cart", dish_id="D0001", quantity=11)
        first = (await call("preview_order"))["confirmation_id"]
        asked = await call("place_order", confirmation_id=first)
        assert (asked["status"], asked["order"]) == ("confirmation_required", None)
        assert await call.refused("track_order") == "not_found"
        placed = await call("place_order", confirmation_id=asked["confirmation_id"])
        assert placed["status"] == "placed"


async def test_our_own_agent_needs_the_users_recorded_approval(host: Host) -> None:
    user = await host.shop.user()
    async with host.connect(await host.agent_token(user)) as call:
        await call("add_to_cart", dish_id="D0001")
        shown = await call("preview_order")
        id_ = shown["confirmation_id"]
        assert await call.refused("place_order", confirmation_id=id_) == "approval_required"
        await user.ok("POST", f"/previews/{shown['preview_id']}/approvals", {"kind": "order"})
        assert (await call("place_order", confirmation_id=id_))["status"] == "placed"


async def test_wrong_arguments_are_explained_and_crashes_are_not(
    host: Host, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with host.assistant() as call:
        assert "quantity" in await call.refused("add_to_cart", dish_id="D0001", quantity=0)
        assert "order_id" in await call.refused("track_order", order_id="latest")

        async def crash(*_: Any) -> None:
            raise RuntimeError("postgresql://secret")

        monkeypatch.setattr(type(host.shop.services.carts), "view", crash)
        assert "secret" not in await call.refused("view_cart")

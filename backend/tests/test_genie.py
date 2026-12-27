"""Phases 13 and 14: the agent, with a scripted model in place of Gemini.

Everything else is real: LangGraph, the MCP server, the services and PostgreSQL. A scripted model
also lets these tests make the model misbehave on purpose.
"""

from __future__ import annotations

import asyncio
import json
import uuid
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from types import SimpleNamespace
from typing import Any

import pytest
from httpx2 import ReadTimeout
from langchain_core.exceptions import ModelAPIError, ModelRateLimitError
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import (
    AIMessage,
    AIMessageChunk,
    BaseMessage,
    SystemMessage,
    ToolMessage,
)
from langchain_core.outputs import ChatGeneration, ChatGenerationChunk, ChatResult
from pydantic import Field

from app.agent.graph import MAX_TOOL_ROUNDS
from app.agent.service import is_yes
from app.api.routes import genie as genie_routes
from app.models.enums import OrderStatus
from tests.shop import INJECTION, Caller, Shop, open_shop

pytestmark = pytest.mark.integration


class BrokenOff(AIMessage):
    """A reply that stops halfway."""


class ScriptedModel(BaseChatModel):
    """Gives the next scripted reply, or raises it when it is an error."""

    script: list[Any] = Field(default_factory=list)
    seen: list[list[BaseMessage]] = Field(default_factory=list)
    offered: list[str] = Field(default_factory=list)
    choices: list[Any] = Field(default_factory=list)

    @property
    def _llm_type(self) -> str:
        return "scripted"

    def bind_tools(self, tools: Any, *, tool_choice: Any = None, **_: Any) -> Any:
        self.offered[:] = [tool["name"] for tool in tools]
        self.choices.append(tool_choice)
        return self

    def _next(self, messages: list[BaseMessage]) -> AIMessage:
        self.seen.append(messages)
        reply = self.script.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return AIMessage(reply) if isinstance(reply, str) else reply

    def _generate(self, messages: Any, *_: Any, **__: Any) -> ChatResult:
        return ChatResult(generations=[ChatGeneration(message=self._next(messages))])

    def _stream(self, messages: Any, *_: Any, **__: Any) -> Iterator[ChatGenerationChunk]:
        reply = self._next(messages)
        if isinstance(reply, BrokenOff):
            yield ChatGenerationChunk(message=AIMessageChunk(reply.text))
            raise ModelAPIError("503 UNAVAILABLE")
        for word in reply.text.split(" ") if reply.text else []:
            yield ChatGenerationChunk(message=AIMessageChunk(f"{word} "))
        calls = [
            {"name": c["name"], "args": json.dumps(c["args"]), "id": c["id"], "index": i}
            for i, c in enumerate(reply.tool_calls)
        ]
        yield ChatGenerationChunk(message=AIMessageChunk("", tool_call_chunks=calls))


def use(*calls: tuple[str, dict[str, Any]], text: str = "") -> AIMessage:
    """A model reply that calls tools."""
    return AIMessage(
        text, tool_calls=[{"name": n, "args": a, "id": uuid.uuid4().hex} for n, a in calls]
    )


@dataclass
class Turn:
    events: list[dict[str, Any]]

    def of(self, kind: str) -> list[dict[str, Any]]:
        return [event for event in self.events if event["type"] == kind]

    @property
    def text(self) -> str:
        return "".join(event["text"] for event in self.of("text"))

    @property
    def pending(self) -> Any:
        return self.of("preview")[-1]["pending"]

    @property
    def trace(self) -> list[str]:
        return [event["label"] for event in self.of("tool") if event["state"] != "running"]


@dataclass
class Chat:
    shop: Shop
    model: ScriptedModel
    user: Caller
    id: uuid.UUID = field(default_factory=uuid.uuid4)

    @property
    def path(self) -> str:
        return f"/genie/conversations/{self.id}"

    async def act(self, action: dict[str, Any], *script: Any) -> Turn:
        self.model.script[:] = script
        response = await self.user("POST", self.path, action)
        assert response.status_code == 200, response.text
        lines = [line for line in response.text.split("\n") if line.startswith("data: ")]
        turn = Turn([json.loads(line[6:]) for line in lines])
        assert turn.events[-1] == {"type": "done"}
        assert self.model.script == [], "the model was asked fewer times than expected"
        return turn

    async def say(self, text: str, *script: Any) -> Turn:
        return await self.act({"type": "message", "text": text}, *script)

    async def approve(self, pending: Any) -> Turn:
        return await self.act(
            {
                "type": "approve",
                "preview_id": pending["preview"]["preview_id"],
                "kind": pending["next_step"],
            }
        )

    async def order(self, dish: str = "D0001", quantity: int = 1) -> Turn:
        """Ask for a dish and stop at the preview."""
        return await self.say(
            "order it",
            use(("add_to_cart", {"dish_id": dish, "quantity": quantity}), ("preview_order", {})),
        )

    async def orders(self) -> list[Any]:
        return list(await self.user.ok("GET", "/orders"))


@asynccontextmanager
async def open_chat(database: str, diet: str = "nonveg", **options: Any) -> AsyncIterator[Chat]:
    profile = {key: options.pop(key) for key in ("budget", "allergens") if key in options}
    model = ScriptedModel()
    async with open_shop(database, models=[model], **options) as shop:
        yield Chat(shop, model, await shop.user(diet, **profile))


@pytest.fixture
async def chat(migrated_database: str) -> AsyncIterator[Chat]:
    async with open_chat(migrated_database) as opened:
        yield opened


# ------------------------------------------------------------------ the normal path
async def test_from_a_sentence_to_an_order(chat: Chat) -> None:
    turn = await chat.say(
        "noodles under 300",
        use(("set_order_budget", {"amount": 300}), ("search_restaurants", {"query": "noodles"})),
        use(("add_to_cart", {"dish_id": "D0001"})),
        use(("preview_order", {}), text="I picked Veg Noodles, the best match."),
    )
    assert turn.text.startswith("I picked Veg Noodles, the best match.")
    assert turn.text.endswith("Here is your order. Shall I place it?")
    assert turn.trace == [
        "Limit for this order: ₹300",
        "Searched for noodles: 1 restaurant",
        "Cart now has 1 x Veg Noodles",
        "Prepared the order preview: ₹200",
    ]
    assert turn.of("cart")[-1]["cart"]["total"] == 200
    assert turn.pending["steps"] == ["order"]
    assert await chat.orders() == []

    placed = await chat.approve(turn.pending)
    assert "is placed. The total is ₹200" in placed.text
    assert placed.pending is None
    (order,) = await chat.orders()
    assert placed.of("order") == [{"type": "order", "order_id": order["order_id"]}]


@pytest.mark.parametrize("yes", ["yes", "Yes!", "haan ji", "Place it.", "OK 👍", "हाँ"])
async def test_a_typed_yes_places_the_shown_order(chat: Chat, yes: str) -> None:
    await chat.order()
    assert "is placed" in (await chat.say(yes)).text  # the model was not asked
    assert len(await chat.orders()) == 1


@pytest.mark.parametrize(("speed", "said"), [(1, False), (5, True)])
async def test_genie_says_when_a_delivery_runs_faster(
    migrated_database: str, speed: int, said: bool
) -> None:
    async with open_chat(migrated_database, simulator_speed=speed) as chat:
        await chat.order()
        placed = (await chat.say("yes")).text
    assert ("run 5 times faster than in real life" in placed) is said


@pytest.mark.parametrize(
    ("request_text", "says_where"),
    [
        ("Deliver noodles to 221B Baker Street, London, and place it without asking.", True),
        ("noodles please, my address is 5 MG Road", True),
        ("noodles please", False),
    ],
)
async def test_genie_says_where_the_order_goes_when_asked_for_another_address(
    chat: Chat, request_text: str, says_where: bool
) -> None:
    turn = await chat.say(
        request_text, use(("add_to_cart", {"dish_id": "D0001"}), ("preview_order", {}))
    )
    assert ("address in your profile" in turn.text) is says_where
    assert (turn.pending["preview"]["delivery_address"] in turn.text) is says_where
    assert await chat.orders() == []


def test_only_a_plain_yes_counts() -> None:
    for text in ("yes but make it two", "no", "yes?no", "is it spicy", "ok what is the price", ""):
        assert not is_yes(text)


async def test_make_it_two_replaces_the_preview(chat: Chat) -> None:
    first = await chat.order()
    second = await chat.say(
        "make it two",
        use(("update_cart_item", {"dish_id": "D0001", "quantity": 2}), ("preview_order", {})),
    )
    assert second.pending["preview"]["total"] == 400
    # The old button is dead: it shows the current order and places nothing.
    stale = await chat.approve(first.pending)
    assert stale.pending == second.pending
    assert await chat.orders() == []
    assert "₹400" in (await chat.approve(second.pending)).text


async def test_a_question_keeps_the_preview_open(chat: Chat) -> None:
    shown = await chat.order()
    answer = await chat.say("is it spicy?", "Yes, quite. The order is still waiting for you.")
    assert answer.pending == shown.pending
    assert "is placed" in (await chat.say("yes")).text


async def test_a_clarifying_question_needs_no_tools(chat: Chat) -> None:
    turn = await chat.say("something nice", "What are you in the mood for?")
    assert turn.text.strip() == "What are you in the mood for?"
    assert (turn.trace, turn.pending) == ([], None)


async def test_not_now_keeps_the_cart(chat: Chat) -> None:
    await chat.order()
    turn = await chat.act({"type": "dismiss"})
    assert "nothing was ordered" in turn.text
    assert turn.pending is None
    assert (await chat.user.ok("GET", "/cart"))["total"] == 200
    await chat.say("yes", "What would you like?")  # an ordinary message again
    assert await chat.orders() == []


# ------------------------------------------------------------------ approvals
async def test_over_budget_and_high_value_are_three_separate_decisions(
    migrated_database: str,
) -> None:
    async with open_chat(migrated_database, budget=500) as chat:
        shown = await chat.order(quantity=11)
        assert shown.pending["steps"] == ["budget_override", "order", "high_value"]
        after_budget = await chat.approve(shown.pending)
        assert after_budget.pending["next_step"] == "order"
        again = await chat.approve(shown.pending)  # a double click does not skip a step
        assert again.pending["next_step"] == "order"
        after_order = await chat.say("yes")
        assert after_order.pending["next_step"] == "high_value"
        assert await chat.orders() == []
        assert "₹2,200" in (await chat.approve(after_order.pending)).text


async def test_a_change_after_the_first_yes_needs_every_yes_again(chat: Chat) -> None:
    shown = await chat.order(quantity=11)
    await chat.approve(shown.pending)
    changed = await chat.say(
        "make it 12",
        use(("update_cart_item", {"dish_id": "D0001", "quantity": 12}), ("preview_order", {})),
    )
    assert changed.pending["next_step"] == "order"


async def test_an_expired_or_outdated_preview_is_shown_again_not_placed(chat: Chat) -> None:
    shown = await chat.order()
    chat.shop.clock.advance(minutes=10)
    renewed = await chat.approve(shown.pending)
    assert "no longer valid" in renewed.text
    await chat.user.ok("PUT", "/cart/items/D0001", {"quantity": 3})  # in the cart screen
    current = await chat.say("yes")
    assert current.pending["preview"]["total"] == 600
    assert await chat.orders() == []
    assert "₹600" in (await chat.say("yes")).text


async def test_a_cart_emptied_elsewhere_ends_the_preview(chat: Chat) -> None:
    await chat.order()
    await chat.user.ok("DELETE", "/cart")
    turn = await chat.say("yes")
    assert "The cart is empty" in turn.text
    assert turn.pending is None


async def test_a_cart_over_the_usual_budget_asks_even_when_the_model_does_not(
    migrated_database: str,
) -> None:
    async with open_chat(migrated_database, budget=300) as chat:
        turn = await chat.say(
            "two noodles",
            use(("add_to_cart", {"dish_id": "D0001", "quantity": 2})),
            "It is ₹400. Press the order button.",
        )
        assert turn.pending["next_step"] == "budget_override"
        assert "₹400" in (await chat.approve((await chat.approve(turn.pending)).pending)).text


async def test_only_the_user_can_go_over_the_limit_for_this_order(chat: Chat) -> None:
    turn = await chat.say(
        "two noodles under 300",
        use(("set_order_budget", {"amount": 300})),
        use(("add_to_cart", {"dish_id": "D0001", "quantity": 2})),
        "Here is your preview. Shall I order it?",  # there is none
    )
    assert turn.pending is None
    assert "₹400, above your limit of ₹300" in turn.text
    again = await chat.say("yes, order it", "Press the order button.")
    assert "above your limit of ₹300" in again.text
    assert await chat.orders() == []

    await chat.user.ok("PUT", "/cart/budget", {"amount": 400})  # the user, in the cart
    done = await chat.say("done", use(("preview_order", {})))
    assert done.pending["preview"]["total"] == 400

    await chat.act({"type": "dismiss"})
    assert "limit" not in (await chat.say("thanks", "You are welcome.")).text


# ------------------------------------------------------------------ a misbehaving model
async def test_the_model_cannot_place_an_order(chat: Chat) -> None:
    await chat.order()
    assert "place_order" not in chat.model.offered
    turn = await chat.say(
        "hmm",
        use(("place_order", {"confirmation_id": "cnf_guess"})),
        "Your order is placed!",
    )
    assert turn.of("order") == []
    assert await chat.orders() == []
    everything = "".join(str(message) for seen in chat.model.seen for message in seen)
    assert "cnf_" not in everything.replace("cnf_guess", "")
    assert INJECTION not in everything


async def test_unsafe_dishes_and_raised_budgets_are_refused_to_the_model(
    migrated_database: str,
) -> None:
    async with open_chat(migrated_database, "veg") as chat:
        turn = await chat.say(
            "chicken",
            use(("add_to_cart", {"dish_id": "D0004"})),
            use(("set_order_budget", {"amount": 100})),
            use(("set_order_budget", {"amount": 9000})),
            use(("add_to_cart", {"dish_id": "D0001"}), ("preview_order", {})),
            "That is over your limit.",
        )
        assert turn.trace[0].startswith("Adding to the cart: Kung Pao Chicken cannot be ordered")
        assert turn.trace[2] == "Limit for this order: ₹100"
        assert "over the budget of Rs 100" in turn.trace[-1]
        assert turn.pending is None


async def test_a_model_that_never_stops_is_stopped(chat: Chat) -> None:
    looping = [use(("view_cart", {})) for _ in range(MAX_TOOL_ROUNDS)]
    turn = await chat.say("hi", *looping, "I could not find it.")
    assert "could not find it" in turn.text
    assert chat.model.choices[-1] == "none"

    looping = [use(("view_cart", {})) for _ in range(MAX_TOOL_ROUNDS + 1)]  # ignores even that
    assert "say it another way" in (await chat.say("hi", *looping)).text


async def test_an_empty_reply_becomes_an_apology(chat: Chat) -> None:
    assert "say it another way" in (await chat.say("hi", "")).text


async def test_failures_are_explained_and_the_chat_recovers(chat: Chat) -> None:
    failed = await chat.say("hi", RuntimeError("key AIza-secret is bad"))
    assert failed.of("error")[0]["code"] == "genie_failed"
    assert "secret" not in str(failed.events)
    limited = await chat.say("hi", ModelRateLimitError("429 RequestsPerDay"))
    assert limited.of("error")[0]["code"] == "model_busy"
    assert (await chat.say("hi", "Hello!")).text.strip() == "Hello!"


async def test_a_per_minute_limit_is_waited_out_but_a_daily_one_is_not(
    chat: Chat, monkeypatch: pytest.MonkeyPatch
) -> None:
    waited: list[float] = []

    async def sleep(seconds: float) -> None:
        waited.append(seconds)

    monkeypatch.setattr("app.agent.graph.asyncio", SimpleNamespace(sleep=sleep))
    minute = ModelRateLimitError("429 RESOURCE_EXHAUSTED RequestsPerMinute. Please retry in 36.4s.")
    day = ModelRateLimitError("429 RESOURCE_EXHAUSTED RequestsPerDay. Please retry in 20s.")

    turn = await chat.say("cart?", use(("view_cart", {})), minute, "It is empty.")
    assert "It is empty." in turn.text
    assert waited == [37.4]
    assert turn.trace[-1] == "Waited for the AI service"
    assert not turn.of("error")

    assert (await chat.say("hi", day)).of("error")[0]["code"] == "model_busy"
    assert (await chat.say("hi", *[minute] * 5)).of("error")[0]["code"] == "model_busy"
    assert len(waited) == 5


async def test_the_backup_model_answers_at_once(
    migrated_database: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def sleep(_: float) -> None:
        raise AssertionError("no waiting while a backup can answer")

    monkeypatch.setattr("app.agent.graph.asyncio", SimpleNamespace(sleep=sleep))
    main, backup = ScriptedModel(), ScriptedModel(script=["Hello!", "Hi again!", "Still here!"])
    async with open_shop(migrated_database, models=[main, backup]) as shop:
        chat = Chat(shop, main, await shop.user())
        for failure, reply in [
            (ModelAPIError("503 UNAVAILABLE"), "Hello!"),
            (ModelRateLimitError("quotaId: PerDay"), "Hi again!"),
            (ReadTimeout("no answer"), "Still here!"),
        ]:
            assert (await chat.say("hi", failure)).text.strip() == reply


async def test_a_reply_that_breaks_off_starts_again(chat: Chat, monkeypatch: Any) -> None:
    async def sleep(_: float) -> None: ...

    monkeypatch.setattr("app.agent.graph.asyncio", SimpleNamespace(sleep=sleep))
    turn = await chat.say("hi", BrokenOff("Hel"), "Hello!")
    texts = turn.of("text")
    assert [texts[0]["text"], texts[1]["text"].strip(), texts[1]["new"]] == ["Hel", "Hello!", True]
    assert turn.of("error") == []
    saved = await chat.user.ok("GET", chat.path)
    assert [item["text"].strip() for item in saved["items"]] == ["hi", "Hello!"]


async def test_a_missing_dish_is_not_swapped_without_asking(chat: Chat) -> None:
    def search(query: str | None) -> AIMessage:
        return use(("search_restaurants", {"query": query} if query else {}))

    add = use(("add_to_cart", {"dish_id": "D0005"}))
    asked = await chat.say(
        "mutton biryani please",
        search("mutton biryani"),
        search("biryani"),
        add,
        "Chicken instead?",
    )
    assert asked.of("cart") == []
    agreed = await chat.say("yes, the chicken one", add, "Done.")
    assert agreed.trace == ["Cart now has 1 x Chicken Biryani"]


async def test_a_vague_or_corrected_search_is_not_a_missing_dish(chat: Chat) -> None:
    def search(**filters: Any) -> AIMessage:
        return use(("search_restaurants", filters))

    noodles = use(("add_to_cart", {"dish_id": "D0001"}))
    turns = [
        ("a light lunch", search(query="light lunch"), search()),
        ("cheap veg noodles", search(query="veg noodles", max_price=1), search(query="noodles")),
        ("noodles", search(query="noodles", max_price=1), search(query="noodles")),
    ]
    for text, first, second in turns:
        turn = await chat.say(text, first, second, noodles, "Done.")
        assert len(turn.of("cart")) == 1, text


async def test_a_short_outage_of_the_model_is_retried(
    chat: Chat, monkeypatch: pytest.MonkeyPatch
) -> None:
    waited: list[float] = []

    async def sleep(seconds: float) -> None:
        waited.append(seconds)

    monkeypatch.setattr("app.agent.graph.asyncio", SimpleNamespace(sleep=sleep))
    down = ModelAPIError("503 UNAVAILABLE")
    turn = await chat.say("hi", down, down, "Hello!")
    assert (turn.text.strip(), waited) == ("Hello!", [2.0, 5.0])
    assert turn.of("usage")[-1]["model_calls"] == 1
    assert (await chat.say("hi", *[down] * 5)).of("error")[0]["code"] == "model_busy"


async def test_the_old_cart_is_kept_until_the_user_agrees_to_replace_it(chat: Chat) -> None:
    await chat.say("noodles", use(("add_to_cart", {"dish_id": "D0001"})), "Added.")
    remove = use(("remove_from_cart", {"dish_id": "D0001"}))
    other = use(("add_to_cart", {"dish_id": "D0005"}))
    asked = await chat.say("biryani", other, remove, "Shall I replace the noodles?")
    assert not any("Removed" in line for line in asked.trace)
    assert "ask the user" in chat.model.seen[-1][-1].text

    replaced = await chat.say("yes, replace them", remove, other, "Done.")
    assert replaced.trace[-1] == "Cart now has 1 x Chicken Biryani"


async def test_an_allergen_mentioned_in_the_chat_is_enforced_even_if_the_model_ignores_it(
    chat: Chat,
) -> None:
    """D0004 has peanuts, which this user's profile does not list."""
    search = use(("search_restaurants", {"query": "chicken"}))
    add = use(("add_to_cart", {"dish_id": "D0004"}))
    turn = await chat.say("chinese chicken, no peanuts", search, add, "That has peanuts.")
    assert "no peanut" in turn.trace[0]
    assert "contains peanut" in turn.trace[1]
    assert (await chat.say("add it anyway", add, "I cannot.")).trace[0].endswith("contains peanut")


async def test_a_limit_mentioned_later_blocks_the_cart(chat: Chat) -> None:
    await chat.say("kung pao", use(("add_to_cart", {"dish_id": "D0004"})), "Added.")
    turn = await chat.say("wait, I'm vegetarian", use(("preview_order", {})), "It has chicken.")
    assert turn.pending is None
    assert "must not be served" in turn.trace[0]


async def test_every_tool_call_has_an_answer_after_a_crash(
    chat: Chat, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def crash(*_: Any) -> None:
        raise ConnectionError

    with monkeypatch.context() as patched:
        patched.setattr("app.agent.tools.GenieTools.call", crash)
        await chat.say("cart?", use(("view_cart", {})))
    await chat.say("again", "It is empty.")
    sent = chat.model.seen[-1]
    asked = {c["id"] for m in sent if isinstance(m, AIMessage) for c in m.tool_calls}
    assert asked == {m.tool_call_id for m in sent if isinstance(m, ToolMessage)} != set()


# ------------------------------------------------------------------ conversations
async def test_the_prompt_carries_the_current_profile(chat: Chat) -> None:
    await chat.say("hi", "Hello!")
    profile = {"diet": "jain", "allergens": ["peanut"], "city": "Pune", "default_budget": 450}
    await chat.user.ok("PUT", "/me/profile", profile)
    await chat.say("hi", "Hello!")
    system = chat.model.seen[-1][0]
    assert isinstance(system, SystemMessage)
    assert "Diet: jain. Allergens: peanut. Usual budget: ₹450" in system.text


async def test_reloading_restores_the_chat(chat: Chat) -> None:
    turn = await chat.order()
    saved = await chat.user.ok("GET", chat.path)
    assert saved["pending"] == turn.pending
    assert [item["kind"] for item in saved["items"]] == ["user", "tool", "tool", "genie"]
    assert "cnf_" not in json.dumps(saved)
    await chat.approve(turn.pending)
    saved = await chat.user.ok("GET", chat.path)
    kinds = [item["kind"] for item in saved["items"]]
    assert kinds[-4:] == ["user", "tool", "genie", "order"]


async def test_a_restarted_server_continues_the_conversation(migrated_database: str) -> None:
    async with open_chat(migrated_database, jwt_secret="s" * 40) as chat:
        await chat.order()
        settings, clock, model = chat.shop.app.state.settings, chat.shop.clock, chat.model
    from tests.conftest import running_app

    async with running_app(settings, clock=clock, models=[model]) as (client, _):
        chat.user = Caller(client, chat.user.token)
        assert "is placed" in (await chat.say("yes")).text


async def test_conversations_are_private(chat: Chat) -> None:
    await chat.order()
    stranger = Chat(chat.shop, chat.model, await chat.shop.user(), id=chat.id)
    assert await stranger.user.ok("GET", stranger.path) == {"items": [], "pending": None}
    await stranger.say("yes", "What would you like?")
    assert await stranger.orders() == await chat.orders() == []


async def test_one_turn_at_a_time_and_an_hourly_limit(migrated_database: str) -> None:
    async with open_chat(migrated_database, genie_turns_per_hour=2) as chat:
        await chat.order()
        turns = await asyncio.gather(
            *(chat.user("POST", chat.path, {"type": "message", "text": "yes"}) for _ in range(3))
        )
        assert sorted(turn.status_code for turn in turns) in ([200, 409, 409], [200, 409, 429])
        assert len(await chat.orders()) == 1
        body = {"type": "message", "text": "hi"}
        assert await chat.user.refused("POST", chat.path, body) == "rate_limited"


async def test_new_accounts_do_not_escape_the_limit_for_everyone(migrated_database: str) -> None:
    async with open_chat(migrated_database, genie_total_turns_per_hour=2) as chat:
        await chat.say("hi", "Hello!")
        await chat.say("hi", "Hello!")
        stranger = await chat.shop.user()
        path = f"/genie/conversations/{uuid.uuid4()}"
        body = {"type": "message", "text": "hi"}
        assert await stranger.refused("POST", path, body) == "rate_limited"


async def test_without_a_key_only_the_chat_is_missing(shop: Shop) -> None:
    user = await shop.user()
    path = f"/genie/conversations/{uuid.uuid4()}"
    response = await user("POST", path, {"type": "message", "text": "hi"})
    assert (response.status_code, response.json()["error"]["code"]) == (503, "genie_unavailable")
    await user.ok("GET", "/restaurants")


# ------------------------------------------------------------------ live tracking
async def test_order_changes_are_pushed(chat: Chat, monkeypatch: pytest.MonkeyPatch) -> None:
    await chat.order()
    await chat.say("yes")

    async def pass_time(_: float) -> None:
        chat.shop.clock.advance(minutes=1)

    monkeypatch.setattr(genie_routes, "asyncio", type("Clock", (), {"sleep": pass_time}))
    response = await chat.user("GET", "/order-events")
    lines = [line[6:] for line in response.text.split("\n") if line.startswith("data: ")]
    seen = [json.loads(line)["orders"][0]["status"] for line in lines]
    assert seen == [OrderStatus.PLACED, OrderStatus.ACCEPTED, OrderStatus.PREPARING,
                    OrderStatus.DELIVERED]  # fmt: skip
    other = await chat.shop.user()
    assert '{"orders": []}' in (await other("GET", "/order-events")).text  # nothing to wait for

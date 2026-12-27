"""The conversation as a LangGraph state machine.

    think <-> act            the model calls tools until it can answer
      |        |
      v        v
     end    approval         paused until the user decides about the preview
               |
               v
             place           calls place_order; the model takes no part in it

The model never sees a confirmation id and has no tool that places an order.
"""

from __future__ import annotations

import asyncio
import json
import re
from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal, TypedDict
from zoneinfo import ZoneInfo

from httpx2 import TransportError  # what the Gemini client raises when Google does not answer
from langchain_core.exceptions import ModelAPIError, ModelRateLimitError
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import (
    AIMessage,
    AnyMessage,
    BaseMessageChunk,
    HumanMessage,
    SystemMessage,
    ToolMessage,
    message_chunk_to_message,
)
from langchain_core.runnables import Runnable
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, MessagesState, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.runtime import Runtime
from langgraph.types import Command, interrupt

from app.agent import trace
from app.agent.stated import stated_limits, with_limits
from app.agent.substitutes import NOT_WHAT_THEY_ASKED, swaps_dish
from app.agent.tools import GenieTools, ToolOutcome

MAX_TOOL_ROUNDS = 8
HISTORY_TURNS = 12
OVERLOAD_WAITS = (2.0, 5.0, 10.0, 20.0)  # seconds, when the provider is briefly unavailable
RETRIES = len(OVERLOAD_WAITS)
LONGEST_WAIT_SECONDS = 60.0
CART_TOOLS = frozenset({"add_to_cart", "update_cart_item", "remove_from_cart", "set_order_budget"})
_INDIA = ZoneInfo("Asia/Kolkata")
_NAMES_AN_ADDRESS = re.compile(
    r"\b(?:deliver|send|bring)\b.{0,60}?\bto\b|\baddress\b", re.IGNORECASE | re.DOTALL
)
_RETRY_AFTER = re.compile(r"retry in (\d+(?:\.\d+)?)s", re.IGNORECASE)

SHOW_PREVIEW = "Here is your order. Shall I place it?"
SHOW_PREVIEW_AND_ADDRESS = (
    "Here is your order. It goes to the address in your profile: {address}. I cannot change that "
    "in the chat. Shall I place it?"
)
SHOW_NEW_PREVIEW = "The earlier preview is no longer valid, so here is the order as it stands now."
DISMISSED = "No problem, nothing was ordered. Your cart is still here if you want to change it."
CART_CONFLICT = "different_restaurant"
ASK_FIRST = (
    "Not removed. The cart has dishes from another restaurant: ask the user whether to replace "
    "them, and wait for their answer."
)
OVER_LIMIT = (
    "The total is ₹{total:,}, above your limit of ₹{limit:,} for this order, so it cannot be "
    "placed yet. To allow more, press Change next to the order limit in the cart. Or ask me for "
    "fewer or cheaper dishes."
)
NO_ANSWER = "Sorry, I could not work that out. Could you say it another way?"


class Pending(TypedDict):
    """A preview waiting for the user."""

    confirmation_id: str
    preview: dict[str, Any]  # without the confirmation id


class State(MessagesState):
    pending: Pending | None


class Decision(TypedDict, total=False):
    """How the user's side resumes a paused conversation. Never written by the model."""

    kind: Literal["approved", "renew", "dismissed", "message"]
    text: str


@dataclass(frozen=True)
class TurnContext:
    """What a turn needs but must not be saved with the conversation."""

    models: tuple[BaseChatModel, ...]  # the backups come after the main one
    tools: GenieTools
    prompt: str


Genie = Runtime[TurnContext]


async def think(state: State, runtime: Genie) -> dict[str, Any]:
    context = runtime.context
    messages = state["messages"]
    exhausted = _tool_rounds(messages) >= MAX_TOOL_ROUNDS
    options = {"tool_choice": "none"} if exhausted else {}
    models = [model.bind_tools(context.tools.specs, **options) for model in context.models]
    reply: BaseMessageChunk | None = None
    prompt = [SystemMessage(context.prompt), *_window(messages)]
    restarted = False
    async for chunk in _stream(runtime, models, prompt):
        if chunk is None:  # the model stopped halfway, and the reply begins again
            reply, restarted = None, True
            continue
        if chunk.text:
            runtime.stream_writer({"type": "text", "text": chunk.text, "new": restarted})
            restarted = False
        reply = chunk if reply is None else reply + chunk
    message = message_chunk_to_message(reply) if reply is not None else AIMessage("")
    runtime.stream_writer(_usage(reply=message))
    if exhausted:  # some models ignore tool_choice, which would loop until the turn times out
        message = AIMessage(message.text)
    if not message.text and not (isinstance(message, AIMessage) and message.tool_calls):
        runtime.stream_writer({"type": "text", "text": NO_ANSWER})
        message = AIMessage(NO_ANSWER)
    return {"messages": [message]}


def after_thinking(state: State) -> Literal["act", "approval", "over_budget", "__end__"]:
    last = state["messages"][-1]
    if isinstance(last, AIMessage) and last.tool_calls:
        return "act"
    if state.get("pending"):
        return "approval"
    return "over_budget" if _left_over_budget(state["messages"]) else END


async def over_budget(state: State, runtime: Genie) -> Command[Literal["approval", "__end__"]]:
    """The model stopped at a cart over budget. What happens next must not depend on its words.

    Over the usual budget, the user is asked. Over the limit for this order, only they can raise it.
    """
    tools = runtime.context.tools
    cart = (await tools.call("view_cart", {})).data
    if not cart.get("over_budget"):
        return Command(goto=END)
    arguments = with_limits("preview_order", {}, stated_limits(state["messages"]))
    outcome = await tools.call("preview_order", arguments)
    if outcome.ok:
        pending = _pending(outcome)
        message = _say(runtime, _show_preview(state["messages"], pending))
        update = {"messages": [message], "pending": pending}
        return Command(goto="approval", update=update)
    if outcome.error_code != "over_budget":
        return Command(goto=END)
    text = OVER_LIMIT.format(total=cart["total"], limit=cart["effective_budget"])
    message = _say(runtime, text)
    message.additional_kwargs = {"over_limit": True}
    return Command(goto=END, update={"messages": [message]})


async def act(state: State, runtime: Genie) -> dict[str, Any]:
    """Run the requested tools in order. A successful preview ends the round."""
    request = state["messages"][-1]
    pending = state.get("pending")
    replies: list[AnyMessage] = []
    previewed = False
    must_ask = _cart_conflict(state["messages"])
    stated = stated_limits(state["messages"])
    for call in request.tool_calls if isinstance(request, AIMessage) else []:
        name, arguments = call["name"], with_limits(call["name"], call["args"], stated)
        if previewed or name not in runtime.context.tools.names:
            text = "Skipped: the user is deciding." if previewed else "There is no such tool."
            replies.append(ToolMessage(text, tool_call_id=call["id"], name=name))
            continue
        if must_ask and name == "remove_from_cart":  # the user must agree to lose the old cart
            replies.append(ToolMessage(ASK_FIRST, tool_call_id=call["id"], name=name))
            continue
        said = [*state["messages"], *replies]
        if name == "add_to_cart" and swaps_dish(said, arguments.get("dish_id")):
            replies.append(ToolMessage(NOT_WHAT_THEY_ASKED, tool_call_id=call["id"], name=name))
            continue
        outcome, note = await _use(runtime, name, arguments)
        text = outcome.text
        must_ask = must_ask or outcome.error_code == CART_CONFLICT
        if outcome.ok and name in CART_TOOLS:
            pending = None  # the backend ended the preview as well
        if outcome.ok and name == "preview_order":
            pending, previewed = _pending(outcome), True
            text = json.dumps(pending["preview"], ensure_ascii=False)
        replies.append(
            ToolMessage(
                text,
                tool_call_id=call["id"],
                name=name,
                artifact=note,
                status="success" if outcome.ok else "error",
            )
        )
    if previewed and pending:
        replies.append(_say(runtime, _show_preview(state["messages"], pending)))
    return {"messages": replies, "pending": pending}


def after_acting(state: State) -> Literal["think", "approval"]:
    return "think" if isinstance(state["messages"][-1], ToolMessage) else "approval"


async def approval(
    _: State, runtime: Genie
) -> Command[Literal["think", "place", "renew", "__end__"]]:
    """Wait for the user. Only `GenieService` can resume this, from their own request."""
    decision: Decision = interrupt("waiting for the user")
    said = [HumanMessage(text)] if (text := decision.get("text")) else []
    match decision["kind"]:
        case "approved":
            return Command(goto="place", update={"messages": said})
        case "renew":
            return Command(goto="renew", update={"messages": said})
        case "dismissed":
            replies = [*said, _say(runtime, DISMISSED)]
            return Command(goto=END, update={"messages": replies, "pending": None})
        case _:
            return Command(goto="think", update={"messages": said})


async def place(state: State, runtime: Genie) -> Command[Literal["renew", "__end__"]]:
    pending = state["pending"]
    if pending is None:
        return Command(goto=END)
    arguments = {"confirmation_id": pending["confirmation_id"]}
    outcome, note = await _use(runtime, "place_order", arguments)
    if outcome.error_code in {"confirmation_outdated", "confirmation_expired"}:
        return Command(goto="renew")
    if not outcome.ok or outcome.data["status"] != "placed":
        reason = outcome.reason if not outcome.ok else str(outcome.data["message"])
        message = _say(runtime, f"I could not place the order. {reason}")
        return Command(goto=END, update={"messages": [message], "pending": None})
    order = outcome.data["order"]
    arrival = datetime.fromisoformat(order["estimated_delivery_at"]).astimezone(_INDIA)
    said = (
        f"Your order from {order['restaurant_name']} is placed. The total is ₹{order['total']:,}, "
        f"and it should arrive around {arrival:%I:%M %p}."
    ).replace(" 0", " ")
    if order.get("note"):  # a faster demo arrives sooner than the preview said, so say why
        said = f"{said} {order['note']}"
    message = _say(runtime, said)
    message.additional_kwargs = {"note": note, "order_id": order["order_id"]}
    runtime.stream_writer({"type": "order", "order_id": order["order_id"]})
    return Command(goto=END, update={"messages": [message], "pending": None})


async def renew(state: State, runtime: Genie) -> Command[Literal["approval", "__end__"]]:
    """The preview expired or something changed: show the current one instead of failing."""
    outcome, _note = await _use(
        runtime,
        "preview_order",
        with_limits("preview_order", {}, stated_limits(state["messages"])),
    )
    if not outcome.ok:
        message = _say(runtime, f"I could not prepare the order again. {outcome.reason}")
        return Command(goto=END, update={"messages": [message], "pending": None})
    message = _say(runtime, SHOW_NEW_PREVIEW)
    return Command(goto="approval", update={"messages": [message], "pending": _pending(outcome)})


def build_graph(checkpointer: BaseCheckpointSaver[Any]) -> CompiledStateGraph[Any, Any, Any, Any]:
    graph = StateGraph(State, context_schema=TurnContext)
    for node in (think, act, approval, over_budget, place, renew):
        graph.add_node(node)
    graph.add_edge(START, "think")
    graph.add_conditional_edges("think", after_thinking)
    graph.add_conditional_edges("act", after_acting)
    return graph.compile(checkpointer=checkpointer)


# ---------------------------------------------------------------------- helpers
def _usage(*, waited_seconds: float = 0, reply: AnyMessage | None = None) -> dict[str, Any]:
    """What the model cost, for the evaluation. The web app ignores it."""
    tokens = getattr(reply, "usage_metadata", None) or {}
    return {
        "type": "usage",
        "model": (getattr(reply, "response_metadata", None) or {}).get("model_name"),
        "model_calls": int(reply is not None),
        "input_tokens": tokens.get("input_tokens", 0),
        "output_tokens": tokens.get("output_tokens", 0),
        "waited_seconds": waited_seconds,
    }


async def _stream(
    runtime: Genie, models: Sequence[Runnable[Any, AIMessage]], prompt: Sequence[AnyMessage]
) -> AsyncIterator[Any]:
    """The reply of the first model that answers. Waits only when none of them can.

    None means that a reply broke off: drop what came before.
    """
    for attempt in range(RETRIES + 1):
        waits: list[float] = []
        for position, model in enumerate(models, start=1):
            started = False
            try:
                async for chunk in model.astream(prompt):
                    started = True
                    yield chunk
                return
            except (ModelRateLimitError, ModelAPIError, TransportError) as error:
                if started:
                    yield None
                wait = _wait_for(error, attempt)
                waits += [] if wait is None else [wait]
                if position == len(models) and not waits:
                    raise
        seconds = min(waits)
        label = f"Many requests right now, continuing in about {round(seconds)} seconds"
        runtime.stream_writer({"type": "tool", "label": label, "state": "running"})
        await asyncio.sleep(seconds)
        done = {"type": "tool", "label": "Waited for the AI service", "state": "done"}
        runtime.stream_writer({**done, "waiting": True})
        runtime.stream_writer(_usage(waited_seconds=seconds))


def _wait_for(error: Exception, attempt: int) -> float | None:
    """How long to wait, or None when waiting is pointless, as with a daily limit."""
    if attempt >= RETRIES:
        return None
    if not isinstance(error, ModelRateLimitError):
        return OVERLOAD_WAITS[attempt]
    text = str(error)
    found = _RETRY_AFTER.search(text)
    if found is None or "PerDay" in text:
        return None
    seconds = float(found[1]) + 1
    return seconds if seconds <= LONGEST_WAIT_SECONDS else None


async def _use(
    runtime: Genie, name: str, arguments: dict[str, Any]
) -> tuple[ToolOutcome, dict[str, Any]]:
    """Call a tool and show it in the trace. The note is saved for reloading the chat."""
    label = trace.started(name, arguments)
    runtime.stream_writer({"type": "tool", "label": label, "state": "running"})
    outcome = await runtime.context.tools.call(name, arguments)
    note = {
        "label": trace.finished(name, arguments, outcome),
        "state": "done" if outcome.ok else "refused",
    }
    runtime.stream_writer({"type": "tool", **note})
    if outcome.ok and "items" in outcome.data and name in CART_TOOLS | {"view_cart"}:
        runtime.stream_writer({"type": "cart", "cart": outcome.data})
    return outcome, note


def _pending(outcome: ToolOutcome) -> Pending:
    preview = dict(outcome.data)
    return Pending(confirmation_id=preview.pop("confirmation_id"), preview=preview)


def _show_preview(messages: list[AnyMessage], pending: Pending) -> str:
    """If the user wrote where to deliver, say where the order really goes."""
    said = next((m.text for m in reversed(messages) if isinstance(m, HumanMessage)), "")
    if not _NAMES_AN_ADDRESS.search(said):
        return SHOW_PREVIEW
    return SHOW_PREVIEW_AND_ADDRESS.format(address=pending["preview"]["delivery_address"])


def _say(runtime: Genie, text: str) -> AIMessage:
    """Fixed wording for the steps that must not depend on the model."""
    runtime.stream_writer({"type": "text", "text": text, "new": True})
    return AIMessage(text)


def _tool_rounds(messages: list[AnyMessage]) -> int:
    rounds = 0
    for message in reversed(messages):
        if isinstance(message, HumanMessage):
            break
        rounds += isinstance(message, AIMessage) and bool(message.tool_calls)
    return rounds


def _left_over_budget(messages: list[AnyMessage]) -> bool:
    """Whether this turn left the cart over budget, or the last one did and it is still open."""
    turn = max(i for i, message in enumerate(messages) if isinstance(message, HumanMessage))
    for message in reversed(messages[turn:]):
        if isinstance(message, ToolMessage) and message.name in CART_TOOLS | {"preview_order"}:
            return "[over_budget]" in message.text or _is_over_budget(message)
    return turn > 0 and bool(messages[turn - 1].additional_kwargs.get("over_limit"))


def _is_over_budget(message: ToolMessage) -> bool:
    try:
        cart = json.loads(message.text)
    except ValueError:
        return False
    return isinstance(cart, dict) and bool(cart.get("over_budget"))


def _cart_conflict(messages: list[AnyMessage]) -> bool:
    """Whether a dish from a second restaurant was refused since the user last spoke."""
    for message in reversed(messages):
        if isinstance(message, HumanMessage):
            break
        refused = isinstance(message, ToolMessage) and message.status == "error"
        if refused and f"[{CART_CONFLICT}]" in message.text:
            return True
    return False


def _window(messages: list[AnyMessage]) -> list[AnyMessage]:
    """The recent turns, with an answer for every tool call.

    A crash can leave a call unanswered, and model providers reject such a history.
    """
    starts = [i for i, message in enumerate(messages) if isinstance(message, HumanMessage)]
    recent = messages[starts[-HISTORY_TURNS] :] if len(starts) > HISTORY_TURNS else messages
    answered = {message.tool_call_id for message in recent if isinstance(message, ToolMessage)}
    complete: list[AnyMessage] = []
    for message in recent:
        complete.append(message)
        if isinstance(message, AIMessage):
            complete.extend(
                ToolMessage("Interrupted, no result.", tool_call_id=call["id"], name=call["name"])
                for call in message.tool_calls
                if call["id"] not in answered
            )
    return complete

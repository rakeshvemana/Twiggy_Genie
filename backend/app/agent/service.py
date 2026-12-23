"""The user's side of the chat: runs turns, records approvals and streams what happens.

Events sent to the browser, as JSON objects with a `type`:

    text      part of a reply; `new` starts a new message
    tool      one line of the tool trace, `running` then `done` or `refused`
    cart      the cart after a change
    preview   the order waiting for the user and the next step, or null
    order     an order was placed
    usage     tokens of one model call, or the time waited for the model's limit
    error     the turn failed; `code` and `message`
    done      the turn is over
"""

from __future__ import annotations

import asyncio
import logging
import re
import uuid
from collections import deque
from collections.abc import AsyncIterator, Sequence
from datetime import datetime, timedelta
from typing import Any

from httpx2 import TransportError
from langchain_core.exceptions import ModelAPIError, ModelRateLimitError
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import Command
from starlette.types import ASGIApp

from app.agent.graph import Decision, Pending, TurnContext, build_graph
from app.agent.memory import ConversationStore
from app.agent.prompt import system_prompt
from app.agent.tools import connect
from app.core.config import Settings
from app.core.exceptions import AppError, ConflictError, RateLimitedError
from app.core.security import Identity, create_token
from app.models.enums import ApprovalKind
from app.schemas.genie import (
    Action,
    Approve,
    ChatItem,
    Conversation,
    Dismiss,
    PendingPreview,
    SendMessage,
)
from app.services.container import Services
from app.services.context import ServiceContext

logger = logging.getLogger(__name__)

TURN_SECONDS = 120
Event = dict[str, Any]
_Config = dict[str, Any]

# A typed "yes" counts as pressing the highlighted button. It must be the whole message: anything
# longer goes to the model, which cannot approve or place anything.
_YES = frozenset(
    {
        "yes",
        "y",
        "yep",
        "yeah",
        "yes please",
        "ok",
        "okay",
        "sure",
        "confirm",
        "confirmed",
        "go ahead",
        "do it",
        "place it",
        "order it",
        "place order",
        "place the order",
        "yes place it",
        "yes order it",
        "yes place the order",
        "yes confirm",
        "yes go ahead",
        "haan",
        "haa",
        "han",
        "haan ji",
        "ji haan",
        "haan kar do",
        "kar do",
        "order kar do",
        "haan order kar do",
        "theek hai",
        "thik hai",
        "हाँ",
        "हां",
        "जी हाँ",
        "हाँ जी",
        "ठीक है",
    }
)


class GenieUnavailableError(AppError):
    status_code = 503
    code = "genie_unavailable"


def is_yes(text: str) -> bool:
    return " ".join(re.sub(r"[.,!?👍।]", " ", text.lower()).split()) in _YES


def required_steps(preview: dict[str, Any]) -> list[ApprovalKind]:
    """Budget first, so nobody confirms an order they are not allowed to place yet."""
    steps = [ApprovalKind.ORDER]
    if preview["needs_budget_override"]:
        steps.insert(0, ApprovalKind.BUDGET_OVERRIDE)
    if preview["needs_high_value_confirmation"]:
        steps.append(ApprovalKind.HIGH_VALUE)
    return steps


class GenieService:
    def __init__(
        self,
        app: ASGIApp,
        services: Services,
        context: ServiceContext,
        models: Sequence[BaseChatModel],
    ) -> None:
        self._app = app
        self._services = services
        self._settings: Settings = context.settings
        self._clock = context.clock
        self._models = tuple(models)
        self._store = ConversationStore(context.settings)
        self._running: dict[str, asyncio.Task[None]] = {}
        self._recent: dict[uuid.UUID | None, deque[datetime]] = {}  # None: everyone

    @property
    def available(self) -> bool:
        return bool(self._models)

    async def close(self) -> None:
        for task in list(self._running.values()):
            task.cancel()
        await asyncio.gather(*self._running.values(), return_exceptions=True)
        await self._store.close()

    # ------------------------------------------------------------------ public
    async def start(
        self, user_id: uuid.UUID, conversation_id: uuid.UUID, action: Action
    ) -> AsyncIterator[Event]:
        """Begin a turn and return its events. Raises before streaming when it cannot begin.

        The turn runs on its own, so closing the browser never stops it half way.
        """
        models = self._require_models()
        thread = _thread(user_id, conversation_id)
        if thread in self._running:
            raise ConflictError("Genie is still answering. Wait a moment.", code="busy")
        self._count_turn(user_id)
        events: asyncio.Queue[Event | None] = asyncio.Queue()
        task = asyncio.create_task(self._turn(models, user_id, thread, action, events))
        self._running[thread] = task
        task.add_done_callback(lambda _: self._running.pop(thread, None))
        return _drain(events)

    async def conversation(self, user_id: uuid.UUID, conversation_id: uuid.UUID) -> Conversation:
        self._require_models()
        graph = await self._graph()
        state = await graph.aget_state(_config(_thread(user_id, conversation_id)))
        pending = _waiting(state)
        return Conversation(
            items=_items(state.values.get("messages", [])),
            pending=await self._describe(user_id, pending) if pending else None,
        )

    # ------------------------------------------------------------------ one turn
    async def _turn(
        self,
        models: tuple[BaseChatModel, ...],
        user_id: uuid.UUID,
        thread: str,
        action: Action,
        events: asyncio.Queue[Event | None],
    ) -> None:
        try:
            async with asyncio.timeout(TURN_SECONDS):
                await self._run(models, user_id, thread, action, events)
        except AppError as error:
            events.put_nowait({"type": "error", "code": error.code, "message": error.message})
        except TimeoutError:
            events.put_nowait(_failure("timeout", "That took too long. Please try again."))
        except Exception as error:
            events.put_nowait(_explain(error))
        finally:
            events.put_nowait({"type": "done"})
            events.put_nowait(None)

    async def _run(
        self,
        models: tuple[BaseChatModel, ...],
        user_id: uuid.UUID,
        thread: str,
        action: Action,
        events: asyncio.Queue[Event | None],
    ) -> None:
        graph = await self._graph()
        config = _config(thread)
        pending = _waiting(await graph.aget_state(config))
        decision = await self._decide(user_id, pending, action, events)
        if decision is None:
            return
        step: Any = (
            Command(resume=decision)
            if pending
            else {"messages": [HumanMessage(decision["text"])], "pending": None}
        )
        account = await self._services.accounts.get_account(user_id)
        token = create_token(
            self._settings,
            Identity(user_id, is_agent=True),
            self._clock(),
            timedelta(seconds=TURN_SECONDS * 2),
        )
        async with connect(self._app, token) as tools:
            turn = TurnContext(models, tools, system_prompt(account.profile))
            async for event in graph.astream(step, config, context=turn, stream_mode="custom"):
                events.put_nowait(event)
        waiting = _waiting(await graph.aget_state(config))
        shown = await self._describe(user_id, waiting) if waiting else None
        events.put_nowait(
            {"type": "preview", "pending": shown.model_dump(mode="json") if shown else None}
        )

    async def _decide(
        self,
        user_id: uuid.UUID,
        pending: Pending | None,
        action: Action,
        events: asyncio.Queue[Event | None],
    ) -> Decision | None:
        """Turn the user's action into how the graph continues. None: nothing to run yet."""
        if isinstance(action, SendMessage) and not (pending and is_yes(action.text)):
            return Decision(kind="message", text=action.text)
        if pending is None:
            raise ConflictError("There is no order waiting for you.", code="nothing_pending")
        if isinstance(action, Dismiss):
            return Decision(kind="dismissed", text="Not now.")
        return await self._approve(user_id, pending, action, events)

    async def _approve(
        self,
        user_id: uuid.UUID,
        pending: Pending,
        action: Approve | SendMessage,
        events: asyncio.Queue[Event | None],
    ) -> Decision | None:
        shown = await self._describe(user_id, pending)
        preview_id = uuid.UUID(pending["preview"]["preview_id"])
        kind = shown.next_step
        if isinstance(action, Approve) and (action.preview_id, action.kind) != (preview_id, kind):
            # An old tab, or a double click: show what is really waiting instead of guessing.
            events.put_nowait({"type": "preview", "pending": shown.model_dump(mode="json")})
            return None
        text = action.text if isinstance(action, SendMessage) else "Yes, place the order."
        try:
            await self._services.orders.approve(user_id, preview_id, kind)
        except ConflictError:  # expired, or the cart changed elsewhere
            return Decision(kind="renew", text=text)
        if kind is not shown.steps[-1]:
            shown = await self._describe(user_id, pending)
            events.put_nowait({"type": "preview", "pending": shown.model_dump(mode="json")})
            return None
        return Decision(kind="approved", text=text)

    async def _describe(self, user_id: uuid.UUID, pending: Pending) -> PendingPreview:
        preview = pending["preview"]
        steps = required_steps(preview)
        approved = await self._services.orders.approved(user_id, uuid.UUID(preview["preview_id"]))
        # All approved but not placed happens only after a crash: the last step is asked again.
        remaining = [step for step in steps if step not in approved] or steps[-1:]
        return PendingPreview(preview=preview, steps=steps, next_step=remaining[0])

    # ------------------------------------------------------------------ helpers
    def _require_models(self) -> tuple[BaseChatModel, ...]:
        if not self._models:
            raise GenieUnavailableError("The chat needs a GEMINI_API_KEY on the server")
        return self._models

    async def _graph(self) -> CompiledStateGraph[Any, Any, Any, Any]:
        return build_graph(await self._store.open())

    def _count_turn(self, user_id: uuid.UUID) -> None:
        now = self._clock()
        settings = self._settings
        checks = [
            (user_id, settings.genie_turns_per_hour, "That is a lot of messages."),
            (None, settings.genie_total_turns_per_hour, "Genie is very busy right now."),
        ]
        counts = [self._recent.setdefault(key, deque()) for key, _, _ in checks]
        for turns, (_, limit, reason) in zip(counts, checks, strict=True):
            while turns and turns[0] <= now - timedelta(hours=1):
                turns.popleft()
            if len(turns) >= limit:
                raise RateLimitedError(f"{reason} Please try again later.")
        for turns in counts:
            turns.append(now)


def _thread(user_id: uuid.UUID, conversation_id: uuid.UUID) -> str:
    """The user id is part of the key, so nobody can open another user's conversation."""
    return f"{user_id}/{conversation_id}"


def _config(thread: str) -> Any:
    return {"configurable": {"thread_id": thread}}


def _waiting(state: Any) -> Pending | None:
    """The pending preview, if the conversation is paused on one."""
    return state.values.get("pending") if state.next == ("approval",) else None


async def _drain(events: asyncio.Queue[Event | None]) -> AsyncIterator[Event]:
    while (event := await events.get()) is not None:
        yield event


def _items(messages: list[Any]) -> list[ChatItem]:
    items: list[ChatItem] = []
    for message in messages:
        if isinstance(message, HumanMessage):
            items.append(ChatItem(kind="user", text=message.text))
        elif isinstance(message, ToolMessage) and message.artifact:
            note = message.artifact
            items.append(ChatItem(kind="tool", text=note["label"], state=note["state"]))
        elif isinstance(message, AIMessage):
            if note := message.additional_kwargs.get("note"):
                items.append(ChatItem(kind="tool", text=note["label"], state=note["state"]))
            if message.text:
                items.append(ChatItem(kind="genie", text=message.text))
            if order_id := message.additional_kwargs.get("order_id"):
                items.append(ChatItem(kind="order", order_id=order_id))
    return items


def _failure(code: str, message: str) -> Event:
    return {"type": "error", "code": code, "message": message}


def _explain(error: Exception) -> Event:
    """Say what the user can do. The provider's own text stays in the log."""
    logger.error("genie turn failed", exc_info=error)
    while isinstance(error, ExceptionGroup):  # the MCP client's task group wraps what went wrong
        error = error.exceptions[0]
    if isinstance(error, ModelRateLimitError):
        return _failure("model_busy", "Genie has reached its AI limit. Please try again later.")
    if isinstance(error, (ModelAPIError, TransportError)):
        return _failure("model_busy", "The AI service is overloaded. Please try again in a minute.")
    return _failure("genie_failed", "Genie could not finish that. Please try again.")

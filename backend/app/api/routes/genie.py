"""Chat with Genie, and live order tracking. Both are streamed as server-sent events."""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import AsyncIterator
from typing import Annotated, Any

from fastapi import APIRouter, Body, Depends, Request
from starlette.responses import StreamingResponse

from app.agent.service import GenieService
from app.api.deps import ServicesDep, UserDep
from app.api.sse import event_stream
from app.models.enums import OrderStatus
from app.schemas.commerce import OrderResponse
from app.schemas.genie import Action, Conversation

router = APIRouter(prefix="/api/v1")

TRACKING_SECONDS = 2.0
FINISHED = frozenset({OrderStatus.DELIVERED, OrderStatus.CANCELLED})


def get_genie(request: Request) -> GenieService:
    genie: GenieService = request.app.state.genie
    return genie


GenieDep = Annotated[GenieService, Depends(get_genie)]


@router.get("/genie/conversations/{conversation_id}", tags=["genie"])
async def get_conversation(
    conversation_id: uuid.UUID, user: UserDep, genie: GenieDep
) -> Conversation:
    """The saved chat, for reloading the page. An unknown id is an empty conversation."""
    return await genie.conversation(user.user_id, conversation_id)


@router.post("/genie/conversations/{conversation_id}", tags=["genie"])
async def take_turn(
    conversation_id: uuid.UUID,
    action: Annotated[Action, Body()],
    user: UserDep,
    genie: GenieDep,
) -> StreamingResponse:
    """Send a message, approve the waiting order, or dismiss it. Streams the reply."""
    return event_stream(await genie.start(user.user_id, conversation_id, action))


@router.get("/order-events", tags=["orders"])
async def follow_orders(user: UserDep, services: ServicesDep) -> StreamingResponse:
    """The recent orders now, and again on every change, until none of them is on its way.

    One stream covers all orders, because browsers allow only a few connections per server.
    """
    orders = await services.orders.recent(user.user_id)

    async def changes() -> AsyncIterator[dict[str, Any]]:
        current = orders
        yield _as_event(current)
        while any(order.status not in FINISHED for order in current):
            await asyncio.sleep(TRACKING_SECONDS)
            latest = await services.orders.recent(user.user_id)
            if latest != current:
                yield _as_event(latest)
            current = latest

    return event_stream(changes())


def _as_event(orders: list[OrderResponse]) -> dict[str, Any]:
    return {"orders": [order.model_dump(mode="json") for order in orders]}

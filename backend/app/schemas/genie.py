"""The chat API. Replies are streamed as server-sent events; see `app/agent/service.py`."""

from __future__ import annotations

import uuid
from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field, StringConstraints

from app.models.enums import ApprovalKind


class SendMessage(BaseModel):
    type: Literal["message"]
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]


class Approve(BaseModel):
    """The user pressed the button of the step that the preview is waiting for."""

    type: Literal["approve"]
    preview_id: uuid.UUID
    kind: ApprovalKind


class Dismiss(BaseModel):
    type: Literal["dismiss"]


Action = Annotated[SendMessage | Approve | Dismiss, Field(discriminator="type")]


class PendingPreview(BaseModel):
    preview: dict[str, Any]
    steps: list[ApprovalKind] = Field(description="Everything this order needs, in order")
    next_step: ApprovalKind


class ChatItem(BaseModel):
    kind: Literal["user", "genie", "tool", "order"]
    text: str = ""
    state: Literal["done", "refused"] | None = None
    order_id: uuid.UUID | None = None


class Conversation(BaseModel):
    items: list[ChatItem]
    pending: PendingPreview | None

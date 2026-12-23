"""Group orders. Friends see only their own dishes; the host sees everyone's."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints

from app.models.enums import OrderStatus
from app.models.group import MAX_GUEST_QUANTITY
from app.schemas.accounts import AllergenNames, DietName
from app.schemas.commerce import LineItem, MenuDish, RestaurantId


class StartGroupRequest(BaseModel):
    restaurant_id: RestaurantId | None = Field(
        default=None, description="Needed only when the cart is empty"
    )


class LockGroupRequest(BaseModel):
    locked: bool


class JoinGroupRequest(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=30)]
    diet: DietName
    allergens: AllergenNames


class JoinGroupResponse(BaseModel):
    guest_token: str


class GuestQuantityRequest(BaseModel):
    quantity: Annotated[int, Field(ge=0, le=MAX_GUEST_QUANTITY, description="0 removes the dish")]


class GuestLine(LineItem):
    problems: list[str]


class HostGuest(BaseModel):
    """What the host sees. Diet and allergens stay between the friend and the server."""

    id: uuid.UUID
    number: int
    name: str
    items: list[GuestLine]
    total: int


class HostGroup(BaseModel):
    id: uuid.UUID
    restaurant_id: str
    restaurant_name: str
    locked: bool
    expires_at: datetime
    guests: list[HostGuest]


GroupState = Literal["open", "locked", "expired", "ordered"]


class GroupInfo(BaseModel):
    """What anyone with the link can see. Nothing about the host."""

    restaurant_name: str
    city: str
    cuisine: str
    state: GroupState
    order_status: OrderStatus | None = None


class GuestView(GroupInfo):
    name: str
    items: list[GuestLine]
    total: int


class GuestMenu(BaseModel):
    dishes: list[MenuDish]

"""Commerce models, used by REST and by the MCP tools (Phase 11).

Restaurant descriptions are deliberately absent: they are untrusted text and some contain prompt
injections.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints

from app.guardrails.food import Stated
from app.models.commerce import MAX_ITEM_QUANTITY
from app.models.enums import ApprovalKind, Diet, OrderStatus, VegType
from app.schemas.accounts import AvoidedAllergens, Budget, StatedDiet

DishId = Annotated[str, StringConstraints(strip_whitespace=True, to_upper=True, max_length=8)]
RestaurantId = DishId
Quantity = Annotated[int, Field(ge=1, le=MAX_ITEM_QUANTITY)]
SpiceLevel = Annotated[int, Field(ge=0, le=5)]
Term = Annotated[str, StringConstraints(strip_whitespace=True, max_length=100)]


# ---------------------------------------------------------------------- catalogue
class StatedLimits(BaseModel):
    """Food limits for one request. They only add to the user's profile."""

    avoid_allergens: AvoidedAllergens | None = None
    stricter_diet: StatedDiet | None = None

    @property
    def stated(self) -> Stated:
        return Stated(self.stricter_diet or Diet.NONVEG, self.avoid_allergens or [])


class SearchFilters(StatedLimits):
    """All filters are optional. Dish filters keep restaurants with at least one match.

    The user's own city, diet and allergens always apply; they can be tightened, never relaxed.
    """

    query: Term | None = Field(default=None, description="Dish, cuisine or restaurant name")
    cuisine: Term | None = None
    veg_only: bool = Field(default=False, description="Only vegetarian dishes")
    max_price: int | None = Field(default=None, gt=0, description="Per dish, in rupees")
    min_rating: float | None = Field(default=None, ge=0, le=5, description="Restaurant rating")
    max_eta_minutes: int | None = Field(default=None, gt=0)
    min_spice: SpiceLevel | None = None
    max_spice: SpiceLevel | None = None
    limit: int = Field(default=10, ge=1, le=20, description="Restaurants to return")


class DishSummary(BaseModel):
    id: str
    name: str
    price: int
    veg_type: VegType
    jain_friendly: bool
    spice_level: int
    allergens: list[str]
    rating: float
    prep_minutes: int
    eta_minutes: int


class RestaurantSummary(BaseModel):
    id: str
    name: str
    city: str
    cuisine: str
    rating: float
    price_band: int
    open_hours: str
    accepting_orders: bool
    distance_km: float


class SearchResult(RestaurantSummary):
    matching_dish_count: int
    matching_dishes: list[DishSummary] = Field(description="Best matches, at most five")


class SearchResponse(BaseModel):
    city: str
    total_restaurants: int
    restaurants: list[SearchResult]
    message: str


class MenuDish(DishSummary):
    allowed: bool
    problems: list[str] = Field(description="Why this user cannot order the dish")


class MenuResponse(BaseModel):
    restaurant: RestaurantSummary
    delivers_to_user: bool
    dishes: list[MenuDish]


# ---------------------------------------------------------------------- cart
class AddItemRequest(StatedLimits):
    dish_id: DishId
    quantity: Quantity = 1


class SetQuantityRequest(BaseModel):
    quantity: Quantity


class OrderBudgetRequest(BaseModel):
    amount: Budget | None = Field(description="Strict limit for this order; null removes it")


class LineItem(BaseModel):
    dish_id: str
    name: str
    quantity: int
    unit_price: int
    line_total: int
    guest: int | None = Field(
        default=None,
        description="Number of the friend who added it to a group order; null for the user",
    )


class CartLine(LineItem):
    veg_type: VegType
    spice_level: int
    allergens: list[str]
    problems: list[str] = Field(description="Reasons this item can no longer be ordered")


class CartRestaurant(BaseModel):
    id: str
    name: str
    accepting_orders: bool


class CartResponse(BaseModel):
    restaurant: CartRestaurant | None
    items: list[CartLine]
    total: int
    eta_minutes: int | None
    effective_budget: int | None
    over_budget: bool


# ---------------------------------------------------------------------- orders
class PreviewResponse(BaseModel):
    preview_id: uuid.UUID
    confirmation_id: str
    expires_at: datetime
    restaurant_name: str
    items: list[LineItem]
    total: int
    delivery_address: str
    eta_minutes: int
    effective_budget: int | None
    needs_budget_override: bool
    needs_high_value_confirmation: bool
    message: str


class ApprovalRequest(BaseModel):
    kind: ApprovalKind


class ApprovalResponse(BaseModel):
    preview_id: uuid.UUID
    approved: list[ApprovalKind]


class PlaceOrderRequest(BaseModel):
    confirmation_id: str = Field(min_length=1, max_length=200)


class StatusEvent(BaseModel):
    status: OrderStatus
    at: datetime


class OrderResponse(BaseModel):
    order_id: uuid.UUID
    status: OrderStatus
    restaurant_name: str
    items: list[LineItem]
    total: int
    delivery_address: str
    placed_at: datetime
    estimated_delivery_at: datetime
    can_cancel: bool
    note: str | None = Field(default=None, description="Set when the delivery demo runs faster")
    history: list[StatusEvent]


class PlaceOrderResponse(BaseModel):
    status: Literal["placed", "confirmation_required"]
    order: OrderResponse | None = None
    confirmation_id: str | None = Field(
        default=None, description="Second confirmation id for a high-value order"
    )
    message: str

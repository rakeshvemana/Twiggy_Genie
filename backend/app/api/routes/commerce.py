"""Search, cart and orders. Thin: every rule lives in `app.services`."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Query

from app.api.deps import ServicesDep, UserDep
from app.schemas.commerce import (
    AddItemRequest,
    ApprovalRequest,
    ApprovalResponse,
    CartResponse,
    DishId,
    MenuResponse,
    OrderBudgetRequest,
    OrderResponse,
    PlaceOrderRequest,
    PlaceOrderResponse,
    PreviewResponse,
    RestaurantId,
    SearchFilters,
    SearchResponse,
    SetQuantityRequest,
)
from app.services.orders import Channel

router = APIRouter(prefix="/api/v1")


@router.get("/restaurants", tags=["catalogue"])
async def search_restaurants(
    filters: Annotated[SearchFilters, Query()], user: UserDep, services: ServicesDep
) -> SearchResponse:
    return await services.catalogue.search(user.user_id, filters)


@router.get("/restaurants/{restaurant_id}/menu", tags=["catalogue"])
async def get_menu(
    restaurant_id: RestaurantId, user: UserDep, services: ServicesDep
) -> MenuResponse:
    return await services.catalogue.menu(user.user_id, restaurant_id)


@router.get("/cart", tags=["cart"])
async def view_cart(user: UserDep, services: ServicesDep) -> CartResponse:
    return await services.carts.view(user.user_id)


@router.delete("/cart", tags=["cart"])
async def clear_cart(user: UserDep, services: ServicesDep) -> CartResponse:
    return await services.carts.clear(user.user_id)


@router.post("/cart/items", tags=["cart"])
async def add_to_cart(
    request: AddItemRequest, user: UserDep, services: ServicesDep
) -> CartResponse:
    return await services.carts.add(user.user_id, request)


@router.put("/cart/items/{dish_id}", tags=["cart"])
async def set_quantity(
    dish_id: DishId, request: SetQuantityRequest, user: UserDep, services: ServicesDep
) -> CartResponse:
    return await services.carts.set_quantity(user.user_id, dish_id, request.quantity)


@router.delete("/cart/items/{dish_id}", tags=["cart"])
async def remove_from_cart(dish_id: DishId, user: UserDep, services: ServicesDep) -> CartResponse:
    return await services.carts.remove(user.user_id, dish_id)


@router.put("/cart/budget", tags=["cart"])
async def set_order_budget(
    request: OrderBudgetRequest, user: UserDep, services: ServicesDep
) -> CartResponse:
    return await services.carts.set_order_budget(user.user_id, request.amount)


@router.post("/cart/preview", tags=["orders"])
async def preview_order(user: UserDep, services: ServicesDep) -> PreviewResponse:
    return await services.orders.preview(user.user_id, Channel.USER)


@router.post("/previews/{preview_id}/approvals", tags=["orders"])
async def approve(
    preview_id: uuid.UUID, request: ApprovalRequest, user: UserDep, services: ServicesDep
) -> ApprovalResponse:
    return await services.orders.approve(user.user_id, preview_id, request.kind)


@router.post("/orders", tags=["orders"])
async def place_order(
    request: PlaceOrderRequest, user: UserDep, services: ServicesDep
) -> PlaceOrderResponse:
    """200 for both outcomes: read `status`, because a high-value order needs a second id."""
    return await services.orders.place(user.user_id, request.confirmation_id, Channel.USER)


@router.get("/orders", tags=["orders"])
async def list_orders(user: UserDep, services: ServicesDep) -> list[OrderResponse]:
    return await services.orders.recent(user.user_id)


@router.get("/orders/{order_id}", tags=["orders"])
async def track_order(order_id: uuid.UUID, user: UserDep, services: ServicesDep) -> OrderResponse:
    return await services.orders.track(user.user_id, order_id)


@router.post("/orders/{order_id}/cancel", tags=["orders"])
async def cancel_order(order_id: uuid.UUID, user: UserDep, services: ServicesDep) -> OrderResponse:
    return await services.orders.cancel(user.user_id, order_id)

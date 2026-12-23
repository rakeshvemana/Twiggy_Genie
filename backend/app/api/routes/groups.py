"""Group orders. The host signs in; friends use the link and their own guest token."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.api.deps import ServicesDep, UserDep
from app.schemas.commerce import DishId
from app.schemas.group import (
    GroupInfo,
    GuestMenu,
    GuestQuantityRequest,
    GuestView,
    HostGroup,
    JoinGroupRequest,
    JoinGroupResponse,
    LockGroupRequest,
    StartGroupRequest,
)

router = APIRouter(prefix="/api/v1", tags=["group orders"])

_guest_bearer = HTTPBearer(auto_error=False, scheme_name="Guest token")


def _guest_token(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_guest_bearer)],
) -> str | None:
    return credentials.credentials if credentials else None


GuestDep = Annotated[str | None, Depends(_guest_token)]


# ---------------------------------------------------------------------- the host
@router.post("/cart/group")
async def start_group(
    request: StartGroupRequest, user: UserDep, services: ServicesDep
) -> HostGroup:
    return await services.groups.start(user.user_id, request.restaurant_id)


@router.get("/cart/group")
async def view_group(user: UserDep, services: ServicesDep) -> HostGroup | None:
    return await services.groups.current(user.user_id)


@router.put("/cart/group/lock")
async def lock_group(request: LockGroupRequest, user: UserDep, services: ServicesDep) -> HostGroup:
    return await services.groups.lock(user.user_id, request.locked)


@router.delete("/cart/group", status_code=status.HTTP_204_NO_CONTENT)
async def end_group(user: UserDep, services: ServicesDep) -> None:
    await services.groups.end(user.user_id)


@router.delete("/cart/group/guests/{guest_id}")
async def remove_guest(guest_id: uuid.UUID, user: UserDep, services: ServicesDep) -> HostGroup:
    return await services.groups.remove_guest(user.user_id, guest_id)


# ---------------------------------------------------------------------- friends
@router.get("/groups/{group_id}")
async def group_info(group_id: uuid.UUID, services: ServicesDep) -> GroupInfo:
    return await services.groups.info(group_id)


@router.post("/groups/{group_id}/guests", status_code=status.HTTP_201_CREATED)
async def join_group(
    group_id: uuid.UUID, request: JoinGroupRequest, services: ServicesDep
) -> JoinGroupResponse:
    return JoinGroupResponse(guest_token=await services.groups.join(group_id, request))


@router.get("/groups/{group_id}/me")
async def my_dishes(group_id: uuid.UUID, token: GuestDep, services: ServicesDep) -> GuestView:
    return await services.groups.view(group_id, token)


@router.get("/groups/{group_id}/menu")
async def group_menu(group_id: uuid.UUID, token: GuestDep, services: ServicesDep) -> GuestMenu:
    return await services.groups.menu(group_id, token)


@router.put("/groups/{group_id}/items/{dish_id}")
async def set_my_quantity(
    group_id: uuid.UUID,
    dish_id: DishId,
    request: GuestQuantityRequest,
    token: GuestDep,
    services: ServicesDep,
) -> GuestView:
    return await services.groups.set_quantity(group_id, token, dish_id, request.quantity)

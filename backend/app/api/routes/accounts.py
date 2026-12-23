"""Signup, login, profile and the organisers' evaluation token."""

from __future__ import annotations

from fastapi import APIRouter, status

from app.api.deps import ServicesDep, UserDep
from app.schemas.accounts import (
    AccountResponse,
    EvaluationProfile,
    LoginRequest,
    ProfileFields,
    SignupRequest,
    TokenResponse,
)
from app.schemas.system import Weather

router = APIRouter()


@router.post("/api/v1/auth/signup", status_code=status.HTTP_201_CREATED, tags=["accounts"])
async def sign_up(request: SignupRequest, services: ServicesDep) -> TokenResponse:
    return TokenResponse(token=await services.accounts.sign_up(request))


@router.post("/api/v1/auth/login", tags=["accounts"])
async def log_in(request: LoginRequest, services: ServicesDep) -> TokenResponse:
    return TokenResponse(token=await services.accounts.log_in(request))


@router.get("/api/v1/me", tags=["accounts"])
async def get_account(user: UserDep, services: ServicesDep) -> AccountResponse:
    return await services.accounts.get_account(user.user_id)


@router.put("/api/v1/me/profile", tags=["accounts"])
async def update_profile(
    fields: ProfileFields, user: UserDep, services: ServicesDep
) -> AccountResponse:
    """Replaces the whole profile."""
    return await services.accounts.update_profile(user.user_id, fields)


@router.get("/api/v1/me/weather", tags=["accounts"])
async def get_weather(user: UserDep, services: ServicesDep) -> Weather:
    """The weather in the user's city, for suggestions. Empty when it is unknown."""
    account = await services.accounts.get_account(user.user_id)
    return await services.weather.now(account.profile.city)


@router.post("/api/eval/token", tags=["evaluation"])
async def create_evaluation_token(
    profile: EvaluationProfile, services: ServicesDep
) -> TokenResponse:
    """Creates a fresh user with this profile. The token also works as the MCP bearer token."""
    return TokenResponse(token=await services.accounts.create_evaluation_token(profile))

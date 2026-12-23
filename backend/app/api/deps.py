"""FastAPI dependencies shared by routes."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.core.config import Settings
from app.core.exceptions import ForbiddenError, UnauthorizedError
from app.core.security import Identity
from app.services.container import Services


def get_app_settings(request: Request) -> Settings:
    settings: Settings = request.app.state.settings
    return settings


def get_services(request: Request) -> Services:
    services: Services = request.app.state.services
    return services


SettingsDep = Annotated[Settings, Depends(get_app_settings)]
ServicesDep = Annotated[Services, Depends(get_services)]

_bearer = HTTPBearer(auto_error=False, description="Token from signup, login or /api/eval/token")


async def get_user(
    services: ServicesDep,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> Identity:
    """The REST API is the user's own channel, so assistants' tokens are refused on all of it."""
    if credentials is None:
        raise UnauthorizedError("Send an access token: Authorization: Bearer <token>")
    identity = await services.accounts.authenticate(credentials.credentials)
    if identity.is_agent or identity.is_assistant:
        raise ForbiddenError("Agent tokens only work with the MCP server")
    return identity


UserDep = Annotated[Identity, Depends(get_user)]

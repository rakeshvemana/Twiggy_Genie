"""Operational endpoints: liveness, readiness and application metadata."""

from __future__ import annotations

from fastapi import APIRouter, Request, Response, status
from fastapi.responses import JSONResponse

from app import __version__
from app.api.deps import SettingsDep
from app.db.session import check_database
from app.schemas.system import HealthResponse, InfoResponse, NotReadyResponse, ReadyResponse

router = APIRouter()

_NO_STORE = {"Cache-Control": "no-store"}


@router.get("/health", response_model=HealthResponse, tags=["system"], summary="Liveness")
async def health(response: Response) -> HealthResponse:
    """The process is up. Deliberately independent of the database."""
    response.headers.update(_NO_STORE)
    return HealthResponse()


@router.get(
    "/ready",
    response_model=ReadyResponse,
    responses={503: {"model": NotReadyResponse, "description": "Database unreachable"}},
    tags=["system"],
    summary="Readiness (checks PostgreSQL)",
)
async def ready(request: Request, settings: SettingsDep) -> Response:
    """Runs `SELECT 1` against PostgreSQL within a bounded timeout. No details are exposed."""
    connected = await check_database(request.app.state.engine, settings.db_health_timeout_seconds)
    if connected:
        return JSONResponse(ReadyResponse().model_dump(), headers=_NO_STORE)
    return JSONResponse(
        NotReadyResponse().model_dump(),
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        headers=_NO_STORE,
    )


@router.get(
    "/api/v1/info",
    response_model=InfoResponse,
    tags=["system"],
    summary="Non-sensitive application metadata",
)
async def info(settings: SettingsDep) -> InfoResponse:
    return InfoResponse(name=settings.app_name, version=__version__, environment=settings.app_env)

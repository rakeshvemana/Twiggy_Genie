"""Response models for the operational endpoints."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel


class HealthResponse(BaseModel):
    status: Literal["healthy"] = "healthy"
    service: str = "twiggy-genie"


class ReadyResponse(BaseModel):
    status: Literal["ready"] = "ready"
    database: Literal["connected"] = "connected"


class NotReadyResponse(BaseModel):
    status: Literal["not_ready"] = "not_ready"
    database: Literal["unavailable"] = "unavailable"


class InfoResponse(BaseModel):
    name: str
    version: str
    environment: str


class Weather(BaseModel):
    kind: Literal["rain", "hot", "cold", "mild"] | None = None
    temperature: int | None = None

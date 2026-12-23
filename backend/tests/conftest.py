"""Shared fixtures.

Tests never read the developer's real environment or `.env` files: every Settings object is
built with `_env_file=None` and a scrubbed environment, so results do not depend on the machine.

PostgreSQL integration tests need `TEST_DATABASE_URL`. Locally they are skipped when it is not
set (with a loud reason). In CI `REQUIRE_POSTGRES=1` turns that skip into a failure, so the
integration suite can never be silently bypassed there.
"""

from __future__ import annotations

import logging
import os
from collections.abc import AsyncIterator, Callable, Iterator
from contextlib import asynccontextmanager
from typing import Any

import httpx
import pytest

from app.core.config import Settings, get_settings
from app.main import create_app

# Every variable Settings can read, plus the Docker Compose ones.
_ENV_NAMES = [
    "APP_NAME", "APP_ENV", "DEBUG", "LOG_LEVEL", "API_DOCS_ENABLED", "CORS_ORIGINS",
    "CORS_ORIGIN_REGEX", "DATABASE_URL", "MIGRATION_DATABASE_URL", "DATABASE_SSL_MODE",
    "DB_POOL_SIZE", "DB_MAX_OVERFLOW", "DB_POOL_TIMEOUT_SECONDS", "DB_POOL_RECYCLE_SECONDS",
    "DB_CONNECT_TIMEOUT_SECONDS", "DB_HEALTH_TIMEOUT_SECONDS", "JWT_SECRET", "JWT_ALGORITHM",
    "ACCESS_TOKEN_EXPIRE_MINUTES", "EVAL_TOKEN_ENABLED", "LLM_PROVIDER", "LLM_MODEL",
    "GEMINI_API_KEY", "DELIVERY_SPEED_KMH", "AVAILABILITY_MODE", "CONFIRMATION_TTL_SECONDS",
    "HIGH_VALUE_ORDER_THRESHOLD", "PORT",
]  # fmt: skip

# Nothing listens on port 1: connections are refused immediately (a *real* failure, no mocks).
UNREACHABLE_DB_URL = "postgresql+psycopg://twiggy:pw-not-real@127.0.0.1:1/twiggy"


@pytest.fixture(autouse=True)
def clean_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in _ENV_NAMES:
        monkeypatch.delenv(name, raising=False)
    get_settings.cache_clear()


@pytest.fixture(autouse=True)
def restore_logging() -> Iterator[None]:
    """configure_logging() installs a root handler bound to the current stdout; undo it."""
    root = logging.getLogger()
    level = root.level
    yield
    for handler in list(root.handlers):
        if getattr(handler, "_twiggy", False):
            root.removeHandler(handler)
    root.setLevel(level)
    logging.getLogger("uvicorn.access").disabled = False


def make_settings(**overrides: Any) -> Settings:
    overrides.setdefault("database_url", UNREACHABLE_DB_URL)
    return Settings(_env_file=None, **overrides)


@pytest.fixture
def settings_factory() -> Callable[..., Settings]:
    return make_settings


@asynccontextmanager
async def running_app(
    settings: Settings, *, raise_app_exceptions: bool = True
) -> AsyncIterator[tuple[httpx.AsyncClient, Any]]:
    """Run the app's lifespan and yield an HTTPX client bound to it (no sockets involved)."""
    app = create_app(settings)
    transport = httpx.ASGITransport(app=app, raise_app_exceptions=raise_app_exceptions)
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(transport=transport, base_url="http://test") as client,
    ):
        yield client, app


@pytest.fixture
def postgres_url() -> str:
    url = os.environ.get("TEST_DATABASE_URL")
    if url:
        return url
    if os.environ.get("REQUIRE_POSTGRES") == "1":
        pytest.fail("REQUIRE_POSTGRES=1 but TEST_DATABASE_URL is not set")
    pytest.skip("TEST_DATABASE_URL not set: PostgreSQL integration test NOT run")

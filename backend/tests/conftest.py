"""Shared fixtures.

Tests never read the developer's real environment or `.env` files: every Settings object is
built with `_env_file=None` and a scrubbed environment, so results do not depend on the machine.

PostgreSQL integration tests need `TEST_DATABASE_URL`. Locally they are skipped when it is not
set (with a loud reason). In CI `REQUIRE_POSTGRES=1` turns that skip into a failure, so the
integration suite can never be silently bypassed there.
"""

from __future__ import annotations

import asyncio
import logging
import os
import subprocess
import sys
import uuid
from collections.abc import AsyncIterator, Callable, Iterator, Sequence
from contextlib import asynccontextmanager, contextmanager
from datetime import datetime
from typing import Any

import httpx
import psycopg
import pytest
from psycopg import sql
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncConnection

from app.core.config import BACKEND_DIR, Settings, get_settings
from app.db.session import create_engine
from app.main import create_app
from app.services.context import utc_now

# Every variable Settings can read, plus the Docker Compose ones.
_ENV_NAMES = [
    "APP_NAME", "APP_ENV", "DEBUG", "LOG_LEVEL", "API_DOCS_ENABLED", "CORS_ORIGINS",
    "CORS_ORIGIN_REGEX", "DATABASE_URL", "MIGRATION_DATABASE_URL", "DATABASE_SSL_MODE",
    "DB_POOL_SIZE", "DB_MAX_OVERFLOW", "DB_POOL_TIMEOUT_SECONDS", "DB_POOL_RECYCLE_SECONDS",
    "DB_CONNECT_TIMEOUT_SECONDS", "DB_HEALTH_TIMEOUT_SECONDS", "JWT_SECRET", "JWT_ALGORITHM",
    "ACCESS_TOKEN_EXPIRE_MINUTES", "EVAL_TOKEN_ENABLED", "LLM_PROVIDER", "LLM_MODEL",
    "LLM_BACKUP_MODEL",
    "GEMINI_API_KEY", "DELIVERY_SPEED_KMH", "AVAILABILITY_MODE", "CONFIRMATION_TTL_SECONDS",
    "HIGH_VALUE_ORDER_THRESHOLD", "EVAL_TOKEN_EXPIRE_MINUTES", "EVAL_TOKENS_PER_HOUR",
    "SIMULATOR_SPEED", "GENIE_TURNS_PER_HOUR", "PORT", "PUBLIC_URL", "RENDER_EXTERNAL_URL",
    "WEATHER_ENABLED", "ASSISTANT_TOKEN_EXPIRE_MINUTES",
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
    overrides.setdefault("weather_enabled", False)  # tests never use the network
    return Settings(_env_file=None, **overrides)


@pytest.fixture
def settings_factory() -> Callable[..., Settings]:
    return make_settings


@asynccontextmanager
async def _lifespan(app: Any) -> AsyncIterator[None]:
    """Start and stop the app in one task, as a server does.

    pytest runs a fixture's setup and teardown in different tasks, which task groups forbid.
    """
    started, stop = asyncio.Event(), asyncio.Event()

    async def run() -> None:
        async with app.router.lifespan_context(app):
            started.set()
            await stop.wait()

    running = asyncio.create_task(run())
    starting = asyncio.create_task(started.wait())
    await asyncio.wait({running, starting}, return_when=asyncio.FIRST_COMPLETED)
    if running.done():
        starting.cancel()
        await running  # raises what stopped the app from starting
    try:
        yield
    finally:
        stop.set()
        await running


@asynccontextmanager
async def running_app(
    settings: Settings,
    *,
    raise_app_exceptions: bool = True,
    clock: Callable[[], datetime] = utc_now,
    models: Sequence[Any] = (),
) -> AsyncIterator[tuple[httpx.AsyncClient, Any]]:
    """Run the app's lifespan and yield an HTTPX client bound to it (no sockets involved)."""
    app = create_app(settings, clock, models)
    transport = httpx.ASGITransport(app=app, raise_app_exceptions=raise_app_exceptions)
    async with (
        _lifespan(app),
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


def run_alembic(*args: str, url: str) -> None:
    env = {**os.environ, "DATABASE_URL": url}
    env.pop("MIGRATION_DATABASE_URL", None)
    subprocess.run(  # noqa: S603 - fixed argv, test-only
        [sys.executable, "-m", "alembic", *args],
        cwd=BACKEND_DIR, env=env, check=True, capture_output=True, timeout=60,
    )  # fmt: skip


@contextmanager
def temporary_database(server_url: str, template: str = "template1") -> Iterator[str]:
    """Create a uniquely named database next to TEST_DATABASE_URL and drop it afterwards."""
    name = f"twiggy_test_{uuid.uuid4().hex}"
    libpq = make_url(server_url).set(drivername="postgresql")
    with psycopg.connect(libpq.render_as_string(hide_password=False), autocommit=True) as admin:
        admin.execute(
            sql.SQL("CREATE DATABASE {} TEMPLATE {}").format(
                sql.Identifier(name), sql.Identifier(template)
            )
        )
        try:
            yield libpq.set(database=name).render_as_string(hide_password=False)
        finally:
            admin.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(name)))


@pytest.fixture
def empty_database(postgres_url: str) -> Iterator[str]:
    with temporary_database(postgres_url) as url:
        yield url


@pytest.fixture(scope="session")
def migrated_template() -> Iterator[str | None]:
    """Migrations run once per session; each test then gets its own fast copy."""
    server = os.environ.get("TEST_DATABASE_URL")
    if not server:
        yield None  # `postgres_url` skips or fails the test
        return
    with temporary_database(server) as url:
        run_alembic("upgrade", "head", url=url)
        yield make_url(url).database


@pytest.fixture
def migrated_database(postgres_url: str, migrated_template: str) -> Iterator[str]:
    with temporary_database(postgres_url, migrated_template) as url:
        yield url


@pytest.fixture
async def connection(migrated_database: str) -> AsyncIterator[AsyncConnection]:
    engine = create_engine(make_settings(database_url=migrated_database))
    async with engine.connect() as conn:
        yield conn
    await engine.dispose()


@pytest.fixture
async def shop(migrated_database: str) -> AsyncIterator[Any]:
    from tests.shop import open_shop  # imports this module

    async with open_shop(migrated_database) as opened:
        yield opened

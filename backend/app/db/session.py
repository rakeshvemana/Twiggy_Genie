"""Async engine, session factory and the database health check.

One strategy everywhere: SQLAlchemy 2.x *async* sessions over psycopg 3. The engine is created
lazily (no connection is opened at construction), so the application starts, and `/health`
answers, even when PostgreSQL is down. Only `/ready` and real queries need the database.

Transactions are explicit: the session dependency never commits implicitly. Services commit
(or roll back) deliberately, which matters for the order/confirmation logic in later phases.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from sqlalchemy import text
from sqlalchemy.engine import URL
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.config import Settings
from app.db.url import DatabaseUrlError, normalize_database_url, uses_pooler

logger = logging.getLogger(__name__)

# Used only when DATABASE_URL is unset outside production; matches docker-compose defaults.
# It is a documented, local-only development credential, never used in production.
DEV_DATABASE_URL = "postgresql+psycopg://twiggy:twiggy_local_dev@localhost:5432/twiggy"


def resolve_database_url(settings: Settings, *, for_migrations: bool = False) -> URL:
    """The normalised URL for the app, or for Alembic (`MIGRATION_DATABASE_URL` wins if set)."""
    secret = None
    if for_migrations:
        secret = settings.migration_database_url
    if secret is None:
        secret = settings.database_url
    raw = secret.get_secret_value() if secret is not None else DEV_DATABASE_URL
    return normalize_database_url(raw, settings.database_ssl_mode)


def build_connect_args(settings: Settings, url: URL) -> dict[str, Any]:
    args: dict[str, Any] = {
        "connect_timeout": settings.db_connect_timeout_seconds,
        "application_name": "twiggy-genie",
    }
    if uses_pooler(url):
        # PgBouncer in transaction mode cannot reuse server-side prepared statements.
        args["prepare_threshold"] = None
    return args


def create_engine(settings: Settings) -> AsyncEngine:
    """Create the async engine. Does not connect."""
    url = resolve_database_url(settings)
    return create_async_engine(
        url,
        echo=False,  # SQL echo would log bound parameters; never enable it automatically
        pool_size=settings.db_pool_size,
        max_overflow=settings.db_max_overflow,
        pool_timeout=settings.db_pool_timeout_seconds,
        pool_recycle=settings.db_pool_recycle_seconds,
        pool_pre_ping=True,
        connect_args=build_connect_args(settings, url),
    )


def create_session_factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(engine, expire_on_commit=False, autoflush=False)


async def check_database(engine: AsyncEngine, max_seconds: float) -> bool:
    """True if a trivial query succeeds within `max_seconds` seconds.

    Never raises and never leaks details: failures are logged by exception *type* only
    (messages from the driver can contain host names and, in odd cases, credentials).
    """
    try:
        async with asyncio.timeout(max_seconds), engine.connect() as connection:
            await connection.execute(text("SELECT 1"))
    except DatabaseUrlError:
        logger.warning("database readiness check failed", extra={"error_type": "DatabaseUrlError"})
        return False
    except Exception as exc:
        logger.warning("database readiness check failed", extra={"error_type": type(exc).__name__})
        return False
    return True

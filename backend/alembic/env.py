"""Alembic environment (async, psycopg 3).

The database URL is NOT read from alembic.ini. It comes from application settings so that
migrations and the app share one source of truth and one URL normaliser:

    MIGRATION_DATABASE_URL   preferred (direct, non-pooled connection; see README "Neon")
    DATABASE_URL             fallback

The URL (and its password) is never written to alembic.ini or printed.
"""

from __future__ import annotations

import asyncio
from logging.config import fileConfig

from sqlalchemy import pool
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import create_async_engine

from alembic import context
from app import models  # noqa: F401  (importing registers every model on Base.metadata)
from app.core.config import get_settings
from app.db.base import Base
from app.db.session import build_connect_args, resolve_database_url

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name, disable_existing_loggers=False)

target_metadata = Base.metadata


def include_name(name: str | None, type_: str, _: object) -> bool:
    """LangGraph creates and migrates its own tables for saved conversations."""
    return not (type_ == "table" and name is not None and name.startswith("checkpoint"))


def run_migrations_offline() -> None:
    """Emit SQL to stdout without connecting. Passwords are not rendered into the script."""
    url = resolve_database_url(get_settings(), for_migrations=True)
    context.configure(
        url=url.render_as_string(hide_password=False),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection: Connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        compare_type=True,
        include_name=include_name,
    )
    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations() -> None:
    settings = get_settings()
    url = resolve_database_url(settings, for_migrations=True)
    engine = create_async_engine(
        url,
        poolclass=pool.NullPool,  # one-shot connection; friendly to poolers and serverless DBs
        connect_args=build_connect_args(settings, url),
    )
    async with engine.connect() as connection:
        await connection.run_sync(do_run_migrations)
    await engine.dispose()


def run_migrations_online() -> None:
    asyncio.run(run_async_migrations())


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()

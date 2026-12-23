"""Conversations are saved in PostgreSQL, so a restarted host continues where it stopped."""

from __future__ import annotations

import asyncio
from typing import Any

from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from psycopg import AsyncConnection
from psycopg.rows import DictRow, dict_row
from psycopg_pool import AsyncConnectionPool

from app.core.config import Settings
from app.db.session import build_connect_args, resolve_database_url


class ConversationStore:
    """Connects on first use, because the application must start without a database."""

    def __init__(self, settings: Settings) -> None:
        url = resolve_database_url(settings)
        self._pool: AsyncConnectionPool[AsyncConnection[DictRow]] = AsyncConnectionPool(
            url.set(drivername="postgresql").render_as_string(hide_password=False),
            min_size=0,
            max_size=settings.db_pool_size,
            timeout=settings.db_pool_timeout_seconds,
            open=False,
            check=AsyncConnectionPool.check_connection,
            kwargs={
                **build_connect_args(settings, url),
                "autocommit": True,
                "row_factory": dict_row,
            },
        )
        self._saver: AsyncPostgresSaver | None = None
        self._opening = asyncio.Lock()

    async def open(self) -> AsyncPostgresSaver:
        async with self._opening:
            if self._saver is None:
                await self._pool.open()
                saver: Any = AsyncPostgresSaver(self._pool)
                await saver.setup()  # creates LangGraph's own tables; does nothing when they exist
                self._saver = saver
            return self._saver

    async def close(self) -> None:
        await self._pool.close()

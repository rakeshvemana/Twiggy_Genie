"""Integration tests against a REAL PostgreSQL (never SQLite).

Provide `TEST_DATABASE_URL` (see README). Locally these skip with a loud reason if it is unset;
in CI `REQUIRE_POSTGRES=1` makes a missing database a hard failure.
"""

from __future__ import annotations

import os
import subprocess
import sys

import pytest
from sqlalchemy import text
from sqlalchemy.engine import make_url

from app.api.deps import get_session
from app.core.config import BACKEND_DIR
from app.db.session import check_database, create_engine
from tests.conftest import make_settings, running_app

pytestmark = pytest.mark.integration


async def test_ready_reports_connected_against_real_postgres(postgres_url: str) -> None:
    async with running_app(make_settings(database_url=postgres_url)) as (client, _):
        ready = await client.get("/ready")
        health = await client.get("/health")
    assert ready.status_code == 200
    assert ready.json() == {"status": "ready", "database": "connected"}
    assert health.status_code == 200


async def test_check_database_true_and_engine_actually_queries(postgres_url: str) -> None:
    engine = create_engine(make_settings(database_url=postgres_url))
    try:
        assert await check_database(engine, 5.0) is True
        async with engine.connect() as conn:
            version = (await conn.execute(text("SHOW server_version_num"))).scalar_one()
        assert int(version) >= 140000
    finally:
        await engine.dispose()


async def test_wrong_password_gives_503_without_leaking_it(postgres_url: str) -> None:
    bad = make_url(postgres_url).set(password="definitely-wrong-pw")
    settings = make_settings(database_url=bad.render_as_string(hide_password=False))
    async with running_app(settings) as (client, _):
        r = await client.get("/ready")
    assert r.status_code == 503
    assert r.json() == {"status": "not_ready", "database": "unavailable"}
    assert "definitely-wrong-pw" not in r.text


async def test_unknown_database_gives_503(postgres_url: str) -> None:
    bad = make_url(postgres_url).set(database="no_such_database_xyz")
    settings = make_settings(database_url=bad.render_as_string(hide_password=False))
    async with running_app(settings) as (client, _):
        assert (await client.get("/ready")).status_code == 503


async def test_recovers_once_database_is_reachable_again(postgres_url: str) -> None:
    """Same running app: failing URL -> 503; a healthy engine on the same app -> 200."""
    async with running_app(make_settings()) as (client, app):
        assert (await client.get("/ready")).status_code == 503
        healthy = create_engine(make_settings(database_url=postgres_url))
        failed_engine = app.state.engine
        app.state.engine = healthy
        try:
            assert (await client.get("/ready")).status_code == 200
        finally:
            app.state.engine = failed_engine
            await healthy.dispose()


async def test_session_dependency_yields_working_session_and_closes_it(postgres_url: str) -> None:
    async with running_app(make_settings(database_url=postgres_url)) as (_, app):
        # Drive the dependency exactly as FastAPI does.
        class _Req:
            pass

        req = _Req()
        req.app = app  # type: ignore[attr-defined]
        gen = get_session(req)  # type: ignore[arg-type]
        session = await anext(gen)
        assert (await session.execute(text("SELECT 41 + 1"))).scalar_one() == 42
        assert session.in_transaction()
        await gen.aclose()
        assert not session.in_transaction()  # closed and released back to the pool


async def test_session_dependency_rolls_back_on_error(postgres_url: str) -> None:
    async with running_app(make_settings(database_url=postgres_url)) as (_, app):

        class _Req:
            pass

        req = _Req()
        req.app = app  # type: ignore[attr-defined]
        gen = get_session(req)  # type: ignore[arg-type]
        session = await anext(gen)
        await session.execute(text("SELECT 1"))
        with pytest.raises(ValueError, match="boom"):
            await gen.athrow(ValueError("boom"))
        assert not session.in_transaction()


async def test_shutdown_disposes_the_engine_pool(postgres_url: str) -> None:
    async with running_app(make_settings(database_url=postgres_url)) as (client, app):
        await client.get("/ready")
        pool = app.state.engine.pool
        assert pool.checkedin() >= 1  # a pooled connection exists while running
    assert pool.checkedin() == 0  # lifespan shutdown disposed it


def _alembic(*args: str, url: str) -> subprocess.CompletedProcess[str]:
    env = {k: v for k, v in os.environ.items() if k not in {"MIGRATION_DATABASE_URL"}}
    env["DATABASE_URL"] = url
    return subprocess.run(  # noqa: S603 - fixed argv, test-only
        [sys.executable, "-m", "alembic", *args],
        cwd=BACKEND_DIR, env=env, capture_output=True, text=True, timeout=60, check=False,
    )  # fmt: skip


def test_alembic_connects_and_has_a_single_head(postgres_url: str) -> None:
    current = _alembic("current", url=postgres_url)
    assert current.returncode == 0, current.stderr
    heads = _alembic("heads", url=postgres_url)
    assert heads.returncode == 0, heads.stderr
    assert len(heads.stdout.strip().splitlines()) == 1  # migrations never branch
    assert make_url(postgres_url).password not in (current.stdout + current.stderr)


def test_alembic_offline_sql_mode_runs_without_a_connection() -> None:
    result = _alembic("upgrade", "head", "--sql", url="postgresql://u:p@localhost:1/none")
    assert result.returncode == 0, result.stderr


def test_alembic_uses_migration_url_when_set(postgres_url: str) -> None:
    env = {**os.environ, "DATABASE_URL": "postgresql://u:p@127.0.0.1:1/unreachable",
           "MIGRATION_DATABASE_URL": postgres_url}  # fmt: skip
    result = subprocess.run(
        [sys.executable, "-m", "alembic", "current"],
        cwd=BACKEND_DIR, env=env, capture_output=True, text=True, timeout=60, check=False,
    )  # fmt: skip
    assert result.returncode == 0, result.stderr

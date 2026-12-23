"""HTTP behaviour of the operational endpoints, CORS and error handling.

These tests need no database server. Where a database is required to be *down* they use an
address that refuses connections (a real failure, no mocking).
"""

from __future__ import annotations

import json
import socket
import time
import tomllib
from collections.abc import AsyncIterator

import pytest
from fastapi import APIRouter
from pydantic import BaseModel

from app import __version__
from app.core.config import BACKEND_DIR
from tests.conftest import UNREACHABLE_DB_URL, make_settings, running_app

DEV_ORIGIN = "http://localhost:5173"


# ------------------------------------------------------------------ health / info
async def test_health_is_200_and_does_not_need_the_database() -> None:
    async with running_app(make_settings()) as (client, _):  # DB URL points at a closed port
        r = await client.get("/health")
    assert r.status_code == 200
    assert r.json() == {"status": "healthy", "service": "twiggy-genie"}
    assert r.headers["cache-control"] == "no-store"


async def test_app_starts_when_database_is_down_and_info_works() -> None:
    async with running_app(make_settings(app_env="test")) as (client, _):
        r = await client.get("/api/v1/info")
    assert r.status_code == 200
    assert r.json() == {"name": "Twiggy Genie", "version": __version__, "environment": "test"}


def test_version_matches_pyproject() -> None:
    meta = tomllib.loads((BACKEND_DIR / "pyproject.toml").read_text())
    assert meta["project"]["version"] == __version__


async def test_info_exposes_no_sensitive_fields() -> None:
    settings = make_settings(jwt_secret="j" * 40, gemini_api_key="gem-key-123456")
    async with running_app(settings) as (client, _):
        body = (await client.get("/api/v1/info")).text
    assert set(json.loads(body)) == {"name", "version", "environment"}
    for secret in ("j" * 40, "gem-key-123456", "pw-not-real", "127.0.0.1"):
        assert secret not in body


# ------------------------------------------------------------------ readiness failure
async def test_ready_is_503_when_postgres_is_unreachable_while_health_stays_200() -> None:
    async with running_app(make_settings()) as (client, _):
        ready = await client.get("/ready")
        health = await client.get("/health")
    assert ready.status_code == 503
    assert ready.json() == {"status": "not_ready", "database": "unavailable"}
    assert health.status_code == 200


async def test_ready_failure_leaks_no_connection_details() -> None:
    async with running_app(make_settings()) as (client, _):
        r = await client.get("/ready")
    text = r.text + json.dumps(dict(r.headers))
    for leaked in ("pw-not-real", "twiggy", "127.0.0.1", "postgresql", "psycopg", "Traceback"):
        assert leaked not in text


async def test_ready_check_is_time_bounded() -> None:
    # 10.255.255.1 is typically a black hole: a connection attempt would hang for a long time.
    settings = make_settings(
        database_url="postgresql+psycopg://u:p@10.255.255.1/db", db_health_timeout_seconds=0.3
    )
    async with running_app(settings) as (client, _):
        started = time.perf_counter()
        r = await client.get("/ready")
        elapsed = time.perf_counter() - started
    assert r.status_code == 503
    assert elapsed < 3.0


# ------------------------------------------------------------------ docs
async def test_swagger_and_openapi_are_available_in_development() -> None:
    async with running_app(make_settings()) as (client, _):
        docs = await client.get("/docs")
        schema = await client.get("/openapi.json")
    assert docs.status_code == 200
    assert "swagger" in docs.text.lower()
    paths = schema.json()["paths"]
    assert {"/health", "/ready", "/api/v1/info"} <= set(paths)
    assert "503" in paths["/ready"]["get"]["responses"]
    assert schema.json()["info"]["version"] == __version__


async def test_docs_are_disabled_in_production_by_default() -> None:
    settings = make_settings(
        app_env="production",
        database_url="postgresql://u:p@h.example.com/db",
        jwt_secret="x" * 32,
    )
    async with running_app(settings) as (client, _):
        assert (await client.get("/docs")).status_code == 404
        assert (await client.get("/openapi.json")).status_code == 404
        assert (await client.get("/health")).status_code == 200


async def test_docs_can_be_explicitly_enabled_in_production() -> None:
    settings = make_settings(
        app_env="production",
        jwt_secret="x" * 32,
        database_url="postgresql://u:p@h.example.com/db",
        api_docs_enabled=True,
    )
    async with running_app(settings) as (client, _):
        assert (await client.get("/docs")).status_code == 200


# ------------------------------------------------------------------ CORS
async def test_cors_preflight_allows_configured_origin() -> None:
    async with running_app(make_settings(cors_origins=[DEV_ORIGIN])) as (client, _):
        r = await client.options(
            "/api/v1/info",
            headers={"Origin": DEV_ORIGIN, "Access-Control-Request-Method": "GET",
                     "Access-Control-Request-Headers": "authorization"},
        )  # fmt: skip
    assert r.status_code == 200
    assert r.headers["access-control-allow-origin"] == DEV_ORIGIN
    assert "access-control-allow-credentials" not in r.headers


async def test_cors_rejects_unlisted_origin() -> None:
    async with running_app(make_settings(cors_origins=[DEV_ORIGIN])) as (client, _):
        r = await client.options(
            "/api/v1/info",
            headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "GET"},
        )
        simple = await client.get("/api/v1/info", headers={"Origin": "https://evil.example"})
    assert r.status_code == 400
    assert "access-control-allow-origin" not in r.headers
    assert "access-control-allow-origin" not in simple.headers


async def test_cors_simple_request_gets_header_and_exposes_request_id() -> None:
    async with running_app(make_settings(cors_origins=[DEV_ORIGIN])) as (client, _):
        r = await client.get("/health", headers={"Origin": DEV_ORIGIN})
    assert r.headers["access-control-allow-origin"] == DEV_ORIGIN
    assert "x-request-id" in r.headers["access-control-expose-headers"].lower()


async def test_cors_regex_supports_preview_deployments() -> None:
    settings = make_settings(
        cors_origins=[DEV_ORIGIN], cors_origin_regex=r"https://twiggy-genie-[a-z0-9]+\.vercel\.app"
    )
    async with running_app(settings) as (client, _):
        ok = await client.get(
            "/health", headers={"Origin": "https://twiggy-genie-abc123.vercel.app"}
        )
        bad = await client.get(
            "/health", headers={"Origin": "https://twiggy-genie-abc123.vercel.app.evil.io"}
        )
    assert ok.headers["access-control-allow-origin"] == "https://twiggy-genie-abc123.vercel.app"
    assert "access-control-allow-origin" not in bad.headers


# ------------------------------------------------------------------ error responses
class _Payload(BaseModel):
    password: str
    quantity: int


def _extra_routes() -> APIRouter:
    router = APIRouter()

    @router.post("/_test/validate")
    async def validate(payload: _Payload) -> dict[str, str]:  # pragma: no cover - never succeeds
        return {"ok": "yes"}

    @router.get("/_test/boom")
    async def boom() -> None:
        raise RuntimeError("db exploded postgresql://twiggy:leak-me-123@db/app Bearer abc.def.ghi")

    return router


async def test_unknown_route_returns_structured_404() -> None:
    async with running_app(make_settings()) as (client, _):
        r = await client.get("/nope")
    assert r.status_code == 404
    err = r.json()["error"]
    assert err["code"] == "not_found"
    assert err["request_id"] == r.headers["x-request-id"]


async def test_oversized_bodies_are_refused_with_or_without_a_length() -> None:
    async def chunks() -> AsyncIterator[bytes]:
        for _ in range(5):
            yield b"x" * 20_000

    async with running_app(make_settings()) as (client, _):
        for content in (b"x" * 100_000, chunks()):
            response = await client.post("/api/v1/auth/login", content=content)
            assert response.status_code == 413
            assert response.json()["error"]["code"] == "too_large"
        allowed = await client.post("/api/v1/auth/login", content=b"x" * 60_000)
        assert allowed.status_code == 422


async def test_validation_error_is_structured_and_does_not_echo_input() -> None:
    settings = make_settings()
    async with running_app(settings) as (client, app):
        app.include_router(_extra_routes())
        r = await client.post(
            "/_test/validate", json={"password": 12345, "quantity": "my-secret-pw"}
        )
    assert r.status_code == 422
    body = r.json()["error"]
    assert body["code"] == "validation_error"
    assert {tuple(d["loc"]) for d in body["details"]} == {
        ("body", "password"),
        ("body", "quantity"),
    }
    assert "my-secret-pw" not in r.text
    assert "12345" not in r.text


async def test_unhandled_exception_returns_generic_500_without_internals() -> None:
    async with running_app(make_settings(), raise_app_exceptions=False) as (client, app):
        app.include_router(_extra_routes())
        r = await client.get("/_test/boom", headers={"Origin": DEV_ORIGIN})
    assert r.status_code == 500
    assert r.json()["error"]["code"] == "internal_error"
    for leaked in ("leak-me-123", "postgresql://", "abc.def.ghi", "exploded", "Traceback"):
        assert leaked not in r.text
    # the 500 still passes through the CORS layer, so a browser can read it
    assert r.headers["access-control-allow-origin"] == DEV_ORIGIN


async def test_unhandled_exception_is_logged_redacted(capsys: pytest.CaptureFixture[str]) -> None:
    async with running_app(make_settings(), raise_app_exceptions=False) as (client, app):
        app.include_router(_extra_routes())
        await client.get("/_test/boom")
    out = capsys.readouterr().out
    assert "unhandled exception" in out
    for leaked in ("leak-me-123", "abc.def.ghi"):
        assert leaked not in out


async def test_request_id_is_propagated_or_generated() -> None:
    async with running_app(make_settings()) as (client, _):
        good = await client.get("/health", headers={"X-Request-ID": "client-supplied-123"})
        bad = await client.get("/health", headers={"X-Request-ID": "bad id with spaces & <script>"})
        none = await client.get("/health")
    assert good.headers["x-request-id"] == "client-supplied-123"
    assert bad.headers["x-request-id"] != "bad id with spaces & <script>"
    assert len(none.headers["x-request-id"]) == 32


async def test_request_log_never_contains_authorization_value(
    capsys: pytest.CaptureFixture[str],
) -> None:
    async with running_app(make_settings()) as (client, _):
        await client.get("/api/v1/info", headers={"Authorization": "Bearer top-secret-token-value"})
    out = capsys.readouterr().out
    assert '"path": "/api/v1/info"' in out
    assert "top-secret-token-value" not in out


def test_unreachable_database_url_constant_really_refuses_connections() -> None:
    # Guards the premise of the failure tests above: nothing listens on 127.0.0.1:1.
    assert "127.0.0.1:1/" in UNREACHABLE_DB_URL
    with socket.socket() as probe:
        probe.settimeout(2)
        assert probe.connect_ex(("127.0.0.1", 1)) != 0

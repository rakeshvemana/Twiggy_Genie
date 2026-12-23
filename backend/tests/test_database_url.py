"""Connection-string normalisation and TLS defaults."""

from __future__ import annotations

import pytest

from app.core.config import Settings
from app.db.session import DEV_DATABASE_URL, build_connect_args, resolve_database_url
from app.db.url import (
    DatabaseUrlError,
    is_local_host,
    normalize_database_url,
    redact_database_url,
    uses_pooler,
)

NEON = (
    "postgresql://neondb_owner:npg_SECRETpw@ep-cool-name-123456-pooler.us-east-2.aws.neon.tech/"
    "neondb?sslmode=require&channel_binding=require"
)


@pytest.mark.parametrize(
    "raw",
    [
        "postgres://u:p@db/app",
        "postgresql://u:p@db/app",
        "postgresql+psycopg://u:p@db/app",
        "postgresql+psycopg2://u:p@db/app",
    ],
)
def test_all_accepted_prefixes_become_psycopg(raw: str) -> None:
    assert normalize_database_url(raw).drivername == "postgresql+psycopg"


@pytest.mark.parametrize(
    "raw",
    [
        "postgresql+asyncpg://u:p@h/db",
        "mysql://u:p@h/db",
        "sqlite:///x.db",
        "postgresql+pg8000://u:p@h/d",
    ],
)
def test_unsupported_drivers_are_rejected(raw: str) -> None:
    with pytest.raises(DatabaseUrlError, match="unsupported database driver"):
        normalize_database_url(raw)


@pytest.mark.parametrize(
    "raw", ["", "   ", "not a url", "postgresql://u:p@/db", "postgresql://u:p@h/"]
)
def test_malformed_urls_are_rejected(raw: str) -> None:
    with pytest.raises(DatabaseUrlError):
        normalize_database_url(raw)


def test_error_messages_never_contain_the_password() -> None:
    for raw in ("postgresql+asyncpg://u:hunter2secret@h/db", "postgresql://u:hunter2secret@h/"):
        with pytest.raises(DatabaseUrlError) as exc:
            normalize_database_url(raw)
        assert "hunter2secret" not in str(exc.value)


@pytest.mark.parametrize(
    ("host", "local"),
    [
        (None, True), ("localhost", True), ("127.0.0.1", True), ("::1", True), ("db", True),
        ("postgres", True), ("10.1.2.3", True), ("172.18.0.2", True), ("192.168.1.5", True),
        ("ep-x.neon.tech", False), ("db.example.com", False), ("34.120.1.1", False),
    ],
)  # fmt: skip
def test_local_host_detection(host: str | None, local: bool) -> None:
    assert is_local_host(host) is local


def test_remote_hosts_get_sslmode_require_when_unspecified() -> None:
    url = normalize_database_url("postgresql://u:p@db.example.com/app")
    assert url.query["sslmode"] == "require"


@pytest.mark.parametrize("raw", ["postgresql://u:p@localhost/app", "postgresql://u:p@db/app"])
def test_local_hosts_do_not_force_ssl(raw: str) -> None:
    assert "sslmode" not in normalize_database_url(raw).query


def test_explicit_sslmode_in_url_is_preserved() -> None:
    url = normalize_database_url("postgresql://u:p@db.example.com/app?sslmode=verify-full")
    assert url.query["sslmode"] == "verify-full"


def test_ssl_mode_setting_applies_when_url_is_silent() -> None:
    assert (
        normalize_database_url("postgresql://u:p@db/app", "require").query["sslmode"] == "require"
    )
    # ...but never overrides what the URL itself says
    assert (
        normalize_database_url("postgresql://u:p@db/app?sslmode=disable", "require").query[
            "sslmode"
        ]
        == "disable"
    )


def test_neon_style_url_keeps_its_libpq_parameters() -> None:
    url = normalize_database_url(NEON)
    assert url.drivername == "postgresql+psycopg"
    assert url.query["sslmode"] == "require"
    assert url.query["channel_binding"] == "require"
    assert uses_pooler(url)


def test_redaction_masks_the_password() -> None:
    shown = redact_database_url(normalize_database_url(NEON))
    assert "npg_SECRETpw" not in shown
    assert "***" in shown


def test_pooler_disables_server_side_prepared_statements() -> None:
    settings = Settings(_env_file=None, database_url=NEON)
    url = resolve_database_url(settings)
    assert build_connect_args(settings, url)["prepare_threshold"] is None
    direct = resolve_database_url(
        Settings(_env_file=None, database_url="postgresql://u:p@db.example.com/x")
    )
    assert "prepare_threshold" not in build_connect_args(settings, direct)


def test_connect_args_carry_timeout_and_application_name() -> None:
    settings = Settings(_env_file=None, db_connect_timeout_seconds=7)
    args = build_connect_args(settings, resolve_database_url(settings))
    assert args["connect_timeout"] == 7
    assert args["application_name"] == "twiggy-genie"


def test_dev_default_is_used_only_when_database_url_is_unset() -> None:
    assert (
        resolve_database_url(Settings(_env_file=None)).render_as_string(False) == DEV_DATABASE_URL
    )


def test_migration_url_takes_precedence_for_alembic_only() -> None:
    s = Settings(
        _env_file=None,
        database_url="postgresql://u:p@pooled-host-pooler.example.com/db",
        migration_database_url="postgresql://u:p@direct-host.example.com/db",
    )
    assert resolve_database_url(s).host == "pooled-host-pooler.example.com"
    assert resolve_database_url(s, for_migrations=True).host == "direct-host.example.com"
    only_app = Settings(_env_file=None, database_url="postgresql://u:p@h.example.com/db")
    assert resolve_database_url(only_app, for_migrations=True).host == "h.example.com"

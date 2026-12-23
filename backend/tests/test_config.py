"""Configuration validation: defaults, parsing, invalid values and production rules."""

from __future__ import annotations

from pathlib import Path
from typing import ClassVar

import pytest

from app.core.config import (
    BACKEND_DIR,
    PROJECT_ROOT,
    ConfigurationError,
    Settings,
    get_settings,
    load_settings,
)

SECRET_32 = "k" * 40


def build(**kw: object) -> Settings:
    return Settings(_env_file=None, **kw)


def test_defaults_are_safe_and_match_documented_values() -> None:
    s = build()
    assert (s.app_name, s.app_env, s.debug, s.log_level) == (
        "Twiggy Genie",
        "development",
        False,
        "INFO",
    )
    assert s.jwt_algorithm == "HS256"
    assert s.access_token_expire_minutes == 60
    assert s.eval_token_enabled is False
    assert s.delivery_speed_kmh == 20
    assert s.availability_mode == "dataset"
    assert s.confirmation_ttl_seconds == 300
    assert s.high_value_order_threshold == 2000
    assert s.llm_provider == "gemini"
    assert s.cors_origins == ["http://localhost:5173", "http://127.0.0.1:5173"]


def test_starts_without_any_llm_credentials() -> None:
    s = build()
    assert s.gemini_api_key is None
    assert s.llm_model.startswith("gemini-")
    assert s.llm_backup_model not in ("", s.llm_model)


def test_environment_variables_are_read_and_override(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DELIVERY_SPEED_KMH", "25")
    monkeypatch.setenv("AVAILABILITY_MODE", "schedule")
    monkeypatch.setenv("LOG_LEVEL", "DEBUG")
    s = build()
    assert (s.delivery_speed_kmh, s.availability_mode, s.log_level) == (25, "schedule", "DEBUG")


def test_cors_origins_parse_from_comma_separated_string(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CORS_ORIGINS", " https://a.example.com/ ,http://localhost:5173,, ")
    assert build().cors_origins == ["https://a.example.com", "http://localhost:5173"]


@pytest.mark.parametrize(
    "bad", ["ftp://x.com", "example.com", "https://x.com/path", "https://x.com?q=1"]
)
def test_invalid_cors_origins_are_rejected(bad: str) -> None:
    with pytest.raises(ValueError, match="CORS origin"):
        build(cors_origins=[bad])


def test_invalid_cors_regex_is_rejected() -> None:
    with pytest.raises(ValueError, match="CORS_ORIGIN_REGEX"):
        build(cors_origin_regex="([unclosed")


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("DELIVERY_SPEED_KMH", "0"),
        ("DELIVERY_SPEED_KMH", "-5"),
        ("DELIVERY_SPEED_KMH", "fast"),
        ("AVAILABILITY_MODE", "always"),
        ("LOG_LEVEL", "LOUD"),
        ("APP_ENV", "staging"),
        ("CONFIRMATION_TTL_SECONDS", "1"),
        ("HIGH_VALUE_ORDER_THRESHOLD", "0"),
        ("ACCESS_TOKEN_EXPIRE_MINUTES", "0"),
        ("JWT_ALGORITHM", "none"),
        ("DB_POOL_SIZE", "0"),
        ("DB_HEALTH_TIMEOUT_SECONDS", "0"),
        ("LLM_PROVIDER", "unknown-llm"),
        ("DATABASE_SSL_MODE", "maybe"),
    ],
)
def test_invalid_environment_values_fail_fast(
    monkeypatch: pytest.MonkeyPatch, name: str, value: str
) -> None:
    monkeypatch.setenv(name, value)
    with pytest.raises(ConfigurationError) as exc:
        load_settings(_env_file=None)
    assert name in str(exc.value)


def test_configuration_error_never_echoes_secret_values() -> None:
    too_short = "super-secret-but-short"
    with pytest.raises(ConfigurationError) as exc:
        load_settings(_env_file=None, jwt_secret=too_short)
    assert "JWT_SECRET" in str(exc.value)
    assert too_short not in str(exc.value)
    assert exc.value.__cause__ is None  # no chained pydantic error that quotes the input


def test_empty_environment_value_means_unset(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", "")
    monkeypatch.setenv("JWT_SECRET", "")
    s = build()
    assert s.database_url is None
    assert s.jwt_secret is None


def test_secrets_are_masked_in_repr_and_str() -> None:
    s = build(
        database_url="postgresql://u:db-password-123@h/db",
        jwt_secret=SECRET_32,
        gemini_api_key="gem-key-abcdef",
    )
    text = repr(s) + str(s)
    for secret in ("db-password-123", SECRET_32, "gem-key-abcdef"):
        assert secret not in text
    assert set(s.secret_values()) == {
        "postgresql://u:db-password-123@h/db",
        SECRET_32,
        "gem-key-abcdef",
    }


def test_docs_enabled_follows_environment_unless_overridden() -> None:
    assert build(app_env="development").docs_enabled is True
    production = {
        "app_env": "production",
        "database_url": "postgresql://u:p@h/db",
        "jwt_secret": SECRET_32,
    }
    assert build(**production).docs_enabled is False
    prod = build(**production, api_docs_enabled=True)
    assert prod.docs_enabled is True
    assert build(api_docs_enabled=False).docs_enabled is False


class TestProductionRules:
    base: ClassVar[dict[str, object]] = {
        "app_env": "production",
        "database_url": "postgresql://u:p@h.example.com/db",
        "jwt_secret": SECRET_32,
    }

    def test_valid_production_config_needs_no_llm(self) -> None:
        s = build(**self.base)
        assert s.is_production
        assert s.gemini_api_key is None

    def test_database_url_required(self) -> None:
        with pytest.raises(ValueError, match="DATABASE_URL is required"):
            build(app_env="production")

    def test_debug_forbidden(self) -> None:
        with pytest.raises(ValueError, match="DEBUG must be false"):
            build(**self.base, debug=True)

    def test_wildcard_cors_forbidden(self) -> None:
        with pytest.raises(ValueError, match="no '\\*'"):
            build(**self.base, cors_origins=["*"])

    def test_wildcard_cors_is_allowed_in_development(self) -> None:
        assert build(cors_origins=["*"]).cors_origins == ["*"]

    def test_jwt_secret_required(self) -> None:
        with pytest.raises(ValueError, match="JWT_SECRET is required"):
            build(**self.base | {"jwt_secret": None})

    def test_placeholder_jwt_secret_rejected(self) -> None:
        with pytest.raises(ValueError, match="placeholder"):
            build(**self.base | {"jwt_secret": "change-me-" + "x" * 30})


def test_env_file_locations_cover_project_root_and_backend_dir() -> None:
    files = Settings.model_config["env_file"]
    assert files == (PROJECT_ROOT / ".env", BACKEND_DIR / ".env")
    assert (BACKEND_DIR / "pyproject.toml").exists()
    assert (PROJECT_ROOT / "backend").resolve() == BACKEND_DIR


def test_env_files_load_and_later_file_wins(tmp_path: Path) -> None:
    root_env = tmp_path / "root.env"
    backend_env = tmp_path / "backend.env"
    root_env.write_text("DELIVERY_SPEED_KMH=15\nAPP_NAME=From Root\nPOSTGRES_PASSWORD=ignored\n")
    backend_env.write_text("DELIVERY_SPEED_KMH=30\n")
    s = Settings(_env_file=(root_env, backend_env))
    assert s.delivery_speed_kmh == 30  # backend/.env overrides project-root .env
    assert s.app_name == "From Root"  # unknown keys (POSTGRES_PASSWORD) are ignored, not errors


def test_real_environment_overrides_env_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text("DELIVERY_SPEED_KMH=15\n")
    monkeypatch.setenv("DELIVERY_SPEED_KMH", "22")
    assert Settings(_env_file=env_file).delivery_speed_kmh == 22


def test_get_settings_is_cached(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "app.core.config.Settings.model_config", {**Settings.model_config, "env_file": None}
    )
    first = get_settings()
    assert get_settings() is first

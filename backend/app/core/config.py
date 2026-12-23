"""Centralised, validated application configuration.

Values come from real environment variables first, then from `.env` files (project root,
then `backend/`). Both files are optional, so the same code works on a laptop, inside Docker
(variables injected by Compose) and on Render (variables injected by the dashboard).

Secrets use `SecretStr` so they never appear in `repr()`, logs or tracebacks by accident.

Which settings are *used* today and which are *reserved* is documented in the README
("Environment variables"). Reserved settings are still validated now so that a bad value
fails fast instead of surfacing in a later phase.
"""

from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Any, Literal
from urllib.parse import urlsplit

from pydantic import (
    AliasChoices,
    Field,
    SecretStr,
    ValidationError,
    ValidationInfo,
    field_validator,
    model_validator,
)
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]
PROJECT_ROOT = BACKEND_DIR.parent

AppEnv = Literal["development", "test", "production"]
LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]
SslMode = Literal["disable", "allow", "prefer", "require", "verify-ca", "verify-full"]

MIN_JWT_SECRET_LENGTH = 32
_PLACEHOLDER_SECRET = re.compile(r"change[-_ ]?me|replace[-_ ]?me|your[-_ ]|example|secret$", re.I)
_DEFAULT_DEV_ORIGINS = ["http://localhost:5173", "http://127.0.0.1:5173"]


class Settings(BaseSettings):
    """All runtime configuration. Field names map to upper-case environment variables."""

    model_config = SettingsConfigDict(
        # Later files override earlier ones; real environment variables override both.
        env_file=(PROJECT_ROOT / ".env", BACKEND_DIR / ".env"),
        env_file_encoding="utf-8",
        env_ignore_empty=True,  # `DATABASE_URL=` in .env.example means "unset"
        extra="ignore",  # .env also carries POSTGRES_* variables used only by Docker Compose
        case_sensitive=False,
    )

    # -- application (used) ------------------------------------------------------------
    app_name: str = Field(default="Twiggy Genie", min_length=1, max_length=80)
    app_env: AppEnv = "development"
    debug: bool = False
    log_level: LogLevel = "INFO"
    # None = automatic: enabled everywhere except production. Set explicitly to override.
    api_docs_enabled: bool | None = None

    # The address clients reach this server at. Render sets RENDER_EXTERNAL_URL by itself.
    public_url: str = Field(
        default="http://localhost:8000",
        validation_alias=AliasChoices("PUBLIC_URL", "RENDER_EXTERNAL_URL"),
    )

    # -- CORS (used) -------------------------------------------------------------------
    cors_origins: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: list(_DEFAULT_DEV_ORIGINS)
    )
    # Optional regex for dynamic origins such as Vercel preview URLs.
    cors_origin_regex: str | None = None

    # -- database (used) ---------------------------------------------------------------
    database_url: SecretStr | None = None
    # Direct (non-pooled) URL for Alembic. Falls back to DATABASE_URL when unset.
    migration_database_url: SecretStr | None = None
    # Forces an SSL mode when the URL itself does not specify `sslmode`.
    database_ssl_mode: SslMode | None = None
    db_pool_size: int = Field(default=5, ge=1, le=50)
    db_max_overflow: int = Field(default=5, ge=0, le=50)
    db_pool_timeout_seconds: float = Field(default=10.0, gt=0, le=120)
    db_pool_recycle_seconds: int = Field(default=1800, ge=30)
    db_connect_timeout_seconds: int = Field(default=10, ge=1, le=60)
    db_health_timeout_seconds: float = Field(default=5.0, gt=0, le=30)

    # -- auth (used) -------------------------------------------------------------------
    # Unset outside production: a random per-process secret is used (tokens die on restart).
    jwt_secret: SecretStr | None = None
    jwt_algorithm: Literal["HS256", "HS384", "HS512"] = "HS256"
    access_token_expire_minutes: int = Field(default=60, ge=1, le=60 * 24 * 7)
    # For assistants that sign in on our page. When it ends, the user signs in there again.
    assistant_token_expire_minutes: int = Field(default=60 * 24 * 7, ge=10, le=60 * 24 * 30)
    eval_token_enabled: bool = False
    # Long enough that no evaluation run outlives its token.
    eval_token_expire_minutes: int = Field(default=60 * 24, ge=10, le=60 * 24 * 7)
    # Across all callers. A safety valve against abuse, far above what an evaluation needs.
    eval_tokens_per_hour: int = Field(default=1000, ge=1)

    # -- Genie (used; without a key everything except the chat works) ------------------
    llm_provider: Literal["gemini"] = "gemini"
    # Any Gemini model with tool calling. The default has the most generous free quota.
    llm_model: str = "gemini-3.5-flash-lite"
    # Answers when the main model is overloaded or out of quota. Each model has its own quota.
    llm_backup_model: str = "gemini-3.1-flash-lite"
    gemini_api_key: SecretStr | None = None
    genie_turns_per_hour: int = Field(default=60, ge=1)  # per user; protects the model quota
    # Everyone together: anyone can sign up, so the limit per user does not cap the bill.
    genie_total_turns_per_hour: int = Field(default=600, ge=1)

    # -- commerce policy (used) ---------------------------------------------------------
    delivery_speed_kmh: float = Field(default=20.0, gt=0, le=120)
    availability_mode: Literal["dataset", "schedule"] = "dataset"
    confirmation_ttl_seconds: int = Field(default=300, ge=30, le=3600)
    high_value_order_threshold: int = Field(default=2000, gt=0)
    # 1 = real time. Raise it for demos so an order is delivered in seconds.
    simulator_speed: float = Field(default=1.0, gt=0, le=1000)

    # Asks Open-Meteo for the weather in a city, to suggest food. Needs no key.
    weather_enabled: bool = True

    # ------------------------------------------------------------------ validators
    @field_validator("cors_origins", mode="before")
    @classmethod
    def _split_origins(cls, value: object) -> object:
        if isinstance(value, str):
            return [part.strip() for part in value.split(",") if part.strip()]
        return value

    @field_validator("cors_origins")
    @classmethod
    def _check_origins(cls, origins: list[str]) -> list[str]:
        cleaned: list[str] = []
        for origin in origins:
            if origin == "*":
                cleaned.append(origin)  # rejected for production in the model validator
                continue
            parts = urlsplit(origin)
            if parts.scheme not in {"http", "https"} or not parts.netloc:
                raise ValueError(f"invalid CORS origin {origin!r}: expected http(s)://host[:port]")
            if parts.path not in {"", "/"} or parts.query or parts.fragment:
                raise ValueError(f"invalid CORS origin {origin!r}: must not contain a path")
            cleaned.append(f"{parts.scheme}://{parts.netloc}")
        return cleaned

    @field_validator("public_url")
    @classmethod
    def _check_public_url(cls, url: str) -> str:
        parts = urlsplit(url)
        local = parts.hostname in {"localhost", "127.0.0.1"}
        if parts.scheme != "https" and not (local and parts.scheme == "http"):
            raise ValueError("PUBLIC_URL must start with https:// (http:// only for localhost)")
        if parts.path not in {"", "/"} or parts.query or parts.fragment or not parts.netloc:
            raise ValueError("PUBLIC_URL must not contain a path")
        return f"{parts.scheme}://{parts.netloc}"

    @field_validator("cors_origin_regex")
    @classmethod
    def _check_origin_regex(cls, pattern: str | None) -> str | None:
        if pattern is not None:
            try:
                re.compile(pattern)
            except re.error as exc:
                raise ValueError(f"invalid CORS_ORIGIN_REGEX: {exc}") from exc
        return pattern

    @field_validator("jwt_secret")
    @classmethod
    def _check_jwt_secret(cls, secret: SecretStr | None) -> SecretStr | None:
        if secret is not None and len(secret.get_secret_value()) < MIN_JWT_SECRET_LENGTH:
            raise ValueError(
                f"JWT_SECRET must be at least {MIN_JWT_SECRET_LENGTH} characters "
                "(generate one with: openssl rand -hex 32)"
            )
        return secret

    @field_validator("llm_model", "llm_backup_model", mode="before")
    @classmethod
    def _blank_model_is_default(cls, model: Any, info: ValidationInfo) -> Any:
        blank = isinstance(model, str) and not model.strip()
        return cls.model_fields[str(info.field_name)].default if blank else model

    @field_validator("gemini_api_key")
    @classmethod
    def _blank_key_is_unset(cls, key: SecretStr | None) -> SecretStr | None:
        return key if key is not None and key.get_secret_value().strip() else None

    @model_validator(mode="after")
    def _production_rules(self) -> Settings:
        if self.app_env != "production":
            return self
        problems: list[str] = []
        if self.debug:
            problems.append("DEBUG must be false in production")
        if "*" in self.cors_origins:
            problems.append("CORS_ORIGINS must list explicit origins in production (no '*')")
        if self.database_url is None:
            problems.append("DATABASE_URL is required in production")
        if self.jwt_secret is not None and _PLACEHOLDER_SECRET.search(
            self.jwt_secret.get_secret_value()
        ):
            problems.append("JWT_SECRET looks like a placeholder")
        if self.jwt_secret is None:
            problems.append("JWT_SECRET is required in production")
        if problems:
            raise ValueError("; ".join(problems))
        return self

    # ------------------------------------------------------------------ helpers
    @property
    def is_production(self) -> bool:
        return self.app_env == "production"

    @property
    def docs_enabled(self) -> bool:
        if self.api_docs_enabled is not None:
            return self.api_docs_enabled
        return not self.is_production

    def secret_values(self) -> list[str]:
        """Every configured secret value, for log redaction. Never log the result."""
        candidates = (
            self.database_url,
            self.migration_database_url,
            self.jwt_secret,
            self.gemini_api_key,
        )
        return [s.get_secret_value() for s in candidates if s is not None]


class ConfigurationError(RuntimeError):
    """Raised when settings are invalid. The message names fields, never their values."""


def load_settings(**overrides: Any) -> Settings:
    """Build `Settings`, converting validation errors into a secret-free `ConfigurationError`.

    Pydantic's own `ValidationError` echoes the rejected input value, which for a malformed
    `JWT_SECRET` or `DATABASE_URL` would print part of a secret. We report only the field
    names and the validation messages instead. `overrides` is for tests (e.g. `_env_file=None`).
    """
    try:
        return Settings(**overrides)
    except ValidationError as exc:
        lines = []
        for err in exc.errors(include_input=False, include_url=False):
            field = ".".join(str(part) for part in err["loc"]) or "settings"
            lines.append(f"  - {field.upper()}: {err['msg']}")
        raise ConfigurationError("Invalid configuration:\n" + "\n".join(lines)) from None


@lru_cache
def get_settings() -> Settings:
    """Process-wide settings. Tests call `get_settings.cache_clear()` after changing the env."""
    return load_settings()

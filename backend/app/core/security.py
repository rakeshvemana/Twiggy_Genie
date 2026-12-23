"""Password hashing, access tokens and one-time confirmation ids."""

from __future__ import annotations

import hashlib
import secrets
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

from app.core.config import Settings
from app.core.exceptions import UnauthorizedError

_ISSUER = "twiggy-genie"
_hasher = PasswordHasher()
# Verified when the account does not exist, so response time does not reveal which emails do.
_DUMMY_HASH = _hasher.hash(secrets.token_urlsafe(16))


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str | None) -> bool:
    try:
        matches = _hasher.verify(password_hash or _DUMMY_HASH, password)
    except (VerificationError, InvalidHashError):
        return False
    return matches and password_hash is not None


@dataclass(frozen=True)
class Identity:
    """Who is calling. Built only from a verified token, never from request data."""

    user_id: uuid.UUID
    # True for tokens minted for the Genie agent. They cannot approve anything or change limits.
    is_agent: bool = False
    # True for tokens an assistant got through the sign-in page. They work only with the MCP server.
    is_assistant: bool = False


def create_token(settings: Settings, identity: Identity, now: datetime, lifetime: timedelta) -> str:
    if settings.jwt_secret is None:
        raise RuntimeError("JWT_SECRET is not configured")
    claims = {
        "iss": _ISSUER,
        "sub": str(identity.user_id),
        "iat": now,
        "exp": now + lifetime,
        "agent": identity.is_agent,
        "assistant": identity.is_assistant,
    }
    return jwt.encode(claims, settings.jwt_secret.get_secret_value(), settings.jwt_algorithm)


def read_token(settings: Settings, token: str, now: datetime) -> Identity:
    if settings.jwt_secret is None:
        raise RuntimeError("JWT_SECRET is not configured")
    try:
        claims = jwt.decode(
            token,
            settings.jwt_secret.get_secret_value(),
            algorithms=[settings.jwt_algorithm],
            issuer=_ISSUER,
            # Expiry is checked below against the injected clock.
            options={"require": ["exp", "sub", "iss"], "verify_exp": False, "verify_iat": False},
        )
        expired = now.timestamp() >= claims["exp"]
        identity = Identity(
            uuid.UUID(claims["sub"]),
            is_agent=claims.get("agent") is not False,
            # Tokens issued before assistants could sign in do not have this claim.
            is_assistant=claims.get("assistant", False) is not False,
        )
    except (jwt.InvalidTokenError, ValueError, TypeError):
        raise UnauthorizedError("Invalid access token", code="invalid_token") from None
    if expired:
        raise UnauthorizedError("Access token has expired", code="token_expired")
    return identity


def new_confirmation_id() -> str:
    return f"cnf_{secrets.token_urlsafe(32)}"


def confirmation_hash(confirmation_id: str) -> bytes:
    """Only this is stored. The id has 256 random bits, so a fast unsalted hash is enough."""
    return hashlib.sha256(confirmation_id.encode()).digest()

"""Accounts, profiles and access tokens."""

from __future__ import annotations

import uuid
from collections import defaultdict, deque
from datetime import datetime, timedelta

from anyio import to_thread
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError

from app.core.exceptions import (
    ConflictError,
    NotFoundError,
    PolicyError,
    RateLimitedError,
    UnauthorizedError,
)
from app.core.security import (
    Identity,
    create_token,
    hash_password,
    read_token,
    verify_password,
)
from app.models import Profile, User
from app.schemas.accounts import (
    AccountResponse,
    EvaluationProfile,
    LoginRequest,
    ProfileFields,
    SignupRequest,
)
from app.services.context import ServiceContext
from app.services.delivery import CITY_CENTRES, CITY_RADIUS_KM, distance_km
from app.services.queries import invalidate_previews, load_profile, lock_active_cart

LOGIN_FAILURES_ALLOWED = 10
LOGIN_FAILURE_WINDOW = timedelta(minutes=5)
_EVALUATION_LOCK = 7_244_027


class AccountService:
    def __init__(self, context: ServiceContext) -> None:
        self._context = context
        self._failures: defaultdict[str, deque[datetime]] = defaultdict(deque)

    # ------------------------------------------------------------------ credentials
    async def sign_up(self, request: SignupRequest) -> str:
        _check_location(request.profile)
        password_hash = await to_thread.run_sync(hash_password, request.password.get_secret_value())
        user = User(id=uuid.uuid4(), email=request.email, password_hash=password_hash)
        try:
            async with self._context.sessions.begin() as session:
                session.add(user)
                await session.flush()
                session.add(Profile(user_id=user.id, **request.profile.model_dump()))
        except IntegrityError as exc:
            if "uq_users_email_lower" not in str(exc.orig):
                raise
            raise ConflictError("This email is already registered", code="email_taken") from None
        return self._user_token(user.id)

    async def log_in(self, request: LoginRequest) -> str:
        return self._user_token(await self.check_password(request))

    async def check_password(self, request: LoginRequest) -> uuid.UUID:
        key = request.email.lower()
        self._check_login_failures(key)
        async with self._context.sessions() as session:
            user = await session.scalar(select(User).where(func.lower(User.email) == key))
        matches = await to_thread.run_sync(
            verify_password, request.password.get_secret_value(), user and user.password_hash
        )
        if user is None or not matches:
            self._failures[key].append(self._context.clock())
            raise UnauthorizedError("Wrong email or password", code="invalid_credentials")
        self._failures.pop(key, None)
        return user.id

    def _check_login_failures(self, key: str) -> None:
        """Per process, so a restart forgets. Slows guessing; does not need to be exact."""
        oldest_counted = self._context.clock() - LOGIN_FAILURE_WINDOW
        for email, failures in list(self._failures.items()):
            while failures and failures[0] <= oldest_counted:
                failures.popleft()
            if not failures:
                del self._failures[email]
        if len(self._failures.get(key, ())) >= LOGIN_FAILURES_ALLOWED:
            raise RateLimitedError("Too many failed logins. Try again in a few minutes.")

    async def create_evaluation_token(self, profile: EvaluationProfile) -> str:
        """A fresh, isolated, credential-less user for each call."""
        settings = self._context.settings
        if not settings.eval_token_enabled:
            raise NotFoundError("Not found")
        now = self._context.clock()
        user = User(id=uuid.uuid4(), is_evaluation=True, created_at=now)
        async with self._context.sessions.begin() as session:
            await session.execute(
                text("SELECT pg_advisory_xact_lock(:key)").bindparams(key=_EVALUATION_LOCK)
            )
            recent = await session.scalar(
                select(func.count())
                .select_from(User)
                .where(User.is_evaluation, User.created_at > now - timedelta(hours=1))
            )
            if (recent or 0) >= settings.eval_tokens_per_hour:
                raise RateLimitedError("Too many evaluation tokens were created in the last hour")
            session.add(user)
            await session.flush()
            session.add(
                Profile(
                    user_id=user.id,
                    diet=profile.diet,
                    allergens=profile.allergens,
                    city=profile.city,
                    default_budget=profile.budget,
                )
            )
        lifetime = timedelta(minutes=settings.eval_token_expire_minutes)
        return create_token(settings, Identity(user.id), now, lifetime)

    def _user_token(self, user_id: uuid.UUID) -> str:
        settings = self._context.settings
        lifetime = timedelta(minutes=settings.access_token_expire_minutes)
        return create_token(settings, Identity(user_id), self._context.clock(), lifetime)

    def assistant_token(self, user_id: uuid.UUID) -> tuple[str, timedelta]:
        """For an assistant the user signed in to. It cannot approve or change limits over REST."""
        settings = self._context.settings
        lifetime = timedelta(minutes=settings.assistant_token_expire_minutes)
        identity = Identity(user_id, is_assistant=True)
        return create_token(settings, identity, self._context.clock(), lifetime), lifetime

    async def authenticate(self, token: str) -> Identity:
        identity = read_token(self._context.settings, token, self._context.clock())
        async with self._context.sessions() as session:
            if await session.get(User, identity.user_id) is None:
                raise UnauthorizedError("This account no longer exists")
        return identity

    # ------------------------------------------------------------------ profile
    async def get_account(self, user_id: uuid.UUID) -> AccountResponse:
        async with self._context.sessions() as session:
            profile = await load_profile(session, user_id)
            user = await session.get_one(User, user_id)
            return AccountResponse(
                id=user.id, email=user.email, profile=ProfileFields.model_validate(profile)
            )

    async def update_profile(self, user_id: uuid.UUID, fields: ProfileFields) -> AccountResponse:
        """Replaces the profile. Open previews were made for the old one, so they end here."""
        _check_location(fields)
        async with self._context.sessions.begin() as session:
            cart = await lock_active_cart(session, user_id)
            profile = await load_profile(session, user_id)
            for name, value in fields.model_dump().items():
                setattr(profile, name, value)
            if cart is not None:
                await invalidate_previews(session, cart.id, self._context.clock())
        return await self.get_account(user_id)


def _check_location(profile: ProfileFields) -> None:
    if profile.lat is None or profile.lng is None:
        return
    if distance_km(CITY_CENTRES[profile.city], (profile.lat, profile.lng)) > CITY_RADIUS_KM:
        raise PolicyError(f"That location is not in {profile.city}", code="location_outside_city")

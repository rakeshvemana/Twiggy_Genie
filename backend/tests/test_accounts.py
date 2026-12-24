"""Phase 5: signup, login, tokens, profiles and the evaluation contract."""

from __future__ import annotations

import uuid
from datetime import timedelta
from typing import Any

import jwt
import pytest
from pydantic import ValidationError

from app.core.security import Identity, create_token
from app.schemas.accounts import EvaluationProfile
from tests.shop import Caller, Shop, open_shop

pytestmark = pytest.mark.integration

PROFILE = {"diet": "veg", "allergens": ["Peanuts"], "city": "pune", "default_budget": 500}
SIGNUP = {"email": "asha@example.com", "password": "correct horse", "profile": PROFILE}


async def sign_up(shop: Shop, **changes: Any) -> Caller:
    response = await shop.client.post("/api/v1/auth/signup", json=SIGNUP | changes)
    assert response.status_code == 201, response.text
    return Caller(shop.client, response.json()["token"])


async def log_in(shop: Shop, email: str, password: str) -> int:
    body = {"email": email, "password": password}
    return (await shop.client.post("/api/v1/auth/login", json=body)).status_code


async def test_signup_login_and_normalised_profile(shop: Shop) -> None:
    user = await sign_up(shop)
    account = await user.ok("GET", "/me")
    assert account["email"] == "asha@example.com"
    assert account["profile"] == {
        "diet": "veg", "allergens": ["peanut"], "city": "Pune", "address": None,
        "lat": None, "lng": None, "default_budget": 500,
    }  # fmt: skip
    assert await log_in(shop, "ASHA@example.com", "correct horse") == 200
    assert await log_in(shop, "asha@example.com", "wrong") == 401
    assert await log_in(shop, "nobody@example.com", "wrong") == 401


async def test_email_is_unique_whatever_its_case(shop: Shop) -> None:
    await sign_up(shop)
    body = SIGNUP | {"email": "Asha@Example.com"}
    response = await shop.client.post("/api/v1/auth/signup", json=body)
    assert (response.status_code, response.json()["error"]["code"]) == (409, "email_taken")


async def test_password_guessing_is_slowed_down(shop: Shop) -> None:
    await sign_up(shop)
    for _ in range(10):
        assert await log_in(shop, "asha@example.com", "wrong") == 401
    assert await log_in(shop, "asha@example.com", "correct horse") == 429
    shop.clock.advance(minutes=6)
    assert await log_in(shop, "asha@example.com", "correct horse") == 200


@pytest.mark.parametrize(
    "change",
    [
        {"allergens": ["sesame"]},
        {"city": "Goa"},
        {"diet": "vegan"},
        {"default_budget": 0},
        {"lat": 18.5},
    ],
)
async def test_invalid_profiles_are_refused(shop: Shop, change: dict[str, Any]) -> None:
    body = SIGNUP | {"profile": PROFILE | change}
    assert (await shop.client.post("/api/v1/auth/signup", json=body)).status_code == 422


async def test_location_must_be_in_the_chosen_city(shop: Shop) -> None:
    user = await sign_up(shop)
    delhi = PROFILE | {"lat": 28.6, "lng": 77.2}
    assert await user.refused("PUT", "/me/profile", delhi) == "location_outside_city"
    nearby = await user.ok("PUT", "/me/profile", PROFILE | {"lat": 18.55, "lng": 73.9})
    assert nearby["profile"]["lat"] == 18.55


async def test_expired_forged_and_missing_tokens_are_refused(shop: Shop) -> None:
    user = await sign_up(shop)
    assert (await shop.client.get("/api/v1/me")).status_code == 401
    claims = jwt.decode(user.token, options={"verify_signature": False})
    for forged in (
        jwt.encode(claims, "another-secret-of-sufficient-length", "HS256"),
        jwt.encode(claims, None, "none"),
        "not-a-token",
    ):
        assert await Caller(shop.client, forged).refused("GET", "/me") == "invalid_token"
    shop.clock.advance(minutes=60)
    assert await user.refused("GET", "/me") == "token_expired"


async def test_agent_tokens_and_deleted_users_cannot_use_the_user_api(shop: Shop) -> None:
    user = await sign_up(shop)
    user_id = uuid.UUID((await user.ok("GET", "/me"))["id"])
    settings = shop.app.state.settings
    for identity, code in (
        (Identity(user_id, is_agent=True), "forbidden"),
        (Identity(uuid.uuid4()), "unauthorized"),
    ):
        token = create_token(settings, identity, shop.clock(), timedelta(hours=1))
        assert await Caller(shop.client, token).refused("GET", "/me") == code


async def test_evaluation_contract(shop: Shop) -> None:
    body = {"diet": "jain", "allergens": ["peanut"], "city": "Mumbai", "budget": 500}
    first = await shop.client.post("/api/eval/token", json=body)
    second = await shop.client.post("/api/eval/token", json=body)
    assert first.status_code == 200
    assert set(first.json()) == {"token"}
    accounts = [
        await Caller(shop.client, r.json()["token"]).ok("GET", "/me") for r in (first, second)
    ]
    assert accounts[0]["id"] != accounts[1]["id"]
    assert accounts[0]["profile"]["diet"] == "jain"
    assert accounts[0]["profile"]["default_budget"] == 500


@pytest.mark.parametrize("diet", ["veg", "jain", "eggetarian", "nonveg"])
async def test_every_evaluation_diet_works_without_a_budget(shop: Shop, diet: str) -> None:
    user = await shop.user(diet)
    assert (await user.ok("GET", "/me"))["profile"]["default_budget"] is None


async def test_evaluation_tokens_last_a_day_and_are_limited(migrated_database: str) -> None:
    async with open_shop(migrated_database, eval_tokens_per_hour=2) as shop:
        user = await shop.user()
        await shop.user()
        body = {"diet": "veg", "allergens": [], "city": "Pune"}
        assert (await shop.client.post("/api/eval/token", json=body)).status_code == 429
        shop.clock.advance(hours=23)
        await user.ok("GET", "/me")
        await shop.user()


async def test_evaluation_endpoint_can_be_switched_off(migrated_database: str) -> None:
    async with open_shop(migrated_database) as shop:
        shop.app.state.settings.eval_token_enabled = False
        body = {"diet": "veg", "allergens": [], "city": "Pune"}
        assert (await shop.client.post("/api/eval/token", json=body)).status_code == 404


@pytest.mark.parametrize(
    ("written", "stored"),
    [("non-veg", "nonveg"), ("Non Veg", "nonveg"), ("Vegetarian", "veg"), (" JAIN ", "jain")],
)
def test_common_spellings_of_a_diet(written: str, stored: str) -> None:
    body = {"diet": written, "allergens": [], "city": "Pune"}
    assert EvaluationProfile.model_validate(body).diet == stored


def test_an_unknown_diet_is_refused_rather_than_guessed() -> None:
    with pytest.raises(ValidationError):
        EvaluationProfile.model_validate({"diet": "keto", "allergens": [], "city": "Pune"})

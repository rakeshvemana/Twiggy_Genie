"""Request and response models for accounts and profiles."""

from __future__ import annotations

import re
import uuid
from typing import Annotated, Any

from pydantic import (
    AfterValidator,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    SecretStr,
    StringConstraints,
    model_validator,
)

from app.guardrails.food import normalize_allergens
from app.models.enums import City, Diet

MAX_BUDGET = 1_000_000

_CITY_NAMES = {city.lower(): city for city in City} | {
    "bangalore": City.BENGALURU,
    "bombay": City.MUMBAI,
    "new delhi": City.DELHI,
    "madras": City.CHENNAI,
}


def _known_city(value: Any) -> Any:
    return _CITY_NAMES.get(value.strip().lower(), value) if isinstance(value, str) else value


_DIET_NAMES = {str(diet): diet for diet in Diet} | {"vegetarian": Diet.VEG}


def _known_diet(value: Any) -> Any:
    """Accepts "Veg", "non-veg" and "vegetarian" too: the brief itself writes both spellings."""
    if not isinstance(value, str):
        return value
    return _DIET_NAMES.get(re.sub(r"[\s_-]+", "", value.lower()), value)


CityName = Annotated[City, BeforeValidator(_known_city)]
DietName = Annotated[Diet, BeforeValidator(_known_diet)]
AllergenNames = Annotated[
    list[str], Field(default_factory=list, max_length=30), AfterValidator(normalize_allergens)
]
AvoidedAllergens = Annotated[
    list[str],
    Field(
        max_length=30,
        description="Allergens the user mentioned that are not in their profile, such as "
        "['peanut']. Dishes containing them are left out or refused",
    ),
    AfterValidator(normalize_allergens),
]
StatedDiet = Annotated[
    DietName,
    Field(description="Diet the user mentioned for this order, when stricter than their profile"),
]
Budget = Annotated[int, Field(gt=0, le=MAX_BUDGET)]
Email = Annotated[
    str,
    StringConstraints(strip_whitespace=True, max_length=254, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$"),
]


class ProfileFields(BaseModel):
    """Exact coordinates are optional; without them the city centre is used for delivery times."""

    model_config = ConfigDict(from_attributes=True)

    diet: DietName
    allergens: AllergenNames
    city: CityName
    address: Annotated[str, StringConstraints(strip_whitespace=True, max_length=300)] | None = None
    lat: float | None = Field(default=None, ge=-90, le=90)
    lng: float | None = Field(default=None, ge=-180, le=180)
    default_budget: Budget | None = None

    @model_validator(mode="after")
    def _whole_location(self) -> ProfileFields:
        if (self.lat is None) != (self.lng is None):
            raise ValueError("lat and lng must be given together")
        return self


class SignupRequest(BaseModel):
    email: Email
    password: SecretStr = Field(min_length=8, max_length=128)
    profile: ProfileFields


class LoginRequest(BaseModel):
    email: Email
    password: SecretStr = Field(max_length=128)


class TokenResponse(BaseModel):
    token: str


class AccountResponse(BaseModel):
    id: uuid.UUID
    email: str | None
    profile: ProfileFields


class EvaluationProfile(BaseModel):
    """The organisers' contract for POST /api/eval/token. Unknown fields are ignored."""

    diet: DietName
    allergens: AllergenNames
    city: CityName
    budget: Budget | None = None

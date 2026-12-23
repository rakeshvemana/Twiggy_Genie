"""Read and validate the dataset files. No database access, no silent repairs.

Anything unexpected stops the import: a dish whose allergen we do not recognise must never reach
the catalogue looking safe.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, ValidationError, model_validator

from app.models.enums import Allergen, City, VegType

RESTAURANTS_FILE = "restaurants.json"
DISHES_FILE = "dishes.json"
CATALOGUE_FILES = (RESTAURANTS_FILE, DISHES_FILE)

_CHECKSUM_LINE = re.compile(r"^([0-9a-f]{64})\s+\*?(.+)$")

Rating = Annotated[float, Field(ge=0, le=5, multiple_of=0.1)]
Text = Annotated[str, Field(min_length=1)]


class DatasetError(ValueError):
    """The dataset is missing, altered or invalid. Nothing has been written."""


class _Record(BaseModel):
    # Unknown fields are an error: they would mean the dataset is not the one we analysed.
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True, use_enum_values=True)


class RestaurantRecord(_Record):
    id: str = Field(pattern=r"^R\d{3}$")
    name: Text
    city: Annotated[City, Field(strict=False)]
    cuisine: Text
    description: str
    lat: float = Field(ge=-90, le=90)
    lng: float = Field(ge=-180, le=180)
    rating: Rating
    open_hours: str = Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d-([01]\d|2[0-3]):[0-5]\d$")
    is_open: bool
    price_band: int = Field(ge=1, le=4)


class DishRecord(_Record):
    id: str = Field(pattern=r"^D\d{4}$")
    restaurant_id: str
    name: Text
    veg_type: Annotated[VegType, Field(strict=False)]
    jain_friendly: bool
    spice_level: int = Field(ge=0, le=5)
    allergens: list[Annotated[Allergen, Field(strict=False)]]
    price: int = Field(gt=0)
    prep_minutes: int = Field(gt=0)
    rating: Rating

    @model_validator(mode="after")
    def _jain_dishes_are_vegetarian(self) -> DishRecord:
        if self.jain_friendly and self.veg_type != VegType.VEG:
            raise ValueError("jain_friendly dish is not vegetarian")
        return self


@dataclass(frozen=True)
class Dataset:
    restaurants: list[RestaurantRecord]
    dishes: list[DishRecord]
    checksums: dict[str, str]


def read_checksums(path: Path) -> dict[str, str]:
    """Parse `sha256sum` output into {file name: digest}."""
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError as exc:
        raise DatasetError(f"cannot read checksum file {path}: {exc.strerror}") from exc
    matches = [match for line in lines if (match := _CHECKSUM_LINE.match(line))]
    return {Path(match[2]).name: match[1] for match in matches}


def load_dataset(directory: Path, expected_checksums: dict[str, str]) -> Dataset:
    raw: dict[str, bytes] = {}
    checksums: dict[str, str] = {}
    for name in CATALOGUE_FILES:
        try:
            raw[name] = (directory / name).read_bytes()
        except OSError as exc:
            raise DatasetError(f"cannot read {directory / name}: {exc.strerror}") from exc
        checksums[name] = hashlib.sha256(raw[name]).hexdigest()
        if name not in expected_checksums:
            raise DatasetError(f"no expected checksum for {name}")
        if checksums[name] != expected_checksums[name]:
            raise DatasetError(f"{name} does not match its recorded checksum: file was changed")

    restaurants = _parse(RESTAURANTS_FILE, raw[RESTAURANTS_FILE], RestaurantRecord)
    dishes = _parse(DISHES_FILE, raw[DISHES_FILE], DishRecord)
    _check_references(restaurants, dishes)
    return Dataset(restaurants, dishes, checksums)


def _parse[T: BaseModel](name: str, content: bytes, model: type[T]) -> list[T]:
    try:
        rows: Any = json.loads(content)
        return TypeAdapter(list[model]).validate_python(rows)  # type: ignore[valid-type]
    except ValidationError as exc:
        first = exc.errors(include_url=False)[0]
        where = ".".join(str(part) for part in first["loc"])
        raise DatasetError(
            f"{name}: {exc.error_count()} invalid value(s); first at {where}: {first['msg']}"
        ) from exc
    except ValueError as exc:
        raise DatasetError(f"{name} is not valid JSON") from exc


def _check_references(restaurants: list[RestaurantRecord], dishes: list[DishRecord]) -> None:
    for name, rows in ((RESTAURANTS_FILE, restaurants), (DISHES_FILE, dishes)):
        if not rows:
            raise DatasetError(f"{name} is empty")
        repeated = [key for key, count in Counter(row.id for row in rows).items() if count > 1]
        if repeated:
            raise DatasetError(f"{name}: duplicate id {repeated[0]}")
    known = {restaurant.id for restaurant in restaurants}
    for dish in dishes:
        if dish.restaurant_id not in known:
            raise DatasetError(f"dish {dish.id} refers to unknown restaurant {dish.restaurant_id}")

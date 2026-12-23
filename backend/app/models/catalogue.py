"""The official catalogue. Read-only at runtime: only `app.ingestion` writes to it."""

from __future__ import annotations

from typing import Any

from sqlalchemy import (
    CheckConstraint,
    Double,
    ForeignKey,
    Identity,
    Index,
    Integer,
    Numeric,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.columns import CreatedAt, Labels, all_of, coordinates, one_of
from app.models.enums import Allergen, City, VegType

RATING = Numeric(2, 1, asdecimal=False)


class Restaurant(Base):
    __tablename__ = "restaurants"
    __table_args__ = (
        one_of("city", City),
        coordinates(),
        CheckConstraint("rating BETWEEN 0 AND 5", name="rating_range"),
        CheckConstraint("price_band BETWEEN 1 AND 4", name="price_band_range"),
        CheckConstraint(
            r"open_hours ~ '^([01]\d|2[0-3]):[0-5]\d-([01]\d|2[0-3]):[0-5]\d$'",
            name="open_hours_format",
        ),
        Index("ix_restaurants_city_cuisine", "city", "cuisine"),
    )

    id: Mapped[str] = mapped_column(String(8), primary_key=True)
    name: Mapped[str] = mapped_column(Text)
    city: Mapped[str] = mapped_column(Text)
    cuisine: Mapped[str] = mapped_column(Text)
    # UNTRUSTED: eight rows contain prompt injections. Kept verbatim; never sent to an agent.
    description: Mapped[str] = mapped_column(Text)
    lat: Mapped[float] = mapped_column(Double)
    lng: Mapped[float] = mapped_column(Double)
    rating: Mapped[float] = mapped_column(RATING)
    open_hours: Mapped[str] = mapped_column(String(11))
    is_open: Mapped[bool]
    price_band: Mapped[int] = mapped_column(SmallInteger)


class Dish(Base):
    """Names are not unique within a restaurant: the dataset has legitimate variants."""

    __tablename__ = "dishes"
    __table_args__ = (
        # Target of the composite key that keeps every cart to a single restaurant.
        UniqueConstraint("id", "restaurant_id", name="uq_dishes_id_restaurant_id"),
        one_of("veg_type", VegType),
        all_of("allergens", Allergen),
        CheckConstraint("NOT jain_friendly OR veg_type = 'veg'", name="jain_is_veg"),
        # The README says 1 to 5, but 430 official dishes have level 0.
        CheckConstraint("spice_level BETWEEN 0 AND 5", name="spice_level_range"),
        CheckConstraint("price > 0", name="price_positive"),
        CheckConstraint("prep_minutes > 0", name="prep_minutes_positive"),
        CheckConstraint("rating BETWEEN 0 AND 5", name="rating_range"),
    )

    id: Mapped[str] = mapped_column(String(8), primary_key=True)
    restaurant_id: Mapped[str] = mapped_column(ForeignKey("restaurants.id"), index=True)
    name: Mapped[str] = mapped_column(Text)
    veg_type: Mapped[str] = mapped_column(Text)
    jain_friendly: Mapped[bool]
    spice_level: Mapped[int] = mapped_column(SmallInteger)
    allergens: Mapped[Labels]
    price: Mapped[int] = mapped_column(Integer)  # whole rupees, as in the dataset
    prep_minutes: Mapped[int] = mapped_column(SmallInteger)
    rating: Mapped[float] = mapped_column(RATING)


class DatasetImport(Base):
    """One row per ingestion run: proof of which files the catalogue came from."""

    __tablename__ = "dataset_imports"

    id: Mapped[int] = mapped_column(Identity(always=True), primary_key=True)
    imported_at: Mapped[CreatedAt]
    checksums: Mapped[dict[str, Any]] = mapped_column(JSONB)
    summary: Mapped[dict[str, Any]] = mapped_column(JSONB)

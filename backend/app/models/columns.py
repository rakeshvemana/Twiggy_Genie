"""Column and constraint helpers shared by the models."""

from __future__ import annotations

import uuid
from datetime import datetime
from enum import StrEnum
from typing import Annotated

from sqlalchemy import CheckConstraint, DateTime, Text, Uuid, func, text
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import mapped_column

UuidPk = Annotated[uuid.UUID, mapped_column(Uuid, primary_key=True, default=uuid.uuid4)]
CreatedAt = Annotated[datetime, mapped_column(DateTime(timezone=True), server_default=func.now())]
UpdatedAt = Annotated[
    datetime,
    mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now()),
]
Timestamp = Annotated[datetime, mapped_column(DateTime(timezone=True))]
Labels = Annotated[list[str], mapped_column(ARRAY(Text), server_default=text("'{}'::text[]"))]


def _literals(values: type[StrEnum]) -> str:
    return ", ".join(f"'{member.value}'" for member in values)


def one_of(column: str, values: type[StrEnum]) -> CheckConstraint:
    return CheckConstraint(f"{column} IN ({_literals(values)})", name=f"{column}_known")


def all_of(column: str, values: type[StrEnum]) -> CheckConstraint:
    """Every element of a text[] column is a known label (and none is NULL)."""
    return CheckConstraint(
        f"{column} <@ ARRAY[{_literals(values)}]::text[] "
        f"AND array_position({column}, NULL) IS NULL",
        name=f"{column}_known",
    )


def coordinates(prefix: str = "") -> CheckConstraint:
    """Latitude and longitude are both present and in range, or both absent."""
    lat, lng = f"{prefix}lat", f"{prefix}lng"
    return CheckConstraint(
        f"({lat} IS NULL) = ({lng} IS NULL) "
        f"AND {lat} BETWEEN -90 AND 90 AND {lng} BETWEEN -180 AND 180",
        name="coordinates_valid",
    )

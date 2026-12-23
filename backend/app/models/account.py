"""Identity and the user-controlled restrictions that guardrails read."""

from __future__ import annotations

import uuid

from sqlalchemy import CheckConstraint, Double, ForeignKey, Index, Integer, Text, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.columns import CreatedAt, Labels, UpdatedAt, UuidPk, all_of, coordinates, one_of
from app.models.enums import Allergen, City, Diet


class User(Base):
    """An account. Evaluation users have no credentials: they exist only through their token."""

    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint(
            "CASE WHEN is_evaluation THEN email IS NULL AND password_hash IS NULL "
            "ELSE email IS NOT NULL AND password_hash IS NOT NULL END",
            name="credentials_match_kind",
        ),
        # Serves the hourly limit on evaluation accounts.
        Index(
            "ix_users_evaluation_created_at",
            "created_at",
            postgresql_where=text("is_evaluation"),
        ),
        Index("uq_users_email_lower", text("lower(email)"), unique=True),
    )

    id: Mapped[UuidPk]
    email: Mapped[str | None] = mapped_column(Text)
    password_hash: Mapped[str | None] = mapped_column(Text)
    is_evaluation: Mapped[bool] = mapped_column(server_default="false")
    created_at: Mapped[CreatedAt]


class Profile(Base):
    __tablename__ = "profiles"
    __table_args__ = (
        one_of("diet", Diet),
        all_of("allergens", Allergen),
        one_of("city", City),
        coordinates(),
        CheckConstraint("default_budget > 0", name="default_budget_positive"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    diet: Mapped[str] = mapped_column(Text)
    allergens: Mapped[Labels]
    city: Mapped[str] = mapped_column(Text)
    address: Mapped[str | None] = mapped_column(Text)
    # NULL means "use the documented city-centre coordinates", never a guessed address.
    lat: Mapped[float | None] = mapped_column(Double)
    lng: Mapped[float | None] = mapped_column(Double)
    default_budget: Mapped[int | None] = mapped_column(Integer)  # rupees; NULL means no limit
    updated_at: Mapped[UpdatedAt]

"""Group orders: friends add dishes to one user's cart through a shared link.

The foreign keys keep every friend's dish inside the cart's one restaurant, as for cart items.
"""

from __future__ import annotations

import uuid

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    ForeignKey,
    ForeignKeyConstraint,
    LargeBinary,
    SmallInteger,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.columns import CreatedAt, Labels, Timestamp, UuidPk, all_of, one_of
from app.models.enums import Allergen, Diet

MAX_GUESTS = 10
MAX_GUEST_QUANTITY = 10


class GroupOrder(Base):
    """At most one per cart. Its random id is the secret part of the link."""

    __tablename__ = "group_orders"
    __table_args__ = (
        UniqueConstraint("cart_id"),
        UniqueConstraint("id", "restaurant_id", name="uq_group_orders_id_restaurant_id"),
        ForeignKeyConstraint(
            ["cart_id", "restaurant_id"],
            ["carts.id", "carts.restaurant_id"],
            name="fk_group_orders_cart_restaurant",
            ondelete="CASCADE",
        ),
    )

    id: Mapped[UuidPk]
    cart_id: Mapped[uuid.UUID]
    restaurant_id: Mapped[str]
    locked: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    expires_at: Mapped[Timestamp]
    created_at: Mapped[CreatedAt]


class GroupGuest(Base):
    """A friend without an account. Their own diet and allergens decide what they can add."""

    __tablename__ = "group_guests"
    __table_args__ = (
        UniqueConstraint("id", "group_id", name="uq_group_guests_id_group_id"),
        UniqueConstraint("group_id", "number", name="uq_group_guests_number"),
        UniqueConstraint("token_hash"),
        one_of("diet", Diet),
        all_of("allergens", Allergen),
        CheckConstraint("octet_length(token_hash) = 32", name="token_hash_sha256"),
        CheckConstraint(f"number BETWEEN 1 AND {MAX_GUESTS}", name="number_range"),
    )

    id: Mapped[UuidPk]
    group_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("group_orders.id", ondelete="CASCADE"))
    number: Mapped[int] = mapped_column(SmallInteger)
    name: Mapped[str] = mapped_column(Text)
    diet: Mapped[str] = mapped_column(Text)
    allergens: Mapped[Labels]
    token_hash: Mapped[bytes] = mapped_column(LargeBinary)
    joined_at: Mapped[CreatedAt]


class GroupItem(Base):
    __tablename__ = "group_items"
    __table_args__ = (
        ForeignKeyConstraint(
            ["guest_id", "group_id"],
            ["group_guests.id", "group_guests.group_id"],
            name="fk_group_items_guest",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["group_id", "restaurant_id"],
            ["group_orders.id", "group_orders.restaurant_id"],
            name="fk_group_items_group_restaurant",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["dish_id", "restaurant_id"],
            ["dishes.id", "dishes.restaurant_id"],
            name="fk_group_items_dish_restaurant",
        ),
        CheckConstraint(f"quantity BETWEEN 1 AND {MAX_GUEST_QUANTITY}", name="quantity_range"),
    )

    guest_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    dish_id: Mapped[str] = mapped_column(primary_key=True)
    group_id: Mapped[uuid.UUID]
    restaurant_id: Mapped[str]
    quantity: Mapped[int] = mapped_column(SmallInteger)
    added_at: Mapped[CreatedAt]

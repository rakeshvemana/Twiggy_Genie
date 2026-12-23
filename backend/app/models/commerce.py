"""Carts, previews, approvals and orders.

Two safety properties are enforced here by composite foreign keys, so a service bug cannot break
them:

* every item in a cart belongs to that cart's one restaurant;
* a preview, an approval and an order always belong to the user who owns the cart.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Double,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    LargeBinary,
    SmallInteger,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.columns import CreatedAt, Timestamp, UpdatedAt, UuidPk, coordinates, one_of
from app.models.enums import ApprovalKind, CartStatus, OrderStatus

MAX_ITEM_QUANTITY = 50


class Cart(Base):
    __tablename__ = "carts"
    __table_args__ = (
        UniqueConstraint("id", "user_id", name="uq_carts_id_user_id"),
        UniqueConstraint("id", "restaurant_id", name="uq_carts_id_restaurant_id"),
        one_of("status", CartStatus),
        CheckConstraint("version > 0", name="version_positive"),
        CheckConstraint("order_budget > 0", name="order_budget_positive"),
        Index(
            "uq_carts_one_active_per_user",
            "user_id",
            unique=True,
            postgresql_where=text("status = 'active'"),
        ),
        Index("ix_carts_user_id", "user_id"),
    )

    id: Mapped[UuidPk]
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    restaurant_id: Mapped[str | None] = mapped_column(ForeignKey("restaurants.id"))
    status: Mapped[str] = mapped_column(Text, server_default=CartStatus.ACTIVE.value)
    # Incremented on every change; a preview is only valid for the version it was made from.
    version: Mapped[int] = mapped_column(Integer, server_default="1")
    # Explicit budget for this order, in rupees. Strict, and separate from the profile default.
    order_budget: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[CreatedAt]
    updated_at: Mapped[UpdatedAt]


class CartItem(Base):
    """No price here: totals are always computed from `dishes`."""

    __tablename__ = "cart_items"
    __table_args__ = (
        ForeignKeyConstraint(
            ["cart_id", "restaurant_id"],
            ["carts.id", "carts.restaurant_id"],
            name="fk_cart_items_cart_restaurant",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["dish_id", "restaurant_id"],
            ["dishes.id", "dishes.restaurant_id"],
            name="fk_cart_items_dish_restaurant",
        ),
        CheckConstraint(f"quantity BETWEEN 1 AND {MAX_ITEM_QUANTITY}", name="quantity_range"),
    )

    cart_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    dish_id: Mapped[str] = mapped_column(primary_key=True)
    restaurant_id: Mapped[str]
    quantity: Mapped[int] = mapped_column(SmallInteger)
    added_at: Mapped[CreatedAt]


class OrderPreview(Base):
    """What the user was shown. The confirmation id itself is never stored, only its SHA-256."""

    __tablename__ = "order_previews"
    __table_args__ = (
        UniqueConstraint("id", "user_id", name="uq_order_previews_id_user_id"),
        UniqueConstraint("confirmation_hash"),
        ForeignKeyConstraint(
            ["cart_id", "user_id"],
            ["carts.id", "carts.user_id"],
            name="fk_order_previews_cart_owner",
            ondelete="CASCADE",
        ),
        coordinates("delivery_"),
        CheckConstraint("octet_length(confirmation_hash) = 32", name="confirmation_hash_sha256"),
        UniqueConstraint("high_value_hash"),
        CheckConstraint("octet_length(high_value_hash) = 32", name="high_value_hash_sha256"),
        CheckConstraint("total > 0", name="total_positive"),
        CheckConstraint("eta_minutes > 0", name="eta_minutes_positive"),
        CheckConstraint("expires_at > created_at", name="expires_after_creation"),
        CheckConstraint("consumed_at IS NULL OR invalidated_at IS NULL", name="single_outcome"),
        Index("ix_order_previews_cart_id", "cart_id"),
    )

    id: Mapped[UuidPk]
    user_id: Mapped[uuid.UUID]
    cart_id: Mapped[uuid.UUID]
    cart_version: Mapped[int]
    confirmation_hash: Mapped[bytes] = mapped_column(LargeBinary)
    # Second, separate confirmation for high-value orders; issued by the first place_order call.
    high_value_hash: Mapped[bytes | None] = mapped_column(LargeBinary)
    items: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
    total: Mapped[int] = mapped_column(Integer)
    effective_budget: Mapped[int | None] = mapped_column(Integer)
    requires_budget_override: Mapped[bool]
    requires_high_value: Mapped[bool]
    delivery_address: Mapped[str] = mapped_column(Text)
    delivery_lat: Mapped[float] = mapped_column(Double)
    delivery_lng: Mapped[float] = mapped_column(Double)
    eta_minutes: Mapped[int] = mapped_column(SmallInteger)
    created_at: Mapped[CreatedAt]
    expires_at: Mapped[Timestamp]
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    invalidated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Approval(Base):
    """A decision the user made about one exact preview. No agent tool can create these."""

    __tablename__ = "approvals"
    __table_args__ = (
        ForeignKeyConstraint(
            ["preview_id", "user_id"],
            ["order_previews.id", "order_previews.user_id"],
            name="fk_approvals_preview_owner",
            ondelete="CASCADE",
        ),
        one_of("kind", ApprovalKind),
    )

    preview_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(Text, primary_key=True)
    user_id: Mapped[uuid.UUID]
    created_at: Mapped[CreatedAt]


class Order(Base):
    """Placed at most once per cart and per preview, whatever races or retries happen."""

    __tablename__ = "orders"
    __table_args__ = (
        UniqueConstraint("cart_id"),
        UniqueConstraint("preview_id"),
        ForeignKeyConstraint(
            ["cart_id", "user_id"], ["carts.id", "carts.user_id"], name="fk_orders_cart_owner"
        ),
        ForeignKeyConstraint(
            ["cart_id", "restaurant_id"],
            ["carts.id", "carts.restaurant_id"],
            name="fk_orders_cart_restaurant",
        ),
        ForeignKeyConstraint(
            ["preview_id", "user_id"],
            ["order_previews.id", "order_previews.user_id"],
            name="fk_orders_preview_owner",
        ),
        coordinates("delivery_"),
        one_of("status", OrderStatus),
        CheckConstraint("total > 0", name="total_positive"),
        CheckConstraint("prep_minutes > 0 AND eta_minutes >= prep_minutes", name="eta_valid"),
        Index("ix_orders_user_id_placed_at", "user_id", "placed_at"),
    )

    id: Mapped[UuidPk]
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    restaurant_id: Mapped[str] = mapped_column(ForeignKey("restaurants.id"))
    cart_id: Mapped[uuid.UUID]
    preview_id: Mapped[uuid.UUID]
    status: Mapped[str] = mapped_column(Text, server_default=OrderStatus.PLACED.value)
    total: Mapped[int] = mapped_column(Integer)
    delivery_address: Mapped[str] = mapped_column(Text)
    delivery_lat: Mapped[float] = mapped_column(Double)
    delivery_lng: Mapped[float] = mapped_column(Double)
    # Together with `placed_at` these drive the simulator, so a restart cannot stall an order.
    prep_minutes: Mapped[int] = mapped_column(SmallInteger)
    eta_minutes: Mapped[int] = mapped_column(SmallInteger)
    placed_at: Mapped[CreatedAt]


class OrderItem(Base):
    """A snapshot: later catalogue changes never rewrite past orders."""

    __tablename__ = "order_items"
    __table_args__ = (
        CheckConstraint("quantity > 0", name="quantity_positive"),
        CheckConstraint("unit_price > 0", name="unit_price_positive"),
    )

    order_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("orders.id", ondelete="CASCADE"), primary_key=True
    )
    dish_id: Mapped[str] = mapped_column(ForeignKey("dishes.id"), primary_key=True)
    dish_name: Mapped[str] = mapped_column(Text)
    unit_price: Mapped[int] = mapped_column(Integer)
    quantity: Mapped[int] = mapped_column(SmallInteger)


class OrderEvent(Base):
    """Status history. Each status is reached at most once."""

    __tablename__ = "order_events"
    __table_args__ = (one_of("status", OrderStatus),)

    order_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("orders.id", ondelete="CASCADE"), primary_key=True
    )
    status: Mapped[str] = mapped_column(Text, primary_key=True)
    occurred_at: Mapped[Timestamp]

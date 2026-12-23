"""Queries shared by several services. Every one is scoped to a user or a cart.

Lock order is always cart, then preview, then order, so concurrent requests cannot deadlock.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import UnauthorizedError
from app.models import Cart, OrderPreview, Profile
from app.models.enums import CartStatus


async def load_profile(session: AsyncSession, user_id: uuid.UUID) -> Profile:
    profile = await session.get(Profile, user_id, populate_existing=True)
    if profile is None:
        raise UnauthorizedError("This account no longer exists")
    return profile


async def lock_active_cart(session: AsyncSession, user_id: uuid.UUID) -> Cart | None:
    return await session.scalar(
        select(Cart)
        .where(Cart.user_id == user_id, Cart.status == CartStatus.ACTIVE)
        .with_for_update()
        .execution_options(populate_existing=True)
    )


async def cart_changed(session: AsyncSession, cart: Cart, now: datetime) -> None:
    """Every change ends open previews: they no longer show what would be ordered."""
    cart.version += 1
    await session.flush()
    await invalidate_previews(session, cart.id, now)


async def invalidate_previews(session: AsyncSession, cart_id: uuid.UUID, now: datetime) -> None:
    """The caller holds the cart lock."""
    await session.execute(
        update(OrderPreview)
        .where(
            OrderPreview.cart_id == cart_id,
            OrderPreview.consumed_at.is_(None),
            OrderPreview.invalidated_at.is_(None),
        )
        .values(invalidated_at=now)
    )

"""The database itself must refuse unsafe or inconsistent rows, whatever the services do."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import delete, insert, inspect, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncConnection, create_async_engine

from app.db.url import normalize_database_url
from app.models import (
    Approval,
    Cart,
    CartItem,
    Dish,
    Order,
    OrderPreview,
    Profile,
    Restaurant,
    User,
)
from tests.conftest import run_alembic

pytestmark = pytest.mark.integration


def restaurant(**changes: Any) -> dict[str, Any]:
    return {
        "id": "R001", "name": "Test Kitchen", "city": "Pune", "cuisine": "Chinese",
        "description": "Plain text.", "lat": 18.5, "lng": 73.8, "rating": 4.2,
        "open_hours": "18:00-02:00", "is_open": True, "price_band": 2, **changes,
    }  # fmt: skip


def dish(**changes: Any) -> dict[str, Any]:
    return {
        "id": "D0001", "restaurant_id": "R001", "name": "Veg Noodles", "veg_type": "veg",
        "jain_friendly": False, "spice_level": 0, "allergens": ["soy"], "price": 180,
        "prep_minutes": 15, "rating": 4.0, **changes,
    }  # fmt: skip


def preview(user_id: uuid.UUID, cart_id: uuid.UUID, **changes: Any) -> dict[str, Any]:
    return {
        "id": uuid.uuid4(), "user_id": user_id, "cart_id": cart_id, "cart_version": 1,
        "confirmation_hash": uuid.uuid4().bytes * 2, "items": [], "total": 180,
        "requires_budget_override": False, "requires_high_value": False,
        "delivery_address": "Pune city centre", "delivery_lat": 18.5, "delivery_lng": 73.8,
        "eta_minutes": 20, "expires_at": datetime.now(UTC) + timedelta(minutes=5), **changes,
    }  # fmt: skip


def order(shown: dict[str, Any], **changes: Any) -> dict[str, Any]:
    return {
        "user_id": shown["user_id"], "cart_id": shown["cart_id"], "preview_id": shown["id"],
        "restaurant_id": "R001", "total": 180, "delivery_address": "Pune city centre",
        "delivery_lat": 18.5, "delivery_lng": 73.8, "prep_minutes": 15, "eta_minutes": 20,
        **changes,
    }  # fmt: skip


async def add_user(db: AsyncConnection) -> uuid.UUID:
    user_id = uuid.uuid4()
    await db.execute(insert(User).values(id=user_id, is_evaluation=True))
    return user_id


async def add_cart(db: AsyncConnection, user_id: uuid.UUID) -> uuid.UUID:
    cart_id = uuid.uuid4()
    await db.execute(insert(Cart).values(id=cart_id, user_id=user_id, restaurant_id="R001"))
    return cart_id


@pytest.fixture
async def db(connection: AsyncConnection) -> AsyncConnection:
    await connection.execute(insert(Restaurant), [restaurant(), restaurant(id="R002")])
    await connection.execute(insert(Dish), [dish(), dish(id="D0002", restaurant_id="R002")])
    return connection


async def assert_rejected(db: AsyncConnection, statement: Any, constraint: str) -> None:
    with pytest.raises(IntegrityError, match=constraint):
        async with db.begin_nested():
            await db.execute(statement)


async def test_migration_upgrades_downgrades_and_matches_the_models(empty_database: str) -> None:
    run_alembic("upgrade", "head", url=empty_database)
    run_alembic("check", url=empty_database)  # fails if the models and migrations differ
    run_alembic("downgrade", "base", url=empty_database)
    engine = create_async_engine(normalize_database_url(empty_database))
    async with engine.connect() as conn:
        tables = await conn.run_sync(lambda sync: inspect(sync).get_table_names())
    await engine.dispose()
    assert tables == ["alembic_version"]


@pytest.mark.parametrize(
    ("changes", "constraint"),
    [
        ({"allergens": ["sesame"]}, "allergens_known"),
        ({"allergens": [None]}, "allergens_known"),
        ({"veg_type": "vegan"}, "veg_type_known"),
        ({"veg_type": "nonveg", "jain_friendly": True}, "jain_is_veg"),
        ({"price": 0}, "price_positive"),
        ({"spice_level": 6}, "spice_level_range"),
        ({"restaurant_id": "R999"}, "fk_dishes_restaurant_id"),
    ],
)
async def test_unsafe_dishes_are_rejected(
    db: AsyncConnection, changes: dict[str, Any], constraint: str
) -> None:
    await assert_rejected(db, insert(Dish).values(dish(id="D0009", **changes)), constraint)


@pytest.mark.parametrize(
    ("changes", "constraint"),
    [
        ({"city": "Kolkata"}, "city_known"),
        ({"open_hours": "25:00-02:00"}, "open_hours_format"),
        ({"lat": 91.0}, "coordinates_valid"),
        ({"price_band": 5}, "price_band_range"),
    ],
)
async def test_invalid_restaurants_are_rejected(
    db: AsyncConnection, changes: dict[str, Any], constraint: str
) -> None:
    row = restaurant(id="R009", **changes)
    await assert_rejected(db, insert(Restaurant).values(row), constraint)


async def test_same_dish_name_is_allowed_twice_in_a_restaurant(db: AsyncConnection) -> None:
    await db.execute(insert(Dish).values(dish(id="D0003")))


@pytest.mark.parametrize(
    ("changes", "constraint"),
    [
        ({"diet": "egg"}, "diet_known"),
        ({"allergens": ["peanuts"]}, "allergens_known"),
        ({"city": "Goa"}, "city_known"),
        ({"lat": 18.5}, "coordinates_valid"),
        ({"default_budget": 0}, "default_budget_positive"),
    ],
)
async def test_invalid_profiles_are_rejected(
    db: AsyncConnection, changes: dict[str, Any], constraint: str
) -> None:
    row = {"user_id": await add_user(db), "diet": "eggetarian", "city": "Pune", **changes}
    await assert_rejected(db, insert(Profile).values(row), constraint)


async def test_accounts_need_credentials_and_unique_emails(db: AsyncConnection) -> None:
    login = {"password_hash": "argon2-hash"}
    await db.execute(insert(User).values(email="a@example.com", **login))
    await assert_rejected(
        db, insert(User).values(email="A@Example.com", **login), "uq_users_email_lower"
    )
    await assert_rejected(db, insert(User).values(email="b@example.com"), "credentials_match_kind")
    await assert_rejected(
        db, insert(User).values(is_evaluation=True, **login), "credentials_match_kind"
    )


async def test_a_user_has_one_active_cart_but_keeps_ordered_ones(db: AsyncConnection) -> None:
    user_id = await add_user(db)
    cart_id = await add_cart(db, user_id)
    second = insert(Cart).values(user_id=user_id)
    await assert_rejected(db, second, "uq_carts_one_active_per_user")
    await db.execute(update(Cart).where(Cart.id == cart_id).values(status="ordered"))
    await db.execute(second)


async def test_a_cart_cannot_mix_restaurants(db: AsyncConnection) -> None:
    cart_id = await add_cart(db, await add_user(db))
    item = {"cart_id": cart_id, "quantity": 1}
    await db.execute(insert(CartItem).values(dish_id="D0001", restaurant_id="R001", **item))
    # Neither naming the dish's real restaurant nor pretending it is the cart's one works.
    for claimed, constraint in (("R002", "cart_restaurant"), ("R001", "dish_restaurant")):
        await assert_rejected(
            db,
            insert(CartItem).values(dish_id="D0002", restaurant_id=claimed, **item),
            constraint,
        )
    await assert_rejected(
        db, update(Cart).where(Cart.id == cart_id).values(restaurant_id="R002"), "cart_restaurant"
    )


async def test_previews_approvals_and_orders_cannot_cross_users(db: AsyncConnection) -> None:
    owner, other = await add_user(db), await add_user(db)
    cart_id = await add_cart(db, owner)
    await assert_rejected(db, insert(OrderPreview).values(preview(other, cart_id)), "cart_owner")
    shown = preview(owner, cart_id)
    await db.execute(insert(OrderPreview).values(shown))
    await assert_rejected(
        db,
        insert(Approval).values(preview_id=shown["id"], user_id=other, kind="order"),
        "preview_owner",
    )
    await assert_rejected(db, insert(Order).values(order(shown, user_id=other)), "owner")


async def test_a_cart_can_only_be_ordered_once(db: AsyncConnection) -> None:
    owner = await add_user(db)
    cart_id = await add_cart(db, owner)
    first, second = preview(owner, cart_id), preview(owner, cart_id)
    await db.execute(insert(OrderPreview), [first, second])
    await db.execute(insert(Order).values(order(first)))
    await assert_rejected(db, insert(Order).values(order(second)), "uq_orders_cart_id")


async def test_an_order_names_the_restaurant_of_its_cart(db: AsyncConnection) -> None:
    owner = await add_user(db)
    shown = preview(owner, await add_cart(db, owner))
    await db.execute(insert(OrderPreview).values(shown))
    await assert_rejected(
        db, insert(Order).values(order(shown, restaurant_id="R002")), "cart_restaurant"
    )


async def test_preview_requires_a_real_hash_and_a_future_expiry(db: AsyncConnection) -> None:
    owner = await add_user(db)
    cart_id = await add_cart(db, owner)
    for changes, constraint in (
        ({"confirmation_hash": b"short"}, "confirmation_hash_sha256"),
        ({"expires_at": datetime(2020, 1, 1, tzinfo=UTC)}, "expires_after_creation"),
    ):
        row = preview(owner, cart_id, **changes)
        await assert_rejected(db, insert(OrderPreview).values(row), constraint)


async def test_deleting_a_user_removes_their_profile_and_cart(db: AsyncConnection) -> None:
    user_id = await add_user(db)
    await db.execute(insert(Profile).values(user_id=user_id, diet="veg", city="Pune"))
    await add_cart(db, user_id)
    await db.execute(delete(User).where(User.id == user_id))
    assert (await db.execute(select(Profile))).first() is None
    assert (await db.execute(select(Cart))).first() is None

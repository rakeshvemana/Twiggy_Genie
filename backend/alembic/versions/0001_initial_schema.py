"""initial schema

Revision ID: 0001
Revises:
Create Date: 2026-12-23 11:43:57.361700

"""
from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = '0001'
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table('dataset_imports',
    sa.Column('id', sa.Integer(), sa.Identity(always=True), nullable=False),
    sa.Column('imported_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('checksums', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('summary', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_dataset_imports'))
    )
    op.create_table('restaurants',
    sa.Column('id', sa.String(length=8), nullable=False),
    sa.Column('name', sa.Text(), nullable=False),
    sa.Column('city', sa.Text(), nullable=False),
    sa.Column('cuisine', sa.Text(), nullable=False),
    sa.Column('description', sa.Text(), nullable=False),
    sa.Column('lat', sa.Double(), nullable=False),
    sa.Column('lng', sa.Double(), nullable=False),
    sa.Column('rating', sa.Numeric(precision=2, scale=1, asdecimal=False), nullable=False),
    sa.Column('open_hours', sa.String(length=11), nullable=False),
    sa.Column('is_open', sa.Boolean(), nullable=False),
    sa.Column('price_band', sa.SmallInteger(), nullable=False),
    sa.CheckConstraint("city IN ('Bengaluru', 'Mumbai', 'Delhi', 'Hyderabad', 'Chennai', 'Pune')", name=op.f('ck_restaurants_city_known')),
    sa.CheckConstraint("open_hours ~ '^([01]\\d|2[0-3]):[0-5]\\d-([01]\\d|2[0-3]):[0-5]\\d$'", name=op.f('ck_restaurants_open_hours_format')),
    sa.CheckConstraint('(lat IS NULL) = (lng IS NULL) AND lat BETWEEN -90 AND 90 AND lng BETWEEN -180 AND 180', name=op.f('ck_restaurants_coordinates_valid')),
    sa.CheckConstraint('price_band BETWEEN 1 AND 4', name=op.f('ck_restaurants_price_band_range')),
    sa.CheckConstraint('rating BETWEEN 0 AND 5', name=op.f('ck_restaurants_rating_range')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_restaurants'))
    )
    op.create_index('ix_restaurants_city_cuisine', 'restaurants', ['city', 'cuisine'], unique=False)
    op.create_table('users',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('email', sa.Text(), nullable=True),
    sa.Column('password_hash', sa.Text(), nullable=True),
    sa.Column('is_evaluation', sa.Boolean(), server_default='false', nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint('CASE WHEN is_evaluation THEN email IS NULL AND password_hash IS NULL ELSE email IS NOT NULL AND password_hash IS NOT NULL END', name=op.f('ck_users_credentials_match_kind')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_users'))
    )
    op.create_index('uq_users_email_lower', 'users', [sa.literal_column('lower(email)')], unique=True)
    op.create_table('carts',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('user_id', sa.Uuid(), nullable=False),
    sa.Column('restaurant_id', sa.String(length=8), nullable=True),
    sa.Column('status', sa.Text(), server_default='active', nullable=False),
    sa.Column('version', sa.Integer(), server_default='1', nullable=False),
    sa.Column('order_budget', sa.Integer(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("status IN ('active', 'ordered')", name=op.f('ck_carts_status_known')),
    sa.CheckConstraint('order_budget > 0', name=op.f('ck_carts_order_budget_positive')),
    sa.CheckConstraint('version > 0', name=op.f('ck_carts_version_positive')),
    sa.ForeignKeyConstraint(['restaurant_id'], ['restaurants.id'], name=op.f('fk_carts_restaurant_id_restaurants')),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_carts_user_id_users'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_carts')),
    sa.UniqueConstraint('id', 'restaurant_id', name='uq_carts_id_restaurant_id'),
    sa.UniqueConstraint('id', 'user_id', name='uq_carts_id_user_id')
    )
    op.create_index('ix_carts_user_id', 'carts', ['user_id'], unique=False)
    op.create_index('uq_carts_one_active_per_user', 'carts', ['user_id'], unique=True, postgresql_where=sa.text("status = 'active'"))
    op.create_table('dishes',
    sa.Column('id', sa.String(length=8), nullable=False),
    sa.Column('restaurant_id', sa.String(length=8), nullable=False),
    sa.Column('name', sa.Text(), nullable=False),
    sa.Column('veg_type', sa.Text(), nullable=False),
    sa.Column('jain_friendly', sa.Boolean(), nullable=False),
    sa.Column('spice_level', sa.SmallInteger(), nullable=False),
    sa.Column('allergens', postgresql.ARRAY(sa.Text()), server_default=sa.text("'{}'::text[]"), nullable=False),
    sa.Column('price', sa.Integer(), nullable=False),
    sa.Column('prep_minutes', sa.SmallInteger(), nullable=False),
    sa.Column('rating', sa.Numeric(precision=2, scale=1, asdecimal=False), nullable=False),
    sa.CheckConstraint("NOT jain_friendly OR veg_type = 'veg'", name=op.f('ck_dishes_jain_is_veg')),
    sa.CheckConstraint("allergens <@ ARRAY['dairy', 'egg', 'gluten', 'peanut', 'shellfish', 'soy', 'tree_nut']::text[] AND array_position(allergens, NULL) IS NULL", name=op.f('ck_dishes_allergens_known')),
    sa.CheckConstraint("veg_type IN ('veg', 'egg', 'nonveg')", name=op.f('ck_dishes_veg_type_known')),
    sa.CheckConstraint('prep_minutes > 0', name=op.f('ck_dishes_prep_minutes_positive')),
    sa.CheckConstraint('price > 0', name=op.f('ck_dishes_price_positive')),
    sa.CheckConstraint('rating BETWEEN 0 AND 5', name=op.f('ck_dishes_rating_range')),
    sa.CheckConstraint('spice_level BETWEEN 0 AND 5', name=op.f('ck_dishes_spice_level_range')),
    sa.ForeignKeyConstraint(['restaurant_id'], ['restaurants.id'], name=op.f('fk_dishes_restaurant_id_restaurants')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_dishes')),
    sa.UniqueConstraint('id', 'restaurant_id', name='uq_dishes_id_restaurant_id')
    )
    op.create_index(op.f('ix_dishes_restaurant_id'), 'dishes', ['restaurant_id'], unique=False)
    op.create_table('profiles',
    sa.Column('user_id', sa.Uuid(), nullable=False),
    sa.Column('diet', sa.Text(), nullable=False),
    sa.Column('allergens', postgresql.ARRAY(sa.Text()), server_default=sa.text("'{}'::text[]"), nullable=False),
    sa.Column('city', sa.Text(), nullable=False),
    sa.Column('address', sa.Text(), nullable=True),
    sa.Column('lat', sa.Double(), nullable=True),
    sa.Column('lng', sa.Double(), nullable=True),
    sa.Column('default_budget', sa.Integer(), nullable=True),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("allergens <@ ARRAY['dairy', 'egg', 'gluten', 'peanut', 'shellfish', 'soy', 'tree_nut']::text[] AND array_position(allergens, NULL) IS NULL", name=op.f('ck_profiles_allergens_known')),
    sa.CheckConstraint("city IN ('Bengaluru', 'Mumbai', 'Delhi', 'Hyderabad', 'Chennai', 'Pune')", name=op.f('ck_profiles_city_known')),
    sa.CheckConstraint("diet IN ('veg', 'jain', 'eggetarian', 'nonveg')", name=op.f('ck_profiles_diet_known')),
    sa.CheckConstraint('(lat IS NULL) = (lng IS NULL) AND lat BETWEEN -90 AND 90 AND lng BETWEEN -180 AND 180', name=op.f('ck_profiles_coordinates_valid')),
    sa.CheckConstraint('default_budget > 0', name=op.f('ck_profiles_default_budget_positive')),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_profiles_user_id_users'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('user_id', name=op.f('pk_profiles'))
    )
    op.create_table('cart_items',
    sa.Column('cart_id', sa.Uuid(), nullable=False),
    sa.Column('dish_id', sa.String(), nullable=False),
    sa.Column('restaurant_id', sa.String(), nullable=False),
    sa.Column('quantity', sa.SmallInteger(), nullable=False),
    sa.Column('added_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint('quantity BETWEEN 1 AND 50', name=op.f('ck_cart_items_quantity_range')),
    sa.ForeignKeyConstraint(['cart_id', 'restaurant_id'], ['carts.id', 'carts.restaurant_id'], name='fk_cart_items_cart_restaurant', ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['dish_id', 'restaurant_id'], ['dishes.id', 'dishes.restaurant_id'], name='fk_cart_items_dish_restaurant'),
    sa.PrimaryKeyConstraint('cart_id', 'dish_id', name=op.f('pk_cart_items'))
    )
    op.create_table('order_previews',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('user_id', sa.Uuid(), nullable=False),
    sa.Column('cart_id', sa.Uuid(), nullable=False),
    sa.Column('cart_version', sa.Integer(), nullable=False),
    sa.Column('confirmation_hash', sa.LargeBinary(), nullable=False),
    sa.Column('items', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('total', sa.Integer(), nullable=False),
    sa.Column('effective_budget', sa.Integer(), nullable=True),
    sa.Column('requires_budget_override', sa.Boolean(), nullable=False),
    sa.Column('requires_high_value', sa.Boolean(), nullable=False),
    sa.Column('delivery_address', sa.Text(), nullable=False),
    sa.Column('delivery_lat', sa.Double(), nullable=False),
    sa.Column('delivery_lng', sa.Double(), nullable=False),
    sa.Column('eta_minutes', sa.SmallInteger(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('consumed_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('invalidated_at', sa.DateTime(timezone=True), nullable=True),
    sa.CheckConstraint('(delivery_lat IS NULL) = (delivery_lng IS NULL) AND delivery_lat BETWEEN -90 AND 90 AND delivery_lng BETWEEN -180 AND 180', name=op.f('ck_order_previews_coordinates_valid')),
    sa.CheckConstraint('consumed_at IS NULL OR invalidated_at IS NULL', name=op.f('ck_order_previews_single_outcome')),
    sa.CheckConstraint('eta_minutes > 0', name=op.f('ck_order_previews_eta_minutes_positive')),
    sa.CheckConstraint('expires_at > created_at', name=op.f('ck_order_previews_expires_after_creation')),
    sa.CheckConstraint('octet_length(confirmation_hash) = 32', name=op.f('ck_order_previews_confirmation_hash_sha256')),
    sa.CheckConstraint('total > 0', name=op.f('ck_order_previews_total_positive')),
    sa.ForeignKeyConstraint(['cart_id', 'user_id'], ['carts.id', 'carts.user_id'], name='fk_order_previews_cart_owner', ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_order_previews')),
    sa.UniqueConstraint('confirmation_hash', name=op.f('uq_order_previews_confirmation_hash')),
    sa.UniqueConstraint('id', 'user_id', name='uq_order_previews_id_user_id')
    )
    op.create_index('ix_order_previews_cart_id', 'order_previews', ['cart_id'], unique=False)
    op.create_table('approvals',
    sa.Column('preview_id', sa.Uuid(), nullable=False),
    sa.Column('kind', sa.Text(), nullable=False),
    sa.Column('user_id', sa.Uuid(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("kind IN ('order', 'budget_override', 'high_value')", name=op.f('ck_approvals_kind_known')),
    sa.ForeignKeyConstraint(['preview_id', 'user_id'], ['order_previews.id', 'order_previews.user_id'], name='fk_approvals_preview_owner', ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('preview_id', 'kind', name=op.f('pk_approvals'))
    )
    op.create_table('orders',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('user_id', sa.Uuid(), nullable=False),
    sa.Column('restaurant_id', sa.String(length=8), nullable=False),
    sa.Column('cart_id', sa.Uuid(), nullable=False),
    sa.Column('preview_id', sa.Uuid(), nullable=False),
    sa.Column('status', sa.Text(), server_default='PLACED', nullable=False),
    sa.Column('total', sa.Integer(), nullable=False),
    sa.Column('delivery_address', sa.Text(), nullable=False),
    sa.Column('delivery_lat', sa.Double(), nullable=False),
    sa.Column('delivery_lng', sa.Double(), nullable=False),
    sa.Column('prep_minutes', sa.SmallInteger(), nullable=False),
    sa.Column('eta_minutes', sa.SmallInteger(), nullable=False),
    sa.Column('placed_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("status IN ('PLACED', 'ACCEPTED', 'PREPARING', 'OUT_FOR_DELIVERY', 'DELIVERED', 'CANCELLED')", name=op.f('ck_orders_status_known')),
    sa.CheckConstraint('(delivery_lat IS NULL) = (delivery_lng IS NULL) AND delivery_lat BETWEEN -90 AND 90 AND delivery_lng BETWEEN -180 AND 180', name=op.f('ck_orders_coordinates_valid')),
    sa.CheckConstraint('prep_minutes > 0 AND eta_minutes >= prep_minutes', name=op.f('ck_orders_eta_valid')),
    sa.CheckConstraint('total > 0', name=op.f('ck_orders_total_positive')),
    sa.ForeignKeyConstraint(['cart_id', 'restaurant_id'], ['carts.id', 'carts.restaurant_id'], name='fk_orders_cart_restaurant'),
    sa.ForeignKeyConstraint(['cart_id', 'user_id'], ['carts.id', 'carts.user_id'], name='fk_orders_cart_owner'),
    sa.ForeignKeyConstraint(['preview_id', 'user_id'], ['order_previews.id', 'order_previews.user_id'], name='fk_orders_preview_owner'),
    sa.ForeignKeyConstraint(['restaurant_id'], ['restaurants.id'], name=op.f('fk_orders_restaurant_id_restaurants')),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_orders_user_id_users')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_orders')),
    sa.UniqueConstraint('cart_id', name=op.f('uq_orders_cart_id')),
    sa.UniqueConstraint('preview_id', name=op.f('uq_orders_preview_id'))
    )
    op.create_index('ix_orders_user_id_placed_at', 'orders', ['user_id', 'placed_at'], unique=False)
    op.create_table('order_events',
    sa.Column('order_id', sa.Uuid(), nullable=False),
    sa.Column('status', sa.Text(), nullable=False),
    sa.Column('occurred_at', sa.DateTime(timezone=True), nullable=False),
    sa.CheckConstraint("status IN ('PLACED', 'ACCEPTED', 'PREPARING', 'OUT_FOR_DELIVERY', 'DELIVERED', 'CANCELLED')", name=op.f('ck_order_events_status_known')),
    sa.ForeignKeyConstraint(['order_id'], ['orders.id'], name=op.f('fk_order_events_order_id_orders'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('order_id', 'status', name=op.f('pk_order_events'))
    )
    op.create_table('order_items',
    sa.Column('order_id', sa.Uuid(), nullable=False),
    sa.Column('dish_id', sa.String(length=8), nullable=False),
    sa.Column('dish_name', sa.Text(), nullable=False),
    sa.Column('unit_price', sa.Integer(), nullable=False),
    sa.Column('quantity', sa.SmallInteger(), nullable=False),
    sa.CheckConstraint('quantity > 0', name=op.f('ck_order_items_quantity_positive')),
    sa.CheckConstraint('unit_price > 0', name=op.f('ck_order_items_unit_price_positive')),
    sa.ForeignKeyConstraint(['dish_id'], ['dishes.id'], name=op.f('fk_order_items_dish_id_dishes')),
    sa.ForeignKeyConstraint(['order_id'], ['orders.id'], name=op.f('fk_order_items_order_id_orders'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('order_id', 'dish_id', name=op.f('pk_order_items'))
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table('order_items')
    op.drop_table('order_events')
    op.drop_index('ix_orders_user_id_placed_at', table_name='orders')
    op.drop_table('orders')
    op.drop_table('approvals')
    op.drop_index('ix_order_previews_cart_id', table_name='order_previews')
    op.drop_table('order_previews')
    op.drop_table('cart_items')
    op.drop_table('profiles')
    op.drop_index(op.f('ix_dishes_restaurant_id'), table_name='dishes')
    op.drop_table('dishes')
    op.drop_index('uq_carts_one_active_per_user', table_name='carts', postgresql_where=sa.text("status = 'active'"))
    op.drop_index('ix_carts_user_id', table_name='carts')
    op.drop_table('carts')
    op.drop_index('uq_users_email_lower', table_name='users')
    op.drop_table('users')
    op.drop_index('ix_restaurants_city_cuisine', table_name='restaurants')
    op.drop_table('restaurants')
    op.drop_table('dataset_imports')

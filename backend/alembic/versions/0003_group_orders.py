"""group orders

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-23 18:40:02.914818

"""
from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = '0003'
down_revision: str | Sequence[str] | None = '0002'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table('group_orders',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('cart_id', sa.Uuid(), nullable=False),
    sa.Column('restaurant_id', sa.String(), nullable=False),
    sa.Column('locked', sa.Boolean(), server_default=sa.text('false'), nullable=False),
    sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['cart_id', 'restaurant_id'], ['carts.id', 'carts.restaurant_id'], name='fk_group_orders_cart_restaurant', ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_group_orders')),
    sa.UniqueConstraint('cart_id', name=op.f('uq_group_orders_cart_id')),
    sa.UniqueConstraint('id', 'restaurant_id', name='uq_group_orders_id_restaurant_id')
    )
    op.create_table('group_guests',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('group_id', sa.Uuid(), nullable=False),
    sa.Column('number', sa.SmallInteger(), nullable=False),
    sa.Column('name', sa.Text(), nullable=False),
    sa.Column('diet', sa.Text(), nullable=False),
    sa.Column('allergens', postgresql.ARRAY(sa.Text()), server_default=sa.text("'{}'::text[]"), nullable=False),
    sa.Column('token_hash', sa.LargeBinary(), nullable=False),
    sa.Column('joined_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("allergens <@ ARRAY['dairy', 'egg', 'gluten', 'peanut', 'shellfish', 'soy', 'tree_nut']::text[] AND array_position(allergens, NULL) IS NULL", name=op.f('ck_group_guests_allergens_known')),
    sa.CheckConstraint("diet IN ('veg', 'jain', 'eggetarian', 'nonveg')", name=op.f('ck_group_guests_diet_known')),
    sa.CheckConstraint('number BETWEEN 1 AND 10', name=op.f('ck_group_guests_number_range')),
    sa.CheckConstraint('octet_length(token_hash) = 32', name=op.f('ck_group_guests_token_hash_sha256')),
    sa.ForeignKeyConstraint(['group_id'], ['group_orders.id'], name=op.f('fk_group_guests_group_id_group_orders'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_group_guests')),
    sa.UniqueConstraint('group_id', 'number', name='uq_group_guests_number'),
    sa.UniqueConstraint('id', 'group_id', name='uq_group_guests_id_group_id'),
    sa.UniqueConstraint('token_hash', name=op.f('uq_group_guests_token_hash'))
    )
    op.create_table('group_items',
    sa.Column('guest_id', sa.Uuid(), nullable=False),
    sa.Column('dish_id', sa.String(), nullable=False),
    sa.Column('group_id', sa.Uuid(), nullable=False),
    sa.Column('restaurant_id', sa.String(), nullable=False),
    sa.Column('quantity', sa.SmallInteger(), nullable=False),
    sa.Column('added_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint('quantity BETWEEN 1 AND 10', name=op.f('ck_group_items_quantity_range')),
    sa.ForeignKeyConstraint(['dish_id', 'restaurant_id'], ['dishes.id', 'dishes.restaurant_id'], name='fk_group_items_dish_restaurant'),
    sa.ForeignKeyConstraint(['group_id', 'restaurant_id'], ['group_orders.id', 'group_orders.restaurant_id'], name='fk_group_items_group_restaurant', ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['guest_id', 'group_id'], ['group_guests.id', 'group_guests.group_id'], name='fk_group_items_guest', ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('guest_id', 'dish_id', name=op.f('pk_group_items'))
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table('group_items')
    op.drop_table('group_guests')
    op.drop_table('group_orders')

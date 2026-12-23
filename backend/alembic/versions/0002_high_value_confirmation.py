"""high value confirmation

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-23 13:24:13.735236

"""
from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '0002'
down_revision: str | Sequence[str] | None = '0001'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column('order_previews', sa.Column('high_value_hash', sa.LargeBinary(), nullable=True))
    op.create_unique_constraint(op.f('uq_order_previews_high_value_hash'), 'order_previews', ['high_value_hash'])
    # Autogenerate does not detect CHECK constraints on existing tables.
    op.create_check_constraint(op.f('ck_order_previews_high_value_hash_sha256'), 'order_previews', 'octet_length(high_value_hash) = 32')
    op.create_index('ix_users_evaluation_created_at', 'users', ['created_at'], unique=False, postgresql_where=sa.text('is_evaluation'))


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index('ix_users_evaluation_created_at', table_name='users', postgresql_where=sa.text('is_evaluation'))
    op.drop_constraint(op.f('uq_order_previews_high_value_hash'), 'order_previews', type_='unique')
    op.drop_constraint(op.f('ck_order_previews_high_value_hash_sha256'), 'order_previews', type_='check')
    op.drop_column('order_previews', 'high_value_hash')

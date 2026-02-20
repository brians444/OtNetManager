"""User locations access control

Revision ID: 1_9_0
Revises: 1_8_0
Create Date: 2026-02-20

"""
from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision = '1_9_0'
down_revision = '1_8_0'
branch_labels = None
depends_on = None


def upgrade() -> None:
  op.create_table(
    'user_locations',
    sa.Column('user_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='CASCADE'), primary_key=True),
    sa.Column('location_id', sa.Integer(), sa.ForeignKey('locations.id', ondelete='CASCADE'), primary_key=True),
  )


def downgrade() -> None:
  op.drop_table('user_locations')

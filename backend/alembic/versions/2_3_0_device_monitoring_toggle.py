"""add monitoring_enabled column to devices

Revision ID: 2_3_0
Revises: 2_2_0
Create Date: 2026-11-14

"""
from alembic import op
import sqlalchemy as sa

revision = '2_3_0'
down_revision = '2_2_0'
branch_labels = None
depends_on = None


def upgrade() -> None:
  op.add_column(
    'devices',
    sa.Column('monitoring_enabled', sa.Boolean(), nullable=False, server_default='1'),
  )


def downgrade() -> None:
  op.drop_column('devices', 'monitoring_enabled')

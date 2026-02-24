"""add webhook_configs table

Revision ID: 2_1_0
Revises: 2_0_0
Create Date: 2026-02-23

"""
from alembic import op
import sqlalchemy as sa

revision = '2_1_0'
down_revision = '2_0_0'
branch_labels = None
depends_on = None


def upgrade() -> None:
  op.create_table(
    'webhook_configs',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('name', sa.String(100), nullable=False),
    sa.Column('url', sa.String(500), nullable=False),
    sa.Column('events', sa.JSON(), nullable=False),
    sa.Column('enabled', sa.Boolean(), nullable=False, server_default='1'),
    sa.Column('secret', sa.String(200), nullable=True),
    sa.Column('created_at', sa.DateTime(), server_default=sa.func.now()),
    sa.Column('updated_at', sa.DateTime(), server_default=sa.func.now()),
    sa.PrimaryKeyConstraint('id'),
  )
  op.create_index('ix_webhook_configs_id', 'webhook_configs', ['id'])


def downgrade() -> None:
  op.drop_index('ix_webhook_configs_id', table_name='webhook_configs')
  op.drop_table('webhook_configs')

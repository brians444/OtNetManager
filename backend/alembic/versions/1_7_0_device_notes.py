"""Device notes table

Revision ID: 1_7_0
Revises: 1_6_0
Create Date: 2024-01-25

"""
from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision = '1_7_0'
down_revision = '1_6_0'
branch_labels = None
depends_on = None


def upgrade() -> None:
  with op.batch_alter_table('_placeholder_', recreate='never') as batch_op:
    pass

  op.create_table(
    'device_notes',
    sa.Column('id', sa.Integer(), primary_key=True, autoincrement=True),
    sa.Column('device_id', sa.Integer(), sa.ForeignKey('devices.id', ondelete='CASCADE'), nullable=False, index=True),
    sa.Column('user_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='SET NULL'), nullable=True),
    sa.Column('username', sa.String(50), nullable=True),
    sa.Column('content', sa.Text(), nullable=False),
    sa.Column('created_at', sa.DateTime(), server_default=sa.func.now()),
    sa.Column('updated_at', sa.DateTime(), server_default=sa.func.now(), onupdate=sa.func.now()),
  )
  op.create_index('ix_device_notes_created_at', 'device_notes', ['created_at'])


def downgrade() -> None:
  op.drop_index('ix_device_notes_created_at')
  op.drop_table('device_notes')

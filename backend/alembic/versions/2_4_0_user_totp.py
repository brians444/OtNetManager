"""add TOTP two-factor columns to users

Revision ID: 2_4_0
Revises: 2_3_0
Create Date: 2026-12-01

"""
from alembic import op
import sqlalchemy as sa

revision = '2_4_0'
down_revision = '2_3_0'
branch_labels = None
depends_on = None


COLUMNS = ('totp_secret', 'totp_enabled', 'totp_last_step')


def upgrade() -> None:
  op.add_column('users', sa.Column('totp_secret', sa.Text(), nullable=True))
  op.add_column(
    'users', sa.Column('totp_enabled', sa.Boolean(), nullable=False, server_default='0')
  )
  op.add_column('users', sa.Column('totp_last_step', sa.Integer(), nullable=True))


def downgrade() -> None:
  # En SQLite, batch_alter_table recrearia la tabla users y fallaria por las
  # claves foraneas que la referencian; DROP COLUMN nativo (SQLite 3.35+) no.
  for column in COLUMNS:
    if op.get_bind().dialect.name == 'sqlite':
      op.execute(f'ALTER TABLE users DROP COLUMN {column}')
    else:
      op.drop_column('users', column)

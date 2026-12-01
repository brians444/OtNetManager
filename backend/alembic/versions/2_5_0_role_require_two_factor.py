"""roles: exigir doble factor

Revision ID: 2_5_0
Revises: 2_4_0
Create Date: 2026-12-01

"""
from alembic import op
import sqlalchemy as sa

revision = '2_5_0'
down_revision = '2_4_0'
branch_labels = None
depends_on = None


def upgrade() -> None:
  op.add_column(
    'roles',
    sa.Column('require_two_factor', sa.Boolean(), nullable=False, server_default='0'),
  )


def downgrade() -> None:
  # DROP COLUMN nativo en SQLite: batch_alter_table recrearia la tabla y
  # fallaria por las claves foraneas de role_permissions/user_roles.
  if op.get_bind().dialect.name == 'sqlite':
    op.execute('ALTER TABLE roles DROP COLUMN require_two_factor')
  else:
    op.drop_column('roles', 'require_two_factor')

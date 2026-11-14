"""Remove redundant network_level from devices, netmask and default_gateway from device_interfaces

Revision ID: 1_8_0
Revises: 1_7_0
Create Date: 2026-02-19

"""
from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision = '1_8_0'
down_revision = '1_7_0'
branch_labels = None
depends_on = None


def upgrade() -> None:
  # recreate='always' forzaba la estrategia de "recrear tabla" (necesaria en
  # SQLite viejo sin soporte nativo de DROP COLUMN) incluso en PostgreSQL,
  # donde rompe por las FKs de otras tablas que apuntan a devices/
  # device_interfaces (Postgres no puede recrear una tabla referenciada sin
  # CASCADE). El modo por defecto (recreate='auto') usa ALTER TABLE nativo
  # en los dialectos que lo soportan (Postgres, y el SQLite moderno de este
  # proyecto) y solo recrea la tabla si hace falta.
  with op.batch_alter_table('devices') as batch_op:
    batch_op.drop_column('network_level')

  with op.batch_alter_table('device_interfaces') as batch_op:
    batch_op.drop_column('netmask')
    batch_op.drop_column('default_gateway')


def downgrade() -> None:
  with op.batch_alter_table('devices') as batch_op:
    batch_op.add_column(sa.Column('network_level', sa.Integer(), nullable=True))
    batch_op.create_foreign_key('fk_devices_network_level', 'network_levels', ['network_level'], ['id'], ondelete='SET NULL')

  with op.batch_alter_table('device_interfaces') as batch_op:
    batch_op.add_column(sa.Column('netmask', sa.String(45), nullable=True))
    batch_op.add_column(sa.Column('default_gateway', sa.String(45), nullable=True))

"""permisos location_manage y alert_manage

Antes de conectar los permisos a la API, cualquier usuario podia crear y
borrar ubicaciones o reconocer alertas, y esas acciones no tenian permiso
propio. Se crean en las bases ya sembradas y se dan a los roles por defecto
que corresponde (en una base sin sembrar los crea create_admin.py).

Revision ID: 2_6_0
Revises: 2_5_0
Create Date: 2026-12-01

"""
from alembic import op
import sqlalchemy as sa

revision = '2_6_0'
down_revision = '2_5_0'
branch_labels = None
depends_on = None

NEW_PERMISSIONS = {
  'location_manage': ('Gestionar ubicaciones, locaciones e instalaciones', 'location'),
  'alert_manage': ('Reconocer y resolver alertas', 'alert'),
}
GRANTS = {
  'super_admin': ('location_manage', 'alert_manage'),
  'admin': ('location_manage', 'alert_manage'),
  'operator': ('location_manage', 'alert_manage'),
}


def upgrade() -> None:
  conn = op.get_bind()
  if not conn.execute(sa.text('SELECT COUNT(*) FROM permissions')).scalar():
    return  # base sin sembrar: create_admin.py crea todo desde DEFAULT_PERMISSIONS

  for name, (description, category) in NEW_PERMISSIONS.items():
    exists = conn.execute(
      sa.text('SELECT id FROM permissions WHERE name = :n'), {'n': name}
    ).scalar()
    if not exists:
      conn.execute(
        sa.text('INSERT INTO permissions (name, description, category) VALUES (:n, :d, :c)'),
        {'n': name, 'd': description, 'c': category},
      )

  for role_name, permissions in GRANTS.items():
    role_id = conn.execute(
      sa.text('SELECT id FROM roles WHERE name = :n'), {'n': role_name}
    ).scalar()
    if role_id is None:
      continue
    for permission in permissions:
      permission_id = conn.execute(
        sa.text('SELECT id FROM permissions WHERE name = :n'), {'n': permission}
      ).scalar()
      granted = conn.execute(
        sa.text('SELECT 1 FROM role_permissions WHERE role_id = :r AND permission_id = :p'),
        {'r': role_id, 'p': permission_id},
      ).scalar()
      if not granted:
        conn.execute(
          sa.text('INSERT INTO role_permissions (role_id, permission_id) VALUES (:r, :p)'),
          {'r': role_id, 'p': permission_id},
        )


def downgrade() -> None:
  conn = op.get_bind()
  for name in NEW_PERMISSIONS:
    conn.execute(
      sa.text(
        'DELETE FROM role_permissions WHERE permission_id IN '
        '(SELECT id FROM permissions WHERE name = :n)'
      ),
      {'n': name},
    )
    conn.execute(sa.text('DELETE FROM permissions WHERE name = :n'), {'n': name})

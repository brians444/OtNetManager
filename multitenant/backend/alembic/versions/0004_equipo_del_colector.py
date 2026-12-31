"""Datos del equipo donde corre cada colector

Revision ID: 0004
Revises: 0003
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0004"
down_revision: Union[str, None] = "0003"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("collectors", sa.Column("hostname", sa.String(255)))
    op.add_column("collectors", sa.Column("os", sa.String(255)))
    op.add_column("collectors", sa.Column("ip_addresses", sa.JSON()))


def downgrade() -> None:
    op.drop_column("collectors", "ip_addresses")
    op.drop_column("collectors", "os")
    op.drop_column("collectors", "hostname")

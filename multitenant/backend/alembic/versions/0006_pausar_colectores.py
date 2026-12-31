"""Pausar un colector, o su paso como relay

Revision ID: 0006
Revises: 0005
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0006"
down_revision: Union[str, None] = "0005"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("collectors", sa.Column("paused", sa.Boolean(), nullable=False, server_default="false"))
    op.add_column("collectors", sa.Column("relay_paused", sa.Boolean(), nullable=False, server_default="false"))
    op.add_column("collectors", sa.Column("relay_resumed_at", sa.DateTime()))


def downgrade() -> None:
    op.drop_column("collectors", "relay_resumed_at")
    op.drop_column("collectors", "relay_paused")
    op.drop_column("collectors", "paused")

"""Colectores que salen a traves de otro (relay)

Revision ID: 0005
Revises: 0004
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0005"
down_revision: Union[str, None] = "0004"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("collectors", sa.Column("relay_address", sa.String(50)))
    op.create_table(
        "collector_routes",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("collector_id", sa.Integer(), sa.ForeignKey("collectors.id", ondelete="CASCADE"), nullable=False),
        sa.Column("relay_id", sa.Integer(), sa.ForeignKey("collectors.id", ondelete="CASCADE"), nullable=False),
        sa.Column("in_use", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column(
            "tenant_id", sa.Integer(), sa.ForeignKey("tenants.id", ondelete="CASCADE"),
            nullable=False, server_default=sa.text("app_tenant_id()"),
        ),
        sa.UniqueConstraint("collector_id", "relay_id"),
        sa.CheckConstraint("collector_id <> relay_id", name="ck_collector_routes_other"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "collector_id"], ["collectors.tenant_id", "collectors.id"],
            name="fk_tenant_collector_routes_collector_id", ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "relay_id"], ["collectors.tenant_id", "collectors.id"],
            name="fk_tenant_collector_routes_relay_id", ondelete="CASCADE",
        ),
    )
    op.create_index("ix_collector_routes_tenant_id", "collector_routes", ["tenant_id"])
    op.create_index("ix_collector_routes_relay_id", "collector_routes", ["relay_id"])
    op.execute("ALTER TABLE collector_routes ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE collector_routes FORCE ROW LEVEL SECURITY")
    op.execute("CREATE POLICY tenant ON collector_routes USING (tenant_id = app_tenant_id())")


def downgrade() -> None:
    op.drop_table("collector_routes")
    op.drop_column("collectors", "relay_address")

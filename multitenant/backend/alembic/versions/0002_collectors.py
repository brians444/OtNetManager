"""Colectores

Revision ID: 0002
Revises: 0001
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0002"
down_revision: Union[str, None] = "0001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "collectors",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("location_id", sa.Integer(), sa.ForeignKey("locations.id", ondelete="SET NULL")),
        sa.Column("public_key", sa.LargeBinary()),
        sa.Column("enroll_hash", sa.String(64)),
        sa.Column("enroll_expires_at", sa.DateTime()),
        sa.Column("enrolled_at", sa.DateTime()),
        sa.Column("last_seen_at", sa.DateTime()),
        sa.Column("version", sa.String(50)),
        sa.Column("platform", sa.String(50)),
        sa.Column("denied_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("last_error", sa.String(500)),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now()),
        sa.Column(
            "tenant_id", sa.Integer(), sa.ForeignKey("tenants.id", ondelete="CASCADE"),
            nullable=False, server_default=sa.text("app_tenant_id()"),
        ),
        sa.UniqueConstraint("tenant_id", "name"),
        sa.UniqueConstraint("tenant_id", "location_id"),
        sa.UniqueConstraint("tenant_id", "id", name="uq_tenant_collectors"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "location_id"], ["locations.tenant_id", "locations.id"],
            name="fk_tenant_collectors_location_id", ondelete="SET NULL (location_id)",
        ),
    )
    op.create_index("ix_collectors_tenant_id", "collectors", ["tenant_id"])
    op.execute("ALTER TABLE collectors ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE collectors FORCE ROW LEVEL SECURITY")
    op.execute("CREATE POLICY tenant ON collectors USING (tenant_id = app_tenant_id())")

    op.add_column("device_status_history", sa.Column("received_at", sa.DateTime()))
    op.add_column("device_status_history", sa.Column("collector_id", sa.Integer()))
    op.create_foreign_key(
        None, "device_status_history", "collectors", ["collector_id"], ["id"], ondelete="SET NULL"
    )
    op.create_foreign_key(
        "fk_tenant_device_status_history_collector_id", "device_status_history", "collectors",
        ["tenant_id", "collector_id"], ["tenant_id", "id"], ondelete="SET NULL (collector_id)",
    )
    op.create_index("ix_device_status_history_collector_id", "device_status_history", ["collector_id"])
    op.create_index(
        "uq_history_collector_check", "device_status_history", ["interface_id", "checked_at"],
        unique=True, postgresql_where=sa.text("collector_id IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_index("uq_history_collector_check", "device_status_history")
    op.drop_column("device_status_history", "collector_id")
    op.drop_column("device_status_history", "received_at")
    op.drop_table("collectors")

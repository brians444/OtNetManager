"""Varios colectores por ubicacion y alertas de colector

Revision ID: 0003
Revises: 0002
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0003"
down_revision: Union[str, None] = "0002"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.drop_constraint("collectors_tenant_id_location_id_key", "collectors", type_="unique")
    op.add_column("collectors", sa.Column(
        "coverage", sa.String(20), nullable=False, server_default="location"))

    op.create_table(
        "collector_subnets",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("collector_id", sa.Integer(), sa.ForeignKey("collectors.id", ondelete="CASCADE"), nullable=False),
        sa.Column("subnet_id", sa.Integer(), sa.ForeignKey("subnets.id", ondelete="CASCADE"), nullable=False),
        sa.Column("is_backup", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column(
            "tenant_id", sa.Integer(), sa.ForeignKey("tenants.id", ondelete="CASCADE"),
            nullable=False, server_default=sa.text("app_tenant_id()"),
        ),
        sa.UniqueConstraint("collector_id", "subnet_id"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "collector_id"], ["collectors.tenant_id", "collectors.id"],
            name="fk_tenant_collector_subnets_collector_id", ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "subnet_id"], ["subnets.tenant_id", "subnets.id"],
            name="fk_tenant_collector_subnets_subnet_id", ondelete="CASCADE",
        ),
    )
    op.create_index("ix_collector_subnets_tenant_id", "collector_subnets", ["tenant_id"])
    op.create_index("ix_collector_subnets_subnet_id", "collector_subnets", ["subnet_id"])
    op.execute("ALTER TABLE collector_subnets ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE collector_subnets FORCE ROW LEVEL SECURITY")
    op.execute("CREATE POLICY tenant ON collector_subnets USING (tenant_id = app_tenant_id())")

    op.alter_column("alerts", "interface_id", nullable=True)
    op.add_column("alerts", sa.Column("collector_id", sa.Integer()))
    op.create_foreign_key(None, "alerts", "collectors", ["collector_id"], ["id"], ondelete="CASCADE")
    op.create_foreign_key(
        "fk_tenant_alerts_collector_id", "alerts", "collectors",
        ["tenant_id", "collector_id"], ["tenant_id", "id"], ondelete="CASCADE",
    )
    op.create_index("ix_alerts_collector_id", "alerts", ["collector_id"])
    op.create_check_constraint("ck_alerts_subject", "alerts", "num_nonnulls(interface_id, collector_id) = 1")


def downgrade() -> None:
    """Falla si alguna ubicacion tiene mas de un colector: hay que elegir cual queda."""
    op.create_unique_constraint(
        "collectors_tenant_id_location_id_key", "collectors", ["tenant_id", "location_id"])
    op.drop_column("collectors", "coverage")
    op.drop_table("collector_subnets")
    op.drop_constraint("ck_alerts_subject", "alerts", type_="check")
    # RLS esconderia las filas a esta sentencia: se quita mientras tanto
    op.execute("ALTER TABLE alerts NO FORCE ROW LEVEL SECURITY")
    op.execute("DELETE FROM alerts WHERE interface_id IS NULL")
    op.execute("ALTER TABLE alerts FORCE ROW LEVEL SECURITY")
    op.drop_column("alerts", "collector_id")
    op.alter_column("alerts", "interface_id", nullable=False)

"""remove subnet location text field

Revision ID: 2_0_0
Revises: 1_9_0
Create Date: 2026-02-20

"""
from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision = '2_0_0'
down_revision = '1_9_0'
branch_labels = None
depends_on = None


def upgrade() -> None:
  op.drop_column('subnets', 'location')


def downgrade() -> None:
  op.add_column('subnets', sa.Column('location', sa.String(100), nullable=True))

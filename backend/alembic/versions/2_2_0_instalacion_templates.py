"""add instalacion_templates and instalacion_template_items tables

Revision ID: 2_2_0
Revises: 2_1_0
Create Date: 2026-11-12

"""
from alembic import op
import sqlalchemy as sa

revision = '2_2_0'
down_revision = '2_1_0'
branch_labels = None
depends_on = None


def upgrade() -> None:
  op.create_table(
    'instalacion_templates',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('name', sa.String(100), nullable=False),
    sa.Column('description', sa.String(500), nullable=True),
    sa.Column('created_at', sa.DateTime(), server_default=sa.func.now()),
    sa.Column('updated_at', sa.DateTime(), server_default=sa.func.now()),
    sa.PrimaryKeyConstraint('id'),
  )
  op.create_index('ix_instalacion_templates_id', 'instalacion_templates', ['id'])

  op.create_table(
    'instalacion_template_items',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('template_id', sa.Integer(), nullable=False),
    sa.Column('name', sa.String(100), nullable=False),
    sa.Column('asset_type_id', sa.Integer(), nullable=True),
    sa.Column('model', sa.String(100), nullable=True),
    sa.Column('brand', sa.String(100), nullable=True),
    sa.Column('sort_order', sa.Integer(), server_default='0'),
    sa.ForeignKeyConstraint(['template_id'], ['instalacion_templates.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['asset_type_id'], ['asset_types.id'], ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id'),
  )
  op.create_index('ix_instalacion_template_items_id', 'instalacion_template_items', ['id'])


def downgrade() -> None:
  op.drop_index('ix_instalacion_template_items_id', table_name='instalacion_template_items')
  op.drop_table('instalacion_template_items')
  op.drop_index('ix_instalacion_templates_id', table_name='instalacion_templates')
  op.drop_table('instalacion_templates')

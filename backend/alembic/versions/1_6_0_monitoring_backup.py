"""Monitoring and backup tables

Revision ID: 1_6_0
Revises: 1_5_0
Create Date: 2024-01-20

"""
from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision = '1_6_0'
down_revision = '1_5_0'
branch_labels = None
depends_on = None


def upgrade() -> None:
  # 1. Device status history table
  op.create_table(
    'device_status_history',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('interface_id', sa.Integer(), nullable=False),
    sa.Column('status', sa.String(20), nullable=False),
    sa.Column('latency_ms', sa.Float(), nullable=True),
    sa.Column('checked_at', sa.DateTime(), server_default=sa.func.now()),
    sa.PrimaryKeyConstraint('id'),
    sa.ForeignKeyConstraint(['interface_id'], ['device_interfaces.id'], ondelete='CASCADE'),
  )
  op.create_index('ix_device_status_history_interface_id', 'device_status_history', ['interface_id'])
  op.create_index('ix_device_status_history_checked_at', 'device_status_history', ['checked_at'])

  # 2. Monitoring config table (singleton)
  op.create_table(
    'monitoring_config',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('enabled', sa.Boolean(), default=True),
    sa.Column('ping_interval_seconds', sa.Integer(), default=300),
    sa.Column('ping_timeout_seconds', sa.Integer(), default=5),
    sa.Column('ping_count', sa.Integer(), default=3),
    sa.Column('history_retention_days', sa.Integer(), default=30),
    sa.Column('updated_at', sa.DateTime(), server_default=sa.func.now(), onupdate=sa.func.now()),
    sa.PrimaryKeyConstraint('id'),
  )

  # Insert default monitoring config
  op.execute("""
    INSERT INTO monitoring_config (id, enabled, ping_interval_seconds, ping_timeout_seconds, ping_count, history_retention_days)
    VALUES (1, TRUE, 300, 5, 3, 30)
  """)

  # 3. Alert configs table
  op.create_table(
    'alert_configs',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('name', sa.String(100), nullable=False),
    sa.Column('interface_id', sa.Integer(), nullable=True),
    sa.Column('enabled', sa.Boolean(), default=True),
    sa.Column('offline_threshold', sa.Integer(), default=3),
    sa.Column('severity', sa.String(20), default='warning'),
    sa.Column('created_at', sa.DateTime(), server_default=sa.func.now()),
    sa.Column('updated_at', sa.DateTime(), server_default=sa.func.now(), onupdate=sa.func.now()),
    sa.PrimaryKeyConstraint('id'),
    sa.ForeignKeyConstraint(['interface_id'], ['device_interfaces.id'], ondelete='CASCADE'),
  )
  op.create_index('ix_alert_configs_interface_id', 'alert_configs', ['interface_id'])

  # Insert default global alert config
  op.execute("""
    INSERT INTO alert_configs (id, name, interface_id, enabled, offline_threshold, severity)
    VALUES (1, 'Default Alert', NULL, TRUE, 3, 'warning')
  """)

  # 4. Alerts table
  op.create_table(
    'alerts',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('interface_id', sa.Integer(), nullable=False),
    sa.Column('alert_config_id', sa.Integer(), nullable=True),
    sa.Column('title', sa.String(200), nullable=False),
    sa.Column('message', sa.Text(), nullable=True),
    sa.Column('severity', sa.String(20), default='warning'),
    sa.Column('status', sa.String(20), default='active'),
    sa.Column('acknowledged_by', sa.Integer(), nullable=True),
    sa.Column('acknowledged_at', sa.DateTime(), nullable=True),
    sa.Column('resolved_by', sa.Integer(), nullable=True),
    sa.Column('resolved_at', sa.DateTime(), nullable=True),
    sa.Column('created_at', sa.DateTime(), server_default=sa.func.now()),
    sa.PrimaryKeyConstraint('id'),
    sa.ForeignKeyConstraint(['interface_id'], ['device_interfaces.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['alert_config_id'], ['alert_configs.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['acknowledged_by'], ['users.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['resolved_by'], ['users.id'], ondelete='SET NULL'),
  )
  op.create_index('ix_alerts_interface_id', 'alerts', ['interface_id'])
  op.create_index('ix_alerts_status', 'alerts', ['status'])
  op.create_index('ix_alerts_created_at', 'alerts', ['created_at'])

  # 5. Backup history table
  op.create_table(
    'backup_history',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('filename', sa.String(255), nullable=False),
    sa.Column('file_path', sa.String(500), nullable=False),
    sa.Column('file_size', sa.Integer(), nullable=True),
    sa.Column('backup_type', sa.String(20), default='manual'),
    sa.Column('status', sa.String(20), default='completed'),
    sa.Column('error_message', sa.Text(), nullable=True),
    sa.Column('created_by', sa.Integer(), nullable=True),
    sa.Column('created_at', sa.DateTime(), server_default=sa.func.now()),
    sa.PrimaryKeyConstraint('id'),
    sa.ForeignKeyConstraint(['created_by'], ['users.id'], ondelete='SET NULL'),
  )
  op.create_index('ix_backup_history_created_at', 'backup_history', ['created_at'])

  # 6. Backup config table (singleton)
  op.create_table(
    'backup_config',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('enabled', sa.Boolean(), default=False),
    sa.Column('schedule_cron', sa.String(100), default='0 2 * * *'),
    sa.Column('retention_count', sa.Integer(), default=7),
    sa.Column('backup_directory', sa.String(500), default='backups'),
    sa.Column('compress', sa.Boolean(), default=True),
    sa.Column('updated_at', sa.DateTime(), server_default=sa.func.now(), onupdate=sa.func.now()),
    sa.PrimaryKeyConstraint('id'),
  )

  # Insert default backup config
  op.execute("""
    INSERT INTO backup_config (id, enabled, schedule_cron, retention_count, backup_directory, compress)
    VALUES (1, FALSE, '0 2 * * *', 7, 'backups', TRUE)
  """)


def downgrade() -> None:
  op.drop_index('ix_backup_history_created_at', 'backup_history')
  op.drop_table('backup_config')
  op.drop_table('backup_history')
  op.drop_index('ix_alerts_created_at', 'alerts')
  op.drop_index('ix_alerts_status', 'alerts')
  op.drop_index('ix_alerts_interface_id', 'alerts')
  op.drop_table('alerts')
  op.drop_index('ix_alert_configs_interface_id', 'alert_configs')
  op.drop_table('alert_configs')
  op.drop_table('monitoring_config')
  op.drop_index('ix_device_status_history_checked_at', 'device_status_history')
  op.drop_index('ix_device_status_history_interface_id', 'device_status_history')
  op.drop_table('device_status_history')

"""Device interfaces - multiple network interfaces per device

Revision ID: 1_5_0
Revises: 1_4_0
Create Date: 2024-01-15

"""
from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision = '1_5_0'
down_revision = '1_4_0'
branch_labels = None
depends_on = None


def upgrade() -> None:
  # 1. Create device_interfaces table
  op.create_table(
    'device_interfaces',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('device_id', sa.Integer(), nullable=False),
    sa.Column('name', sa.String(100), nullable=False),
    sa.Column('ip_address', sa.String(45), nullable=True),
    sa.Column('mac_address', sa.String(17), nullable=True),
    sa.Column('subnet_id', sa.Integer(), nullable=True),
    sa.Column('netmask', sa.String(45), nullable=True),
    sa.Column('default_gateway', sa.String(45), nullable=True),
    sa.Column('is_primary', sa.Boolean(), default=False),
    sa.Column('description', sa.Text(), nullable=True),
    sa.Column('created_at', sa.DateTime(), server_default=sa.func.now()),
    sa.Column('updated_at', sa.DateTime(), server_default=sa.func.now(), onupdate=sa.func.now()),
    sa.PrimaryKeyConstraint('id'),
    sa.ForeignKeyConstraint(['device_id'], ['devices.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['subnet_id'], ['subnets.id'], ondelete='SET NULL'),
  )
  op.create_index('ix_device_interfaces_device_id', 'device_interfaces', ['device_id'])
  op.create_index('ix_device_interfaces_ip_address', 'device_interfaces', ['ip_address'])
  op.create_index('ix_device_interfaces_mac_address', 'device_interfaces', ['mac_address'])

  # 2. Migrate existing device data to device_interfaces
  # Get connection for data migration
  conn = op.get_bind()

  # Select all devices that have ip_address
  devices = conn.execute(sa.text("""
    SELECT id, ip_address, mac_address, subnet_id, netmask, default_gateway
    FROM devices
    WHERE ip_address IS NOT NULL AND ip_address != ''
  """)).fetchall()

  # Insert as primary interfaces
  for device in devices:
    conn.execute(sa.text("""
      INSERT INTO device_interfaces (device_id, name, ip_address, mac_address, subnet_id, netmask, default_gateway, is_primary)
      VALUES (:device_id, :name, :ip_address, :mac_address, :subnet_id, :netmask, :default_gateway, TRUE)
    """), {
      'device_id': device[0],
      'name': 'eth0',
      'ip_address': device[1],
      'mac_address': device[2],
      'subnet_id': device[3],
      'netmask': device[4],
      'default_gateway': device[5],
    })

  # 3. Update switch_ports to reference device_interfaces instead of devices
  # First, add interface_id column to switch_ports
  with op.batch_alter_table('switch_ports') as batch_op:
    batch_op.add_column(sa.Column('interface_id', sa.Integer(), nullable=True))

  # Migrate switch_ports.device_id to interface_id (find the primary interface)
  conn.execute(sa.text("""
    UPDATE switch_ports
    SET interface_id = (
      SELECT di.id FROM device_interfaces di
      WHERE di.device_id = switch_ports.device_id AND di.is_primary = TRUE
      LIMIT 1
    )
    WHERE device_id IS NOT NULL
  """))

  # Drop device_id column and add foreign key constraint for interface_id
  # SQLite handles FK constraints internally in batch mode, no need to drop by name
  with op.batch_alter_table('switch_ports') as batch_op:
    batch_op.drop_column('device_id')
    batch_op.create_foreign_key(
      'fk_switch_ports_interface_id',
      'device_interfaces',
      ['interface_id'],
      ['id'],
      ondelete='SET NULL'
    )

  # 4. Remove network-related columns from devices table
  # First drop the indexes that reference columns we're about to drop
  op.drop_index('ix_devices_ip_address', table_name='devices')
  op.drop_index('ix_devices_mac_address', table_name='devices')

  # SQLite handles FK constraints internally in batch mode
  with op.batch_alter_table('devices') as batch_op:
    batch_op.drop_column('ip_address')
    batch_op.drop_column('mac_address')
    batch_op.drop_column('subnet_id')
    batch_op.drop_column('netmask')
    batch_op.drop_column('default_gateway')


def downgrade() -> None:
  # 1. Re-add columns to devices
  with op.batch_alter_table('devices') as batch_op:
    batch_op.add_column(sa.Column('ip_address', sa.String(45), nullable=True))
    batch_op.add_column(sa.Column('mac_address', sa.String(17), nullable=True))
    batch_op.add_column(sa.Column('subnet_id', sa.Integer(), nullable=True))
    batch_op.add_column(sa.Column('netmask', sa.String(45), nullable=True))
    batch_op.add_column(sa.Column('default_gateway', sa.String(45), nullable=True))
    batch_op.create_foreign_key('fk_devices_subnet_id', 'subnets', ['subnet_id'], ['id'], ondelete='SET NULL')

  # 2. Restore data from primary interfaces
  conn = op.get_bind()
  conn.execute(sa.text("""
    UPDATE devices
    SET
      ip_address = (SELECT ip_address FROM device_interfaces WHERE device_id = devices.id AND is_primary = TRUE LIMIT 1),
      mac_address = (SELECT mac_address FROM device_interfaces WHERE device_id = devices.id AND is_primary = TRUE LIMIT 1),
      subnet_id = (SELECT subnet_id FROM device_interfaces WHERE device_id = devices.id AND is_primary = TRUE LIMIT 1),
      netmask = (SELECT netmask FROM device_interfaces WHERE device_id = devices.id AND is_primary = TRUE LIMIT 1),
      default_gateway = (SELECT default_gateway FROM device_interfaces WHERE device_id = devices.id AND is_primary = TRUE LIMIT 1)
  """))

  # 3. Restore switch_ports.device_id
  with op.batch_alter_table('switch_ports') as batch_op:
    batch_op.add_column(sa.Column('device_id', sa.Integer(), nullable=True))

  conn.execute(sa.text("""
    UPDATE switch_ports
    SET device_id = (
      SELECT di.device_id FROM device_interfaces di
      WHERE di.id = switch_ports.interface_id
      LIMIT 1
    )
    WHERE interface_id IS NOT NULL
  """))

  with op.batch_alter_table('switch_ports') as batch_op:
    batch_op.drop_column('interface_id')
    batch_op.create_foreign_key('fk_switch_ports_device_id', 'devices', ['device_id'], ['id'], ondelete='SET NULL')

  # 4. Drop device_interfaces table
  op.drop_index('ix_device_interfaces_mac_address', 'device_interfaces')
  op.drop_index('ix_device_interfaces_ip_address', 'device_interfaces')
  op.drop_index('ix_device_interfaces_device_id', 'device_interfaces')
  op.drop_table('device_interfaces')

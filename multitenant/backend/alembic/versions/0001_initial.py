"""Esquema inicial multi-tenant

Revision ID: 0001
Revises:

Ademas de las tablas, define el aislamiento entre clientes:

- app_tenant_id(): tenant de la transaccion, que informa app/core/tenancy.py.
- Row Level Security en cada tabla con datos de un tenant. FORCE hace que
  tambien valga para el dueno de las tablas, que es el usuario de la app.
- Claves foraneas compuestas (tenant_id, x_id). Las comunes no alcanzan: al
  validarlas PostgreSQL ignora RLS, y un cliente podria referenciar filas de
  otro adivinando el id.

Una tabla nueva con tenant_id necesita las tres cosas en su migracion;
tests/test_tenant_schema.py falla si falta alguna.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '0001'
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


# Con politica "solo las filas del tenant actual"
TENANT_TABLES = [
    "alert_configs",
    "alerts",
    "asset_types",
    "credentials",
    "device_interfaces",
    "device_notes",
    "device_status_history",
    "devices",
    "instalacion_template_items",
    "instalacion_templates",
    "instalaciones",
    "locations",
    "monitoring_config",
    "network_levels",
    "role_permissions",
    "roles",
    "sectors",
    "subnets",
    "switch_ports",
    "switches",
    "user_locations",
    "user_roles",
    "vlans",
    "webhook_configs",
]

# (tabla, columna, tabla referida, columna referida, al borrar)
TENANT_REFERENCES = [
    ("alert_configs", "interface_id", "device_interfaces", "id", "CASCADE"),
    ("alerts", "alert_config_id", "alert_configs", "id", "SET NULL"),
    ("alerts", "interface_id", "device_interfaces", "id", "CASCADE"),
    ("credentials", "device_id", "devices", "id", "CASCADE"),
    ("device_interfaces", "device_id", "devices", "id", "CASCADE"),
    ("device_interfaces", "subnet_id", "subnets", "id", "SET NULL"),
    ("device_notes", "device_id", "devices", "id", "CASCADE"),
    ("device_status_history", "interface_id", "device_interfaces", "id", "CASCADE"),
    ("devices", "asset_type", "asset_types", "id", "SET NULL"),
    ("devices", "instalacion_id", "instalaciones", "id", "SET NULL"),
    ("devices", "location_id", "locations", "id", "SET NULL"),
    ("devices", "sector_id", "sectors", "id", "SET NULL"),
    ("instalacion_template_items", "asset_type_id", "asset_types", "id", "SET NULL"),
    ("instalacion_template_items", "template_id", "instalacion_templates", "id", "CASCADE"),
    ("instalaciones", "locacion_id", "sectors", "id", "CASCADE"),
    ("role_permissions", "role_id", "roles", "id", "CASCADE"),
    ("sectors", "location_id", "locations", "id", "CASCADE"),
    ("subnets", "location_id", "locations", "id", "SET NULL"),
    ("subnets", "network_level_id", "network_levels", "id", "SET NULL"),
    ("switch_ports", "interface_id", "device_interfaces", "id", "SET NULL"),
    ("switch_ports", "switch_id", "switches", "id", "CASCADE"),
    ("switch_ports", "vlan_id", "vlans", "id", "SET NULL"),
    ("switches", "location_id", "locations", "id", "SET NULL"),
    ("user_locations", "location_id", "locations", "id", "CASCADE"),
    ("user_locations", "user_id", "tenant_memberships", "user_id", "CASCADE"),
    ("user_roles", "role_id", "roles", "id", "CASCADE"),
    ("user_roles", "user_id", "tenant_memberships", "user_id", "CASCADE"),
    ("vlans", "subnet_id", "subnets", "id", "SET NULL"),
]


def upgrade() -> None:
    op.execute("""
        CREATE FUNCTION app_tenant_id() RETURNS integer LANGUAGE sql STABLE AS
        $$ SELECT NULLIF(current_setting('app.tenant_id', true), '')::integer $$
    """)
    op.execute("""
        CREATE FUNCTION app_user_id() RETURNS integer LANGUAGE sql STABLE AS
        $$ SELECT NULLIF(current_setting('app.user_id', true), '')::integer $$
    """)

    op.create_table('permissions',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('name', sa.String(length=50), nullable=False),
    sa.Column('description', sa.String(length=200), nullable=True),
    sa.Column('category', sa.String(length=50), nullable=True),
    sa.Column('created_at', sa.DateTime(), server_default=sa.text('now()'), nullable=True),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('name')
    )
    op.create_index(op.f('ix_permissions_id'), 'permissions', ['id'], unique=False)
    op.create_table('tenants',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('name', sa.String(length=100), nullable=False),
    sa.Column('is_active', sa.Boolean(), server_default=sa.text('true'), nullable=False),
    sa.Column('data_key', sa.Text(), nullable=False),
    sa.Column('created_at', sa.DateTime(), server_default=sa.text('now()'), nullable=True),
    sa.Column('updated_at', sa.DateTime(), server_default=sa.text('now()'), nullable=True),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('name')
    )
    op.create_table('users',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('username', sa.String(length=50), nullable=False),
    sa.Column('email', sa.String(length=100), nullable=False),
    sa.Column('hashed_password', sa.String(length=255), nullable=False),
    sa.Column('is_platform_admin', sa.Boolean(), server_default='false', nullable=False),
    sa.Column('totp_secret', sa.Text(), nullable=True),
    sa.Column('totp_enabled', sa.Boolean(), server_default='false', nullable=False),
    sa.Column('totp_last_step', sa.Integer(), nullable=True),
    sa.Column('created_at', sa.DateTime(), server_default=sa.text('now()'), nullable=True),
    sa.Column('updated_at', sa.DateTime(), server_default=sa.text('now()'), nullable=True),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('email'),
    sa.UniqueConstraint('username')
    )
    op.create_index(op.f('ix_users_id'), 'users', ['id'], unique=False)
    op.create_table('asset_types',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('name', sa.String(length=50), nullable=False),
    sa.Column('description', sa.String(length=200), nullable=True),
    sa.Column('created_at', sa.DateTime(), server_default=sa.text('now()'), nullable=True),
    sa.Column('updated_at', sa.DateTime(), server_default=sa.text('now()'), nullable=True),
    sa.Column('tenant_id', sa.Integer(), server_default=sa.text('app_tenant_id()'), nullable=False),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('tenant_id', 'name')
    )
    op.create_index(op.f('ix_asset_types_id'), 'asset_types', ['id'], unique=False)
    op.create_index(op.f('ix_asset_types_tenant_id'), 'asset_types', ['tenant_id'], unique=False)
    op.create_table('audit_logs',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('tenant_id', sa.Integer(), server_default=sa.text('app_tenant_id()'), nullable=True),
    sa.Column('user_id', sa.Integer(), nullable=True),
    sa.Column('username', sa.String(length=50), nullable=True),
    sa.Column('action', sa.String(length=50), nullable=False),
    sa.Column('resource_type', sa.String(length=50), nullable=False),
    sa.Column('resource_id', sa.Integer(), nullable=True),
    sa.Column('resource_name', sa.String(length=200), nullable=True),
    sa.Column('details', sa.JSON(), nullable=True),
    sa.Column('ip_address', sa.String(length=45), nullable=True),
    sa.Column('user_agent', sa.String(length=500), nullable=True),
    sa.Column('http_method', sa.String(length=10), nullable=True),
    sa.Column('endpoint', sa.String(length=500), nullable=True),
    sa.Column('status_code', sa.Integer(), nullable=True),
    sa.Column('created_at', sa.DateTime(), server_default=sa.text('now()'), nullable=True),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_audit_logs_id'), 'audit_logs', ['id'], unique=False)
    op.create_index(op.f('ix_audit_logs_tenant_id'), 'audit_logs', ['tenant_id'], unique=False)
    op.create_table('instalacion_templates',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('name', sa.String(length=100), nullable=False),
    sa.Column('description', sa.String(length=500), nullable=True),
    sa.Column('created_at', sa.DateTime(), server_default=sa.text('now()'), nullable=True),
    sa.Column('updated_at', sa.DateTime(), server_default=sa.text('now()'), nullable=True),
    sa.Column('tenant_id', sa.Integer(), server_default=sa.text('app_tenant_id()'), nullable=False),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_instalacion_templates_id'), 'instalacion_templates', ['id'], unique=False)
    op.create_index(op.f('ix_instalacion_templates_tenant_id'), 'instalacion_templates', ['tenant_id'], unique=False)
    op.create_table('locations',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('name', sa.String(length=100), nullable=False),
    sa.Column('description', sa.String(length=500), nullable=True),
    sa.Column('created_at', sa.DateTime(), server_default=sa.text('now()'), nullable=True),
    sa.Column('updated_at', sa.DateTime(), server_default=sa.text('now()'), nullable=True),
    sa.Column('tenant_id', sa.Integer(), server_default=sa.text('app_tenant_id()'), nullable=False),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('tenant_id', 'name')
    )
    op.create_index(op.f('ix_locations_id'), 'locations', ['id'], unique=False)
    op.create_index(op.f('ix_locations_tenant_id'), 'locations', ['tenant_id'], unique=False)
    op.create_table('monitoring_config',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('enabled', sa.Boolean(), nullable=True),
    sa.Column('ping_interval_seconds', sa.Integer(), nullable=True),
    sa.Column('ping_timeout_seconds', sa.Integer(), nullable=True),
    sa.Column('ping_count', sa.Integer(), nullable=True),
    sa.Column('history_retention_days', sa.Integer(), nullable=True),
    sa.Column('updated_at', sa.DateTime(), server_default=sa.text('now()'), nullable=True),
    sa.Column('tenant_id', sa.Integer(), server_default=sa.text('app_tenant_id()'), nullable=False),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('tenant_id')
    )
    op.create_index(op.f('ix_monitoring_config_id'), 'monitoring_config', ['id'], unique=False)
    op.create_index(op.f('ix_monitoring_config_tenant_id'), 'monitoring_config', ['tenant_id'], unique=False)
    op.create_table('network_levels',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('name', sa.String(length=50), nullable=False),
    sa.Column('description', sa.String(length=200), nullable=True),
    sa.Column('created_at', sa.DateTime(), server_default=sa.text('now()'), nullable=True),
    sa.Column('updated_at', sa.DateTime(), server_default=sa.text('now()'), nullable=True),
    sa.Column('tenant_id', sa.Integer(), server_default=sa.text('app_tenant_id()'), nullable=False),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('tenant_id', 'name')
    )
    op.create_index(op.f('ix_network_levels_id'), 'network_levels', ['id'], unique=False)
    op.create_index(op.f('ix_network_levels_tenant_id'), 'network_levels', ['tenant_id'], unique=False)
    op.create_table('roles',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('name', sa.String(length=50), nullable=False),
    sa.Column('description', sa.String(length=200), nullable=True),
    sa.Column('is_system', sa.Integer(), nullable=True),
    sa.Column('require_two_factor', sa.Boolean(), server_default='false', nullable=False),
    sa.Column('created_at', sa.DateTime(), server_default=sa.text('now()'), nullable=True),
    sa.Column('tenant_id', sa.Integer(), server_default=sa.text('app_tenant_id()'), nullable=False),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('tenant_id', 'name')
    )
    op.create_index(op.f('ix_roles_id'), 'roles', ['id'], unique=False)
    op.create_index(op.f('ix_roles_tenant_id'), 'roles', ['tenant_id'], unique=False)
    op.create_table('tenant_memberships',
    sa.Column('tenant_id', sa.Integer(), server_default=sa.text('app_tenant_id()'), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=False),
    sa.Column('is_admin', sa.Boolean(), server_default=sa.text('false'), nullable=False),
    sa.Column('is_active', sa.Boolean(), server_default=sa.text('true'), nullable=False),
    sa.Column('created_at', sa.DateTime(), server_default=sa.text('now()'), nullable=True),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('tenant_id', 'user_id')
    )
    op.create_index(op.f('ix_tenant_memberships_user_id'), 'tenant_memberships', ['user_id'], unique=False)
    op.create_table('webhook_configs',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('name', sa.String(length=100), nullable=False),
    sa.Column('url', sa.String(length=500), nullable=False),
    sa.Column('events', sa.JSON(), nullable=False),
    sa.Column('enabled', sa.Boolean(), nullable=True),
    sa.Column('secret', sa.String(length=200), nullable=True),
    sa.Column('created_at', sa.DateTime(), server_default=sa.text('now()'), nullable=True),
    sa.Column('updated_at', sa.DateTime(), server_default=sa.text('now()'), nullable=True),
    sa.Column('tenant_id', sa.Integer(), server_default=sa.text('app_tenant_id()'), nullable=False),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_webhook_configs_id'), 'webhook_configs', ['id'], unique=False)
    op.create_index(op.f('ix_webhook_configs_tenant_id'), 'webhook_configs', ['tenant_id'], unique=False)
    op.create_table('instalacion_template_items',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('template_id', sa.Integer(), nullable=False),
    sa.Column('name', sa.String(length=100), nullable=False),
    sa.Column('asset_type_id', sa.Integer(), nullable=True),
    sa.Column('model', sa.String(length=100), nullable=True),
    sa.Column('brand', sa.String(length=100), nullable=True),
    sa.Column('sort_order', sa.Integer(), nullable=True),
    sa.Column('tenant_id', sa.Integer(), server_default=sa.text('app_tenant_id()'), nullable=False),
    sa.ForeignKeyConstraint(['asset_type_id'], ['asset_types.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['template_id'], ['instalacion_templates.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_instalacion_template_items_id'), 'instalacion_template_items', ['id'], unique=False)
    op.create_index(op.f('ix_instalacion_template_items_tenant_id'), 'instalacion_template_items', ['tenant_id'], unique=False)
    op.create_table('role_permissions',
    sa.Column('tenant_id', sa.Integer(), server_default=sa.text('app_tenant_id()'), nullable=False),
    sa.Column('role_id', sa.Integer(), nullable=False),
    sa.Column('permission_id', sa.Integer(), nullable=False),
    sa.ForeignKeyConstraint(['permission_id'], ['permissions.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['role_id'], ['roles.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('role_id', 'permission_id')
    )
    op.create_index(op.f('ix_role_permissions_tenant_id'), 'role_permissions', ['tenant_id'], unique=False)
    op.create_table('sectors',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('name', sa.String(length=100), nullable=False),
    sa.Column('location_id', sa.Integer(), nullable=True),
    sa.Column('description', sa.String(length=500), nullable=True),
    sa.Column('created_at', sa.DateTime(), server_default=sa.text('now()'), nullable=True),
    sa.Column('updated_at', sa.DateTime(), server_default=sa.text('now()'), nullable=True),
    sa.Column('tenant_id', sa.Integer(), server_default=sa.text('app_tenant_id()'), nullable=False),
    sa.ForeignKeyConstraint(['location_id'], ['locations.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('tenant_id', 'name')
    )
    op.create_index(op.f('ix_sectors_id'), 'sectors', ['id'], unique=False)
    op.create_index(op.f('ix_sectors_tenant_id'), 'sectors', ['tenant_id'], unique=False)
    op.create_table('subnets',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('name', sa.String(length=100), nullable=False),
    sa.Column('location_id', sa.Integer(), nullable=True),
    sa.Column('network_level_id', sa.Integer(), nullable=True),
    sa.Column('subnet', sa.String(length=45), nullable=False),
    sa.Column('default_gateway', sa.String(length=45), nullable=True),
    sa.Column('netmask', sa.String(length=45), nullable=True),
    sa.Column('max_devices', sa.Integer(), nullable=False),
    sa.Column('current_devices', sa.Integer(), nullable=True),
    sa.Column('created_at', sa.DateTime(), server_default=sa.text('now()'), nullable=True),
    sa.Column('updated_at', sa.DateTime(), server_default=sa.text('now()'), nullable=True),
    sa.Column('tenant_id', sa.Integer(), server_default=sa.text('app_tenant_id()'), nullable=False),
    sa.ForeignKeyConstraint(['location_id'], ['locations.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['network_level_id'], ['network_levels.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_subnets_id'), 'subnets', ['id'], unique=False)
    op.create_index(op.f('ix_subnets_tenant_id'), 'subnets', ['tenant_id'], unique=False)
    op.create_table('switches',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('name', sa.String(length=100), nullable=False),
    sa.Column('ip_address', sa.String(length=45), nullable=True),
    sa.Column('model', sa.String(length=100), nullable=True),
    sa.Column('location_id', sa.Integer(), nullable=True),
    sa.Column('description', sa.String(length=500), nullable=True),
    sa.Column('created_at', sa.DateTime(), server_default=sa.text('now()'), nullable=True),
    sa.Column('updated_at', sa.DateTime(), server_default=sa.text('now()'), nullable=True),
    sa.Column('tenant_id', sa.Integer(), server_default=sa.text('app_tenant_id()'), nullable=False),
    sa.ForeignKeyConstraint(['location_id'], ['locations.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_switches_id'), 'switches', ['id'], unique=False)
    op.create_index(op.f('ix_switches_ip_address'), 'switches', ['ip_address'], unique=False)
    op.create_index(op.f('ix_switches_tenant_id'), 'switches', ['tenant_id'], unique=False)
    op.create_table('user_locations',
    sa.Column('tenant_id', sa.Integer(), server_default=sa.text('app_tenant_id()'), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=False),
    sa.Column('location_id', sa.Integer(), nullable=False),
    sa.ForeignKeyConstraint(['location_id'], ['locations.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('user_id', 'location_id')
    )
    op.create_index(op.f('ix_user_locations_tenant_id'), 'user_locations', ['tenant_id'], unique=False)
    op.create_table('user_roles',
    sa.Column('tenant_id', sa.Integer(), server_default=sa.text('app_tenant_id()'), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=False),
    sa.Column('role_id', sa.Integer(), nullable=False),
    sa.ForeignKeyConstraint(['role_id'], ['roles.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('user_id', 'role_id')
    )
    op.create_index(op.f('ix_user_roles_tenant_id'), 'user_roles', ['tenant_id'], unique=False)
    op.create_table('instalaciones',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('name', sa.String(length=100), nullable=False),
    sa.Column('locacion_id', sa.Integer(), nullable=True),
    sa.Column('description', sa.String(length=500), nullable=True),
    sa.Column('created_at', sa.DateTime(), server_default=sa.text('now()'), nullable=True),
    sa.Column('updated_at', sa.DateTime(), server_default=sa.text('now()'), nullable=True),
    sa.Column('tenant_id', sa.Integer(), server_default=sa.text('app_tenant_id()'), nullable=False),
    sa.ForeignKeyConstraint(['locacion_id'], ['sectors.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_instalaciones_id'), 'instalaciones', ['id'], unique=False)
    op.create_index(op.f('ix_instalaciones_tenant_id'), 'instalaciones', ['tenant_id'], unique=False)
    op.create_table('vlans',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('vlan_number', sa.Integer(), nullable=False),
    sa.Column('name', sa.String(length=100), nullable=False),
    sa.Column('subnet_id', sa.Integer(), nullable=True),
    sa.Column('description', sa.String(length=500), nullable=True),
    sa.Column('created_at', sa.DateTime(), server_default=sa.text('now()'), nullable=True),
    sa.Column('updated_at', sa.DateTime(), server_default=sa.text('now()'), nullable=True),
    sa.Column('tenant_id', sa.Integer(), server_default=sa.text('app_tenant_id()'), nullable=False),
    sa.ForeignKeyConstraint(['subnet_id'], ['subnets.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_vlans_id'), 'vlans', ['id'], unique=False)
    op.create_index(op.f('ix_vlans_tenant_id'), 'vlans', ['tenant_id'], unique=False)
    op.create_table('devices',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('name', sa.String(length=100), nullable=False),
    sa.Column('hostname', sa.String(length=100), nullable=True),
    sa.Column('location_id', sa.Integer(), nullable=True),
    sa.Column('sector_id', sa.Integer(), nullable=True),
    sa.Column('instalacion_id', sa.Integer(), nullable=True),
    sa.Column('detail', sa.Text(), nullable=True),
    sa.Column('is_public', sa.Boolean(), nullable=True),
    sa.Column('access_level', sa.String(length=20), nullable=True),
    sa.Column('model', sa.String(length=100), nullable=True),
    sa.Column('brand', sa.String(length=100), nullable=True),
    sa.Column('asset_type', sa.Integer(), nullable=True),
    sa.Column('monitoring_enabled', sa.Boolean(), server_default='true', nullable=False),
    sa.Column('created_by', sa.Integer(), nullable=True),
    sa.Column('created_at', sa.DateTime(), server_default=sa.text('now()'), nullable=True),
    sa.Column('updated_at', sa.DateTime(), server_default=sa.text('now()'), nullable=True),
    sa.Column('tenant_id', sa.Integer(), server_default=sa.text('app_tenant_id()'), nullable=False),
    sa.ForeignKeyConstraint(['asset_type'], ['asset_types.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['created_by'], ['users.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['instalacion_id'], ['instalaciones.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['location_id'], ['locations.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['sector_id'], ['sectors.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_devices_id'), 'devices', ['id'], unique=False)
    op.create_index(op.f('ix_devices_tenant_id'), 'devices', ['tenant_id'], unique=False)
    op.create_table('credentials',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('device_id', sa.Integer(), nullable=False),
    sa.Column('username', sa.Text(), nullable=False),
    sa.Column('password', sa.Text(), nullable=False),
    sa.Column('description', sa.String(length=200), nullable=True),
    sa.Column('created_at', sa.DateTime(), server_default=sa.text('now()'), nullable=True),
    sa.Column('updated_at', sa.DateTime(), server_default=sa.text('now()'), nullable=True),
    sa.Column('tenant_id', sa.Integer(), server_default=sa.text('app_tenant_id()'), nullable=False),
    sa.ForeignKeyConstraint(['device_id'], ['devices.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_credentials_id'), 'credentials', ['id'], unique=False)
    op.create_index(op.f('ix_credentials_tenant_id'), 'credentials', ['tenant_id'], unique=False)
    op.create_table('device_interfaces',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('device_id', sa.Integer(), nullable=False),
    sa.Column('name', sa.String(length=100), nullable=False),
    sa.Column('ip_address', sa.String(length=45), nullable=True),
    sa.Column('mac_address', sa.String(length=17), nullable=True),
    sa.Column('subnet_id', sa.Integer(), nullable=True),
    sa.Column('is_primary', sa.Boolean(), nullable=True),
    sa.Column('description', sa.Text(), nullable=True),
    sa.Column('created_at', sa.DateTime(), server_default=sa.text('now()'), nullable=True),
    sa.Column('updated_at', sa.DateTime(), server_default=sa.text('now()'), nullable=True),
    sa.Column('tenant_id', sa.Integer(), server_default=sa.text('app_tenant_id()'), nullable=False),
    sa.ForeignKeyConstraint(['device_id'], ['devices.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['subnet_id'], ['subnets.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_device_interfaces_id'), 'device_interfaces', ['id'], unique=False)
    op.create_index(op.f('ix_device_interfaces_ip_address'), 'device_interfaces', ['ip_address'], unique=False)
    op.create_index(op.f('ix_device_interfaces_mac_address'), 'device_interfaces', ['mac_address'], unique=False)
    op.create_index(op.f('ix_device_interfaces_tenant_id'), 'device_interfaces', ['tenant_id'], unique=False)
    op.create_table('device_notes',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('device_id', sa.Integer(), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=True),
    sa.Column('username', sa.String(length=50), nullable=True),
    sa.Column('content', sa.Text(), nullable=False),
    sa.Column('created_at', sa.DateTime(), server_default=sa.text('now()'), nullable=True),
    sa.Column('updated_at', sa.DateTime(), server_default=sa.text('now()'), nullable=True),
    sa.Column('tenant_id', sa.Integer(), server_default=sa.text('app_tenant_id()'), nullable=False),
    sa.ForeignKeyConstraint(['device_id'], ['devices.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_device_notes_device_id'), 'device_notes', ['device_id'], unique=False)
    op.create_index(op.f('ix_device_notes_id'), 'device_notes', ['id'], unique=False)
    op.create_index(op.f('ix_device_notes_tenant_id'), 'device_notes', ['tenant_id'], unique=False)
    op.create_table('alert_configs',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('name', sa.String(length=100), nullable=False),
    sa.Column('interface_id', sa.Integer(), nullable=True),
    sa.Column('is_default', sa.Boolean(), server_default='false', nullable=False),
    sa.Column('enabled', sa.Boolean(), nullable=True),
    sa.Column('offline_threshold', sa.Integer(), nullable=True),
    sa.Column('severity', sa.String(length=20), nullable=True),
    sa.Column('created_at', sa.DateTime(), server_default=sa.text('now()'), nullable=True),
    sa.Column('updated_at', sa.DateTime(), server_default=sa.text('now()'), nullable=True),
    sa.Column('tenant_id', sa.Integer(), server_default=sa.text('app_tenant_id()'), nullable=False),
    sa.ForeignKeyConstraint(['interface_id'], ['device_interfaces.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_alert_configs_id'), 'alert_configs', ['id'], unique=False)
    op.create_index(op.f('ix_alert_configs_interface_id'), 'alert_configs', ['interface_id'], unique=False)
    op.create_index(op.f('ix_alert_configs_tenant_id'), 'alert_configs', ['tenant_id'], unique=False)
    op.create_table('device_status_history',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('interface_id', sa.Integer(), nullable=False),
    sa.Column('status', sa.String(length=20), nullable=False),
    sa.Column('latency_ms', sa.Float(), nullable=True),
    sa.Column('checked_at', sa.DateTime(), server_default=sa.text('now()'), nullable=True),
    sa.Column('tenant_id', sa.Integer(), server_default=sa.text('app_tenant_id()'), nullable=False),
    sa.ForeignKeyConstraint(['interface_id'], ['device_interfaces.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_device_status_history_checked_at'), 'device_status_history', ['checked_at'], unique=False)
    op.create_index(op.f('ix_device_status_history_id'), 'device_status_history', ['id'], unique=False)
    op.create_index(op.f('ix_device_status_history_interface_id'), 'device_status_history', ['interface_id'], unique=False)
    op.create_index(op.f('ix_device_status_history_tenant_id'), 'device_status_history', ['tenant_id'], unique=False)
    op.create_table('switch_ports',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('switch_id', sa.Integer(), nullable=False),
    sa.Column('port_number', sa.String(length=50), nullable=False),
    sa.Column('vlan_id', sa.Integer(), nullable=True),
    sa.Column('interface_id', sa.Integer(), nullable=True),
    sa.Column('description', sa.String(length=500), nullable=True),
    sa.Column('created_at', sa.DateTime(), server_default=sa.text('now()'), nullable=True),
    sa.Column('updated_at', sa.DateTime(), server_default=sa.text('now()'), nullable=True),
    sa.Column('tenant_id', sa.Integer(), server_default=sa.text('app_tenant_id()'), nullable=False),
    sa.ForeignKeyConstraint(['interface_id'], ['device_interfaces.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['switch_id'], ['switches.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['vlan_id'], ['vlans.id'], ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_switch_ports_id'), 'switch_ports', ['id'], unique=False)
    op.create_index(op.f('ix_switch_ports_tenant_id'), 'switch_ports', ['tenant_id'], unique=False)
    op.create_table('alerts',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('interface_id', sa.Integer(), nullable=False),
    sa.Column('alert_config_id', sa.Integer(), nullable=True),
    sa.Column('title', sa.String(length=200), nullable=False),
    sa.Column('message', sa.Text(), nullable=True),
    sa.Column('severity', sa.String(length=20), nullable=True),
    sa.Column('status', sa.String(length=20), nullable=True),
    sa.Column('acknowledged_by', sa.Integer(), nullable=True),
    sa.Column('acknowledged_at', sa.DateTime(), nullable=True),
    sa.Column('resolved_by', sa.Integer(), nullable=True),
    sa.Column('resolved_at', sa.DateTime(), nullable=True),
    sa.Column('created_at', sa.DateTime(), server_default=sa.text('now()'), nullable=True),
    sa.Column('tenant_id', sa.Integer(), server_default=sa.text('app_tenant_id()'), nullable=False),
    sa.ForeignKeyConstraint(['acknowledged_by'], ['users.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['alert_config_id'], ['alert_configs.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['interface_id'], ['device_interfaces.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['resolved_by'], ['users.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_alerts_created_at'), 'alerts', ['created_at'], unique=False)
    op.create_index(op.f('ix_alerts_id'), 'alerts', ['id'], unique=False)
    op.create_index(op.f('ix_alerts_interface_id'), 'alerts', ['interface_id'], unique=False)
    op.create_index(op.f('ix_alerts_status'), 'alerts', ['status'], unique=False)
    op.create_index(op.f('ix_alerts_tenant_id'), 'alerts', ['tenant_id'], unique=False)

    parents = sorted({parent for _, _, parent, _, _ in TENANT_REFERENCES} - {"tenant_memberships"})
    for parent in parents:
        op.create_unique_constraint(f"uq_tenant_{parent}", parent, ["tenant_id", "id"])
    for table, column, parent, parent_column, ondelete in TENANT_REFERENCES:
        # Solo la columna: tenant_id no puede quedar en NULL
        action = f"SET NULL ({column})" if ondelete == "SET NULL" else ondelete
        op.create_foreign_key(
            f"fk_tenant_{table}_{column}", table, parent,
            ["tenant_id", column], ["tenant_id", parent_column], ondelete=action,
        )

    for table in TENANT_TABLES:
        enable_rls(table)
        op.execute(f"CREATE POLICY tenant ON {table} USING (tenant_id = app_tenant_id())")

    # Sin tenant (NULL) se ven y escriben solo las acciones de plataforma
    enable_rls("audit_logs")
    op.execute(
        "CREATE POLICY tenant ON audit_logs USING (tenant_id IS NOT DISTINCT FROM app_tenant_id())"
    )

    # En el login todavia no hay tenant: el usuario ve sus pertenencias para elegir
    enable_rls("tenant_memberships")
    op.execute("CREATE POLICY tenant ON tenant_memberships USING (tenant_id = app_tenant_id())")
    op.execute(
        "CREATE POLICY own ON tenant_memberships FOR SELECT "
        "USING (app_tenant_id() IS NULL AND user_id = app_user_id())"
    )

    # Las cuentas son globales, pero desde un tenant solo se ven sus miembros
    enable_rls("users")
    op.execute("""
        CREATE POLICY members ON users USING (
            app_tenant_id() IS NULL
            OR EXISTS (
                SELECT 1 FROM tenant_memberships m
                WHERE m.user_id = users.id AND m.tenant_id = app_tenant_id()
            )
        )
    """)


def enable_rls(table: str) -> None:
    op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")


def downgrade() -> None:
    raise NotImplementedError("Es la primera migracion: para volver atras, borrar la base")

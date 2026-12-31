from pydantic import AfterValidator, BaseModel, Field, field_validator, model_validator
from typing import Annotated, Literal, Optional, List, TYPE_CHECKING
from ..core.collector_link import MAX_PORTS
from .types import UTCDatetime
import re

if TYPE_CHECKING:
    from typing import ForwardRef

_EMAIL_RE = re.compile(
  r"^[^@\s]+@[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
  r"(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)*$"
)


def _validate_email(value: str) -> str:
  """Sintaxis de email sin exigir dominio publico. EmailStr rechaza dominios
  reservados como .local o localhost, habituales en redes industriales (p. ej.
  operador@planta.local)."""
  value = value.strip()
  if len(value) > 100 or not _EMAIL_RE.match(value):
    raise ValueError("value is not a valid email address")
  local, domain = value.rsplit("@", 1)
  return f"{local}@{domain.lower()}"


InternalEmail = Annotated[str, AfterValidator(_validate_email)]


class UserBase(BaseModel):
  username: str = Field(..., min_length=3, max_length=50)
  email: InternalEmail

class UserCreate(UserBase):
  password: str = Field(..., min_length=8)
  is_admin: bool = False

class UserUpdate(BaseModel):
  username: Optional[str] = Field(None, min_length=3, max_length=50)
  email: Optional[InternalEmail] = None
  password: Optional[str] = Field(None, min_length=8)
  is_active: Optional[bool] = None
  is_admin: Optional[bool] = None

class UserLogin(BaseModel):
  username: str
  password: str

class UserResponse(BaseModel):
  # Sin validar el email al responder: un usuario guardado con un email que
  # hoy no pasaria la validacion (p. ej. creado con create_admin.py) no puede
  # dejar /me en 500, porque el frontend bloquea la app si /me falla.
  username: str
  email: str
  id: int
  is_active: bool
  is_admin: bool
  totp_enabled: bool = False
  two_factor_required: bool = False  # algun rol lo exige
  created_at: Optional[UTCDatetime] = None

  class Config:
    from_attributes = True

class TenantSummary(BaseModel):
  id: int
  name: str

  class Config:
    from_attributes = True

class TenantSwitch(BaseModel):
  tenant_id: int

class CurrentUserResponse(UserResponse):
  is_platform_admin: bool = False
  tenant: Optional[TenantSummary] = None  # None: admin de plataforma sin tenant

class TenantResponse(TenantSummary):
  is_active: bool
  created_at: Optional[UTCDatetime] = None

class TenantCreate(BaseModel):
  """Tenant con su primer administrador."""
  name: str = Field(..., min_length=1, max_length=100)
  admin: "UserCreate"

class MemberAdd(BaseModel):
  username: str
  is_admin: bool = False

class TenantUpdate(BaseModel):
  name: Optional[str] = Field(None, min_length=1, max_length=100)
  is_active: Optional[bool] = None

class Token(BaseModel):
  access_token: str
  refresh_token: str
  token_type: str = "bearer"

class LoginResponse(BaseModel):
  """Respuesta de /login. Con doble factor activo no trae los tokens de
  sesion sino two_factor_token, que se canjea en /login/2fa con el codigo."""
  access_token: Optional[str] = None
  refresh_token: Optional[str] = None
  token_type: str = "bearer"
  two_factor_required: bool = False
  two_factor_token: Optional[str] = None

class TwoFactorLogin(BaseModel):
  two_factor_token: str
  code: str = Field(..., min_length=6, max_length=8)

class TwoFactorCode(BaseModel):
  code: str = Field(..., min_length=6, max_length=8)

class TwoFactorSetup(BaseModel):
  secret: str
  otpauth_uri: str

class TokenPayload(BaseModel):
  sub: Optional[int] = None
  exp: Optional[int] = None

class AssetTypeBase(BaseModel):
  name: str = Field(..., min_length=1, max_length=50)
  description: Optional[str] = None

class AssetTypeCreate(AssetTypeBase):
  pass

class AssetTypeUpdate(BaseModel):
  name: Optional[str] = Field(None, min_length=1, max_length=50)
  description: Optional[str] = None

class AssetTypeResponse(AssetTypeBase):
  id: int
  created_at: Optional[UTCDatetime] = None

  class Config:
    from_attributes = True

class NetworkLevelBase(BaseModel):
  name: str = Field(..., min_length=1, max_length=50)
  description: Optional[str] = None

class NetworkLevelCreate(NetworkLevelBase):
  pass

class NetworkLevelUpdate(BaseModel):
  name: Optional[str] = Field(None, min_length=1, max_length=50)
  description: Optional[str] = None

class NetworkLevelResponse(NetworkLevelBase):
  id: int
  created_at: Optional[UTCDatetime] = None

  class Config:
    from_attributes = True

class LocationBase(BaseModel):
  name: str = Field(..., min_length=1, max_length=100)
  description: Optional[str] = None

class LocationCreate(LocationBase):
  pass

class LocationUpdate(BaseModel):
  name: Optional[str] = Field(None, min_length=1, max_length=100)
  description: Optional[str] = None

class LocationResponse(LocationBase):
  id: int
  created_at: Optional[UTCDatetime] = None

  class Config:
    from_attributes = True

class SectorBase(BaseModel):
  name: str = Field(..., min_length=1, max_length=100)
  location_id: int
  description: Optional[str] = None

class SectorCreate(SectorBase):
  pass

class SectorUpdate(BaseModel):
  name: Optional[str] = Field(None, min_length=1, max_length=100)
  location_id: Optional[int] = None
  description: Optional[str] = None

class SectorResponse(SectorBase):
  id: int
  created_at: Optional[UTCDatetime] = None
  location_name: Optional[str] = None

  class Config:
    from_attributes = True

class InstalacionBase(BaseModel):
  name: str = Field(..., min_length=1, max_length=100)
  locacion_id: int
  description: Optional[str] = None

class InstalacionCreate(InstalacionBase):
  pass

class InstalacionUpdate(BaseModel):
  name: Optional[str] = Field(None, min_length=1, max_length=100)
  locacion_id: Optional[int] = None
  description: Optional[str] = None

class InstalacionResponse(InstalacionBase):
  id: int
  created_at: Optional[UTCDatetime] = None
  locacion_name: Optional[str] = None

  class Config:
    from_attributes = True

class InstalacionTemplateItemBase(BaseModel):
  name: str = Field(..., min_length=1, max_length=100)
  asset_type_id: Optional[int] = None
  model: Optional[str] = None
  brand: Optional[str] = None
  order: int = 0

class InstalacionTemplateItemCreate(InstalacionTemplateItemBase):
  pass

class InstalacionTemplateItemResponse(InstalacionTemplateItemBase):
  id: int
  template_id: int

  class Config:
    from_attributes = True

class InstalacionTemplateCreate(BaseModel):
  name: str = Field(..., min_length=1, max_length=100)
  description: Optional[str] = None
  items: List[InstalacionTemplateItemCreate] = Field(default_factory=list)

class InstalacionTemplateUpdate(BaseModel):
  name: Optional[str] = Field(None, min_length=1, max_length=100)
  description: Optional[str] = None
  items: Optional[List[InstalacionTemplateItemCreate]] = None

class InstalacionTemplateResponse(BaseModel):
  id: int
  name: str
  description: Optional[str] = None
  created_at: Optional[UTCDatetime] = None
  items: List[InstalacionTemplateItemResponse] = Field(default_factory=list)

  class Config:
    from_attributes = True

class ApplyInstalacionTemplateItemOverride(BaseModel):
  item_id: int
  ip_address: str
  device_name: Optional[str] = Field(None, max_length=100)

class ApplyInstalacionTemplateRequest(BaseModel):
  template_id: int
  instalacion_id: int
  subnet_id: int
  ip_overrides: Optional[List[ApplyInstalacionTemplateItemOverride]] = None

class ApplyInstalacionTemplateResultItem(BaseModel):
  device_id: int
  device_name: str
  ip_address: Optional[str] = None

class ApplyInstalacionTemplateResponse(BaseModel):
  created: List[ApplyInstalacionTemplateResultItem]

class SubnetBase(BaseModel):
  name: str = Field(..., min_length=1, max_length=100)
  location_id: Optional[int] = None
  network_level_id: Optional[int] = None
  subnet: str = Field(..., pattern=r"^([0-9]{1,3}\.){3}[0-9]{1,3}/[0-9]{1,2}$", description="Subnet in CIDR notation (e.g., 192.168.1.0/24)")
  default_gateway: str = Field(..., max_length=45)
  netmask: str = Field(..., max_length=45)
  max_devices: int = Field(..., gt=0)

class SubnetCreate(SubnetBase):
  pass

class SubnetUpdate(BaseModel):
  name: Optional[str] = Field(None, min_length=1, max_length=100)
  location_id: Optional[int] = None
  network_level_id: Optional[int] = None
  subnet: Optional[str] = Field(None, pattern=r"^([0-9]{1,3}\.){3}[0-9]{1,3}/[0-9]{1,2}$")
  default_gateway: Optional[str] = None
  netmask: Optional[str] = None
  max_devices: Optional[int] = Field(None, gt=0)

class SubnetResponse(SubnetBase):
  id: int
  current_devices: int
  usable_ips: int = 0  # hosts menos el gateway (red y broadcast ya excluidos)
  used_ips: int = 0
  free_ips: int = 0
  created_at: Optional[UTCDatetime] = None
  location_name: Optional[str] = None
  network_level_name: Optional[str] = None

  class Config:
    from_attributes = True

class DeviceBase(BaseModel):
  name: str = Field(..., min_length=1, max_length=100)
  hostname: Optional[str] = None
  location_id: Optional[int] = None
  sector_id: Optional[int] = None
  instalacion_id: Optional[int] = None
  detail: Optional[str] = None
  model: Optional[str] = None
  brand: Optional[str] = None
  part_number: Optional[str] = Field(None, max_length=100)
  asset_type: Optional[int] = None
  monitoring_enabled: bool = True

class DeviceCreate(DeviceBase):
  pass

class DeviceUpdate(BaseModel):
  name: Optional[str] = Field(None, min_length=1, max_length=100)
  hostname: Optional[str] = None
  location_id: Optional[int] = None
  sector_id: Optional[int] = None
  instalacion_id: Optional[int] = None
  detail: Optional[str] = None
  model: Optional[str] = None
  brand: Optional[str] = None
  part_number: Optional[str] = Field(None, max_length=100)
  asset_type: Optional[int] = None
  monitoring_enabled: Optional[bool] = None

class DeviceBulkUpdateRequest(BaseModel):
  ids: List[int] = Field(..., min_length=1)
  location_id: Optional[int] = None
  sector_id: Optional[int] = None
  instalacion_id: Optional[int] = None
  asset_type: Optional[int] = None
  model: Optional[str] = None
  brand: Optional[str] = None
  part_number: Optional[str] = Field(None, max_length=100)
  is_public: Optional[bool] = None
  access_level: Optional[str] = None

class DeviceBulkUpdateSkipped(BaseModel):
  id: int
  reason: str

class DeviceBulkUpdateResponse(BaseModel):
  updated_count: int
  updated_ids: List[int]
  skipped: List[DeviceBulkUpdateSkipped]

class DeviceBulkRenameItem(BaseModel):
  id: int
  name: str = Field(..., min_length=1, max_length=100)

class DeviceBulkRenameRequest(BaseModel):
  items: List[DeviceBulkRenameItem] = Field(..., min_length=1)

class DeviceBulkRenameResponse(BaseModel):
  updated_count: int
  updated_ids: List[int]
  skipped: List[DeviceBulkUpdateSkipped]


# Edicion en lote de locaciones e instalaciones. Los campos omitidos no se
# tocan; `names` trae el nombre nuevo de cada registro (el frontend calcula el
# buscar/reemplazar, prefijo o sufijo, igual que en dispositivos).
class SectorBulkUpdateRequest(BaseModel):
  ids: List[int] = Field(..., min_length=1)
  location_id: Optional[int] = None
  description: Optional[str] = None
  names: Optional[List[DeviceBulkRenameItem]] = None

class InstalacionBulkUpdateRequest(BaseModel):
  ids: List[int] = Field(..., min_length=1)
  locacion_id: Optional[int] = None
  description: Optional[str] = None
  names: Optional[List[DeviceBulkRenameItem]] = None

BulkUpdateResponse = DeviceBulkUpdateResponse


# Device Interface Schemas
def _normalize_ip(v: Optional[str]) -> Optional[str]:
  """'' -> None; cualquier otro valor tiene que ser una IP valida."""
  if v is None or not v.strip():
    return None
  import ipaddress
  try:
    return str(ipaddress.ip_address(v.strip()))
  except ValueError:
    raise ValueError(f"Direccion IP invalida: {v}")

class DeviceInterfaceBase(BaseModel):
  name: str = Field(..., min_length=1, max_length=100)
  ip_address: Optional[str] = Field(None, max_length=45)
  mac_address: Optional[str] = None
  subnet_id: Optional[int] = None
  is_primary: bool = False
  description: Optional[str] = None

  @field_validator('ip_address')
  @classmethod
  def validate_ip_address(cls, v: Optional[str]) -> Optional[str]:
    return _normalize_ip(v)

  @field_validator('mac_address')
  @classmethod
  def validate_mac_address(cls, v: Optional[str]) -> Optional[str]:
    if v is None or v == '':
      return None
    import re
    if not re.match(r'^([0-9A-Fa-f]{2}[:-]){5}([0-9A-Fa-f]{2})$', v):
      raise ValueError('MAC address must be in format 00:11:22:33:44:55')
    return v

class DeviceInterfaceCreate(DeviceInterfaceBase):
  pass

class DeviceInterfaceUpdate(BaseModel):
  name: Optional[str] = Field(None, min_length=1, max_length=100)
  ip_address: Optional[str] = Field(None, max_length=45)
  mac_address: Optional[str] = None
  subnet_id: Optional[int] = None
  is_primary: Optional[bool] = None
  description: Optional[str] = None

  @field_validator('ip_address')
  @classmethod
  def validate_ip_address(cls, v: Optional[str]) -> Optional[str]:
    return _normalize_ip(v)

  @field_validator('mac_address')
  @classmethod
  def validate_mac_address(cls, v: Optional[str]) -> Optional[str]:
    if v is None or v == '':
      return None
    import re
    if not re.match(r'^([0-9A-Fa-f]{2}[:-]){5}([0-9A-Fa-f]{2})$', v):
      raise ValueError('MAC address must be in format 00:11:22:33:44:55')
    return v

class DeviceInterfaceResponse(DeviceInterfaceBase):
  id: int
  device_id: int
  created_at: Optional[UTCDatetime] = None
  subnet_name: Optional[str] = None
  subnet_netmask: Optional[str] = None
  subnet_gateway: Optional[str] = None
  subnet_network_level_name: Optional[str] = None

  class Config:
    from_attributes = True

class CredentialBase(BaseModel):
  username: str = Field(..., min_length=1)
  password: str = Field(..., min_length=1)
  description: Optional[str] = None

class CredentialCreate(CredentialBase):
  pass

class CredentialUpdate(BaseModel):
  username: Optional[str] = None
  password: Optional[str] = None
  description: Optional[str] = None

class CredentialResponse(CredentialBase):
  id: int
  device_id: int
  created_at: Optional[UTCDatetime] = None

  class Config:
    from_attributes = True

class CredentialSafeResponse(BaseModel):
  id: int
  device_id: int
  username: str
  description: Optional[str] = None
  created_at: Optional[UTCDatetime] = None

  class Config:
    from_attributes = True

class CredentialRevealResponse(BaseModel):
  id: int
  username: str
  password: str

# Database Configuration Schemas
# Import/Export Schemas
class ImportPreviewItem(BaseModel):
  row_number: int
  data: dict
  status: str  # "valid", "warning", "error"
  message: Optional[str] = None

class ImportPreview(BaseModel):
  total_rows: int
  valid_rows: int
  warnings: int
  errors: int
  items: List[ImportPreviewItem]

class ImportRequest(BaseModel):
  entity_type: str = Field(..., pattern=r"^(devices|subnets|users|locations|sectors|instalaciones|interfaces|switches|vlans|asset_types|network_levels)$")
  data: List[dict]
  merge_mode: bool = True  # True=merge, False=replace
  dry_run: bool = False  # True=preview only

class ImportResponse(BaseModel):
  success: bool
  message: str
  preview: Optional[ImportPreview] = None
  imported_count: Optional[int] = None
  errors: Optional[List[str]] = None

class ExportRequest(BaseModel):
  entity_type: str = Field(..., pattern=r"^(devices|subnets|users|locations|sectors|instalaciones|interfaces|switches|vlans|asset_types|network_levels)$")
  format: str = Field(..., pattern=r"^(csv|json)$")
  filters: Optional[dict] = None

class ExportResponse(BaseModel):
  success: bool
  message: str
  download_url: Optional[str] = None
  filename: Optional[str] = None
  record_count: Optional[int] = None

class DeviceResponse(DeviceBase):
  id: int
  created_by: Optional[int] = None
  created_at: Optional[UTCDatetime] = None
  location_id: Optional[int] = None
  sector_id: Optional[int] = None
  instalacion_id: Optional[int] = None
  detail: Optional[str] = None
  is_public: Optional[bool] = None
  access_level: Optional[str] = None
  credentials: List[CredentialSafeResponse] = []
  interfaces: List[DeviceInterfaceResponse] = []
  asset_type_name: Optional[str] = None
  network_level_name: Optional[str] = None
  location_name: Optional[str] = None
  sector_name: Optional[str] = None
  instalacion_name: Optional[str] = None
  # Computed from primary interface for backwards compatibility
  primary_ip: Optional[str] = None
  primary_mac: Optional[str] = None
  primary_subnet_name: Optional[str] = None

  class Config:
    from_attributes = True

# Permission & Role Schemas
class PermissionResponse(BaseModel):
  id: int
  name: str
  description: Optional[str] = None
  category: Optional[str] = None

  class Config:
    from_attributes = True

class RoleBase(BaseModel):
  name: str = Field(..., min_length=1, max_length=50)
  description: Optional[str] = None
  require_two_factor: bool = False

class RoleCreate(RoleBase):
  permission_ids: List[int] = []

class RoleUpdate(BaseModel):
  name: Optional[str] = Field(None, min_length=1, max_length=50)
  description: Optional[str] = None
  require_two_factor: Optional[bool] = None
  permission_ids: Optional[List[int]] = None

class RoleResponse(BaseModel):
  id: int
  name: str
  description: Optional[str] = None
  is_system: int = 0
  require_two_factor: bool = False
  permissions: List[PermissionResponse] = []
  created_at: Optional[UTCDatetime] = None

  class Config:
    from_attributes = True

class UserRoleAssign(BaseModel):
  role_ids: List[int]

class UserWithRolesResponse(BaseModel):
  id: int
  username: str
  email: str
  is_active: bool
  is_admin: bool
  created_at: Optional[UTCDatetime] = None
  roles: List[RoleResponse] = []

  class Config:
    from_attributes = True

class UserPermissionsResponse(BaseModel):
  user_id: int
  username: str
  permissions: List[str]

class UserLocationAssign(BaseModel):
  location_ids: List[int]

class UserWithLocationsResponse(BaseModel):
  id: int
  username: str
  email: str
  is_active: bool
  is_admin: bool
  locations: List[LocationResponse] = []

  class Config:
    from_attributes = True

# Audit Log Schemas
class AuditLogResponse(BaseModel):
  id: int
  user_id: Optional[int] = None
  username: Optional[str] = None
  action: str
  resource_type: str
  resource_id: Optional[int] = None
  resource_name: Optional[str] = None
  details: Optional[dict] = None
  ip_address: Optional[str] = None
  user_agent: Optional[str] = None
  http_method: Optional[str] = None
  endpoint: Optional[str] = None
  status_code: Optional[int] = None
  created_at: Optional[UTCDatetime] = None

  class Config:
    from_attributes = True

class AuditLogFilter(BaseModel):
  user_id: Optional[int] = None
  username: Optional[str] = None
  action: Optional[str] = None
  resource_type: Optional[str] = None
  date_from: Optional[UTCDatetime] = None
  date_to: Optional[UTCDatetime] = None

# Subnet IP Info Schemas
class SubnetIPInfo(BaseModel):
  subnet_id: int
  subnet_cidr: str
  total_ips: int
  used_ips: int
  free_ips: int
  usage_percentage: float

class FreeIPResponse(BaseModel):
  ip: str
  available: bool

class IPValidationRequest(BaseModel):
  ip_address: str

class IPValidationResponse(BaseModel):
  ip_address: str
  valid: bool
  in_subnet: bool
  available: bool
  message: str

# IPAM Schemas
class IPAMEntry(BaseModel):
  ip: str
  status: str  # "used", "free", "gateway", "network", "broadcast"
  online: Optional[bool] = None
  latency_ms: Optional[float] = None
  device_name: Optional[str] = None
  device_id: Optional[int] = None
  interface_name: Optional[str] = None
  mac_address: Optional[str] = None

class IPAMResponse(BaseModel):
  subnet_id: int
  subnet_cidr: str
  subnet_name: str
  total_ips: int
  used_ips: int
  free_ips: int
  usage_percentage: float
  entries: List[IPAMEntry]

# Ping Schemas
class PingResult(BaseModel):
  ip: str
  online: bool
  latency_ms: Optional[float] = None
  error: Optional[str] = None

class DevicePingResult(BaseModel):
  device_id: int
  device_name: str
  ip_address: str
  online: bool
  latency_ms: Optional[float] = None
  error: Optional[str] = None

class PingMultipleRequest(BaseModel):
  device_ids: List[int]

# Port Scan Schemas
class PortScanRequest(BaseModel):
  interface_id: Optional[int] = None  # None: la principal
  ports: List[Annotated[int, Field(ge=1, le=65535)]] = Field(min_length=1, max_length=MAX_PORTS)

class PortScanEntry(BaseModel):
  port: int
  state: Literal["open", "closed", "filtered"]

class PortScanResponse(BaseModel):
  device_id: int
  ip_address: str
  collector_name: str
  results: List[PortScanEntry]
  error: Optional[str] = None  # si alguno no se pudo probar

# Network Scan Schemas
class NetworkScanResult(BaseModel):
  ip: str
  online: bool
  latency_ms: Optional[float] = None
  is_registered: bool
  device_id: Optional[int] = None
  device_name: Optional[str] = None

class NetworkScanResponse(BaseModel):
  subnet_id: int
  subnet_cidr: str
  scanned_ips: int
  online_count: int
  offline_count: int
  registered_count: int
  new_count: int
  collector_name: Optional[str] = None  # None: escaneo el servidor
  results: List[NetworkScanResult]

class QuickAddDeviceRequest(BaseModel):
  ip_address: str
  name: str
  subnet_id: int
  hostname: Optional[str] = None
  asset_type: Optional[int] = None
  interface_name: str = "eth0"  # Default interface name

# Switch Schemas
class SwitchBase(BaseModel):
  name: str = Field(..., min_length=1, max_length=100)
  ip_address: Optional[str] = Field(None, max_length=45)
  model: Optional[str] = Field(None, max_length=100)
  location_id: Optional[int] = None
  description: Optional[str] = None

class SwitchCreate(SwitchBase):
  pass

class SwitchUpdate(BaseModel):
  name: Optional[str] = Field(None, min_length=1, max_length=100)
  ip_address: Optional[str] = Field(None, max_length=45)
  model: Optional[str] = Field(None, max_length=100)
  location_id: Optional[int] = None
  description: Optional[str] = None

class SwitchResponse(SwitchBase):
  id: int
  created_at: Optional[UTCDatetime] = None
  location_name: Optional[str] = None
  ports_count: int = 0

  class Config:
    from_attributes = True

# VLAN Schemas
class VlanBase(BaseModel):
  vlan_number: int = Field(..., ge=1, le=4094)
  name: str = Field(..., min_length=1, max_length=100)
  subnet_id: Optional[int] = None
  description: Optional[str] = None

class VlanCreate(VlanBase):
  pass

class VlanUpdate(BaseModel):
  vlan_number: Optional[int] = Field(None, ge=1, le=4094)
  name: Optional[str] = Field(None, min_length=1, max_length=100)
  subnet_id: Optional[int] = None
  description: Optional[str] = None

class VlanResponse(VlanBase):
  id: int
  created_at: Optional[UTCDatetime] = None
  subnet_name: Optional[str] = None

  class Config:
    from_attributes = True

# SwitchPort Schemas
class SwitchPortBase(BaseModel):
  switch_id: int
  port_number: str = Field(..., min_length=1, max_length=50)
  vlan_id: Optional[int] = None
  interface_id: Optional[int] = None
  description: Optional[str] = None

class SwitchPortCreate(BaseModel):
  port_number: str = Field(..., min_length=1, max_length=50)
  vlan_id: Optional[int] = None
  interface_id: Optional[int] = None
  description: Optional[str] = None

class SwitchPortUpdate(BaseModel):
  port_number: Optional[str] = Field(None, min_length=1, max_length=50)
  vlan_id: Optional[int] = None
  interface_id: Optional[int] = None
  description: Optional[str] = None

class SwitchPortResponse(BaseModel):
  id: int
  switch_id: int
  port_number: str
  vlan_id: Optional[int] = None
  interface_id: Optional[int] = None
  description: Optional[str] = None
  created_at: Optional[UTCDatetime] = None
  switch_name: Optional[str] = None
  vlan_name: Optional[str] = None
  interface_name: Optional[str] = None
  interface_ip: Optional[str] = None
  device_id: Optional[int] = None
  device_name: Optional[str] = None

  class Config:
    from_attributes = True


# ========== WEBHOOKS ==========

WEBHOOK_EVENTS = ["device.created", "device.updated", "device.deleted"]

class WebhookConfigCreate(BaseModel):
  name: str = Field(..., min_length=1, max_length=100)
  url: str = Field(..., min_length=1, max_length=500)
  events: List[str] = Field(..., min_length=1)
  enabled: bool = True
  secret: Optional[str] = Field(None, max_length=200)

  @field_validator("events")
  @classmethod
  def validate_events(cls, v: List[str]) -> List[str]:
    for event in v:
      if event not in WEBHOOK_EVENTS:
        raise ValueError(f"Evento inválido: {event}. Válidos: {WEBHOOK_EVENTS}")
    return v

class WebhookConfigUpdate(BaseModel):
  name: Optional[str] = Field(None, min_length=1, max_length=100)
  url: Optional[str] = Field(None, min_length=1, max_length=500)
  events: Optional[List[str]] = None
  enabled: Optional[bool] = None
  secret: Optional[str] = Field(None, max_length=200)

  @field_validator("events")
  @classmethod
  def validate_events(cls, v: Optional[List[str]]) -> Optional[List[str]]:
    if v is not None:
      for event in v:
        if event not in WEBHOOK_EVENTS:
          raise ValueError(f"Evento inválido: {event}. Válidos: {WEBHOOK_EVENTS}")
    return v

class WebhookConfigResponse(BaseModel):
  id: int
  name: str
  url: str
  events: List[str]
  enabled: bool
  # El secreto nunca se devuelve: solo si hay uno configurado
  has_secret: bool = False
  created_at: Optional[UTCDatetime] = None
  updated_at: UTCDatetime

  class Config:
    from_attributes = True

class WebhookBulkResult(BaseModel):
  total: int  # dispositivos
  webhooks: int  # webhooks habilitados suscriptos al evento
  sent: int  # dispositivos que aceptaron todos los webhooks
  errors: int
  unreachable: List[str] = []  # webhooks abandonados por fallar seguido


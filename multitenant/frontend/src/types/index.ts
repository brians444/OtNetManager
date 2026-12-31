export interface User {
  id: number;
  username: string;
  email: string;
  is_active: boolean;
  is_admin: boolean;
  totp_enabled: boolean;
  two_factor_required?: boolean; // algun rol lo exige
  created_at: string;
}

export interface Tenant {
  id: number;
  name: string;
}

/** Usuario de la sesion: is_admin e is_active valen en el tenant actual. */
export interface CurrentUser extends User {
  is_platform_admin: boolean;
  tenant: Tenant | null; // null: administrador de plataforma sin tenant
}

export interface TenantDetail extends Tenant {
  is_active: boolean;
  created_at: string;
}

export interface TenantCreate {
  name: string;
  admin: { username: string; email: string; password: string };
}

export interface Token {
  access_token: string;
  refresh_token: string;
  token_type: string;
}

// /login: con doble factor activo no trae la sesion, sino el paso intermedio
export type LoginResponse =
  | (Token & { two_factor_required: false })
  | { two_factor_required: true; two_factor_token: string };

export interface TwoFactorSetup {
  secret: string;
  otpauth_uri: string;
}

export interface Credential {
  id: number;
  device_id: number;
  username: string;
  password?: string;
  description: string | null;
  created_at: string;
}

// Device Interface (multiple NICs per device)
export interface DeviceInterface {
  id: number;
  device_id: number;
  name: string;
  ip_address: string | null;
  mac_address: string | null;
  subnet_id: number | null;
  is_primary: boolean;
  description: string | null;
  created_at: string;
  subnet_name: string | null;
  subnet_netmask: string | null;
  subnet_gateway: string | null;
  subnet_network_level_name: string | null;
}

export interface DeviceInterfaceCreate {
  name: string;
  ip_address?: string | null;
  mac_address?: string | null;
  subnet_id?: number | null;
  is_primary?: boolean;
  description?: string | null;
}

export interface DeviceInterfaceUpdate {
  name?: string;
  ip_address?: string | null;
  mac_address?: string | null;
  subnet_id?: number | null;
  is_primary?: boolean;
  description?: string | null;
}

export interface Device {
  id: number;
  name: string;
  hostname: string | null;
  location_id: number | null;
  sector_id: number | null;
  instalacion_id: number | null;
  detail: string | null;
  model: string | null;
  brand: string | null;
  part_number: string | null; // código del fabricante
  asset_type: number | null;
  monitoring_enabled: boolean;
  is_public: boolean;
  access_level: string;
  created_by: number;
  created_at: string;
  credentials: Credential[];
  interfaces: DeviceInterface[];
  asset_type_name: string | null;
  network_level_name: string | null;
  location_name: string | null;
  sector_name: string | null;
  instalacion_name: string | null;
  // Computed from primary interface
  primary_ip: string | null;
  primary_mac: string | null;
  primary_subnet_name: string | null;
}

export interface DeviceCreate {
  name: string;
  hostname?: string;
  location_id?: number | null;
  sector_id?: number | null;
  instalacion_id?: number | null;
  detail?: string | null;
  model?: string | null;
  brand?: string | null;
  part_number?: string | null; // código del fabricante
  asset_type?: number | null;
  monitoring_enabled?: boolean;
  is_public?: boolean;
  access_level?: string;
}

export interface DeviceUpdate {
  name?: string;
  hostname?: string | null;
  location_id?: number | null;
  sector_id?: number | null;
  instalacion_id?: number | null;
  detail?: string | null;
  model?: string | null;
  brand?: string | null;
  part_number?: string | null; // código del fabricante
  asset_type?: number | null;
  monitoring_enabled?: boolean;
  is_public?: boolean;
  access_level?: string;
}

export interface DeviceBulkUpdateRequest {
  ids: number[];
  location_id?: number | null;
  sector_id?: number | null;
  instalacion_id?: number | null;
  asset_type?: number | null;
  model?: string | null;
  brand?: string | null;
  part_number?: string | null; // código del fabricante
  is_public?: boolean;
  access_level?: string;
}

export interface DeviceBulkUpdateSkipped {
  id: number;
  reason: string;
}

export interface DeviceBulkUpdateResponse {
  updated_count: number;
  updated_ids: number[];
  skipped: DeviceBulkUpdateSkipped[];
}

export interface DeviceBulkRenameItem {
  id: number;
  name: string;
}

/** Edicion en lote de locaciones: los campos omitidos no se tocan. */
export interface SectorBulkUpdateRequest {
  ids: number[];
  location_id?: number;
  description?: string;
  names?: DeviceBulkRenameItem[];
}

/** Edicion en lote de instalaciones: los campos omitidos no se tocan. */
export interface InstalacionBulkUpdateRequest {
  ids: number[];
  locacion_id?: number;
  description?: string;
  names?: DeviceBulkRenameItem[];
}

export interface DeviceBulkRenameRequest {
  items: DeviceBulkRenameItem[];
}

export interface DeviceBulkRenameResponse {
  updated_count: number;
  updated_ids: number[];
  skipped: DeviceBulkUpdateSkipped[];
}

export interface Subnet {
  id: number;
  name: string;
  location_id: number | null;
  network_level_id: number | null;
  subnet: string;
  default_gateway: string;
  netmask: string;
  max_devices: number;
  current_devices: number;
  /** Hosts asignables (sin red, broadcast ni gateway) */
  usable_ips: number;
  used_ips: number;
  free_ips: number;
  created_at: string;
  location_name: string | null;
  network_level_name: string | null;
}

export interface SubnetCreate {
  name: string;
  location_id?: number | null;
  network_level_id?: number | null;
  subnet: string;
  default_gateway: string;
  netmask: string;
  max_devices: number;
}

export interface SubnetUpdate {
  name?: string;
  location_id?: number | null;
  network_level_id?: number | null;
  subnet?: string;
  default_gateway?: string;
  netmask?: string;
  max_devices?: number;
}

export interface AssetType {
  id: number;
  name: string;
  description: string | null;
  created_at: string;
}

export interface NetworkLevel {
  id: number;
  name: string;
  description: string | null;
  created_at: string;
}

export interface Location {
  id: number;
  name: string;
  description: string | null;
  created_at: string;
}

export interface LocationCreate {
  name: string;
  description?: string;
}

export interface LocationUpdate {
  name?: string;
  description?: string;
}

export interface Sector {
  id: number;
  name: string;
  location_id: number;
  description: string | null;
  created_at: string;
  location_name?: string | null;
}

export interface SectorCreate {
  name: string;
  location_id: number | null;
  description?: string;
}

export interface SectorUpdate {
  name?: string;
  location_id?: number | null;
  description?: string;
}

export interface Instalacion {
  id: number;
  name: string;
  locacion_id: number;
  description: string | null;
  created_at: string;
  locacion_name?: string | null;
}

export interface InstalacionCreate {
  name: string;
  locacion_id: number | null;
  description?: string;
}

export interface InstalacionUpdate {
  name?: string;
  locacion_id?: number | null;
  description?: string;
}

export interface InstalacionTemplateItem {
  id: number;
  template_id: number;
  name: string;
  asset_type_id: number | null;
  model: string | null;
  brand: string | null;
  order: number;
}

export interface InstalacionTemplateItemCreate {
  name: string;
  asset_type_id?: number | null;
  model?: string | null;
  brand?: string | null;
  order?: number;
}

export interface InstalacionTemplate {
  id: number;
  name: string;
  description: string | null;
  created_at: string;
  items: InstalacionTemplateItem[];
}

export interface InstalacionTemplateCreate {
  name: string;
  description?: string;
  items: InstalacionTemplateItemCreate[];
}

export interface InstalacionTemplateUpdate {
  name?: string;
  description?: string;
  items?: InstalacionTemplateItemCreate[];
}

export interface ApplyInstalacionTemplateItemOverride {
  item_id: number;
  ip_address: string;
  device_name?: string;
}

export interface ApplyInstalacionTemplateRequest {
  template_id: number;
  instalacion_id: number;
  subnet_id: number;
  ip_overrides?: ApplyInstalacionTemplateItemOverride[];
}

export interface ApplyInstalacionTemplateResultItem {
  device_id: number;
  device_name: string;
  ip_address: string | null;
}

export interface ApplyInstalacionTemplateResponse {
  created: ApplyInstalacionTemplateResultItem[];
}

export interface CredentialCreate {
  username: string;
  password: string;
  description?: string;
}

export interface CredentialUpdate {
  username?: string;
  password?: string;
  description?: string;
}

// Import/Export Types
export interface ImportPreviewItem {
  row_number: number;
  data: Record<string, any>;
  status: "valid" | "warning" | "error";
  message?: string;
}

export interface ImportPreview {
  total_rows: number;
  valid_rows: number;
  warnings: number;
  errors: number;
  items: ImportPreviewItem[];
}

export interface ImportRequest {
  entity_type: "devices" | "subnets" | "users" | "locations" | "sectors" | "instalaciones" | "interfaces" | "switches" | "vlans" | "asset_types" | "network_levels";
  data: Record<string, any>[];
  merge_mode?: boolean;
  dry_run?: boolean;
}

export interface ImportResponse {
  success: boolean;
  message: string;
  preview?: ImportPreview;
  imported_count?: number;
  errors?: string[];
}

export interface ExportRequest {
  entity_type: "devices" | "subnets" | "users" | "locations" | "sectors" | "instalaciones" | "interfaces" | "switches" | "vlans" | "asset_types" | "network_levels";
  format: "csv" | "json";
  filters?: Record<string, any>;
}

export interface ExportResponse {
  success: boolean;
  message: string;
  download_url?: string;
  filename?: string;
  record_count?: number;
}

// Audit Log Types
export interface AuditLog {
  id: number;
  user_id: number | null;
  username: string | null;
  action: string;
  resource_type: string;
  resource_id: number | null;
  resource_name: string | null;
  details: Record<string, any> | null;
  ip_address: string | null;
  user_agent: string | null;
  http_method: string | null;
  endpoint: string | null;
  status_code: number | null;
  created_at: string;
}

// Subnet IP Info Types
export interface SubnetIPInfo {
  subnet_id: number;
  subnet_cidr: string;
  total_ips: number;
  used_ips: number;
  free_ips: number;
  usage_percentage: number;
}

export interface FreeIP {
  ip: string;
  available: boolean;
}

export interface IPValidationResponse {
  ip_address: string;
  valid: boolean;
  in_subnet: boolean;
  available: boolean;
  message: string;
}

// Ping Types
export interface PingResult {
  ip: string;
  online: boolean;
  latency_ms: number | null;
  error: string | null;
}

export interface DevicePingResult {
  device_id: number;
  device_name: string;
  ip_address: string;
  online: boolean;
  latency_ms: number | null;
  error: string | null;
}

// Port Scan Types
export type PortState = "open" | "closed" | "filtered";

export interface PortScanEntry {
  port: number;
  state: PortState;
}

export interface PortScanResponse {
  device_id: number;
  ip_address: string;
  collector_name: string;
  results: PortScanEntry[];
  /** Si algún puerto no se pudo probar */
  error: string | null;
}

// Network Scan Types
export interface NetworkScanResult {
  ip: string;
  online: boolean;
  latency_ms: number | null;
  is_registered: boolean;
  device_id: number | null;
  device_name: string | null;
}

export interface NetworkScanResponse {
  subnet_id: number;
  subnet_cidr: string;
  scanned_ips: number;
  online_count: number;
  offline_count: number;
  registered_count: number;
  new_count: number;
  /** null: escaneó el servidor */
  collector_name: string | null;
  results: NetworkScanResult[];
}

export interface QuickAddDeviceRequest {
  ip_address: string;
  name: string;
  subnet_id: number;
  hostname?: string;
  asset_type?: number;
}

// Permission & Role Types
export interface Permission {
  id: number;
  name: string;
  description: string | null;
  category: string | null;
}

export interface Role {
  id: number;
  name: string;
  description: string | null;
  is_system: number;
  require_two_factor: boolean;
  permissions: Permission[];
  created_at: string;
}

export interface RoleCreate {
  name: string;
  description?: string;
  require_two_factor?: boolean;
  permission_ids: number[];
}

export interface RoleUpdate {
  name?: string;
  description?: string;
  require_two_factor?: boolean;
  permission_ids?: number[];
}

export interface UserWithRoles {
  id: number;
  username: string;
  email: string;
  is_active: boolean;
  is_admin: boolean;
  created_at: string;
  roles: Role[];
}

export interface UserPermissions {
  user_id: number;
  username: string;
  permissions: string[];
}

export interface UserLocationAssign {
  location_ids: number[];
}

export interface UserWithLocations {
  id: number;
  username: string;
  email: string;
  is_active: boolean;
  is_admin: boolean;
  locations: Location[];
}

export interface MyPermissions {
  user_id: number;
  username: string;
  is_admin: boolean;
  permissions: string[];
}

// Switch Types
export interface Switch {
  id: number;
  name: string;
  ip_address: string | null;
  model: string | null;
  location_id: number | null;
  description: string | null;
  created_at: string;
  location_name: string | null;
  ports_count: number;
}

export interface SwitchCreate {
  name: string;
  ip_address?: string | null;
  model?: string | null;
  location_id?: number | null;
  description?: string | null;
}

export interface SwitchUpdate {
  name?: string;
  ip_address?: string | null;
  model?: string | null;
  location_id?: number | null;
  description?: string | null;
}

// VLAN Types
export interface Vlan {
  id: number;
  vlan_number: number;
  name: string;
  subnet_id: number | null;
  description: string | null;
  created_at: string;
  subnet_name: string | null;
}

export interface VlanCreate {
  vlan_number: number;
  name: string;
  subnet_id?: number | null;
  description?: string | null;
}

export interface VlanUpdate {
  vlan_number?: number;
  name?: string;
  subnet_id?: number | null;
  description?: string | null;
}

// SwitchPort Types
export interface SwitchPort {
  id: number;
  switch_id: number;
  port_number: string;
  vlan_id: number | null;
  interface_id: number | null;
  description: string | null;
  created_at: string;
  switch_name: string | null;
  vlan_name: string | null;
  interface_name: string | null;
  interface_ip: string | null;
  device_id: number | null;
  device_name: string | null;
}

export interface SwitchPortCreate {
  port_number: string;
  vlan_id?: number | null;
  interface_id?: number | null;
  description?: string | null;
}

export interface SwitchPortUpdate {
  port_number?: string;
  vlan_id?: number | null;
  interface_id?: number | null;
  description?: string | null;
}

// Dashboard Types
export interface DashboardStats {
  total_devices: number;
  total_subnets: number;
  total_locations: number;
  total_users: number;
  total_switches: number;
  total_vlans: number;
  devices_online: number;
  devices_offline: number;
  devices_unknown: number;
  active_alerts: number;
}

export interface DevicesByLocation {
  location_id: number;
  location_name: string;
  count: number;
}

export interface DevicesByType {
  type_id: number;
  type_name: string;
  count: number;
}

export interface SubnetUsage {
  subnet_id: number;
  subnet_name: string;
  subnet_cidr: string;
  max_devices: number;
  current_devices: number;
  usage_percentage: number;
}

export interface DeviceStatusSummary {
  device_id: number;
  device_name: string;
  interface_id: number;
  interface_name: string;
  ip_address: string;
  status: string;
  last_check: string | null;
  latency_ms: number | null;
}

export interface RecentActivity {
  id: number;
  action: string;
  resource_type: string;
  resource_name: string | null;
  username: string | null;
  created_at: string;
}

export interface AlertSummary {
  id: number;
  title: string;
  severity: string;
  status: string;
  device_name: string;
  interface_name: string;
  ip_address: string;
  created_at: string;
}

export interface AvailabilityHistory {
  date: string;
  online_percentage: number;
  total_checks: number;
  online_checks: number;
}

// Search Types
export interface SearchResult {
  type: string;
  id: number;
  title: string;
  subtitle: string | null;
  url: string;
  match_field: string;
  match_value: string;
}

export interface SearchResponse {
  query: string;
  total: number;
  results: SearchResult[];
}

// Monitoring Types
export interface InterfaceStatus {
  interface_id: number;
  device_id: number;
  device_name: string;
  interface_name: string;
  ip_address: string;
  status: string;
  last_check: string | null;
  latency_ms: number | null;
  measured_by: string | null; // colector; null: el servidor
}

export interface MonitoringStatusResponse {
  total_interfaces: number;
  online: number;
  offline: number;
  unknown: number;
  interfaces: InterfaceStatus[];
}

export interface StatusHistoryEntry {
  id: number;
  status: string;
  latency_ms: number | null;
  checked_at: string;
}

export interface InterfaceHistoryResponse {
  interface_id: number;
  device_name: string;
  interface_name: string;
  ip_address: string;
  history: StatusHistoryEntry[];
  uptime_percentage: number;
}

export interface MonitoringConfig {
  id: number;
  enabled: boolean;
  ping_interval_seconds: number;
  ping_timeout_seconds: number;
  ping_count: number;
  history_retention_days: number;
}

export interface MonitoringConfigUpdate {
  enabled?: boolean;
  ping_interval_seconds?: number;
  ping_timeout_seconds?: number;
  ping_count?: number;
  history_retention_days?: number;
}

// Alert Types
export interface AlertResponse {
  id: number;
  interface_id: number | null; // null en las alertas de colector
  collector_id: number | null;
  device_id: number | null;
  device_name: string;
  interface_name: string;
  ip_address: string;
  title: string;
  message: string | null;
  severity: string;
  status: string;
  acknowledged_by: number | null;
  acknowledged_by_name: string | null;
  acknowledged_at: string | null;
  resolved_by: number | null;
  resolved_by_name: string | null;
  resolved_at: string | null;
  created_at: string;
}

export interface AlertConfigResponse {
  id: number;
  name: string;
  interface_id: number | null;
  device_name: string | null;
  interface_name: string | null;
  enabled: boolean;
  offline_threshold: number;
  severity: string;
  created_at: string;
}

export interface AlertConfigCreate {
  name: string;
  interface_id?: number | null;
  enabled?: boolean;
  offline_threshold?: number;
  severity?: string;
}

export interface AlertConfigUpdate {
  name?: string;
  interface_id?: number | null;
  enabled?: boolean;
  offline_threshold?: number;
  severity?: string;
}

// Device Note Types
export interface DeviceNote {
  id: number;
  device_id: number;
  user_id: number | null;
  username: string | null;
  content: string;
  created_at: string;
  updated_at: string | null;
}

export interface DeviceNoteCreate {
  content: string;
}

// Device History Types
export interface FieldChange {
  field: string;
  old_value: any;
  new_value: any;
}

export interface DeviceHistory {
  id: number;
  username: string | null;
  action: string;
  changes: FieldChange[];
  details: Record<string, any> | null;
  created_at: string;
}

// IPAM Types
export interface IPAMEntry {
  ip: string;
  status: "used" | "free" | "gateway" | "network" | "broadcast";
  online?: boolean | null;
  latency_ms?: number | null;
  device_name: string | null;
  device_id: number | null;
  interface_name: string | null;
  mac_address: string | null;
}

export interface IPAMResponse {
  subnet_id: number;
  subnet_cidr: string;
  subnet_name: string;
  total_ips: number;
  used_ips: number;
  free_ips: number;
  usage_percentage: number;
  entries: IPAMEntry[];
}

// Colectores: equipos en cada planta que hacen los pings
export type CollectorCoverage = "location" | "location_backup" | "subnets";

export interface AssignedSubnet {
  subnet_id: number;
  is_backup: boolean;
}

export interface Collector {
  id: number;
  name: string;
  location_id: number | null;
  location_name: string | null;
  status: "pending" | "connected" | "disconnected" | "no_route"; // no_route: cayó su relay
  last_seen_at: string | null;
  version: string | null;
  platform: string | null;
  /** Equipo donde corre; lo informan desde la 0.5 */
  hostname: string | null;
  os: string | null;
  ip_addresses: string[];
  denied_count: number; // equipos fuera de las redes que tiene permitidas
  last_error: string | null;
  coverage: CollectorCoverage;
  subnets: (AssignedSubnet & { name: string; cidr: string })[];
  target_count: number; // equipos que mide ahora
  relay_address: string | null; // dónde escucha a otros colectores, si es relay
  relays: CollectorRelay[]; // por los que puede salir
  paused: boolean; // no mide ni escanea, aunque esté conectado
  relay_paused: boolean; // no deja salir a otros por él
}

export interface CollectorRelay {
  id: number;
  name: string;
  reference: string | null; // para --via; null: falta activarlo en ese equipo
  in_use: boolean;
}

export interface CollectorInput {
  name: string;
  location_id: number;
  coverage: CollectorCoverage;
  subnets: AssignedSubnet[]; // solo con coverage "subnets"
  relay_ids: number[];
}

export interface CollectorWithCode extends Collector {
  enrollment_code: string; // se muestra una sola vez
  enrollment_expires_at: string;
}

// Webhook Types
export type WebhookEvent = "device.created" | "device.updated" | "device.deleted";

export interface WebhookConfig {
  id: number;
  name: string;
  url: string;
  events: WebhookEvent[];
  enabled: boolean;
  // El secreto nunca se devuelve: solo si hay uno configurado
  has_secret: boolean;
  created_at: string;
  updated_at: string;
}

export interface WebhookConfigCreate {
  name: string;
  url: string;
  events: WebhookEvent[];
  enabled: boolean;
  secret?: string | null;
}

export interface WebhookConfigUpdate {
  name?: string;
  url?: string;
  events?: WebhookEvent[];
  enabled?: boolean;
  // Sin el campo se conserva el secreto actual; "" o null lo borran
  secret?: string | null;
}

export interface WebhookBulkResult {
  total: number; // dispositivos
  webhooks: number; // webhooks habilitados suscriptos a device.created
  sent: number; // dispositivos que aceptaron todos los webhooks
  errors: number;
  unreachable: string[]; // webhooks abandonados por fallar seguido
}

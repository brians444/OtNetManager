from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, status, Query
from sqlalchemy.orm import Session
from sqlalchemy import func
from typing import List, Optional
from ..core.database import get_db
from ..schemas.schemas import (
  DeviceCreate, DeviceUpdate, DeviceResponse,
  DeviceBulkUpdateRequest, DeviceBulkUpdateResponse, DeviceBulkUpdateSkipped,
  DeviceBulkRenameRequest, DeviceBulkRenameResponse,
  DeviceInterfaceCreate, DeviceInterfaceUpdate, DeviceInterfaceResponse,
  CredentialCreate, CredentialUpdate, CredentialResponse,
  CredentialSafeResponse, CredentialRevealResponse,
  DevicePingResult, PingMultipleRequest,
  PortScanEntry, PortScanRequest, PortScanResponse
)
from ..crud.crud import get_devices, get_device, create_device, update_device, delete_device
from ..crud import crud
from ..core.deps import get_current_active_user, get_current_admin_user, get_allowed_location_ids, check_location_access, require_permission
from ..core.collectors import ping_from, responsible_or_error, scan_ports_from
from ..core.tenancy import encrypt_for_tenant, decrypt_for_tenant
from ..models.user import Credential, DeviceInterface
from ..models.audit_log import AuditLog
from ..utils.network import ping_host, ping_multiple_hosts, is_ip_in_subnet
from ..utils.webhooks import fire_event, device_to_payload

router = APIRouter()

def enrich_interface(interface, db: Session) -> dict:
  """Add subnet-derived fields to interface response"""
  interface_dict = {
    "id": interface.id,
    "device_id": interface.device_id,
    "name": interface.name,
    "ip_address": interface.ip_address,
    "mac_address": interface.mac_address,
    "subnet_id": interface.subnet_id,
    "is_primary": interface.is_primary,
    "description": interface.description,
    "created_at": interface.created_at,
    "subnet_name": None,
    "subnet_netmask": None,
    "subnet_gateway": None,
    "subnet_network_level_name": None,
  }

  if interface.subnet_id:
    subnet = crud.get_subnet(db, interface.subnet_id)
    if subnet:
      interface_dict["subnet_name"] = subnet.name
      interface_dict["subnet_netmask"] = subnet.netmask
      interface_dict["subnet_gateway"] = subnet.default_gateway
      if subnet.network_level_id:
        nl = crud.get_network_level(db, subnet.network_level_id)
        if nl:
          interface_dict["subnet_network_level_name"] = nl.name

  return interface_dict


def enrich_device(device, db: Session) -> dict:
  """Add related names to device response"""
  # Get credentials for this device
  credentials = db.query(Credential).filter(Credential.device_id == device.id).all()

  # Get interfaces for this device
  interfaces = crud.get_device_interfaces(db, device.id)
  enriched_interfaces = [enrich_interface(iface, db) for iface in interfaces]

  # Find primary interface
  primary_interface = next((i for i in enriched_interfaces if i["is_primary"]), None)
  if not primary_interface and enriched_interfaces:
    primary_interface = enriched_interfaces[0]  # Fallback to first

  # Derive network_level_name from primary interface's subnet
  network_level_name = None
  if primary_interface and primary_interface.get("subnet_network_level_name"):
    network_level_name = primary_interface["subnet_network_level_name"]

  device_dict = {
    "id": device.id,
    "name": device.name,
    "hostname": device.hostname,
    "location_id": device.location_id,
    "sector_id": device.sector_id,
    "instalacion_id": device.instalacion_id,
    "detail": device.detail,
    "model": device.model,
    "brand": device.brand,
    "part_number": device.part_number,
    "asset_type": device.asset_type,
    "monitoring_enabled": device.monitoring_enabled,
    "created_by": device.created_by,
    "created_at": device.created_at,
    "is_public": device.is_public,
    "access_level": device.access_level,
    "credentials": credentials,
    "interfaces": enriched_interfaces,
    "asset_type_name": None,
    "network_level_name": network_level_name,
    "location_name": None,
    "sector_name": None,
    "instalacion_name": None,
    # Computed from primary interface
    "primary_ip": primary_interface["ip_address"] if primary_interface else None,
    "primary_mac": primary_interface["mac_address"] if primary_interface else None,
    "primary_subnet_name": primary_interface["subnet_name"] if primary_interface else None,
  }

  if device.asset_type:
    asset_type = crud.get_asset_type(db, device.asset_type)
    if asset_type:
      device_dict["asset_type_name"] = asset_type.name

  if device.location_id:
    location = crud.get_location(db, device.location_id)
    if location:
      device_dict["location_name"] = location.name

  if device.sector_id:
    sector = crud.get_sector(db, device.sector_id)
    if sector:
      device_dict["sector_name"] = sector.name

  if device.instalacion_id:
    instalacion = crud.get_instalacion(db, device.instalacion_id)
    if instalacion:
      device_dict["instalacion_name"] = instalacion.name

  return device_dict

@router.get("", response_model=List[DeviceResponse])
def get_device_list(
  skip: int = 0,
  limit: Optional[int] = Query(None, ge=1),
  db: Session = Depends(get_db),
  current_user = Depends(get_current_active_user)
):
  allowed_ids = get_allowed_location_ids(db, current_user)
  devices = get_devices(db, skip=skip, limit=limit, allowed_location_ids=allowed_ids)
  return [enrich_device(device, db) for device in devices]

@router.get("/{device_id}", response_model=DeviceResponse)
def read_device(
  device_id: int,
  db: Session = Depends(get_db),
  current_user = Depends(get_current_active_user)
):
  db_device = get_device(db, device_id=device_id)
  if db_device is None:
    raise HTTPException(status_code=404, detail="Device not found")
  allowed_ids = get_allowed_location_ids(db, current_user)
  if not check_location_access(allowed_ids, db_device.location_id):
    raise HTTPException(status_code=403, detail="No access to this location")
  return enrich_device(db_device, db)

@router.post("", response_model=DeviceResponse, status_code=status.HTTP_201_CREATED)
def create_new_device(
  device: DeviceCreate,
  background_tasks: BackgroundTasks,
  db: Session = Depends(get_db),
  current_user = Depends(require_permission("device_create"))
):
  allowed_ids = get_allowed_location_ids(db, current_user)
  if not check_location_access(allowed_ids, device.location_id):
    raise HTTPException(status_code=403, detail="No access to this location")
  db_device = create_device(db=db, device=device, user_id=current_user.id)
  payload = device_to_payload(db_device, db)
  background_tasks.add_task(fire_event, db, "device.created", payload)
  return enrich_device(db_device, db)

@router.patch("/bulk", response_model=DeviceBulkUpdateResponse)
def bulk_update_devices(
  payload: DeviceBulkUpdateRequest,
  background_tasks: BackgroundTasks,
  db: Session = Depends(get_db),
  current_user = Depends(require_permission("device_update"))
):
  """Aplica los mismos valores a varios dispositivos de una sola vez.
  Solo se actualizan los campos efectivamente enviados en el body (los
  omitidos quedan sin tocar); los IDs sin acceso o inexistentes se listan
  en 'skipped' en vez de hacer fallar toda la operacion."""
  update_fields = payload.model_dump(exclude_unset=True, exclude={"ids"})
  if not update_fields:
    raise HTTPException(status_code=400, detail="No se especifico ningun campo para actualizar")

  allowed_ids = get_allowed_location_ids(db, current_user)
  if "location_id" in update_fields and not check_location_access(allowed_ids, update_fields["location_id"]):
    raise HTTPException(status_code=403, detail="No access to the target location")

  updated_ids = []
  skipped = []
  for device_id in payload.ids:
    existing = get_device(db, device_id=device_id)
    if existing is None:
      skipped.append(DeviceBulkUpdateSkipped(id=device_id, reason="No encontrado"))
      continue
    if not check_location_access(allowed_ids, existing.location_id):
      skipped.append(DeviceBulkUpdateSkipped(id=device_id, reason="Sin acceso a la ubicacion actual"))
      continue

    if "location_id" in update_fields and update_fields["location_id"] != existing.location_id:
      taken_ip = crud.find_ip_conflict_after_move(db, existing, update_fields["location_id"])
      if taken_ip:
        skipped.append(DeviceBulkUpdateSkipped(id=device_id, reason=f"La IP {taken_ip} ya esta en uso en esa ubicacion"))
        continue

    for field, value in update_fields.items():
      setattr(existing, field, value)
    db.commit()
    db.refresh(existing)
    updated_ids.append(device_id)

    webhook_payload = device_to_payload(existing, db)
    background_tasks.add_task(fire_event, db, "device.updated", webhook_payload)

  return DeviceBulkUpdateResponse(updated_count=len(updated_ids), updated_ids=updated_ids, skipped=skipped)

@router.patch("/bulk-rename", response_model=DeviceBulkRenameResponse)
def bulk_rename_devices(
  payload: DeviceBulkRenameRequest,
  background_tasks: BackgroundTasks,
  db: Session = Depends(get_db),
  current_user = Depends(require_permission("device_update"))
):
  """Aplica un nombre distinto por cada dispositivo (ej. resultado de un
  buscar/reemplazar o agregar prefijo/sufijo calculado en el frontend)."""
  allowed_ids = get_allowed_location_ids(db, current_user)

  updated_ids = []
  skipped = []
  for item in payload.items:
    existing = get_device(db, device_id=item.id)
    if existing is None:
      skipped.append(DeviceBulkUpdateSkipped(id=item.id, reason="No encontrado"))
      continue
    if not check_location_access(allowed_ids, existing.location_id):
      skipped.append(DeviceBulkUpdateSkipped(id=item.id, reason="Sin acceso a la ubicacion actual"))
      continue

    existing.name = item.name
    db.commit()
    db.refresh(existing)
    updated_ids.append(item.id)

    webhook_payload = device_to_payload(existing, db)
    background_tasks.add_task(fire_event, db, "device.updated", webhook_payload)

  return DeviceBulkRenameResponse(updated_count=len(updated_ids), updated_ids=updated_ids, skipped=skipped)

@router.put("/{device_id}", response_model=DeviceResponse)
def update_existing_device(
  device_id: int,
  device: DeviceUpdate,
  background_tasks: BackgroundTasks,
  db: Session = Depends(get_db),
  current_user = Depends(require_permission("device_update"))
):
  existing = get_device(db, device_id=device_id)
  if existing is None:
    raise HTTPException(status_code=404, detail="Device not found")
  allowed_ids = get_allowed_location_ids(db, current_user)
  if not check_location_access(allowed_ids, existing.location_id):
    raise HTTPException(status_code=403, detail="No access to this location")
  provided = device.model_dump(exclude_unset=True)
  if "location_id" in provided and provided["location_id"] != existing.location_id:
    taken_ip = crud.find_ip_conflict_after_move(db, existing, provided["location_id"])
    if taken_ip:
      raise HTTPException(
        status_code=400, detail=f"La IP {taken_ip} ya esta en uso en esa ubicacion"
      )
  db_device = update_device(db, device_id=device_id, device=device)
  payload = device_to_payload(db_device, db)
  background_tasks.add_task(fire_event, db, "device.updated", payload)
  return enrich_device(db_device, db)

@router.delete("/{device_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_existing_device(
  device_id: int,
  background_tasks: BackgroundTasks,
  db: Session = Depends(get_db),
  current_user = Depends(require_permission("device_delete"))
):
  existing = get_device(db, device_id=device_id)
  if existing is None:
    raise HTTPException(status_code=404, detail="Device not found")
  allowed_ids = get_allowed_location_ids(db, current_user)
  if not check_location_access(allowed_ids, existing.location_id):
    raise HTTPException(status_code=403, detail="No access to this location")
  payload = device_to_payload(existing, db)
  delete_device(db, device_id=device_id)
  background_tasks.add_task(fire_event, db, "device.deleted", payload)
  return None

# ========== INTERFACES ==========

def _get_accessible_device(db: Session, device_id: int, current_user):
  """Dispositivo existente y dentro de las ubicaciones del usuario (404/403)."""
  db_device = get_device(db, device_id=device_id)
  if db_device is None:
    raise HTTPException(status_code=404, detail="Device not found")
  allowed_ids = get_allowed_location_ids(db, current_user)
  if not check_location_access(allowed_ids, db_device.location_id):
    raise HTTPException(status_code=403, detail="No access to this location")
  return db_device

def _check_ip_in_subnet(db: Session, ip_address, subnet_id) -> None:
  """Si la interfaz queda con IP y subred, la IP tiene que pertenecer a ella."""
  if not ip_address or not subnet_id:
    return
  subnet = crud.get_subnet(db, subnet_id)
  if subnet is None:
    raise HTTPException(status_code=404, detail="Subnet not found")
  if not is_ip_in_subnet(ip_address, subnet.subnet):
    raise HTTPException(
      status_code=400,
      detail=f"La IP {ip_address} no pertenece a la subred {subnet.name} ({subnet.subnet})"
    )

@router.get("/{device_id}/interfaces", response_model=List[DeviceInterfaceResponse])
def get_device_interfaces(
  device_id: int,
  db: Session = Depends(get_db),
  current_user = Depends(get_current_active_user)
):
  """Get all interfaces for a device"""
  _get_accessible_device(db, device_id, current_user)

  interfaces = crud.get_device_interfaces(db, device_id)
  return [enrich_interface(iface, db) for iface in interfaces]

@router.post("/{device_id}/interfaces", response_model=DeviceInterfaceResponse, status_code=status.HTTP_201_CREATED)
def create_device_interface(
  device_id: int,
  interface: DeviceInterfaceCreate,
  db: Session = Depends(get_db),
  current_user = Depends(require_permission("device_update"))
):
  """Add an interface to a device"""
  db_device = _get_accessible_device(db, device_id, current_user)
  _check_ip_in_subnet(db, interface.ip_address, interface.subnet_id)

  # Check if IP is already in use
  if interface.ip_address:
    existing = crud.get_interface_by_ip(db, interface.ip_address, db_device.location_id)
    if existing:
      raise HTTPException(status_code=400, detail="IP address already in use")

  # If this is the first interface or marked as primary, set it
  existing_interfaces = crud.get_device_interfaces(db, device_id)
  if not existing_interfaces or interface.is_primary:
    # Unset other primaries if this one is primary
    if interface.is_primary:
      for iface in existing_interfaces:
        if iface.is_primary:
          iface.is_primary = False
          db.commit()

  # If no interfaces exist, make this one primary
  if not existing_interfaces:
    interface_data = interface.model_dump()
    interface_data["is_primary"] = True
    from ..schemas.schemas import DeviceInterfaceCreate as DIC
    interface = DIC(**interface_data)

  db_interface = crud.create_device_interface(db, device_id, interface)
  return enrich_interface(db_interface, db)

@router.get("/{device_id}/interfaces/{interface_id}", response_model=DeviceInterfaceResponse)
def get_interface(
  device_id: int,
  interface_id: int,
  db: Session = Depends(get_db),
  current_user = Depends(get_current_active_user)
):
  """Get a specific interface"""
  _get_accessible_device(db, device_id, current_user)
  db_interface = crud.get_device_interface(db, interface_id)
  if db_interface is None or db_interface.device_id != device_id:
    raise HTTPException(status_code=404, detail="Interface not found")
  return enrich_interface(db_interface, db)

@router.put("/{device_id}/interfaces/{interface_id}", response_model=DeviceInterfaceResponse)
def update_interface(
  device_id: int,
  interface_id: int,
  interface: DeviceInterfaceUpdate,
  db: Session = Depends(get_db),
  current_user = Depends(require_permission("device_update"))
):
  """Update an interface"""
  db_device = _get_accessible_device(db, device_id, current_user)
  db_interface = crud.get_device_interface(db, interface_id)
  if db_interface is None or db_interface.device_id != device_id:
    raise HTTPException(status_code=404, detail="Interface not found")

  # Solo si cambia la IP o la subred: editar otro campo de una interfaz con
  # datos viejos inconsistentes (p.ej. importados) no debe quedar bloqueado.
  provided = interface.model_dump(exclude_unset=True)
  if "ip_address" in provided or "subnet_id" in provided:
    _check_ip_in_subnet(
      db,
      provided.get("ip_address", db_interface.ip_address),
      provided.get("subnet_id", db_interface.subnet_id),
    )

  # Check if new IP is already in use by another interface
  if interface.ip_address and interface.ip_address != db_interface.ip_address:
    existing = crud.get_interface_by_ip(db, interface.ip_address, db_device.location_id)
    if existing and existing.id != interface_id:
      raise HTTPException(status_code=400, detail="IP address already in use")

  # Handle primary flag
  if interface.is_primary:
    crud.set_primary_interface(db, device_id, interface_id)

  db_interface = crud.update_device_interface(db, interface_id, interface)
  return enrich_interface(db_interface, db)

@router.delete("/{device_id}/interfaces/{interface_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_interface(
  device_id: int,
  interface_id: int,
  db: Session = Depends(get_db),
  current_user = Depends(require_permission("device_update"))
):
  """Delete an interface"""
  _get_accessible_device(db, device_id, current_user)
  db_interface = crud.get_device_interface(db, interface_id)
  if db_interface is None or db_interface.device_id != device_id:
    raise HTTPException(status_code=404, detail="Interface not found")

  success = crud.delete_device_interface(db, interface_id)
  if not success:
    raise HTTPException(status_code=404, detail="Interface not found")
  return None

@router.post("/{device_id}/interfaces/{interface_id}/set-primary", response_model=DeviceInterfaceResponse)
def set_interface_as_primary(
  device_id: int,
  interface_id: int,
  db: Session = Depends(get_db),
  current_user = Depends(require_permission("device_update"))
):
  """Set an interface as the primary interface for the device"""
  _get_accessible_device(db, device_id, current_user)
  db_interface = crud.get_device_interface(db, interface_id)
  if db_interface is None or db_interface.device_id != device_id:
    raise HTTPException(status_code=404, detail="Interface not found")

  db_interface = crud.set_primary_interface(db, device_id, interface_id)
  return enrich_interface(db_interface, db)

# ========== CREDENTIALS ==========

@router.post("/{device_id}/credentials", response_model=CredentialSafeResponse, status_code=status.HTTP_201_CREATED)
def add_credential(
  device_id: int,
  credential: CredentialCreate,
  db: Session = Depends(get_db),
  current_user = Depends(require_permission("credential_manage"))
):
  """Add a credential to a device"""
  # Check device exists
  db_device = get_device(db, device_id=device_id)
  if db_device is None:
    raise HTTPException(status_code=404, detail="Device not found")

  # Check location access
  allowed_ids = get_allowed_location_ids(db, current_user)
  if not check_location_access(allowed_ids, db_device.location_id):
    raise HTTPException(status_code=403, detail="No access to this location")

  # Encrypt password before storing
  encrypted_password = encrypt_for_tenant(db, credential.password)

  db_credential = Credential(
    device_id=device_id,
    username=credential.username,
    password=encrypted_password,
    description=credential.description
  )
  db.add(db_credential)
  db.commit()
  db.refresh(db_credential)

  return db_credential

@router.get("/credentials/{credential_id}/reveal", response_model=CredentialRevealResponse)
def reveal_credential(
  credential_id: int,
  request: Request,
  db: Session = Depends(get_db),
  current_user = Depends(require_permission("credential_view"))
):
  """Reveal decrypted password for a credential (location-checked + audited)"""
  db_credential = db.query(Credential).filter(Credential.id == credential_id).first()
  if db_credential is None:
    raise HTTPException(status_code=404, detail="Credential not found")

  # Check location access via the parent device
  db_device = get_device(db, device_id=db_credential.device_id)
  if db_device is None:
    raise HTTPException(status_code=404, detail="Device not found")
  allowed_ids = get_allowed_location_ids(db, current_user)
  if not check_location_access(allowed_ids, db_device.location_id):
    raise HTTPException(status_code=403, detail="No access to this location")

  # Decrypt password
  try:
    decrypted_password = decrypt_for_tenant(db, db_credential.password)
  except Exception:
    raise HTTPException(status_code=500, detail="No se pudo descifrar la credencial")

  # Manual audit (middleware doesn't capture GETs)
  audit = AuditLog(
    user_id=current_user.id,
    username=current_user.username,
    action="REVEAL",
    resource_type="credential",
    resource_id=db_credential.id,
    resource_name=f"{db_credential.username}@{db_device.name}",
    details={"device_id": db_device.id, "device_name": db_device.name},
    ip_address=request.client.host if request.client else None,
    user_agent=request.headers.get("user-agent"),
    http_method="GET",
    endpoint=str(request.url.path),
    status_code=200,
  )
  db.add(audit)
  db.commit()

  return {
    "id": db_credential.id,
    "username": db_credential.username,
    "password": decrypted_password,
  }

@router.delete("/credentials/{credential_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_credential(
  credential_id: int,
  db: Session = Depends(get_db),
  current_user = Depends(require_permission("credential_manage"))
):
  """Delete a credential"""
  db_credential = db.query(Credential).filter(Credential.id == credential_id).first()
  if db_credential is None:
    raise HTTPException(status_code=404, detail="Credential not found")

  # Check location access via the parent device
  db_device = get_device(db, device_id=db_credential.device_id)
  if db_device is None:
    raise HTTPException(status_code=404, detail="Device not found")
  allowed_ids = get_allowed_location_ids(db, current_user)
  if not check_location_access(allowed_ids, db_device.location_id):
    raise HTTPException(status_code=403, detail="No access to this location")

  db.delete(db_credential)
  db.commit()
  return None

# ========== PING ==========

def _interface_with_ip(db: Session, device_id: int, interface_id: Optional[int]) -> DeviceInterface:
  """La interfaz indicada, o la principal, o la primera. Error si no tiene IP."""
  if interface_id:
    db_interface = crud.get_device_interface(db, interface_id)
    if db_interface is None or db_interface.device_id != device_id:
      raise HTTPException(status_code=404, detail="Interface not found")
  else:
    db_interface = crud.get_primary_interface(db, device_id)
    if not db_interface:
      interfaces = crud.get_device_interfaces(db, device_id)
      db_interface = interfaces[0] if interfaces else None

  if not db_interface or not db_interface.ip_address:
    raise HTTPException(status_code=400, detail="Device has no IP address")
  return db_interface


@router.get("/{device_id}/ping", response_model=DevicePingResult)
def ping_device(
  device_id: int,
  interface_id: int = None,
  db: Session = Depends(get_db),
  current_user = Depends(get_current_active_user)
):
  """Ping a device (uses primary interface by default, or specific interface if provided)"""
  db_device = get_device(db, device_id=device_id)
  if db_device is None:
    raise HTTPException(status_code=404, detail="Device not found")

  db_interface = _interface_with_ip(db, device_id, interface_id)
  collector = responsible_or_error(
    db, db_device.location_id, db_interface.subnet_id, db_interface.ip_address)
  if collector is not None:
    [result] = ping_from(db, collector, [db_interface.ip_address], current_user.username)
  else:
    result = ping_host(db_interface.ip_address, timeout=2)

  return DevicePingResult(
    device_id=db_device.id,
    device_name=db_device.name,
    ip_address=db_interface.ip_address,
    online=result["online"],
    latency_ms=result["latency_ms"],
    error=result["error"]
  )

@router.post("/{device_id}/ports", response_model=PortScanResponse)
def scan_device_ports(
  device_id: int,
  body: PortScanRequest,
  db: Session = Depends(get_db),
  current_user = Depends(get_current_admin_user)
):
  """Estado de puertos TCP (admin only). Lo hace siempre un colector: desde el
  servidor, el administrador de un tenant podria explorar la red del servidor."""
  db_device = get_device(db, device_id=device_id)
  if db_device is None:
    raise HTTPException(status_code=404, detail="Device not found")
  db_interface = _interface_with_ip(db, device_id, body.interface_id)
  ip = db_interface.ip_address
  collector = responsible_or_error(db, db_device.location_id, db_interface.subnet_id, ip)
  if collector is None:
    raise HTTPException(
      status_code=409,
      detail="El escaneo de puertos necesita un colector en la ubicación del equipo")
  collector_name = collector.name

  states, error = scan_ports_from(
    db, collector, ip, list(dict.fromkeys(body.ports)), current_user.username)
  return PortScanResponse(
    device_id=device_id, ip_address=ip, collector_name=collector_name, error=error,
    results=[PortScanEntry(port=port, state=states[port]) for port in sorted(states)],
  )

@router.post("/ping-multiple", response_model=List[DevicePingResult])
def ping_multiple_devices(
  body: PingMultipleRequest,
  db: Session = Depends(get_db),
  current_user = Depends(require_permission("network_ping"))
):
  """Ping multiple devices (uses primary interface for each)"""
  devices_to_ping = []
  for device_id in body.device_ids:
    db_device = get_device(db, device_id=device_id)
    if db_device:
      # Get primary interface
      primary = crud.get_primary_interface(db, device_id)
      if not primary:
        interfaces = crud.get_device_interfaces(db, device_id)
        primary = interfaces[0] if interfaces else None
      if primary and primary.ip_address:
        devices_to_ping.append((db_device, primary))

  requested_by = current_user.username
  # Por quien los mide: dos plantas pueden repetir la misma IP
  groups = {}
  for device, interface in devices_to_ping:
    try:
      collector = responsible_or_error(
        db, device.location_id, interface.subnet_id, interface.ip_address)
    except HTTPException:
      continue  # nadie lo puede medir: se omite, no es lo mismo que caido
    groups.setdefault(collector and collector.id, (collector, []))[1].append((device, interface))

  results = []
  for collector, members in groups.values():
    ips = list(dict.fromkeys(interface.ip_address for _, interface in members))
    if collector is None:
      ping_results = ping_multiple_hosts(ips, max_workers=20, timeout=2)
    else:
      try:
        ping_results = ping_from(db, collector, ips, requested_by)
      except HTTPException:
        continue
    ip_to_result = {r["ip"]: r for r in ping_results}
    for device, interface in members:
      pr = ip_to_result.get(interface.ip_address)
      if pr is None:
        continue
      results.append(DevicePingResult(
        device_id=device.id,
        device_name=device.name,
        ip_address=interface.ip_address,
        online=pr["online"],
        latency_ms=pr["latency_ms"],
        error=pr["error"]
      ))

  return results

import ipaddress
from fastapi import APIRouter, Depends, HTTPException, status, Query, Query
from sqlalchemy.orm import Session
from typing import List, Optional
from ..core.database import get_db
from ..schemas.schemas import (
  SubnetCreate, SubnetUpdate, SubnetResponse,
  SubnetIPInfo, FreeIPResponse, IPValidationRequest, IPValidationResponse,
  IPAMEntry, IPAMResponse
)
from ..crud.crud import (
  get_subnets, get_subnet, create_subnet, update_subnet, delete_subnet,
  get_subnets_by_location, get_location, get_network_level
)
from ..core.collectors import ping_from, responsible_or_error
from ..core.deps import get_current_active_user, get_allowed_location_ids, check_location_access, require_permission
from ..models.user import DeviceInterface, Device
from ..utils.network import (
  get_used_ips_in_subnet, get_free_ips_in_subnet, is_ip_in_subnet,
  ping_multiple_hosts, get_used_ips_by_subnet, compute_subnet_capacity,
  get_reserved_ips,
)

router = APIRouter()

def enrich_subnet(subnet, db: Session, usage: Optional[dict] = None) -> dict:
  """Add related names and live usage counters to subnet response.

  current_devices se calcula desde las interfaces (la columna homonima nunca
  se mantuvo y quedaba siempre en 0). `usage` es el resultado de
  get_used_ips_by_subnet; si no se pasa, se consulta solo esta subred."""
  if usage is None:
    usage = get_used_ips_by_subnet(db, [subnet.id])
  subnet_usage = usage.get(subnet.id, {"ips": set(), "devices": set()})
  capacity = compute_subnet_capacity(
    subnet.subnet, subnet.default_gateway, subnet_usage["ips"]
  )
  subnet_dict = {
    "id": subnet.id,
    "name": subnet.name,
    "location_id": subnet.location_id,
    "network_level_id": subnet.network_level_id,
    "subnet": subnet.subnet,
    "default_gateway": subnet.default_gateway,
    "netmask": subnet.netmask,
    "max_devices": subnet.max_devices,
    "current_devices": len(subnet_usage["devices"]),
    "usable_ips": capacity["usable_ips"],
    "used_ips": capacity["used_ips"],
    "free_ips": capacity["free_ips"],
    "created_at": subnet.created_at,
    "location_name": None,
    "network_level_name": None,
  }
  if subnet.location_id:
    location = get_location(db, location_id=subnet.location_id)
    if location:
      subnet_dict["location_name"] = location.name
  if subnet.network_level_id:
    nl = get_network_level(db, network_level_id=subnet.network_level_id)
    if nl:
      subnet_dict["network_level_name"] = nl.name
  return subnet_dict

@router.get("/by-location/{location_id}", response_model=List[SubnetResponse])
def get_subnets_by_location_endpoint(
  location_id: int,
  db: Session = Depends(get_db),
  current_user = Depends(get_current_active_user)
):
  """Get subnets filtered by location"""
  allowed_ids = get_allowed_location_ids(db, current_user)
  if not check_location_access(allowed_ids, location_id):
    raise HTTPException(status_code=403, detail="No access to this location")
  subnets = get_subnets_by_location(db, location_id=location_id)
  usage = get_used_ips_by_subnet(db, [s.id for s in subnets])
  return [enrich_subnet(s, db, usage) for s in subnets]

@router.get("", response_model=List[SubnetResponse])
def get_subnet_list(
  skip: int = 0,
  limit: Optional[int] = Query(None, ge=1),
  db: Session = Depends(get_db),
  current_user = Depends(get_current_active_user)
):
  allowed_ids = get_allowed_location_ids(db, current_user)
  subnets = get_subnets(db, skip=skip, limit=limit, allowed_location_ids=allowed_ids)
  usage = get_used_ips_by_subnet(db, [s.id for s in subnets])
  return [enrich_subnet(s, db, usage) for s in subnets]

@router.get("/{subnet_id}", response_model=SubnetResponse)
def read_subnet(
  subnet_id: int,
  db: Session = Depends(get_db),
  current_user = Depends(get_current_active_user)
):
  db_subnet = get_subnet(db, subnet_id=subnet_id)
  if db_subnet is None:
    raise HTTPException(status_code=404, detail="Subnet not found")
  allowed_ids = get_allowed_location_ids(db, current_user)
  if not check_location_access(allowed_ids, db_subnet.location_id):
    raise HTTPException(status_code=403, detail="No access to this location")
  return enrich_subnet(db_subnet, db)

@router.post("", response_model=SubnetResponse, status_code=status.HTTP_201_CREATED)
def create_new_subnet(
  subnet: SubnetCreate,
  db: Session = Depends(get_db),
  current_user = Depends(require_permission("subnet_create"))
):
  allowed_ids = get_allowed_location_ids(db, current_user)
  if not check_location_access(allowed_ids, subnet.location_id):
    raise HTTPException(status_code=403, detail="No access to this location")
  db_subnet = create_subnet(db=db, subnet=subnet)
  return enrich_subnet(db_subnet, db)

@router.put("/{subnet_id}", response_model=SubnetResponse)
def update_existing_subnet(
  subnet_id: int,
  subnet: SubnetUpdate,
  db: Session = Depends(get_db),
  current_user = Depends(require_permission("subnet_update"))
):
  existing = get_subnet(db, subnet_id=subnet_id)
  if existing is None:
    raise HTTPException(status_code=404, detail="Subnet not found")
  allowed_ids = get_allowed_location_ids(db, current_user)
  if not check_location_access(allowed_ids, existing.location_id):
    raise HTTPException(status_code=403, detail="No access to this location")
  db_subnet = update_subnet(db, subnet_id=subnet_id, subnet=subnet)
  return enrich_subnet(db_subnet, db)

@router.delete("/{subnet_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_existing_subnet(
  subnet_id: int,
  db: Session = Depends(get_db),
  current_user = Depends(require_permission("subnet_delete"))
):
  existing = get_subnet(db, subnet_id=subnet_id)
  if existing is None:
    raise HTTPException(status_code=404, detail="Subnet not found")
  allowed_ids = get_allowed_location_ids(db, current_user)
  if not check_location_access(allowed_ids, existing.location_id):
    raise HTTPException(status_code=403, detail="No access to this location")
  delete_subnet(db, subnet_id=subnet_id)
  return None

@router.get("/{subnet_id}/ip-info", response_model=SubnetIPInfo)
def get_subnet_ip_info(
  subnet_id: int,
  db: Session = Depends(get_db),
  current_user = Depends(get_current_active_user)
):
  """Get IP usage info for a subnet"""
  db_subnet = get_subnet(db, subnet_id=subnet_id)
  if db_subnet is None:
    raise HTTPException(status_code=404, detail="Subnet not found")

  used_ips = get_used_ips_in_subnet(db, subnet_id)
  capacity = compute_subnet_capacity(
    db_subnet.subnet, db_subnet.default_gateway, used_ips
  )
  total = capacity["usable_ips"]
  used = capacity["used_ips"]
  free = capacity["free_ips"]
  usage_pct = round((used / total * 100), 2) if total > 0 else 0

  return SubnetIPInfo(
    subnet_id=subnet_id,
    subnet_cidr=db_subnet.subnet,
    total_ips=total,
    used_ips=used,
    free_ips=free,
    usage_percentage=usage_pct
  )

@router.get("/{subnet_id}/free-ips", response_model=List[FreeIPResponse])
def get_subnet_free_ips(
  subnet_id: int,
  limit: int = Query(50, ge=0, description="0 = sin limite, devuelve todas las IPs libres"),
  db: Session = Depends(get_db),
  current_user = Depends(get_current_active_user)
):
  """Get list of free IPs in a subnet. limit=0 devuelve todas las disponibles."""
  db_subnet = get_subnet(db, subnet_id=subnet_id)
  if db_subnet is None:
    raise HTTPException(status_code=404, detail="Subnet not found")

  free_ips = get_free_ips_in_subnet(
    db, subnet_id, db_subnet.subnet, limit=limit,
    gateway=db_subnet.default_gateway,
  )
  return [FreeIPResponse(ip=ip, available=True) for ip in free_ips]

@router.post("/{subnet_id}/validate-ip", response_model=IPValidationResponse)
def validate_ip_in_subnet(
  subnet_id: int,
  body: IPValidationRequest,
  db: Session = Depends(get_db),
  current_user = Depends(get_current_active_user)
):
  """Validate if an IP is available in a subnet"""
  db_subnet = get_subnet(db, subnet_id=subnet_id)
  if db_subnet is None:
    raise HTTPException(status_code=404, detail="Subnet not found")

  ip = body.ip_address
  in_subnet = is_ip_in_subnet(ip, db_subnet.subnet)

  if not in_subnet:
    return IPValidationResponse(
      ip_address=ip, valid=False, in_subnet=False, available=False,
      message=f"La IP {ip} no pertenece a la subred {db_subnet.subnet}"
    )

  if ip in get_reserved_ips(db_subnet.subnet, db_subnet.default_gateway):
    return IPValidationResponse(
      ip_address=ip, valid=True, in_subnet=True, available=False,
      message=f"La IP {ip} está reservada (red, broadcast o gateway)"
    )

  used_ips = get_used_ips_in_subnet(db, subnet_id)
  available = ip not in used_ips

  if not available:
    return IPValidationResponse(
      ip_address=ip, valid=True, in_subnet=True, available=False,
      message=f"La IP {ip} ya está en uso"
    )

  return IPValidationResponse(
    ip_address=ip, valid=True, in_subnet=True, available=True,
    message=f"La IP {ip} está disponible"
  )

@router.get("/{subnet_id}/ipam", response_model=IPAMResponse)
def get_subnet_ipam(
  subnet_id: int,
  db: Session = Depends(get_db),
  current_user = Depends(get_current_active_user)
):
  """Get full IPAM view for a subnet with all IPs and their status"""
  db_subnet = get_subnet(db, subnet_id=subnet_id)
  if db_subnet is None:
    raise HTTPException(status_code=404, detail="Subnet not found")

  cidr = db_subnet.subnet
  try:
    network = ipaddress.ip_network(cidr, strict=False)
  except ValueError:
    raise HTTPException(status_code=400, detail="Invalid subnet CIDR")

  network_addr = str(network.network_address)
  broadcast_addr = str(network.broadcast_address)
  gateway = db_subnet.default_gateway

  # Get used IPs with device/interface info via JOIN
  used_interfaces = (
    db.query(DeviceInterface, Device)
    .join(Device, DeviceInterface.device_id == Device.id)
    .filter(
      DeviceInterface.subnet_id == subnet_id,
      DeviceInterface.ip_address.isnot(None)
    )
    .all()
  )
  used_map = {}
  for iface, device in used_interfaces:
    used_map[iface.ip_address] = {
      "device_name": device.name,
      "device_id": device.id,
      "interface_name": iface.name,
      "mac_address": iface.mac_address,
    }

  # Build entries for all IPs in the network
  entries = []
  all_hosts = list(network.hosts())

  for ip_obj in all_hosts:
    ip_str = str(ip_obj)
    if ip_str == gateway:
      entry_status = "gateway"
    elif ip_str in used_map:
      entry_status = "used"
    else:
      entry_status = "free"

    info = used_map.get(ip_str, {})
    entries.append(IPAMEntry(
      ip=ip_str,
      status=entry_status,
      device_name=info.get("device_name"),
      device_id=info.get("device_id"),
      interface_name=info.get("interface_name"),
      mac_address=info.get("mac_address"),
    ))

  # Add network and broadcast as special entries
  entries.insert(0, IPAMEntry(ip=network_addr, status="network"))
  entries.append(IPAMEntry(ip=broadcast_addr, status="broadcast"))

  total = len(all_hosts)
  used = len(used_map)
  free = total - used
  # Don't count gateway as used if it's not assigned to a device
  if gateway and gateway not in used_map:
    free -= 1
  usage_pct = round((used / total * 100), 2) if total > 0 else 0

  return IPAMResponse(
    subnet_id=subnet_id,
    subnet_cidr=cidr,
    subnet_name=db_subnet.name,
    total_ips=total,
    used_ips=used,
    free_ips=free,
    usage_percentage=usage_pct,
    entries=entries,
  )

@router.post("/{subnet_id}/ipam/ping", response_model=IPAMResponse)
def ping_subnet_ipam(
  subnet_id: int,
  db: Session = Depends(get_db),
  current_user = Depends(require_permission("network_ping"))
):
  """Ping all IPs in a subnet and return IPAM view with online status"""
  db_subnet = get_subnet(db, subnet_id=subnet_id)
  if db_subnet is None:
    raise HTTPException(status_code=404, detail="Subnet not found")

  collector = responsible_or_error(db, db_subnet.location_id, subnet_id)

  cidr = db_subnet.subnet
  try:
    network = ipaddress.ip_network(cidr, strict=False)
  except ValueError:
    raise HTTPException(status_code=400, detail="Invalid subnet CIDR")

  network_addr = str(network.network_address)
  broadcast_addr = str(network.broadcast_address)
  gateway = db_subnet.default_gateway

  # Get used IPs with device/interface info via JOIN
  used_interfaces = (
    db.query(DeviceInterface, Device)
    .join(Device, DeviceInterface.device_id == Device.id)
    .filter(
      DeviceInterface.subnet_id == subnet_id,
      DeviceInterface.ip_address.isnot(None)
    )
    .all()
  )
  used_map = {}
  for iface, device in used_interfaces:
    used_map[iface.ip_address] = {
      "device_name": device.name,
      "device_id": device.id,
      "interface_name": iface.name,
      "mac_address": iface.mac_address,
    }

  # Get all host IPs and ping them
  all_hosts = list(network.hosts())
  all_host_strs = [str(ip) for ip in all_hosts]
  if collector is not None:
    ping_results = ping_from(db, collector, all_host_strs, current_user.username)
  else:
    ping_results = ping_multiple_hosts(all_host_strs, max_workers=20, timeout=2)
  ping_map = {pr["ip"]: pr for pr in ping_results}

  # Build entries
  entries = []
  for ip_obj in all_hosts:
    ip_str = str(ip_obj)
    if ip_str == gateway:
      entry_status = "gateway"
    elif ip_str in used_map:
      entry_status = "used"
    else:
      entry_status = "free"

    info = used_map.get(ip_str, {})
    pr = ping_map.get(ip_str, {})
    entries.append(IPAMEntry(
      ip=ip_str,
      status=entry_status,
      online=pr.get("online"),
      latency_ms=pr.get("latency_ms"),
      device_name=info.get("device_name"),
      device_id=info.get("device_id"),
      interface_name=info.get("interface_name"),
      mac_address=info.get("mac_address"),
    ))

  entries.insert(0, IPAMEntry(ip=network_addr, status="network"))
  entries.append(IPAMEntry(ip=broadcast_addr, status="broadcast"))

  total = len(all_hosts)
  used = len(used_map)
  free = total - used
  if gateway and gateway not in used_map:
    free -= 1
  usage_pct = round((used / total * 100), 2) if total > 0 else 0

  return IPAMResponse(
    subnet_id=subnet_id,
    subnet_cidr=cidr,
    subnet_name=db_subnet.name,
    total_ips=total,
    used_ips=used,
    free_ips=free,
    usage_percentage=usage_pct,
    entries=entries,
  )
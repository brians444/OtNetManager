from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from typing import List

from ..core.collectors import ping_from, responsible_or_error
from ..core.database import get_db
from ..core.deps import get_current_admin_user, get_current_active_user
from ..crud.crud import get_interface_by_ip, get_subnet
from ..schemas.schemas import (
  NetworkScanResult, NetworkScanResponse, QuickAddDeviceRequest, DeviceResponse
)
from ..utils.network import (
  get_all_ips_in_subnet, get_used_ips_in_subnet,
  ping_multiple_hosts, is_ip_in_subnet, get_reserved_ips
)
from ..models.user import Device, DeviceInterface

router = APIRouter()

@router.post("/{subnet_id}/scan", response_model=NetworkScanResponse)
def scan_subnet(
  subnet_id: int,
  db: Session = Depends(get_db),
  current_user = Depends(get_current_admin_user)
):
  """Scan all IPs in a subnet (admin only)"""
  db_subnet = get_subnet(db, subnet_id=subnet_id)
  if db_subnet is None:
    raise HTTPException(status_code=404, detail="Subnet not found")

  collector = responsible_or_error(db, db_subnet.location_id, subnet_id)
  collector_name = collector.name if collector is not None else None

  all_ips = get_all_ips_in_subnet(db_subnet.subnet)
  used_ips = get_used_ips_in_subnet(db, subnet_id)

  # Get all device interfaces in this subnet for name lookup
  used_interfaces = (
    db.query(DeviceInterface, Device)
    .join(Device, DeviceInterface.device_id == Device.id)
    .filter(DeviceInterface.subnet_id == subnet_id, DeviceInterface.ip_address.isnot(None))
    .all()
  )
  ip_to_device = {iface.ip_address: device for iface, device in used_interfaces}

  # Ping all IPs
  if collector is not None:
    ping_results = ping_from(db, collector, all_ips, current_user.username)
  else:
    ping_results = ping_multiple_hosts(all_ips, max_workers=20, timeout=2)

  results = []
  online_count = 0
  offline_count = 0
  registered_count = 0
  new_count = 0

  for pr in ping_results:
    is_registered = pr["ip"] in ip_to_device
    device = ip_to_device.get(pr["ip"])

    result = NetworkScanResult(
      ip=pr["ip"],
      online=pr["online"],
      latency_ms=pr["latency_ms"],
      is_registered=is_registered,
      device_id=device.id if device else None,
      device_name=device.name if device else None
    )
    results.append(result)

    if pr["online"]:
      online_count += 1
      if not is_registered:
        new_count += 1
    else:
      offline_count += 1

    if is_registered:
      registered_count += 1

  return NetworkScanResponse(
    subnet_id=subnet_id,
    subnet_cidr=db_subnet.subnet,
    scanned_ips=len(ping_results),
    online_count=online_count,
    offline_count=offline_count,
    registered_count=registered_count,
    new_count=new_count,
    collector_name=collector_name,
    results=results
  )

@router.post("/quick-add", status_code=status.HTTP_201_CREATED)
def quick_add_device(
  body: QuickAddDeviceRequest,
  db: Session = Depends(get_db),
  current_user = Depends(get_current_admin_user)
):
  """Quickly add a discovered device from scan (admin only)"""
  # Verify subnet exists
  db_subnet = get_subnet(db, subnet_id=body.subnet_id)
  if db_subnet is None:
    raise HTTPException(status_code=404, detail="Subnet not found")

  if not is_ip_in_subnet(body.ip_address, db_subnet.subnet):
    raise HTTPException(
      status_code=400,
      detail=f"La IP {body.ip_address} no es valida o no pertenece a la subred {db_subnet.subnet}"
    )
  if body.ip_address in get_reserved_ips(db_subnet.subnet, db_subnet.default_gateway):
    raise HTTPException(
      status_code=400,
      detail=f"La IP {body.ip_address} esta reservada (red, broadcast o gateway)"
    )

  # Check if IP is already assigned in the same location
  existing = get_interface_by_ip(db, body.ip_address, db_subnet.location_id)
  if existing:
    device = db.query(Device).filter(Device.id == existing.device_id).first()
    raise HTTPException(
      status_code=400,
      detail=f"IP {body.ip_address} already assigned to device '{device.name if device else 'unknown'}'"
    )

  db_device = Device(
    name=body.name,
    hostname=body.hostname,
    asset_type=body.asset_type,
    location_id=db_subnet.location_id,
    created_by=current_user.id
  )
  db.add(db_device)
  db.flush()

  # Create the network interface for the device
  db_iface = DeviceInterface(
    device_id=db_device.id,
    name=body.interface_name,
    ip_address=body.ip_address,
    subnet_id=body.subnet_id,
    is_primary=True,
  )
  db.add(db_iface)
  db.commit()
  db.refresh(db_device)

  return {
    "id": db_device.id,
    "name": db_device.name,
    "ip_address": body.ip_address,
    "message": f"Dispositivo '{db_device.name}' creado exitosamente"
  }

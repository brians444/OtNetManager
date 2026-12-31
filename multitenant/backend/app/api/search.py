"""Global search API endpoint"""
from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session
from sqlalchemy import or_
from typing import List

from ..core.database import get_db
from ..core.deps import (
  get_current_user, get_allowed_location_ids, location_scope, scope_interfaces_query
)
from ..models.user import (
  User, Device, DeviceInterface, Subnet, Location, Sector, Instalacion, Switch, Vlan
)
from ..schemas.search import SearchResult, SearchResponse

router = APIRouter()


@router.get("", response_model=SearchResponse)
def global_search(
  q: str = Query(..., min_length=1, description="Search query"),
  limit: int = Query(20, ge=1, le=100, description="Max results per type"),
  db: Session = Depends(get_db),
  current_user: User = Depends(get_current_user)
):
  """
  Search across all entities: devices, interfaces, subnets, locations, sectors,
  instalaciones, switches, and VLANs.
  """
  search_term = f"%{q.lower()}%"
  results: List[SearchResult] = []
  # Mismo alcance que los listados de cada modulo. Las VLANs son un catalogo
  # global (su API no filtra por ubicacion), asi que no se restringen.
  allowed_ids = get_allowed_location_ids(db, current_user)

  def scoped(query, column):
    return query if allowed_ids is None else query.filter(location_scope(column, allowed_ids))

  # Search Devices
  devices = scoped(db.query(Device), Device.location_id).filter(
    or_(
      Device.name.ilike(search_term),
      Device.hostname.ilike(search_term),
      Device.detail.ilike(search_term),
      Device.model.ilike(search_term),
      Device.brand.ilike(search_term),
      Device.part_number.ilike(search_term)
    )
  ).limit(limit).all()

  for d in devices:
    match_field = "name"
    match_value = d.name
    if d.hostname and q.lower() in d.hostname.lower():
      match_field = "hostname"
      match_value = d.hostname
    elif d.part_number and q.lower() in d.part_number.lower():
      match_field = "part_number"
      match_value = d.part_number
    elif d.detail and q.lower() in d.detail.lower():
      match_field = "detail"
      match_value = d.detail[:50] + "..." if len(d.detail or "") > 50 else d.detail

    results.append(SearchResult(
      type="device",
      id=d.id,
      title=d.name,
      subtitle=f"{d.hostname or ''} - {d.model or 'Unknown model'}",
      url=f"/devices?id={d.id}",
      match_field=match_field,
      match_value=match_value or ""
    ))

  # Search Device Interfaces (by IP or MAC)
  interfaces = scope_interfaces_query(db.query(DeviceInterface), allowed_ids).filter(
    or_(
      DeviceInterface.ip_address.ilike(search_term),
      DeviceInterface.mac_address.ilike(search_term),
      DeviceInterface.name.ilike(search_term)
    )
  ).limit(limit).all()

  for i in interfaces:
    device = i.device
    match_field = "ip_address"
    match_value = i.ip_address or ""
    if i.mac_address and q.lower() in i.mac_address.lower():
      match_field = "mac_address"
      match_value = i.mac_address

    results.append(SearchResult(
      type="interface",
      id=i.id,
      title=f"{device.name} - {i.name}",
      subtitle=f"IP: {i.ip_address or 'N/A'} | MAC: {i.mac_address or 'N/A'}",
      url=f"/devices?id={device.id}",
      match_field=match_field,
      match_value=match_value
    ))

  # Search Subnets
  subnets = scoped(db.query(Subnet), Subnet.location_id).filter(
    or_(
      Subnet.name.ilike(search_term),
      Subnet.subnet.ilike(search_term),
    )
  ).limit(limit).all()

  for s in subnets:
    results.append(SearchResult(
      type="subnet",
      id=s.id,
      title=s.name,
      subtitle=f"CIDR: {s.subnet} | Gateway: {s.default_gateway or 'N/A'}",
      url=f"/subnets?id={s.id}",
      match_field="subnet" if q in (s.subnet or "") else "name",
      match_value=s.subnet if q in (s.subnet or "") else s.name
    ))

  # Search Locations
  loc_query = db.query(Location)
  if allowed_ids is not None:
    loc_query = loc_query.filter(Location.id.in_(allowed_ids))
  locations = loc_query.filter(
    or_(
      Location.name.ilike(search_term),
      Location.description.ilike(search_term)
    )
  ).limit(limit).all()

  for loc in locations:
    results.append(SearchResult(
      type="location",
      id=loc.id,
      title=loc.name,
      subtitle=loc.description or "Location",
      url=f"/locations-sectors?location={loc.id}",
      match_field="name",
      match_value=loc.name
    ))

  # Search Sectors (Locaciones)
  sectors = scoped(db.query(Sector), Sector.location_id).filter(
    or_(
      Sector.name.ilike(search_term),
      Sector.description.ilike(search_term)
    )
  ).limit(limit).all()

  for sec in sectors:
    location = sec.location
    results.append(SearchResult(
      type="sector",
      id=sec.id,
      title=sec.name,
      subtitle=f"Location: {location.name if location else 'N/A'}",
      url=f"/locations-sectors?sector={sec.id}",
      match_field="name",
      match_value=sec.name
    ))

  # Search Instalaciones
  inst_query = db.query(Instalacion)
  if allowed_ids is not None:
    inst_query = scoped(
      inst_query.join(Sector, Instalacion.locacion_id == Sector.id), Sector.location_id
    )
  instalaciones = inst_query.filter(
    or_(
      Instalacion.name.ilike(search_term),
      Instalacion.description.ilike(search_term)
    )
  ).limit(limit).all()

  for inst in instalaciones:
    locacion = inst.locacion
    results.append(SearchResult(
      type="instalacion",
      id=inst.id,
      title=inst.name,
      subtitle=f"Locación: {locacion.name if locacion else 'N/A'}",
      url=f"/locations-sectors?instalacion={inst.id}",
      match_field="name",
      match_value=inst.name
    ))

  # Search Switches
  switches = scoped(db.query(Switch), Switch.location_id).filter(
    or_(
      Switch.name.ilike(search_term),
      Switch.ip_address.ilike(search_term),
      Switch.model.ilike(search_term)
    )
  ).limit(limit).all()

  for sw in switches:
    results.append(SearchResult(
      type="switch",
      id=sw.id,
      title=sw.name,
      subtitle=f"IP: {sw.ip_address or 'N/A'} | Model: {sw.model or 'N/A'}",
      url=f"/switches-vlans?switch={sw.id}",
      match_field="ip_address" if sw.ip_address and q.lower() in sw.ip_address.lower() else "name",
      match_value=sw.ip_address if sw.ip_address and q.lower() in sw.ip_address.lower() else sw.name
    ))

  # Search VLANs
  vlans = db.query(Vlan).filter(
    or_(
      Vlan.name.ilike(search_term),
      Vlan.description.ilike(search_term)
    )
  ).limit(limit).all()

  for v in vlans:
    results.append(SearchResult(
      type="vlan",
      id=v.id,
      title=f"VLAN {v.vlan_number}: {v.name}",
      subtitle=v.description or "VLAN",
      url=f"/switches-vlans?vlan={v.id}",
      match_field="name",
      match_value=v.name
    ))

  return SearchResponse(
    query=q,
    total=len(results),
    results=results
  )

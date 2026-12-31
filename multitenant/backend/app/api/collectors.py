"""Administracion de los colectores del tenant."""
from datetime import datetime
from typing import List, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..core.collector_link import revoke
from ..core.collectors import CollectorsUnavailable, new_enrollment_code, relay_reference, targets_of
from ..core.coverage import Coverage, is_connected
from ..core.database import get_db
from ..core.deps import get_current_admin_user
from ..core.routes import RouteError, Routes, check_routes
from ..models.collector import (
  COVERS_LOCATION, COVERS_SUBNETS, Collector, CollectorRoute, CollectorSubnet,
)
from ..models.user import Location, Subnet
from ..schemas.types import UTCDatetime

router = APIRouter()


class AssignedSubnet(BaseModel):
  subnet_id: int
  is_backup: bool = False


CoverageKind = Literal["location", "location_backup", "subnets"]


class CollectorInput(BaseModel):
  name: str = Field(..., min_length=1, max_length=100)
  location_id: int
  coverage: CoverageKind = COVERS_LOCATION
  # Solo con coverage "subnets": tienen que ser de la misma ubicacion
  subnets: List[AssignedSubnet] = []
  # Colectores por los que puede salir si no llega al servidor
  relay_ids: List[int] = []


class PauseInput(BaseModel):
  """Lo que no viene queda como esta."""
  paused: Optional[bool] = None
  relay_paused: Optional[bool] = None


class AssignedSubnetResponse(AssignedSubnet):
  name: str
  cidr: str


class RelayResponse(BaseModel):
  id: int
  name: str
  # Para `--via` y `collector salida`; None si no esta activado en el equipo
  reference: Optional[str]
  in_use: bool


class CollectorResponse(BaseModel):
  id: int
  name: str
  location_id: Optional[int]
  location_name: Optional[str]
  status: str  # pending (sin alta), connected, disconnected, no_route (cayo su relay)
  last_seen_at: Optional[UTCDatetime]
  version: Optional[str]
  platform: Optional[str]
  hostname: Optional[str]
  os: Optional[str]
  ip_addresses: List[str]
  denied_count: int
  last_error: Optional[str]
  coverage: CoverageKind
  subnets: List[AssignedSubnetResponse]
  relay_address: Optional[str]
  relays: List[RelayResponse]
  paused: bool  # no mide ni escanea, aunque este conectado
  relay_paused: bool  # no deja salir a otros por el
  target_count: int  # interfaces que le toca medir ahora


class CollectorWithCode(CollectorResponse):
  """El codigo se muestra una sola vez: en la base queda solo su hash."""
  enrollment_code: str
  enrollment_expires_at: UTCDatetime


def _fields(db: Session, collector: Collector, coverage: Coverage, routes: Routes) -> dict:
  if collector.public_key is None:
    state = "pending"
  elif is_connected(collector):
    state = "connected"
  else:
    state = "no_route" if routes.without_route(collector) else "disconnected"
  return {
    "id": collector.id, "name": collector.name, "location_id": collector.location_id,
    "location_name": collector.location.name if collector.location else None,
    "status": state, "last_seen_at": collector.last_seen_at,
    "version": collector.version, "platform": collector.platform,
    "hostname": collector.hostname, "os": collector.os,
    "ip_addresses": collector.ip_addresses or [],
    "denied_count": collector.denied_count, "last_error": collector.last_error,
    "coverage": collector.coverage,
    "subnets": [
      {"subnet_id": a.subnet_id, "is_backup": a.is_backup,
       "name": a.subnet.name, "cidr": a.subnet.subnet}
      for a in collector.subnets
    ],
    "relay_address": collector.relay_address,
    "paused": collector.paused, "relay_paused": collector.relay_paused,
    "relays": [
      {"id": r.relay_id, "name": r.relay.name, "reference": relay_reference(r.relay),
       "in_use": r.in_use}
      for r in collector.routes
    ],
    "target_count": len(targets_of(db, coverage, collector)),
  }


def _get(db: Session, collector_id: int) -> Collector:
  collector = db.get(Collector, collector_id)
  if collector is None:
    raise HTTPException(status_code=404, detail="Collector not found")
  return collector


def _apply(db: Session, collector: Collector, body: CollectorInput) -> None:
  if db.query(Collector).filter(Collector.id != collector.id, Collector.name == body.name).first():
    raise HTTPException(status_code=400, detail="Ya existe un colector con ese nombre")
  if db.get(Location, body.location_id) is None:
    raise HTTPException(status_code=400, detail="La ubicación no existe")
  wanted = {}
  if body.coverage == COVERS_SUBNETS:
    wanted = {s.subnet_id: s.is_backup for s in body.subnets}
    valid = db.query(Subnet).filter(
      Subnet.id.in_(wanted), Subnet.location_id == body.location_id).count()
    if not wanted or valid != len(wanted):
      raise HTTPException(status_code=400, detail="Elegir una o más subredes de esa ubicación")
  collector.name, collector.location_id = body.name, body.location_id
  collector.coverage = body.coverage
  current = {a.subnet_id: a for a in collector.subnets}
  for subnet_id, is_backup in wanted.items():
    if subnet_id in current:
      current[subnet_id].is_backup = is_backup
    else:
      collector.subnets.append(CollectorSubnet(subnet_id=subnet_id, is_backup=is_backup))
  for subnet_id in current.keys() - wanted.keys():
    collector.subnets.remove(current[subnet_id])


def _apply_relays(db: Session, collector: Collector, relay_ids: List[int]) -> None:
  """El colector ya tiene que tener id."""
  wanted = set(relay_ids)
  if db.query(Collector).filter(Collector.id.in_(wanted)).count() != len(wanted):
    raise HTTPException(status_code=400, detail="El colector relay no existe")
  relays: dict[int, set[int]] = {}
  for route in db.query(CollectorRoute).filter(CollectorRoute.collector_id != collector.id):
    relays.setdefault(route.collector_id, set()).add(route.relay_id)
  try:
    check_routes({**relays, collector.id: wanted})
  except RouteError as e:
    raise HTTPException(status_code=400, detail=str(e)) from e
  current = {r.relay_id: r for r in collector.routes}
  for relay_id in sorted(wanted - current.keys()):
    collector.routes.append(CollectorRoute(relay_id=relay_id))
  for relay_id in current.keys() - wanted:
    collector.routes.remove(current[relay_id])


def _with_code(db: Session, collector: Collector) -> CollectorWithCode:
  try:
    code = new_enrollment_code(collector)
  except CollectorsUnavailable as e:
    raise HTTPException(status_code=503, detail=str(e)) from e
  db.commit()
  return CollectorWithCode(
    **_fields(db, collector, Coverage(db), Routes(db)), enrollment_code=code,
    enrollment_expires_at=collector.enroll_expires_at,
  )


@router.get("", response_model=List[CollectorResponse])
def list_collectors(db: Session = Depends(get_db), _admin=Depends(get_current_admin_user)):
  coverage, routes = Coverage(db), Routes(db)
  return [_fields(db, c, coverage, routes) for c in db.query(Collector).order_by(Collector.name)]


@router.post("", response_model=CollectorWithCode, status_code=status.HTTP_201_CREATED)
def create_collector(
  body: CollectorInput, db: Session = Depends(get_db), _admin=Depends(get_current_admin_user)
):
  collector = Collector()
  _apply(db, collector, body)
  db.add(collector)
  db.flush()
  _apply_relays(db, collector, body.relay_ids)
  return _with_code(db, collector)


@router.post("/{collector_id}/enrollment-code", response_model=CollectorWithCode)
def renew_enrollment_code(
  collector_id: int, db: Session = Depends(get_db), _admin=Depends(get_current_admin_user)
):
  """Codigo nuevo, para reinstalar o si vencio el anterior. El equipo actual
  sigue funcionando hasta que se use."""
  return _with_code(db, _get(db, collector_id))


@router.put("/{collector_id}", response_model=CollectorResponse)
def update_collector(
  collector_id: int, body: CollectorInput,
  db: Session = Depends(get_db), _admin=Depends(get_current_admin_user),
):
  collector = _get(db, collector_id)
  _apply(db, collector, body)
  _apply_relays(db, collector, body.relay_ids)
  db.commit()
  return _fields(db, collector, Coverage(db), Routes(db))


@router.put("/{collector_id}/pause", response_model=CollectorResponse)
def pause_collector(
  collector_id: int, body: PauseInput,
  db: Session = Depends(get_db), _admin=Depends(get_current_admin_user),
):
  """Pausa o reanuda. El colector se entera en el proximo latido (15 s), o al
  conectarse si ahora no lo esta. Sirve con cualquier version."""
  collector = _get(db, collector_id)
  if body.paused is not None:
    collector.paused = body.paused
  if body.relay_paused is not None:
    if collector.relay_paused and not body.relay_paused:
      collector.relay_resumed_at = datetime.utcnow()
    collector.relay_paused = body.relay_paused
  db.commit()
  return _fields(db, collector, Coverage(db), Routes(db))


@router.delete("/{collector_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_collector(
  collector_id: int, db: Session = Depends(get_db), _admin=Depends(get_current_admin_user)
):
  """Lo revoca: su clave deja de servir, y si esta conectado deja de medir. El
  historial que midio se conserva."""
  db.delete(_get(db, collector_id))
  db.commit()
  revoke(collector_id)

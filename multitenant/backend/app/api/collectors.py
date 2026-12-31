"""Administracion de los colectores del tenant."""
from typing import List, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..core.collectors import CollectorsUnavailable, new_enrollment_code, targets_of
from ..core.coverage import Coverage, is_connected
from ..core.database import get_db
from ..core.deps import get_current_admin_user
from ..models.collector import COVERS_LOCATION, COVERS_SUBNETS, Collector, CollectorSubnet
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


class AssignedSubnetResponse(AssignedSubnet):
  name: str
  cidr: str


class CollectorResponse(BaseModel):
  id: int
  name: str
  location_id: Optional[int]
  location_name: Optional[str]
  status: str  # pending (sin alta), connected, disconnected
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
  target_count: int  # interfaces que le toca medir ahora


class CollectorWithCode(CollectorResponse):
  """El codigo se muestra una sola vez: en la base queda solo su hash."""
  enrollment_code: str
  enrollment_expires_at: UTCDatetime


def _fields(db: Session, collector: Collector, coverage: Coverage) -> dict:
  if collector.public_key is None:
    state = "pending"
  elif is_connected(collector):
    state = "connected"
  else:
    state = "disconnected"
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


def _with_code(db: Session, collector: Collector) -> CollectorWithCode:
  try:
    code = new_enrollment_code(collector)
  except CollectorsUnavailable as e:
    raise HTTPException(status_code=503, detail=str(e)) from e
  db.commit()
  return CollectorWithCode(
    **_fields(db, collector, Coverage(db)), enrollment_code=code,
    enrollment_expires_at=collector.enroll_expires_at,
  )


@router.get("", response_model=List[CollectorResponse])
def list_collectors(db: Session = Depends(get_db), _admin=Depends(get_current_admin_user)):
  coverage = Coverage(db)
  return [_fields(db, c, coverage) for c in db.query(Collector).order_by(Collector.name)]


@router.post("", response_model=CollectorWithCode, status_code=status.HTTP_201_CREATED)
def create_collector(
  body: CollectorInput, db: Session = Depends(get_db), _admin=Depends(get_current_admin_user)
):
  collector = Collector()
  _apply(db, collector, body)
  db.add(collector)
  db.flush()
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
  db.commit()
  return _fields(db, collector, Coverage(db))


@router.delete("/{collector_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_collector(
  collector_id: int, db: Session = Depends(get_db), _admin=Depends(get_current_admin_user)
):
  """Lo revoca: su clave deja de servir. El historial que midio se conserva."""
  db.delete(_get(db, collector_id))
  db.commit()

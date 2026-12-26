"""Administracion de los colectores del tenant."""
from datetime import datetime
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..core.collectors import CONNECTED_WITHIN, CollectorsUnavailable, new_enrollment_code
from ..core.database import get_db
from ..core.deps import get_current_admin_user
from ..models.collector import Collector
from ..models.user import Location
from ..schemas.types import UTCDatetime

router = APIRouter()


class CollectorCreate(BaseModel):
  name: str = Field(..., min_length=1, max_length=100)
  location_id: int


class CollectorUpdate(BaseModel):
  name: Optional[str] = Field(None, min_length=1, max_length=100)
  location_id: Optional[int] = None


class CollectorResponse(BaseModel):
  id: int
  name: str
  location_id: Optional[int]
  location_name: Optional[str]
  status: str  # pending (sin alta), connected, disconnected
  last_seen_at: Optional[UTCDatetime]
  version: Optional[str]
  platform: Optional[str]
  denied_count: int
  last_error: Optional[str]


class CollectorWithCode(CollectorResponse):
  """El codigo se muestra una sola vez: en la base queda solo su hash."""
  enrollment_code: str
  enrollment_expires_at: UTCDatetime


def _fields(collector: Collector) -> dict:
  if collector.public_key is None:
    state = "pending"
  elif collector.last_seen_at and datetime.utcnow() - collector.last_seen_at < CONNECTED_WITHIN:
    state = "connected"
  else:
    state = "disconnected"
  return {
    "id": collector.id, "name": collector.name, "location_id": collector.location_id,
    "location_name": collector.location.name if collector.location else None,
    "status": state, "last_seen_at": collector.last_seen_at,
    "version": collector.version, "platform": collector.platform,
    "denied_count": collector.denied_count, "last_error": collector.last_error,
  }


def _get(db: Session, collector_id: int) -> Collector:
  collector = db.get(Collector, collector_id)
  if collector is None:
    raise HTTPException(status_code=404, detail="Collector not found")
  return collector


def _check(db: Session, name: Optional[str], location_id: Optional[int], exclude: int = 0) -> None:
  others = db.query(Collector).filter(Collector.id != exclude)
  if name is not None and others.filter(Collector.name == name).first():
    raise HTTPException(status_code=400, detail="Ya existe un colector con ese nombre")
  if location_id is not None:
    if db.get(Location, location_id) is None:
      raise HTTPException(status_code=400, detail="La ubicación no existe")
    if others.filter(Collector.location_id == location_id).first():
      raise HTTPException(status_code=400, detail="Esa ubicación ya tiene un colector")


def _with_code(db: Session, collector: Collector) -> CollectorWithCode:
  try:
    code = new_enrollment_code(collector)
  except CollectorsUnavailable as e:
    raise HTTPException(status_code=503, detail=str(e)) from e
  db.commit()
  return CollectorWithCode(
    **_fields(collector), enrollment_code=code,
    enrollment_expires_at=collector.enroll_expires_at,
  )


@router.get("", response_model=List[CollectorResponse])
def list_collectors(db: Session = Depends(get_db), _admin=Depends(get_current_admin_user)):
  return [_fields(c) for c in db.query(Collector).order_by(Collector.name)]


@router.post("", response_model=CollectorWithCode, status_code=status.HTTP_201_CREATED)
def create_collector(
  body: CollectorCreate, db: Session = Depends(get_db), _admin=Depends(get_current_admin_user)
):
  _check(db, body.name, body.location_id)
  collector = Collector(name=body.name, location_id=body.location_id)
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
  collector_id: int, body: CollectorUpdate,
  db: Session = Depends(get_db), _admin=Depends(get_current_admin_user),
):
  collector = _get(db, collector_id)
  _check(db, body.name, body.location_id, exclude=collector_id)
  if body.name is not None:
    collector.name = body.name
  if body.location_id is not None:
    collector.location_id = body.location_id
  db.commit()
  return _fields(collector)


@router.delete("/{collector_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_collector(
  collector_id: int, db: Session = Depends(get_db), _admin=Depends(get_current_admin_user)
):
  """Lo revoca: su clave deja de servir. El historial que midio se conserva."""
  db.delete(_get(db, collector_id))
  db.commit()

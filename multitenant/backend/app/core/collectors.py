"""Colectores: alta, identidad, que mide cada uno y registro de resultados.

Protocolo (JSON sobre WebSocket con TLS, ver app/api/collector_ws.py): el
servidor manda un numero aleatorio y el colector lo firma con su clave Ed25519.
La firma incluye la huella del servidor al que se conecto, para que no sirva en
otro. El tenant que declara el colector solo decide donde buscar su clave: sin
una firma valida no se hace nada con el.
"""
import base64
import hashlib
import json
import logging
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional

from cryptography import x509
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from fastapi import HTTPException
from sqlalchemy import func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from ..models.audit_log import AuditLog
from ..models.collector import Collector
from ..models.monitoring import DeviceStatusHistory, MonitoringConfig
from ..models.tenant import Tenant
from ..models.user import Device, DeviceInterface
from .alerting import update_alerts
from .config import get_config_path, settings
from .tenancy import tenant_session

logger = logging.getLogger(__name__)

ENROLL_CONTEXT = b"ipcontroller-collector-enroll-v1\0"
AUTH_CONTEXT = b"ipcontroller-collector-auth-v1\0"
ENROLL_VALID_FOR = timedelta(hours=1)
SECRET_BYTES = 10
CODE_FINGERPRINT_BYTES = 16
# Un colector conectado da senales cada 15 s
CONNECTED_WITHIN = timedelta(seconds=60)
MAX_CLOCK_AHEAD = timedelta(minutes=2)


class CollectorsUnavailable(Exception):
  """Falta el certificado TLS del servidor."""


def server_fingerprint() -> bytes:
  """SHA-256 de la clave publica del certificado que ven los colectores. Es de
  la clave y no del certificado para poder renovarlo sin tocar las plantas."""
  configured = settings.collectors.certificate or settings.server.ssl_certfile
  if not configured:
    raise CollectorsUnavailable(
      "Los colectores necesitan HTTPS: configurar server.ssl_certfile o "
      "collectors.certificate en config.yaml"
    )
  path = Path(configured)
  if not path.is_absolute():
    path = get_config_path().parent / path
  try:
    certificate = x509.load_pem_x509_certificate(path.read_bytes())
  except (OSError, ValueError) as e:
    raise CollectorsUnavailable(f"No se pudo leer el certificado {path}: {e}") from e
  key = certificate.public_key().public_bytes(Encoding.DER, PublicFormat.SubjectPublicKeyInfo)
  return hashlib.sha256(key).digest()


# ========== ALTA ==========

def new_enrollment_code(collector: Collector) -> str:
  """Codigo de un solo uso: tenant, secreto y huella del servidor, en base32.
  La huella viaja aca para que el colector no acepte otro servidor ni en la
  primera conexion. El codigo anterior deja de valer."""
  fingerprint = server_fingerprint()
  secret = secrets.token_bytes(SECRET_BYTES)
  collector.enroll_hash = hashlib.sha256(secret).hexdigest()
  collector.enroll_expires_at = datetime.utcnow() + ENROLL_VALID_FOR
  raw = collector.tenant_id.to_bytes(4, "big") + secret + fingerprint[:CODE_FINGERPRINT_BYTES]
  text = base64.b32encode(raw).decode()
  return "-".join(text[i:i + 4] for i in range(0, len(text), 4))


@dataclass(frozen=True)
class Identity:
  tenant_id: int
  collector_id: int
  name: str


def _verify(public_key: bytes, signature: bytes, message: bytes) -> bool:
  try:
    Ed25519PublicKey.from_public_bytes(public_key).verify(signature, message)
    return True
  except (InvalidSignature, ValueError):
    return False


def _active_tenant_session(tenant_id: int) -> Optional[Session]:
  db = tenant_session(tenant_id)
  tenant = db.get(Tenant, tenant_id)
  if tenant is None or not tenant.is_active:
    db.close()
    return None
  return db


def enroll(
  tenant_id: int, secret: bytes, public_key: bytes, signature: bytes, nonce: bytes,
  version: str, platform: str,
) -> Optional[Identity]:
  """Cambia el codigo por la clave publica del colector. None si no vale."""
  if not _verify(public_key, signature, ENROLL_CONTEXT + server_fingerprint() + nonce + secret):
    return None
  db = _active_tenant_session(tenant_id)
  if db is None:
    return None
  with db:
    collector = db.query(Collector).filter(
      Collector.enroll_hash == hashlib.sha256(secret).hexdigest(),
      Collector.enroll_expires_at > datetime.utcnow(),
    ).with_for_update().first()  # dos usos simultaneos: gana uno solo
    if collector is None:
      return None
    collector.public_key = public_key
    collector.enroll_hash = collector.enroll_expires_at = None
    collector.enrolled_at = datetime.utcnow()
    collector.version, collector.platform = version, platform
    db.add(AuditLog(
      username=f"colector {collector.name}", action="COLLECTOR_ENROLL",
      resource_type="collector", resource_id=collector.id, details={"platform": platform},
    ))
    identity = Identity(tenant_id, collector.id, collector.name)
    db.commit()
  return identity


def authenticate(
  tenant_id: int, collector_id: int, signature: bytes, nonce: bytes, version: str, platform: str,
) -> Optional[Identity]:
  db = _active_tenant_session(tenant_id)
  if db is None:
    return None
  with db:
    collector = db.get(Collector, collector_id)
    if collector is None or collector.public_key is None:
      return None
    if not _verify(collector.public_key, signature, AUTH_CONTEXT + server_fingerprint() + nonce):
      return None
    collector.version, collector.platform = version, platform
    collector.last_seen_at = datetime.utcnow()
    identity = Identity(tenant_id, collector.id, collector.name)
    db.commit()
  return identity


# ========== QUE MIDE CADA UNO ==========

def covered_locations():
  """Ubicaciones que mide un colector. Cuenta aunque este desconectado: si el
  servidor los midiera en su lugar, sin llegar a la red de la planta, daria
  por caidos a todos los equipos."""
  return select(Collector.location_id).where(
    Collector.public_key.isnot(None), Collector.location_id.isnot(None)
  )


def measured_by_server():
  """Condicion: dispositivos que no le tocan a ningun colector."""
  return or_(Device.location_id.is_(None), Device.location_id.not_in(covered_locations()))


def collector_name_for(db: Session, location_id: Optional[int]) -> Optional[str]:
  if location_id is None:
    return None
  return db.query(Collector.name).filter(
    Collector.location_id == location_id, Collector.public_key.isnot(None)
  ).scalar()


def server_can_ping(db: Session, location_id: Optional[int]) -> bool:
  return settings.collectors.server_ping and collector_name_for(db, location_id) is None


def ensure_server_can_ping(db: Session, location_id: Optional[int]) -> None:
  """El servidor no llega a la red de una ubicacion con colector: un ping desde
  aca diria que todo esta caido."""
  name = collector_name_for(db, location_id)
  if name is not None:
    raise HTTPException(
      status_code=409,
      detail=f"Esta ubicación la mide el colector '{name}': el ping a pedido todavía no está disponible",
    )
  if not settings.collectors.server_ping:
    raise HTTPException(status_code=409, detail="Esta ubicación no tiene un colector asignado")


def _interfaces_of(db: Session, collector: Collector):
  return db.query(DeviceInterface.id, DeviceInterface.ip_address).join(
    Device, DeviceInterface.device_id == Device.id
  ).filter(
    # Sin ubicacion no mide nada (y no lo que tampoco tiene ubicacion)
    Device.location_id.isnot(None), Device.location_id == collector.location_id,
  )


def heartbeat_and_config(identity: Identity) -> Optional[str]:
  """Anota que el colector esta conectado y devuelve su configuracion en JSON.
  None si fue eliminado, cambio su clave o se desactivo el tenant."""
  db = _active_tenant_session(identity.tenant_id)
  if db is None:
    return None
  with db:
    collector = db.get(Collector, identity.collector_id)
    if collector is None or collector.public_key is None:
      return None
    collector.last_seen_at = datetime.utcnow()
    config = db.query(MonitoringConfig).first()
    targets = []
    if config is not None and config.enabled:
      targets = [
        {"id": row.id, "ip": row.ip_address}
        for row in _interfaces_of(db, collector).filter(
          DeviceInterface.ip_address.isnot(None), DeviceInterface.ip_address != "",
          Device.monitoring_enabled.is_(True),
        ).order_by(DeviceInterface.id)
      ]
    message = json.dumps({
      "type": "config",
      "interval_seconds": config.ping_interval_seconds if config else 300,
      "timeout_seconds": config.ping_timeout_seconds if config else 5,
      "attempts": config.ping_count if config else 3,
      "targets": targets,
    })
    db.commit()
  return message


# ========== RESULTADOS ==========

@dataclass(frozen=True)
class Batch:
  """Una ronda de ping. results: {interface_id: latencia en ms, o None si no
  contesto}. Lo que no se pudo medir no viene."""
  measured_at: datetime
  results: dict[int, Optional[float]]
  denied: int = 0
  error: Optional[str] = None


def record_batch(identity: Identity, batch: Batch) -> tuple[int, bool]:
  """Guarda una ronda; repetirla no duplica nada. Devuelve cuantos resultados
  eran nuevos y si se abrio alguna alerta.

  Una ronda atrasada (hubo un corte) completa el historial pero no toca las
  alertas: solo cuenta el estado actual de cada equipo."""
  now = datetime.utcnow()
  with tenant_session(identity.tenant_id) as db:
    collector = db.get(Collector, identity.collector_id)
    if collector is None:
      return 0, False
    config = db.query(MonitoringConfig).first()
    interval = timedelta(seconds=config.ping_interval_seconds if config else 300)
    is_current = now - batch.measured_at <= interval + timedelta(minutes=2)
    if is_current:
      collector.denied_count = batch.denied
      collector.last_error = batch.error[:500] if batch.error else None

    if batch.measured_at > now + MAX_CLOCK_AHEAD:
      logger.warning("Colector %s: ronda con hora futura, descartada", identity.name)
      db.commit()
      return 0, False

    # Solo interfaces asignadas: un colector no puede informar sobre otras
    allowed = {row.id for row in _interfaces_of(db, collector)} & batch.results.keys()
    if not allowed:
      db.commit()
      return 0, False
    inserted = set(db.execute(
      insert(DeviceStatusHistory).values([
        {
          "interface_id": interface_id, "collector_id": collector.id,
          "status": "offline" if batch.results[interface_id] is None else "online",
          "latency_ms": batch.results[interface_id],
          "checked_at": batch.measured_at, "received_at": now,
        }
        for interface_id in sorted(allowed)
      ]).on_conflict_do_nothing().returning(DeviceStatusHistory.interface_id)
    ).scalars())

    alerts = 0
    if is_current and inserted:
      newest = dict(db.query(
        DeviceStatusHistory.interface_id, func.max(DeviceStatusHistory.checked_at)
      ).filter(DeviceStatusHistory.interface_id.in_(inserted)).group_by(
        DeviceStatusHistory.interface_id
      ).all())
      alerts = update_alerts(db, {
        interface_id: batch.results[interface_id] is not None
        for interface_id in inserted if newest[interface_id] == batch.measured_at
      })
    db.commit()
  return len(inserted), alerts > 0

"""Colectores: alta, identidad, que mide cada uno y registro de resultados.

Protocolo (JSON sobre WebSocket con TLS, ver app/api/collector_ws.py): el
servidor manda un numero aleatorio y el colector lo firma con su clave Ed25519.
La firma incluye la huella del servidor al que se conecto, para que no sirva en
otro. Desde la 0.6 firma todo lo que manda. El tenant que declara el colector solo decide donde buscar su clave: sin
una firma valida no se hace nada con el.
"""
import base64
import hashlib
import hmac
import json
import logging
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Callable, Optional

from cryptography import x509
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from fastapi import HTTPException
from sqlalchemy import func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, contains_eager

from ..models.audit_log import AuditLog
from ..models.collector import Collector, CollectorRoute
from ..models.monitoring import DeviceStatusHistory, MonitoringConfig
from ..models.tenant import Tenant
from ..models.user import Device, DeviceInterface
from .alerting import update_alerts
from .collector_link import CollectorUnreachable, ask_ping, ask_ports
from .config import get_config_path, settings
from .coverage import Coverage, is_connected
from .tenancy import tenant_session

logger = logging.getLogger(__name__)

# Hasta la 0.5: el codigo viaja al servidor y los mensajes van sin firmar
ENROLL_CONTEXT_V1 = b"ipcontroller-collector-enroll-v1\0"
AUTH_CONTEXT_V1 = b"ipcontroller-collector-auth-v1\0"
# Desde la 0.6, para que un relay no pueda hacerse pasar por el colector
ENROLL_CONTEXT = b"ipcontroller-collector-enroll-v2\0"
CODE_CONTEXT = b"ipcontroller-collector-code-v1\0"
RELAY_CODE_CONTEXT = b"ipcontroller-collector-relay-code-v1\0"
SIGNED_CONTEXT = b"ipcontroller-collector-signed-v1\0"
# Lo que va antes de una clave Ed25519 en SubjectPublicKeyInfo
ED25519_HEADER = bytes.fromhex("302a300506032b6570032100")
ENROLL_VALID_FOR = timedelta(hours=1)
SECRET_BYTES = 10
CODE_FINGERPRINT_BYTES = 16
MAX_ON_DEMAND = 1024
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
  public_key: bytes = b""


@dataclass
class SignedStream:
  """Mensajes firmados de una conexion. El numero crece en cada uno: un relay no
  puede repetirlos, ni cambiarlos de conexion o de servidor."""
  fingerprint: bytes
  nonce: bytes
  last_seq: int = 0

  def verify(self, public_key: bytes, seq: int, body: str, signature: bytes) -> bool:
    text = SIGNED_CONTEXT + self.fingerprint + self.nonce + seq.to_bytes(8, "big") + body.encode()
    if seq <= self.last_seq or not _verify(public_key, signature, text):
      return False
    self.last_seq = seq
    return True


def relay_reference(collector: Collector) -> Optional[str]:
  """Como se escribe en `--via` y `collector salida`: donde escucha y la huella de
  su clave, para que no se pueda poner otro equipo en su lugar."""
  if collector.relay_address is None or collector.public_key is None:
    return None
  fingerprint = hashlib.sha256(ED25519_HEADER + collector.public_key).digest()
  return f"{fingerprint[:CODE_FINGERPRINT_BYTES].hex()}@{collector.relay_address}"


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


def _pending_with(db: Session, matches) -> Optional[int]:
  """Alta pendiente cuyo codigo cumple la condicion. Se comparan todas porque el
  colector prueba que lo tiene sin mandarlo."""
  for collector_id, code_hash in db.query(Collector.id, Collector.enroll_hash).filter(
    Collector.enroll_hash.isnot(None), Collector.enroll_expires_at > datetime.utcnow()
  ):
    if matches(bytes.fromhex(code_hash)):
      return collector_id
  return None


def enroll(
  tenant_id: int, secret: Optional[bytes], proof: Optional[bytes], public_key: bytes,
  signature: bytes, nonce: bytes, version: str, platform: str,
) -> Optional[Identity]:
  """Cambia el codigo por la clave publica del colector. None si no vale. Hasta la
  0.5 llega el codigo (secret); despues, una prueba atada a la clave (proof)."""
  fingerprint = server_fingerprint()
  if proof is not None:
    signed = ENROLL_CONTEXT + fingerprint + nonce + proof
    proven = CODE_CONTEXT + fingerprint + nonce + public_key

    def matches(code: bytes) -> bool:
      return hmac.compare_digest(hmac.digest(code, proven, "sha256"), proof)
  else:
    signed = ENROLL_CONTEXT_V1 + fingerprint + nonce + secret
    received = hashlib.sha256(secret).digest()

    def matches(code: bytes) -> bool:
      return hmac.compare_digest(code, received)
  if not _verify(public_key, signature, signed):
    return None
  db = _active_tenant_session(tenant_id)
  if db is None:
    return None
  with db:
    collector = db.query(Collector).filter(
      Collector.id == _pending_with(db, matches), Collector.enroll_hash.isnot(None),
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


def is_authentic_v1(signature: bytes, nonce: bytes) -> Callable[[bytes], bool]:
  """Ingreso de los colectores hasta la 0.5."""
  return lambda public_key: _verify(
    public_key, signature, AUTH_CONTEXT_V1 + server_fingerprint() + nonce)


def authenticate(
  tenant_id: int, collector_id: int, is_authentic: Callable[[bytes], bool],
  version: str, platform: str,
  host: Optional[dict] = None, via: Optional[int] = None, relay_address: Optional[str] = None,
) -> Optional[Identity]:
  """is_authentic: si el mensaje esta firmado con esa clave publica."""
  db = _active_tenant_session(tenant_id)
  if db is None:
    return None
  with db:
    collector = db.get(Collector, collector_id)
    if collector is None or collector.public_key is None:
      return None
    if not is_authentic(collector.public_key):
      return None
    collector.version, collector.platform = version, platform
    if host is not None:
      collector.hostname, collector.os = host["hostname"], host["os"]
      collector.ip_addresses = host["ips"]
    collector.relay_address = relay_address
    for route in collector.routes:
      route.in_use = route.relay_id == via
    collector.last_seen_at = datetime.utcnow()
    identity = Identity(tenant_id, collector.id, collector.name, collector.public_key)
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


def responsible_or_error(
  db: Session, location_id: Optional[int], subnet_id: Optional[int], ip: Optional[str] = None
) -> Optional[Collector]:
  """Colector al que pedirle un ping. None: lo hace el servidor. El servidor no
  llega a la red de una ubicacion con colector: desde aca todo parece caido."""
  coverage = Coverage(db)
  if not coverage.collectors_in(location_id):
    if not settings.collectors.server_ping:
      raise HTTPException(status_code=409, detail="Esta ubicación no tiene un colector asignado")
    return None
  candidates = coverage.candidates(location_id, subnet_id, ip)
  if not candidates:
    paused = coverage.candidates(location_id, subnet_id, ip, paused=True)
    if paused:
      names = ", ".join(c.name for c in paused)
      raise HTTPException(status_code=409, detail=f"Colector pausado: {names}")
    raise HTTPException(status_code=409, detail="Ningún colector tiene asignada esta subred")
  for collector in candidates:
    if is_connected(collector):
      return collector
  names = ", ".join(c.name for c in candidates)
  raise HTTPException(status_code=503, detail=f"Colector sin conexión: {names}")


def require_version(collector: Collector, major: int, minor: int) -> None:
  try:
    current = tuple(map(int, (collector.version or "").split(".")[:2]))
  except ValueError:
    current = ()
  if current < (major, minor):
    raise HTTPException(status_code=409, detail=(
      f"Actualizar el colector '{collector.name}' a la versión {major}.{minor} o superior"))


def ping_from(
  db: Session, collector: Collector, ips: list[str], requested_by: str,
  timeout: int = 2, attempts: int = 1,
) -> list[dict]:
  """Ping desde un colector, con el formato de ping_multiple_hosts. Lo que no se
  pudo medir no viene; si no se pudo medir nada, es un error."""
  if len(ips) > MAX_ON_DEMAND:
    raise HTTPException(
      status_code=400,
      detail=f"Un colector escanea hasta {MAX_ON_DEMAND} direcciones por vez (subred /22)",
    )
  require_version(collector, 0, 3)
  collector_id, name = collector.id, collector.name
  db.commit()  # no retener una conexion a la base mientras se espera
  try:
    answer = ask_ping(collector_id, ips, timeout, attempts, requested_by)
  except CollectorUnreachable as e:
    raise HTTPException(status_code=503, detail=f"El colector '{name}' no respondió") from e
  measured = dict(answer.results)
  if ips and not measured:
    reason = answer.error or "la dirección está fuera de sus redes permitidas"
    raise HTTPException(status_code=409, detail=f"El colector '{name}' no pudo medir: {reason}")
  return [
    {"ip": ip, "online": measured[i] is not None, "latency_ms": measured[i], "error": None}
    for i, ip in enumerate(ips) if i in measured
  ]


def scan_ports_from(
  db: Session, collector: Collector, ip: str, ports: list[int], requested_by: str
) -> tuple[dict[int, str], Optional[str]]:
  """Estado de cada puerto TCP visto desde un colector, y el motivo si alguno no
  se pudo probar. Si no se pudo probar ninguno, es un error."""
  require_version(collector, 0, 4)
  collector_id, name = collector.id, collector.name
  db.commit()  # como en ping_from
  try:
    answer = ask_ports(collector_id, ip, ports, requested_by)
  except CollectorUnreachable as e:
    raise HTTPException(status_code=503, detail=f"El colector '{name}' no respondió") from e
  wanted = set(ports)
  found = {port: state for port, state in answer.results if port in wanted}
  if not found:
    raise HTTPException(
      status_code=409,
      detail=f"El colector '{name}' no pudo escanear: {answer.error or 'sin detalle'}")
  return found, answer.error


def _interfaces_of(db: Session, collector: Collector):
  """Interfaces de su ubicacion, sean suyas o no."""
  return db.query(DeviceInterface).join(DeviceInterface.device).options(
    contains_eager(DeviceInterface.device)
  ).filter(
    # Sin ubicacion no mide nada (y no lo que tampoco tiene ubicacion)
    Device.location_id.isnot(None), Device.location_id == collector.location_id,
  )


def targets_of(db: Session, coverage: Coverage, collector: Collector) -> list[DeviceInterface]:
  """Las que le toca medir ahora."""
  return [
    interface for interface in _interfaces_of(db, collector).filter(
      DeviceInterface.ip_address.isnot(None), DeviceInterface.ip_address != "",
      Device.monitoring_enabled.is_(True),
    ).order_by(DeviceInterface.id)
    if coverage.responsible_for(interface) is collector
  ]


def allowed_through(db: Session, relay: Collector) -> dict:
  """A quienes tiene que dejar salir un relay. De un alta pendiente recibe algo
  derivado del codigo: puede reconocerlo, pero no usarlo."""
  if relay.relay_paused:
    return {"clients": [], "codes": []}
  waiting = db.query(Collector).join(
    CollectorRoute, CollectorRoute.collector_id == Collector.id
  ).filter(CollectorRoute.relay_id == relay.id).order_by(Collector.id).all()
  now = datetime.utcnow()
  return {
    "clients": [
      {"id": c.id, "name": c.name, "public_key": c.public_key.hex()}
      for c in waiting if c.public_key is not None
    ],
    "codes": [
      {"name": c.name, "hash": hashlib.sha256(
        RELAY_CODE_CONTEXT + bytes.fromhex(c.enroll_hash)).hexdigest()}
      for c in waiting if c.enroll_hash and c.enroll_expires_at > now
    ],
  }


def heartbeat_and_config(
  identity: Identity, silent_for: timedelta = timedelta(0)
) -> Optional[str]:
  """Anota cuando dio su ultima senal el colector y devuelve su configuracion en JSON.
  None si fue eliminado, cambio su clave o se desactivo el tenant."""
  db = _active_tenant_session(identity.tenant_id)
  if db is None:
    return None
  with db:
    collector = db.get(Collector, identity.collector_id)
    if collector is None or collector.public_key is None:
      return None
    collector.last_seen_at = datetime.utcnow() - silent_for
    db.flush()
    config = db.query(MonitoringConfig).first()
    targets = []
    if config is not None and config.enabled:
      targets = [
        {"id": interface.id, "ip": interface.ip_address}
        for interface in targets_of(db, Coverage(db), collector)
      ]
    message = json.dumps({
      "type": "config",
      "interval_seconds": config.ping_interval_seconds if config else 300,
      "timeout_seconds": config.ping_timeout_seconds if config else 5,
      "attempts": config.ping_count if config else 3,
      "targets": targets,
      "relay": allowed_through(db, collector),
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

    # Solo interfaces suyas (tambien como respaldo): no puede informar sobre otras
    coverage = Coverage(db)
    allowed = {
      interface.id for interface in _interfaces_of(db, collector).filter(
        DeviceInterface.id.in_(batch.results))
      if collector in coverage.candidates_for(interface)
    }
    if not is_current and allowed:
      # Mientras estuvo desconectado pudo medir otro, que si llegaba al
      # servidor: vale lo de ese, y lo atrasado solo completa huecos
      allowed -= set(db.execute(select(DeviceStatusHistory.interface_id).where(
        DeviceStatusHistory.interface_id.in_(allowed),
        DeviceStatusHistory.checked_at.between(
          batch.measured_at - interval, batch.measured_at + interval),
        DeviceStatusHistory.collector_id.is_distinct_from(collector.id),
      )).scalars())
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

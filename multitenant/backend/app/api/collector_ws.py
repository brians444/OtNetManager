"""Conexion de los colectores. La abren ellos, hacia afuera de la planta.

  servidor -> challenge {nonce}
  colector -> enroll {...}  y el servidor contesta enrolled y cierra, o
  colector -> auth {...}    y el servidor contesta welcome {server_time}
  servidor -> config {...}  al empezar y cuando cambia
  servidor -> alive {server_time}  cada HEARTBEAT; el colector contesta igual
  (desde la 0.6 todo lo del colector va dentro de signed {seq, body, signature},
  desde auth inclusive: puede llegar a traves de otro, ver collector/src/relay.rs)
  colector -> results {...} y el servidor contesta ack {batch}
  servidor -> ping {id, ips} a pedido; el colector contesta ping_result {id, results}
  servidor -> ports {id, ip, ports} a pedido; el colector contesta ports_result
"""
import asyncio
import json
import logging
import secrets
from datetime import datetime, timezone
from typing import Annotated, Literal, Optional

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field, ValidationError, model_validator

from ..core import collectors
from ..core.collector_link import CLOSE_UNAUTHORIZED, Link, links
from ..core.scheduler import _broadcast_sync

router = APIRouter()
logger = logging.getLogger(__name__)

HANDSHAKE_TIMEOUT = 10
HEARTBEAT = 15
SILENCE_TIMEOUT = 60
MAX_MESSAGE = 4 * 1024 * 1024

CLOSE_PROTOCOL = 4000
CLOSE_REPLACED = 4009
CLOSE_UNAVAILABLE = 4503

Hex32 = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
HexSignature = Annotated[str, Field(pattern=r"^[0-9a-f]{128}$")]
DbId = Annotated[int, Field(ge=1, le=2**31 - 1)]
ShortText = Annotated[str, Field(max_length=50)]


class Enroll(BaseModel):
  type: Literal["enroll"]
  tenant_id: DbId
  # Uno de los dos: el codigo (hasta la 0.5) o la prueba de que lo tiene
  secret: Optional[Annotated[str, Field(pattern=r"^[0-9a-f]{20}$")]] = None
  proof: Optional[Hex32] = None
  public_key: Hex32
  signature: HexSignature
  version: ShortText
  platform: ShortText

  @model_validator(mode="after")
  def _one_of(self) -> "Enroll":
    if (self.secret is None) == (self.proof is None):
      raise ValueError("secret o proof")
    return self


class Signed(BaseModel):
  type: Literal["signed"]
  seq: Annotated[int, Field(ge=1, lt=2**63)]
  body: str
  signature: HexSignature


class Host(BaseModel):
  """Equipo donde corre el colector."""
  hostname: Annotated[str, Field(max_length=255)]
  os: Annotated[str, Field(max_length=255)]
  ips: Annotated[list[ShortText], Field(max_length=100)]


class Auth(BaseModel):
  type: Literal["auth"]
  tenant_id: DbId
  collector_id: DbId
  signature: Optional[HexSignature] = None  # solo hasta la 0.5: despues va afuera
  version: ShortText
  platform: ShortText
  host: Optional[Host] = None  # desde la 0.5
  # Desde la 0.6: colector por el que sale, y donde escucha si es relay
  via: Optional[DbId] = None
  relay: Optional[ShortText] = None


class Results(BaseModel):
  type: Literal["results"]
  batch: Annotated[str, Field(max_length=64)]
  # Milisegundos desde 1970, hasta el ano 2100
  measured_at: Annotated[int, Field(ge=0, le=4_102_444_800_000)]
  results: list[tuple[DbId, Optional[Annotated[float, Field(ge=0, allow_inf_nan=False)]]]]
  denied: Annotated[int, Field(ge=0, le=2**31 - 1)] = 0
  error: Optional[str] = None


class PingAnswer(BaseModel):
  type: Literal["ping_result"]
  id: int
  # Posicion en la lista pedida y latencia, null si no contesto. Lo que no se
  # pudo medir no viene
  results: list[tuple[int, Optional[Annotated[float, Field(ge=0, allow_inf_nan=False)]]]]
  error: Optional[str] = None


class PortsAnswer(BaseModel):
  type: Literal["ports_result"]
  id: int
  # Lo que no se pudo probar no viene
  results: list[tuple[int, Literal["open", "closed", "filtered"]]]
  error: Optional[str] = None


ANSWERS = {"ping_result": PingAnswer, "ports_result": PortsAnswer}


@router.websocket("/collector/ws")
async def collector_endpoint(websocket: WebSocket) -> None:
  await websocket.accept()
  identity = None
  link = Link(websocket)
  try:
    entered = await asyncio.wait_for(_handshake(websocket), HANDSHAKE_TIMEOUT)
    if entered is not None:
      identity, stream = entered
      await _serve(link, identity, stream)
  except (asyncio.TimeoutError, WebSocketDisconnect):
    pass
  except (ValidationError, ValueError) as e:
    logger.warning("Colector %s: mensaje invalido: %s", identity and identity.name, e)
    await _close(websocket, CLOSE_PROTOCOL, "Mensaje invalido")
  except collectors.CollectorsUnavailable as e:
    logger.error("%s", e)
    await _close(websocket, CLOSE_UNAVAILABLE, "Servidor sin certificado configurado")
  except Exception:
    # Sin confirmar la ronda: el colector se reconecta y la vuelve a mandar
    logger.exception("Colector %s: conexion interrumpida", identity and identity.name)
  finally:
    link.closed()
    if identity is not None and links.get(identity.collector_id) is link:
      del links[identity.collector_id]
      logger.info("Colector %s desconectado", identity.name)
    await _close(websocket, 1000, "")


async def _close(websocket: WebSocket, code: int, reason: str) -> None:
  try:
    await websocket.close(code=code, reason=reason)
  except (RuntimeError, WebSocketDisconnect):
    pass  # ya estaba cerrada


async def _handshake(
  websocket: WebSocket
) -> Optional[tuple[collectors.Identity, Optional[collectors.SignedStream]]]:
  """Quien es y, si firma sus mensajes, con que comprobarlos."""
  nonce = secrets.token_bytes(32)
  await websocket.send_json({"type": "challenge", "nonce": nonce.hex()})
  message = json.loads(await _receive(websocket))
  kind = message.get("type") if isinstance(message, dict) else None

  if kind == "enroll":
    data = Enroll.model_validate(message)
    identity = await run_in_threadpool(
      collectors.enroll, data.tenant_id, data.secret and bytes.fromhex(data.secret),
      data.proof and bytes.fromhex(data.proof),
      bytes.fromhex(data.public_key), bytes.fromhex(data.signature), nonce,
      data.version, data.platform,
    )
    if identity is None:
      await _close(websocket, CLOSE_UNAUTHORIZED, "Codigo invalido, usado o vencido")
      return None
    logger.info("Colector %s dado de alta", identity.name)
    await websocket.send_json({
      "type": "enrolled", "collector_id": identity.collector_id, "name": identity.name,
    })
    return None

  stream = None
  if kind == "signed":
    envelope = Signed.model_validate(message)
    data = Auth.model_validate_json(envelope.body)
    stream = collectors.SignedStream(
      await run_in_threadpool(collectors.server_fingerprint), nonce)

    def is_authentic(public_key: bytes) -> bool:
      return stream.verify(
        public_key, envelope.seq, envelope.body, bytes.fromhex(envelope.signature))
  else:
    data = Auth.model_validate(message)
    if data.signature is None:
      raise ValueError("auth sin firma")
    is_authentic = collectors.is_authentic_v1(bytes.fromhex(data.signature), nonce)
  identity = await run_in_threadpool(
    collectors.authenticate, data.tenant_id, data.collector_id, is_authentic,
    data.version, data.platform,
    data.host and data.host.model_dump(), data.via, data.relay,
  )
  if identity is None:
    await _close(websocket, CLOSE_UNAUTHORIZED, "Colector no autorizado")
    return None
  return identity, stream


def _open(text: str, identity: collectors.Identity, stream: Optional[collectors.SignedStream]):
  """Contenido de un mensaje. Quien firmo el ingreso tiene que firmar todo: si no,
  a un relay le alcanzaria con sacar la firma."""
  if stream is not None:
    envelope = Signed.model_validate_json(text)
    if not stream.verify(
      identity.public_key, envelope.seq, envelope.body, bytes.fromhex(envelope.signature)
    ):
      raise ValueError("firma invalida o mensaje repetido")
    text = envelope.body
  return json.loads(text)


async def _serve(
  link: Link, identity: collectors.Identity, stream: Optional[collectors.SignedStream]
) -> None:
  websocket = link.websocket
  previous = links.get(identity.collector_id)
  links[identity.collector_id] = link
  if previous is not None:
    await _close(previous.websocket, CLOSE_REPLACED, "Se conecto otro equipo con la misma identidad")
  logger.info("Colector %s conectado", identity.name)

  await websocket.send_json({"type": "welcome", "server_time": _now_ms()})
  heartbeat = asyncio.create_task(_heartbeat(link, identity))
  try:
    while True:
      text = await asyncio.wait_for(_receive(websocket), SILENCE_TIMEOUT)
      message = _open(text, identity, stream)
      link.heard()
      kind = message.get("type") if isinstance(message, dict) else None
      if kind == "alive":
        continue
      if kind in ANSWERS:
        answer = ANSWERS[kind].model_validate(message)
        link.answered(answer.id, answer)
        continue
      await _store(websocket, identity, Results.model_validate(message))
  finally:
    heartbeat.cancel()


async def _receive(websocket: WebSocket) -> str:
  text = await websocket.receive_text()
  if len(text) > MAX_MESSAGE:
    raise ValueError("mensaje demasiado grande")
  return text


async def _heartbeat(link: Link, identity: collectors.Identity) -> None:
  """Manda la configuracion cuando cambia. Se consulta en cada latido en lugar
  de avisar desde cada endpoint que toca dispositivos: no hay forma de que uno
  se olvide."""
  websocket = link.websocket
  sent = None
  while True:
    try:
      config = await run_in_threadpool(
        collectors.heartbeat_and_config, identity, link.silent_for())
    except Exception:
      logger.exception("Colector %s: no se pudo leer su configuracion", identity.name)
      config = sent  # la base no responde: se reintenta en el proximo latido
    else:
      if config is None:
        try:
          await link.revoke()
        except (RuntimeError, WebSocketDisconnect):
          pass  # ya se habia cerrado
        return
    try:
      if config != sent:
        await websocket.send_text(config)
        sent = config
      else:
        await websocket.send_json({"type": "alive", "server_time": _now_ms()})
    except (RuntimeError, WebSocketDisconnect):
      return  # se cerro mientras tanto
    await asyncio.sleep(HEARTBEAT)


async def _store(
  websocket: WebSocket, identity: collectors.Identity, data: Results
) -> None:
  batch = collectors.Batch(
    measured_at=datetime.fromtimestamp(data.measured_at / 1000, timezone.utc).replace(tzinfo=None),
    results=dict(data.results), denied=data.denied, error=data.error,
  )
  new, alerted = await run_in_threadpool(collectors.record_batch, identity, batch)
  # Recien ahora el colector puede borrar su copia
  await websocket.send_json({"type": "ack", "batch": data.batch})
  if new:
    _broadcast_sync(identity.tenant_id, "monitoring", {"type": "device_status_update"})
    _broadcast_sync(identity.tenant_id, "dashboard", {"type": "stats_update"})
  if alerted:
    _broadcast_sync(identity.tenant_id, "alerts", {"type": "alert_created"})


def _now_ms() -> int:
  return int(datetime.now(timezone.utc).timestamp() * 1000)

"""Pings y escaneos de puertos a pedido por la conexion abierta de un colector.

Las conexiones viven en el loop de uvicorn y los endpoints corren en otros
hilos: ask_ping y ask_ports son el puente entre los dos."""
import asyncio
import itertools
import logging
import math
from datetime import timedelta
from typing import Optional

from fastapi import WebSocket

logger = logging.getLogger(__name__)

# El colector envia de a esta cantidad y espera el timeout en cada tanda
COLLECTOR_CHUNK = 64
MARGIN_SECONDS = 10
# Iguales a los de collector/src/puertos.rs
MAX_PORTS = 64
PORTS_AT_ONCE = 4
PORT_TIMEOUT = 3

CLOSE_UNAUTHORIZED = 4001
NOTHING_TO_DO = {
  "type": "config", "interval_seconds": 300, "timeout_seconds": 5, "attempts": 1,
  "targets": [], "relay": {"clients": [], "codes": []},
}


class CollectorUnreachable(Exception):
  """No hay conexion, se corto o no contesto a tiempo."""


class Link:
  """Una conexion abierta. Se crea y se usa desde el loop de esa conexion."""

  def __init__(self, websocket: WebSocket) -> None:
    self.websocket = websocket
    self.loop = asyncio.get_running_loop()
    self._last_heard = self.loop.time()
    self._ids = itertools.count(1)
    self._pending: dict[int, asyncio.Future] = {}

  def heard(self) -> None:
    self._last_heard = self.loop.time()

  def silent_for(self) -> timedelta:
    """Desde lo ultimo recibido. Que se le pueda enviar no prueba que este: con
    un cable cortado la conexion sigue abierta un rato."""
    return timedelta(seconds=self.loop.time() - self._last_heard)

  async def ping(self, ips: list[str], timeout: int, attempts: int, requested_by: str):
    chunks = math.ceil(len(ips) / COLLECTOR_CHUNK)
    return await self._ask({
      "type": "ping", "ips": ips, "timeout_seconds": timeout, "attempts": attempts,
      "requested_by": requested_by,  # para el registro del colector
    }, chunks * timeout * attempts)

  async def ports(self, ip: str, ports: list[int], requested_by: str):
    rounds = math.ceil(len(ports) / PORTS_AT_ONCE)
    return await self._ask({
      "type": "ports", "ip": ip, "ports": ports, "requested_by": requested_by,
    }, rounds * PORT_TIMEOUT)

  async def revoke(self) -> None:
    """Corta la conexion de un colector dado de baja. Antes lo deja sin nada que
    medir: si no, seguiria con lo ultimo que recibio, como en un corte de red."""
    await self.websocket.send_json(NOTHING_TO_DO)
    await self.websocket.close(code=CLOSE_UNAUTHORIZED, reason="Colector no autorizado")

  async def _ask(self, message: dict, seconds: int):
    request_id = next(self._ids)
    answer = self._pending[request_id] = self.loop.create_future()
    try:
      await self.websocket.send_json({**message, "id": request_id})
      return await asyncio.wait_for(answer, seconds + MARGIN_SECONDS)
    except Exception as e:
      raise CollectorUnreachable() from e
    finally:
      del self._pending[request_id]

  def answered(self, request_id: int, result) -> None:
    answer = self._pending.get(request_id)
    if answer is not None and not answer.done():
      answer.set_result(result)

  def closed(self) -> None:
    for answer in self._pending.values():
      if not answer.done():
        answer.set_exception(CollectorUnreachable())


# Conexion vigente de cada colector: una nueva reemplaza a la anterior
links: dict[int, Link] = {}


def ask_ping(collector_id: int, ips: list[str], timeout: int, attempts: int, requested_by: str):
  """Bloquea hasta tener la respuesta. No llamar desde el loop."""
  link = _open_link(collector_id)
  return asyncio.run_coroutine_threadsafe(
    link.ping(ips, timeout, attempts, requested_by), link.loop).result()


def ask_ports(collector_id: int, ip: str, ports: list[int], requested_by: str):
  """Bloquea, igual que ask_ping."""
  link = _open_link(collector_id)
  return asyncio.run_coroutine_threadsafe(link.ports(ip, ports, requested_by), link.loop).result()


def revoke(collector_id: int) -> None:
  """Si esta conectado, ya: sin esperar al proximo latido, un relay podria dejar de
  repetirle los mensajes antes de que se entere."""
  try:
    link = _open_link(collector_id)
    asyncio.run_coroutine_threadsafe(link.revoke(), link.loop).result(timeout=5)
  except Exception:
    logger.info("El colector %s no estaba conectado al eliminarlo", collector_id)


def _open_link(collector_id: int) -> Link:
  link: Optional[Link] = links.get(collector_id)
  if link is None or link.loop.is_closed():
    raise CollectorUnreachable()
  return link

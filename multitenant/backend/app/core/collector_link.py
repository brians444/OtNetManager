"""Pings a pedido por la conexion abierta de un colector.

Las conexiones viven en el loop de uvicorn y los endpoints corren en otros
hilos: ask_ping es el puente entre los dos."""
import asyncio
import itertools
import math
from datetime import timedelta
from typing import Optional

from fastapi import WebSocket

# El colector envia de a esta cantidad y espera el timeout en cada tanda
COLLECTOR_CHUNK = 64
MARGIN_SECONDS = 10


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

  async def ping(self, ips: list[str], timeout: int, attempts: int):
    request_id = next(self._ids)
    answer = self._pending[request_id] = self.loop.create_future()
    chunks = math.ceil(len(ips) / COLLECTOR_CHUNK)
    try:
      await self.websocket.send_json({
        "type": "ping", "id": request_id, "ips": ips,
        "timeout_seconds": timeout, "attempts": attempts,
      })
      return await asyncio.wait_for(answer, chunks * timeout * attempts + MARGIN_SECONDS)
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


def ask_ping(collector_id: int, ips: list[str], timeout: int, attempts: int):
  """Bloquea hasta tener la respuesta. No llamar desde el loop."""
  link: Optional[Link] = links.get(collector_id)
  if link is None or link.loop.is_closed():
    raise CollectorUnreachable()
  return asyncio.run_coroutine_threadsafe(link.ping(ips, timeout, attempts), link.loop).result()

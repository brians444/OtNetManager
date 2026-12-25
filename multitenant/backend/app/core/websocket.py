"""WebSocket connection manager for live updates"""
from fastapi import WebSocket
from typing import Dict, Set
import json
import logging

logger = logging.getLogger(__name__)


class ConnectionManager:
  """Conexiones por tenant y tema: un aviso solo llega a los clientes de ese
  tenant."""

  def __init__(self):
    self.connections: Dict[tuple[int, str], Set[WebSocket]] = {}

  async def connect(self, websocket: WebSocket, tenant_id: int, topics: list[str]):
    """Accept WebSocket and subscribe to topics"""
    await websocket.accept()
    for topic in topics:
      self.connections.setdefault((tenant_id, topic), set()).add(websocket)
    logger.info(f"WebSocket connected to topics: {topics}")

  def disconnect(self, websocket: WebSocket):
    """Remove WebSocket from all topics"""
    for key in list(self.connections.keys()):
      self.connections[key].discard(websocket)
      if not self.connections[key]:
        del self.connections[key]

  async def broadcast(self, tenant_id: int, topic: str, message: dict):
    """Send message to the tenant connections subscribed to a topic"""
    connections = self.connections.get((tenant_id, topic))
    if not connections:
      return

    dead_connections = set()
    for ws in list(connections):
      try:
        await ws.send_json(message)
      except Exception:
        dead_connections.add(ws)

    # Clean up dead connections
    for ws in dead_connections:
      self.disconnect(ws)

  def get_connection_count(self) -> int:
    """Get total unique connections"""
    all_ws = set()
    for ws_set in self.connections.values():
      all_ws.update(ws_set)
    return len(all_ws)


# Global instance
manager = ConnectionManager()

# Loop de asyncio de uvicorn, registrado en el lifespan. Los jobs del
# scheduler corren en hilos sin loop propio y lo necesitan para entregar
# broadcasts a las conexiones, que viven en este loop.
_main_loop = None


def set_main_loop(loop) -> None:
  global _main_loop
  _main_loop = loop


def get_main_loop():
  return _main_loop

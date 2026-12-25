"""WebSocket endpoint for live updates"""
from fastapi import APIRouter, WebSocket, WebSocketDisconnect, Query
from typing import Optional
import logging
import asyncio

from ..core.security import decode_token, ACCESS_TOKEN_TYPE
from ..core.websocket import manager

router = APIRouter()
logger = logging.getLogger(__name__)


@router.websocket("/ws")
async def websocket_endpoint(
  websocket: WebSocket,
  token: Optional[str] = Query(None),
  topics: Optional[str] = Query("dashboard,monitoring,alerts"),
):
  """WebSocket endpoint for real-time updates.

  Connect with: ws://host/ws?token=JWT&topics=dashboard,monitoring,alerts
  """
  # Validate JWT token
  if not token:
    await websocket.close(code=4001, reason="Token required")
    return

  payload = decode_token(token, expected_type=ACCESS_TOKEN_TYPE)
  tenant_id = payload.get("tenant") if payload else None
  if tenant_id is None:
    await websocket.close(code=4001, reason="Invalid token")
    return

  # Parse topics
  topic_list = [t.strip() for t in (topics or "").split(",") if t.strip()]
  if not topic_list:
    topic_list = ["dashboard", "monitoring", "alerts"]

  await manager.connect(websocket, tenant_id, topic_list)

  try:
    while True:
      # Wait for client messages (keepalive pings)
      data = await websocket.receive_text()
      if data == "ping":
        await websocket.send_text("pong")
  except WebSocketDisconnect:
    manager.disconnect(websocket)
    logger.info("WebSocket disconnected")
  except Exception as e:
    manager.disconnect(websocket)
    logger.error(f"WebSocket error: {e}")

"""Tipos compartidos por los schemas de respuesta."""
from datetime import datetime, timezone
from typing import Annotated

from pydantic import PlainSerializer


def _as_utc_iso(value: datetime) -> str:
  """Las fechas se guardan en UTC sin zona horaria (la sesion de
  PostgreSQL usa UTC; datetime.utcnow()). Sin el sufijo de zona, el navegador las toma
  como hora local: en UTC-3, un chequeo de recien aparecia 'en 3 horas'."""
  if value.tzinfo is None:
    value = value.replace(tzinfo=timezone.utc)
  return value.isoformat().replace("+00:00", "Z")


UTCDatetime = Annotated[datetime, PlainSerializer(_as_utc_iso, return_type=str, when_used="json")]

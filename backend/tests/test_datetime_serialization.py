"""Las fechas de la API salen con zona horaria: sin ella, el navegador las
toma como hora local y en UTC-3 todo aparecia corrido 3 horas."""
from datetime import datetime, timedelta, timezone

from app.schemas.types import UTCDatetime
from pydantic import BaseModel


class _Model(BaseModel):
  at: UTCDatetime


def test_naive_datetimes_are_serialized_as_utc():
  naive = datetime(2026, 11, 30, 12, 0, 0)
  assert _Model(at=naive).model_dump_json() == '{"at":"2026-11-30T12:00:00Z"}'


def test_aware_datetimes_keep_their_offset():
  aware = datetime(2026, 11, 30, 9, 0, tzinfo=timezone(timedelta(hours=-3)))
  assert _Model(at=aware).model_dump_json() == '{"at":"2026-11-30T09:00:00-03:00"}'


def test_api_responses_carry_utc_suffix(client, admin_headers, location_factory):
  location_factory(name="Planta")
  body = client.get("/api/locations", headers=admin_headers).json()
  assert body[0]["created_at"].endswith("Z")

"""Que colector mide cada equipo.

Para cada interfaz hay una lista ordenada de candidatos; la mide el primero que
este conectado. De lo mas especifico a lo mas general:

  1. los que tienen asignada su subred, como principales
  2. los que la tienen asignada como respaldo
  3. los que cubren toda la ubicacion
  4. los que son respaldo de toda la ubicacion

Un colector asignado a subredes no reemplaza a nadie fuera de ellas: podria no
llegar a esa red y daria todo por caido.

Uno pausado no es candidato, asi que toma su lugar el siguiente; pero su ubicacion
sigue siendo de colectores, y el servidor no la mide."""
from datetime import datetime, timedelta
from typing import Optional

from sqlalchemy.orm import Session, selectinload

from ..models.collector import COVERS_LOCATION, COVERS_LOCATION_BACKUP, Collector
from ..models.monitoring import DeviceStatusHistory, MonitoringConfig
from ..models.user import DeviceInterface
from ..utils.network import is_ip_in_subnet

# Da senales cada 15 s; pasado esto, lo reemplaza el siguiente
CONNECTED_WITHIN = timedelta(seconds=90)
DEFAULT_INTERVAL = 300


def is_connected(collector: Collector) -> bool:
  seen = collector.last_seen_at
  return seen is not None and datetime.utcnow() - seen < CONNECTED_WITHIN


class Coverage:
  """Reparto vigente del tenant de la sesion."""

  def __init__(self, db: Session) -> None:
    self._by_location: dict[int, list[Collector]] = {}
    for collector in db.query(Collector).options(selectinload(Collector.subnets)).filter(
      Collector.public_key.isnot(None), Collector.location_id.isnot(None)
    ).order_by(Collector.id):
      self._by_location.setdefault(collector.location_id, []).append(collector)

  def collectors_in(self, location_id: Optional[int]) -> list[Collector]:
    """Con al menos uno, el servidor no mide esa ubicacion: no llega a su red."""
    return self._by_location.get(location_id, [])

  def candidates(
    self, location_id: Optional[int], subnet_id: Optional[int], ip: Optional[str] = None,
    paused: bool = False,
  ) -> list[Collector]:
    """Con paused, solo los que lo serian si no estuvieran pausados."""
    ranked = []
    for collector in self.collectors_in(location_id):
      if collector.paused != paused:
        continue
      ranks = [
        int(assigned.is_backup) for assigned in collector.subnets
        if assigned.subnet_id == subnet_id
        # Interfaz cargada sin subred: se deduce de la IP
        or (subnet_id is None and ip and is_ip_in_subnet(ip, assigned.subnet.subnet))
      ]
      if collector.coverage == COVERS_LOCATION:
        ranks.append(2)
      elif collector.coverage == COVERS_LOCATION_BACKUP:
        ranks.append(3)
      if ranks:
        ranked.append((min(ranks), collector.id, collector))
    return [collector for *_, collector in sorted(ranked, key=lambda r: r[:2])]

  def candidates_for(self, interface: DeviceInterface) -> list[Collector]:
    return self.candidates(
      interface.device.location_id, interface.subnet_id, interface.ip_address)

  def responsible_for(self, interface: DeviceInterface) -> Optional[Collector]:
    return next(filter(is_connected, self.candidates_for(interface)), None)


class CurrentStatus:
  """Ultimo estado conocido de una interfaz."""

  def __init__(self, status="unknown", last_check=None, latency_ms=None, measured_by=None) -> None:
    self.status = status
    self.last_check = last_check
    self.latency_ms = latency_ms
    self.measured_by = measured_by


def current_statuses(db: Session, interfaces: list[DeviceInterface]) -> dict[int, CurrentStatus]:
  """Estado actual por interfaz. Si le toca a un colector y ninguno la esta
  midiendo es "unknown": no se sabe, que no es lo mismo que caido."""
  latest = {
    row.interface_id: row
    for row in db.query(DeviceStatusHistory).filter(
      DeviceStatusHistory.interface_id.in_([i.id for i in interfaces])
    ).distinct(DeviceStatusHistory.interface_id).order_by(
      DeviceStatusHistory.interface_id, DeviceStatusHistory.checked_at.desc(),
      DeviceStatusHistory.id.desc(),
    )
  }
  coverage = Coverage(db)
  config = db.query(MonitoringConfig).first()
  interval = config.ping_interval_seconds if config else DEFAULT_INTERVAL
  # Alcanza para que un respaldo tome el lugar sin pasar por "unknown"
  oldest = datetime.utcnow() - timedelta(seconds=2 * interval) - CONNECTED_WITHIN * 2
  names = dict(db.query(Collector.id, Collector.name).all())

  result = {}
  for interface in interfaces:
    row = latest.get(interface.id)
    if row is None:
      result[interface.id] = CurrentStatus()
      continue
    known = not coverage.collectors_in(interface.device.location_id) or (
      row.checked_at >= oldest and coverage.responsible_for(interface) is not None
    )
    result[interface.id] = CurrentStatus(
      status=row.status if known else "unknown", last_check=row.checked_at,
      latency_ms=row.latency_ms if known else None, measured_by=names.get(row.collector_id),
    )
  return result

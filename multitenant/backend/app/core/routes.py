"""Por donde sale cada colector: directo al servidor o a traves de otro (relay).

La web solo autoriza. En cada equipo se define donde escucha el relay
(relay.txt) y que salidas prueba el que esta detras (salida.txt); al conectarse
informa cual esta usando."""
from datetime import datetime, timedelta
from typing import Optional

from sqlalchemy.orm import Session

from ..models.collector import Collector, CollectorRoute
from .coverage import is_connected

# Colectores en cadena, como mucho. Igual que en collector/src/salida.rs
MAX_CHAIN = 4
# Cuando cae un relay, los de atras dejan de dar senales casi juntos pero no a
# la vez: se lo da por caido antes, para no culpar a los otros. Son tres latidos
RELAY_SILENT_AFTER = timedelta(seconds=45)


class RouteError(ValueError):
  """Autorizacion que no se puede dar."""


def check_routes(relays: dict[int, set[int]]) -> None:
  """relays: por cual puede salir cada colector. Sin circulos ni cadenas de mas
  de MAX_CHAIN."""
  def length(collector: int, seen: tuple[int, ...]) -> int:
    if collector in seen:
      raise RouteError("Los colectores no pueden salir uno por el otro en círculo")
    if len(seen) == MAX_CHAIN:
      raise RouteError(f"Se pueden encadenar hasta {MAX_CHAIN} colectores")
    return 1 + max((length(r, (*seen, collector)) for r in relays.get(collector, ())), default=0)

  for collector in relays:
    length(collector, ())


class Routes:
  """Salidas en uso del tenant de la sesion."""

  def __init__(self, db: Session) -> None:
    self._collectors = {c.id: c for c in db.query(Collector)}
    self._relay_of = {
      route.collector_id: self._collectors[route.relay_id]
      for route in db.query(CollectorRoute).filter(CollectorRoute.in_use.is_(True))
    }

  def relay_of(self, collector: Collector) -> Optional[Collector]:
    """Por el que sale, o salio la ultima vez que se conecto."""
    return self._relay_of.get(collector.id)

  def relays_of(self, collector: Collector) -> list[Collector]:
    """Toda la cadena, del mas cercano al ultimo."""
    chain = []
    while (relay := self.relay_of(collector)) is not None and relay not in chain:
      chain.append(relay)
      collector = relay
    return chain

  def without_route(self, collector: Collector) -> bool:
    """No esta conectado porque el relay tampoco, o porque esta pausado: de el no se
    sabe nada."""
    relay = self.relay_of(collector)
    if relay is None or is_connected(collector):
      return False
    if relay.relay_paused:
      return True
    seen = relay.last_seen_at
    return seen is None or datetime.utcnow() - seen >= RELAY_SILENT_AFTER

  def cut_off_by(self, relay: Collector) -> list[Collector]:
    """Los que se quedaron sin conexion por salir a traves de este."""
    return [
      c for c in self._collectors.values()
      if c is not relay and relay in self.relays_of(c) and self.without_route(c)
    ]

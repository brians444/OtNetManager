"""Las listas devuelven todas las filas por defecto: el frontend filtra y pagina
en el cliente, asi que un tope de 100 dejaba registros invisibles."""
from app.models.user import Instalacion, Location, Sector

TOTAL = 130


def test_lists_return_every_row_by_default(client, admin_headers, db_session):
  location = Location(name="Planta")
  db_session.add(location)
  db_session.flush()
  sectors = [Sector(name=f"PAD{i}", location_id=location.id) for i in range(TOTAL)]
  db_session.add_all(sectors)
  db_session.flush()
  db_session.add_all(Instalacion(name=f"Tablero {i}", locacion_id=sectors[i].id) for i in range(TOTAL))
  db_session.add_all(Location(name=f"Sitio {i}") for i in range(TOTAL))
  db_session.commit()

  for path, expected in [
    ("/api/locations/sectors", TOTAL),
    ("/api/locations/instalaciones", TOTAL),
    ("/api/locations", TOTAL + 1),
  ]:
    r = client.get(path, headers=admin_headers)
    assert r.status_code == 200, r.text
    assert len(r.json()) == expected, path


def test_explicit_limit_still_works(client, admin_headers, db_session):
  db_session.add_all(Location(name=f"Sitio {i}") for i in range(5))
  db_session.commit()
  r = client.get("/api/locations", headers=admin_headers, params={"skip": 1, "limit": 2})
  assert len(r.json()) == 2
  assert client.get("/api/locations", headers=admin_headers, params={"limit": 0}).status_code == 422

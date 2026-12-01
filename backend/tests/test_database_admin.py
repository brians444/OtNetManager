"""Migracion entre bases, copia de datos y ciclo de escritura dual
(enable -> resync -> cutover). Los endpoints basicos de config estan en
test_scan_config_ws.py."""
from pathlib import Path

import pytest
import yaml
from sqlalchemy import create_engine, inspect, text

import app.api.config as config_module
from app.core.database import Base

BACKEND_DIR = Path(__file__).parent.parent


def _sqlite_url(path) -> str:
  return f"sqlite:///{path}"


@pytest.fixture()
def isolated_config(tmp_path, monkeypatch):
  def _write(database: dict):
    config_file = tmp_path / "config.yaml"
    config_file.write_text(yaml.safe_dump({"database": database}), encoding="utf-8")
    return config_file

  monkeypatch.setattr(config_module, "CONFIG_PATH", str(tmp_path / "config.yaml"))
  monkeypatch.chdir(tmp_path)  # save_config deja config_backup_*.yaml en el cwd
  return _write


def _saved(config_file):
  return yaml.safe_load(config_file.read_text(encoding="utf-8"))["database"]


# ========== COPIA DE DATOS ==========

def test_copy_all_data_preserves_ids_and_is_idempotent(tmp_path):
  source = tmp_path / "origen.db"
  target = tmp_path / "destino.db"
  for path in (source, target):
    Base.metadata.create_all(create_engine(_sqlite_url(path)))

  src = create_engine(_sqlite_url(source))
  with src.begin() as conn:
    conn.execute(text("INSERT INTO locations (id, name) VALUES (7, 'FDP'), (42, 'LBAS')"))
    conn.execute(text("INSERT INTO sectors (id, name, location_id) VALUES (3, 'FDP:PAD1', 7)"))

  results = config_module._copy_all_data(_sqlite_url(source), _sqlite_url(target))
  rows = {r["name"]: r["rows"] for r in results}
  assert rows["locations"] == 2 and rows["sectors"] == 1

  tgt = create_engine(_sqlite_url(target))
  with tgt.connect() as conn:
    assert conn.execute(text("SELECT id, name FROM locations ORDER BY id")).all() == [(7, "FDP"), (42, "LBAS")]
    assert conn.execute(text("SELECT location_id FROM sectors WHERE id = 3")).scalar() == 7

  # Re-copiar (resync) actualiza por PK en lugar de duplicar o fallar
  with src.begin() as conn:
    conn.execute(text("UPDATE locations SET name = 'FDP-2' WHERE id = 7"))
  config_module._copy_all_data(_sqlite_url(source), _sqlite_url(target))
  with tgt.connect() as conn:
    assert conn.execute(text("SELECT COUNT(*) FROM locations")).scalar() == 2
    assert conn.execute(text("SELECT name FROM locations WHERE id = 7")).scalar() == "FDP-2"


def test_alembic_chain_matches_models(tmp_path, monkeypatch):
  """La cadena completa de migraciones sobre una base vacia tiene que crear
  exactamente las tablas que declaran los modelos: si alguien agrega un
  modelo sin su migracion, una instalacion nueva queda incompleta."""
  monkeypatch.chdir(BACKEND_DIR)
  target = tmp_path / "fresh.db"
  config_module._run_alembic_upgrade(_sqlite_url(target))

  created = set(inspect(create_engine(_sqlite_url(target))).get_table_names()) - {"alembic_version"}
  assert created == set(Base.metadata.tables)


def _alembic_upgrade_with(monkeypatch, primary, secondary_url):
  """Corre `alembic upgrade head` como install.bat, con config.yaml simulado:
  base primaria y, opcionalmente, una secundaria de escritura dual."""
  from types import SimpleNamespace

  from alembic import command
  from alembic.config import Config

  from app.core.config import settings

  secondary = SimpleNamespace(enabled=True, url=secondary_url) if secondary_url else None
  monkeypatch.setattr(settings, "database", SimpleNamespace(url=_sqlite_url(primary), secondary=secondary))
  monkeypatch.delenv("ALEMBIC_OVERRIDE_DATABASE_URL", raising=False)
  monkeypatch.chdir(BACKEND_DIR)
  command.upgrade(Config("alembic.ini"), "head")


def _revision(path):
  with create_engine(_sqlite_url(path)).connect() as conn:
    return conn.execute(text("SELECT version_num FROM alembic_version")).scalar()


def test_alembic_upgrade_also_migrates_dual_write_secondary(tmp_path, monkeypatch):
  """Si la secundaria queda en una revision vieja, cada escritura a una
  columna nueva falla en el espejo (ej. users.totp_last_step)."""
  primary, secondary = tmp_path / "primaria.db", tmp_path / "secundaria.db"
  _alembic_upgrade_with(monkeypatch, primary, _sqlite_url(secondary))

  assert _revision(secondary) == _revision(primary)
  columns = {c["name"] for c in inspect(create_engine(_sqlite_url(secondary))).get_columns("users")}
  assert {"totp_secret", "totp_enabled", "totp_last_step"} <= columns


def test_alembic_upgrade_survives_unreachable_secondary(tmp_path, monkeypatch):
  primary = tmp_path / "primaria.db"
  unreachable = _sqlite_url(tmp_path / "no-existe" / "secundaria.db")
  _alembic_upgrade_with(monkeypatch, primary, unreachable)
  assert _revision(primary) is not None


# ========== MIGRACION ==========

def test_migrate_to_same_type_rejected(client, admin_headers, isolated_config):
  isolated_config({"type": "sqlite", "name": "ipcontroller"})
  response = client.post(
    "/api/config/database/migrate", headers=admin_headers, json={"type": "sqlite", "name": "otra"}
  )
  assert response.status_code == 400


def test_migrate_admin_only(client, regular_headers, isolated_config):
  isolated_config({"type": "sqlite", "name": "ipcontroller"})
  body = {"type": "postgresql", "host": "h", "user": "u", "password": "p", "name": "db"}
  assert client.post("/api/config/database/migrate", headers=regular_headers, json=body).status_code == 403
  assert client.post("/api/config/database/dual-write/enable", headers=regular_headers, json=body).status_code == 403
  assert client.post("/api/config/database/dual-write/resync", headers=regular_headers).status_code == 403
  assert client.post("/api/config/database/backup", headers=regular_headers).status_code == 403


@pytest.fixture()
def named_sqlite_db():
  """Un .db con nombre propio donde lo pone build_database_url (backend/)."""
  path = BACKEND_DIR / "zz_test_planta.db"
  path.write_bytes(b"contenido-de-planta")
  yield path
  path.unlink(missing_ok=True)


def test_database_backup_uses_configured_sqlite_name(
  client, admin_headers, isolated_config, named_sqlite_db, tmp_path
):
  isolated_config({"type": "sqlite", "name": "zz_test_planta"})
  response = client.post("/api/config/database/backup", headers=admin_headers)
  assert response.status_code == 200
  backup_file = tmp_path / response.json()["backup_file"]
  assert backup_file.read_bytes() == named_sqlite_db.read_bytes()


def test_database_backup_missing_file_returns_500(client, admin_headers, isolated_config):
  isolated_config({"type": "sqlite", "name": "zz_test_no_existe"})
  assert client.post("/api/config/database/backup", headers=admin_headers).status_code == 500


# ========== ESCRITURA DUAL ==========

@pytest.fixture()
def fake_migration(monkeypatch):
  """Sin PostgreSQL en los tests: se simula el esquema y la copia, y se
  registra contra que URLs se llamaron."""
  calls = []
  monkeypatch.setattr(config_module, "_run_alembic_upgrade", lambda url: calls.append(("alembic", url)))
  monkeypatch.setattr(
    config_module, "_copy_all_data",
    lambda src, dst: calls.append(("copy", src, dst)) or [{"name": "devices", "rows": 3}],
  )
  monkeypatch.setattr(
    config_module, "test_database_connection",
    lambda *a, **k: config_module.ConnectionTest(success=True, message="ok"),
  )
  return calls


SECONDARY = {"type": "postgresql", "host": "pg", "port": 5432, "user": "u", "password": "p", "name": "ipc"}


def test_dual_write_full_cycle(client, admin_headers, isolated_config, fake_migration):
  from app.core import database as database_module

  config_file = isolated_config({"type": "sqlite", "name": "ipcontroller"})
  database_module._record_dual_write_error("error viejo")

  enabled = client.post("/api/config/database/dual-write/enable", headers=admin_headers, json=SECONDARY)
  assert enabled.status_code == 200
  assert enabled.json()["tables"] == [{"name": "devices", "rows": 3}]
  assert [c[0] for c in fake_migration] == ["alembic", "copy"]
  assert fake_migration[1][2].startswith("postgresql+psycopg2://u:p@pg:5432/ipc")
  assert _saved(config_file)["secondary"] == {**SECONDARY, "enabled": True}
  assert database_module.get_dual_write_error_state() == (None, None)  # se limpia el error previo

  status = client.get("/api/config/database/dual-write/status", headers=admin_headers).json()
  assert status["enabled"] is True

  resync = client.post("/api/config/database/dual-write/resync", headers=admin_headers)
  assert resync.status_code == 200
  # resync actualiza primero el esquema de la secundaria y despues copia
  assert [c[0] for c in fake_migration[-2:]] == ["alembic", "copy"]
  assert fake_migration[-2][1] == fake_migration[-1][2]

  cutover = client.post("/api/config/database/cutover", headers=admin_headers)
  assert cutover.status_code == 200
  assert _saved(config_file) == SECONDARY  # la secundaria es la nueva principal, sin "enabled"


def test_dual_write_disable(client, admin_headers, isolated_config):
  config_file = isolated_config({"type": "sqlite", "name": "ipc", "secondary": {**SECONDARY, "enabled": True}})
  assert client.post("/api/config/database/dual-write/disable", headers=admin_headers).status_code == 200
  assert _saved(config_file)["secondary"]["enabled"] is False

  # sin secundaria habilitada no hay resync ni cutover
  assert client.post("/api/config/database/dual-write/resync", headers=admin_headers).status_code == 400
  assert client.post("/api/config/database/cutover", headers=admin_headers).status_code == 400


def test_dual_write_enable_validations(client, admin_headers, isolated_config, monkeypatch):
  isolated_config({"type": "sqlite", "name": "ipc"})
  same_type = client.post(
    "/api/config/database/dual-write/enable", headers=admin_headers, json={"type": "sqlite", "name": "x"}
  )
  assert same_type.status_code == 400

  monkeypatch.setattr(
    config_module, "test_database_connection",
    lambda *a, **k: config_module.ConnectionTest(success=False, message="sin red"),
  )
  unreachable = client.post("/api/config/database/dual-write/enable", headers=admin_headers, json=SECONDARY)
  assert unreachable.status_code == 400


def test_dual_write_enable_failure_leaves_config_untouched(
  client, admin_headers, isolated_config, fake_migration, monkeypatch
):
  config_file = isolated_config({"type": "sqlite", "name": "ipc"})
  before = config_file.read_text(encoding="utf-8")

  def boom(src, dst):
    raise RuntimeError("se corto la conexion")

  monkeypatch.setattr(config_module, "_copy_all_data", boom)
  response = client.post("/api/config/database/dual-write/enable", headers=admin_headers, json=SECONDARY)
  assert response.status_code == 500
  assert config_file.read_text(encoding="utf-8") == before


def test_migrate_success_updates_config_after_copy(
  client, admin_headers, isolated_config, fake_migration, named_sqlite_db
):
  config_file = isolated_config({"type": "sqlite", "name": "zz_test_planta"})

  response = client.post("/api/config/database/migrate", headers=admin_headers, json=SECONDARY)
  assert response.status_code == 200
  assert response.json()["backup_file"].startswith("zz_test_planta_backup_")
  assert "PostgreSQL" in response.json()["message"]
  assert _saved(config_file) == SECONDARY


def test_migrate_failure_keeps_original_config(
  client, admin_headers, isolated_config, fake_migration, monkeypatch, named_sqlite_db
):
  config_file = isolated_config({"type": "sqlite", "name": "zz_test_planta"})
  monkeypatch.setattr(config_module, "_run_alembic_upgrade", lambda url: (_ for _ in ()).throw(RuntimeError("x")))

  response = client.post("/api/config/database/migrate", headers=admin_headers, json=SECONDARY)
  assert response.status_code == 500
  assert _saved(config_file) == {"type": "sqlite", "name": "zz_test_planta"}

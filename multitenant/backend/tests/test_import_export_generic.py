"""Import/export generico (por tabla). El reporte legible de dispositivos y
las credenciales estan en test_import_export.py."""
import csv
import io
import json
import re
import sys

import pytest

from app.core import provisioning


def _upload(client, headers, entity_type, content, filename="data.csv", endpoint="import", **form):
  data = {"entity_type": entity_type, "merge_mode": "true", "dry_run": "false", **form}
  if endpoint == "import/preview":
    data = {"entity_type": entity_type}
  return client.post(
    f"/api/import-export/{endpoint}", headers=headers, data=data,
    files={"file": (filename, content, "text/csv")},
  )


def _preview_statuses(client, headers, entity_type, content, filename="data.csv"):
  body = _upload(client, headers, entity_type, content, filename, endpoint="import/preview").json()
  return [(i["status"], i["message"]) for i in body["items"]]


# ========== PREVIEW / VALIDACION ==========

def test_preview_rejects_unknown_entity_and_extension(client, admin_headers):
  assert _upload(client, admin_headers, "naves", "a\n1\n", endpoint="import/preview").status_code == 400
  assert _upload(
    client, admin_headers, "locations", "name\nX\n", filename="data.txt", endpoint="import/preview"
  ).status_code == 400
  assert _upload(client, admin_headers, "naves", "a\n1\n").status_code == 400


def test_preview_reports_missing_required_fields(client, admin_headers):
  statuses = _preview_statuses(client, admin_headers, "subnets", "name;subnet;max_devices\nS1;;10\n")
  assert statuses[0][0] == "error"
  assert "subnet" in statuses[0][1]


@pytest.mark.parametrize("entity_type,csv_content,expected", [
  ("subnets", "name;subnet;max_devices\nS1;10.0.0.0;10\n", "error"),
  ("subnets", "name;subnet;max_devices\nS1;10.0.0.0/24;10\n", "valid"),
  ("users", "username;email;password\nu1;no-es-mail;Clave12345\n", "error"),
  ("interfaces", "device_id;name;ip_address\n1;eth0;999.1.1.1\n", "error"),
  ("interfaces", "device_id;name;mac_address\n1;eth0;zz\n", "warning"),
  ("vlans", "vlan_number;name\nveinte;OT\n", "error"),
  ("vlans", "vlan_number;name\n5000;OT\n", "warning"),
  ("vlans", "vlan_number;name\n20;OT\n", "valid"),
])
def test_preview_validations(client, admin_headers, entity_type, csv_content, expected):
  assert _preview_statuses(client, admin_headers, entity_type, csv_content)[0][0] == expected


def test_preview_warns_on_existing_user(client, admin_headers, regular_user):
  content = f"username;email;password\n{regular_user.username};x@test.com;Clave12345\n"
  status, message = _preview_statuses(client, admin_headers, "users", content)[0]
  assert status == "warning" and "ya existe" in message


@pytest.mark.parametrize("payload", [
  [{"name": "A"}, {"name": "B"}],
  {"data": [{"name": "A"}, {"name": "B"}]},
])
def test_preview_accepts_json_list_or_data_wrapper(client, admin_headers, payload):
  body = _upload(
    client, admin_headers, "locations", json.dumps(payload), filename="d.json", endpoint="import/preview"
  ).json()
  assert body["total_rows"] == 2 and body["valid_rows"] == 2


def test_preview_accepts_single_json_object(client, admin_headers):
  body = _upload(
    client, admin_headers, "locations", json.dumps({"name": "A"}), filename="d.json", endpoint="import/preview"
  ).json()
  assert body["total_rows"] == 1


# ========== IMPORT GENERICO ==========

def test_import_locations_then_merge_by_name(client, admin_headers, db_session):
  from app.models.user import Location

  first = _upload(client, admin_headers, "locations", "name;description\nFDP;Vieja\nLBAS;\n")
  assert first.json()["imported_count"] == 2

  second = _upload(client, admin_headers, "locations", "name;description\nFDP;Nueva\n")
  assert second.json()["imported_count"] == 1
  db_session.expire_all()
  assert db_session.query(Location).count() == 2  # actualizo, no duplico
  assert db_session.query(Location).filter_by(name="FDP").one().description == "Nueva"
  assert db_session.query(Location).filter_by(name="LBAS").one().description is None  # "" -> NULL


def test_import_dry_run_writes_nothing(client, admin_headers, db_session):
  from app.models.user import Location

  response = _upload(client, admin_headers, "locations", "name\nFDP\n", dry_run="true")
  assert response.json()["preview"]["valid_rows"] == 1
  assert db_session.query(Location).count() == 0


def test_import_replace_mode_deletes_existing_rows(client, admin_headers, db_session, asset_type_factory):
  from app.models.user import AssetType

  asset_type_factory("Viejo")
  _upload(client, admin_headers, "asset_types", "name\nNuevo\n", merge_mode="false")
  db_session.expire_all()
  assert [a.name for a in db_session.query(AssetType).all()] == ["Nuevo"]


def test_import_casts_ints_and_collects_row_errors(client, admin_headers, db_session, location_factory):
  from app.models.user import Sector

  loc = location_factory(name="FDP")
  content = f"name;location_id\nFDP:PAD1;{loc.id}\nHuerfano;999\n"
  body = _upload(client, admin_headers, "sectors", content).json()
  assert body["imported_count"] == 1
  assert len(body["errors"]) == 1 and "ForeignKeyViolation" in body["errors"][0]
  db_session.expire_all()
  assert db_session.query(Sector).one().location_id == loc.id


def test_import_errors_report_row_number(client, admin_headers, location_factory):
  loc = location_factory(name="FDP")
  content = f"name;location_id\nFDP:PAD1;{loc.id}\nHuerfano;999\n"
  body = _upload(client, admin_headers, "sectors", content).json()
  assert "fila 2" in body["errors"][0]


def test_import_interfaces_parses_booleans(client, admin_headers, db_session, device_factory):
  from app.models.user import DeviceInterface

  device = device_factory(name="PLC")
  content = f"device_id;name;ip_address;is_primary\n{device.id};eth0;10.0.0.5;True\n{device.id};eth1;;no\n"
  assert _upload(client, admin_headers, "interfaces", content).json()["imported_count"] == 2
  flags = {i.name: i.is_primary for i in db_session.query(DeviceInterface).all()}
  assert flags == {"eth0": True, "eth1": False}


def test_import_subnets_never_overwrites_current_devices(client, admin_headers, db_session):
  from app.models.user import Subnet

  content = "name;subnet;max_devices;current_devices\nS1;10.0.0.0/24;50;999\n"
  _upload(client, admin_headers, "subnets", content)
  db_session.expire_all()
  assert db_session.query(Subnet).one().current_devices in (0, None)


def test_import_users_hashes_password_and_merges(client, admin_headers, db_session, regular_user):
  created = _upload(client, admin_headers, "users", "username;email;password\nnuevo;n@test.com;ClaveNueva1\n")
  assert created.json()["imported_count"] == 1
  login = client.post("/api/auth/login", data={"username": "nuevo", "password": "ClaveNueva1"})
  assert login.status_code == 200

  merged = _upload(
    client, admin_headers, "users",
    f"username;email;password\n{regular_user.username};cambiado@test.com;ClaveCambiada1\n",
  )
  assert merged.json()["imported_count"] == 1
  db_session.expire_all()
  db_session.refresh(regular_user)
  assert regular_user.email == "cambiado@test.com"
  assert client.post(
    "/api/auth/login", data={"username": regular_user.username, "password": "ClaveCambiada1"}
  ).status_code == 200


def test_import_users_requires_password_only_for_new_ones(client, admin_headers, regular_user):
  content = f"username;email;password\n{regular_user.username};x@test.com;\nnuevo;n@test.com;\n"
  rows = _preview_statuses(client, admin_headers, "users", content)
  assert [row[0] for row in rows] == ["warning", "error"]


def test_users_export_reimport_roundtrip(client, admin_headers, db_session, regular_user):
  from app.models.user import User

  export = client.post(
    "/api/import-export/export", headers=admin_headers, data={"entity_type": "users", "format": "csv"}
  ).json()
  raw = client.get(f"/api/import-export/download/{export['filename']}", headers=admin_headers).content
  assert b"hashed_password" not in raw
  provisioning.remove_from_tenant(db_session, regular_user)
  db_session.commit()

  # Sin contrasenas en el archivo no se puede recrear la cuenta borrada...
  _upload(client, admin_headers, "users", raw, merge_mode="true")
  assert db_session.query(User).filter_by(username="user_test").count() == 0
  # ...pero agregandolas si
  raw = raw.decode("utf-8-sig").replace("username", "password;username", 1).splitlines()
  rows = [raw[0]] + [re.sub(r"^(\d+;)", r"\1ClaveNueva1;", line) for line in raw[1:]]
  body = _upload(client, admin_headers, "users", "\n".join(rows), merge_mode="true").json()
  assert body["errors"] is None
  db_session.expire_all()
  assert db_session.query(User).filter_by(username="user_test").count() == 1


# ========== EXPORT GENERICO ==========

def test_export_json_and_validations(client, admin_headers, location_factory):
  location_factory(name="FDP")
  export = client.post(
    "/api/import-export/export", headers=admin_headers, data={"entity_type": "locations", "format": "json"}
  ).json()
  assert export["record_count"] == 1
  raw = client.get(f"/api/import-export/download/{export['filename']}", headers=admin_headers)
  assert json.loads(raw.content)[0]["name"] == "FDP"

  assert client.post(
    "/api/import-export/export", headers=admin_headers, data={"entity_type": "locations", "format": "xml"}
  ).status_code == 400
  assert client.post(
    "/api/import-export/export", headers=admin_headers, data={"entity_type": "naves", "format": "csv"}
  ).status_code == 400


def test_export_empty_table_csv(client, admin_headers):
  export = client.post(
    "/api/import-export/export", headers=admin_headers, data={"entity_type": "vlans", "format": "csv"}
  ).json()
  assert export["record_count"] == 0


def test_import_export_admin_only(client, regular_headers):
  assert client.post(
    "/api/import-export/export", headers=regular_headers, data={"entity_type": "locations", "format": "csv"}
  ).status_code == 403
  assert _upload(client, regular_headers, "locations", "name\nX\n").status_code == 403
  assert client.get("/api/import-export/download/x.csv", headers=regular_headers).status_code == 403


def test_download_missing_file(client, admin_headers):
  assert client.get("/api/import-export/download/no-existe.csv", headers=admin_headers).status_code == 404


def test_download_rejects_path_traversal(client, admin_headers):
  response = client.get("/api/import-export/download/..%5Cconfig.yaml", headers=admin_headers)
  assert response.status_code in (400, 404)


def test_import_rejects_invalid_boolean_with_row_number(client, admin_headers, device_factory):
  device = device_factory(name="PLC")
  content = f"device_id;name;is_primary\n{device.id};eth0;quizas\n"
  body = _upload(client, admin_headers, "interfaces", content).json()
  assert body["imported_count"] == 0
  assert "fila 1" in body["errors"][0] and "is_primary" in body["errors"][0]


@pytest.mark.parametrize("name", ["..%5C..%5Cconfig.yaml", "..%5Cexports%5Cx.csv", "%2E%2E%5Cconfig.yaml"])
def test_download_rejects_backslash_names(client, admin_headers, name):
  assert client.get(f"/api/import-export/download/{name}", headers=admin_headers).status_code in (400, 404)

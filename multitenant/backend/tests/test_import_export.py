import csv
import io


def test_export_devices_report_shape(
  client, admin_headers, location_factory, sector_factory, instalacion_factory,
  subnet_factory, device_factory, interface_factory
):
  loc = location_factory(name="FDP")
  sector = sector_factory(name="FDP:PAD1", location_id=loc.id)
  inst = instalacion_factory(name="Tablero 5", locacion_id=sector.id)
  subnet = subnet_factory(name="SUB24", cidr="10.10.20.0/24", location_id=loc.id)

  with_ifaces = device_factory(
    name="Tablero 5-PLC", location_id=loc.id, sector_id=sector.id, instalacion_id=inst.id,
  )
  interface_factory(with_ifaces.id, name="eth0", ip_address="10.10.20.5", subnet_id=subnet.id, is_primary=True)
  interface_factory(with_ifaces.id, name="eth1", ip_address="10.10.20.6", subnet_id=subnet.id, is_primary=False)

  device_factory(name="SinInterfaces")
  device_factory(name="SinMonitoreo", monitoring_enabled=False)

  export_response = client.post(
    "/api/import-export/export",
    headers=admin_headers,
    data={"entity_type": "devices_report", "format": "csv"},
  )
  assert export_response.status_code == 200
  filename = export_response.json()["filename"]

  download_response = client.get(f"/api/import-export/download/{filename}", headers=admin_headers)
  assert download_response.status_code == 200

  text = download_response.content.decode("utf-8-sig")
  assert text.splitlines()[0].startswith("device_name;")
  rows = list(csv.DictReader(io.StringIO(text), delimiter=";"))
  assert rows[0]["device_name"] == rows[0]["device_name"]  # columna existe
  by_name = {}
  for r in rows:
    by_name.setdefault(r["device_name"], []).append(r)

  assert len(by_name["Tablero 5-PLC"]) == 2  # una fila por interfaz
  assert {r["ip_address"] for r in by_name["Tablero 5-PLC"]} == {"10.10.20.5", "10.10.20.6"}
  assert by_name["Tablero 5-PLC"][0]["ubicacion"] == "FDP"
  assert by_name["Tablero 5-PLC"][0]["subred"] == "SUB24"

  assert len(by_name["SinInterfaces"]) == 1  # sin interfaces: una fila con campos vacios
  assert by_name["SinInterfaces"][0]["ip_address"] == ""

  assert by_name["Tablero 5-PLC"][0]["monitoreo_habilitado"] == "Si"
  assert by_name["SinMonitoreo"][0]["monitoreo_habilitado"] == "No"


def _upload_csv(client, headers, entity_type, csv_content, endpoint="import"):
  files = {"file": ("report.csv", csv_content, "text/csv")}
  return client.post(
    f"/api/import-export/{endpoint}",
    headers=headers,
    data={"entity_type": entity_type, "merge_mode": "true", "dry_run": "false"},
    files=files,
  )


def test_import_devices_report_creates_and_updates(
  client, admin_headers, location_factory, sector_factory, instalacion_factory, device_factory
):
  loc = location_factory(name="FDP")
  sector = sector_factory(name="FDP:PAD1", location_id=loc.id)
  instalacion_factory(name="Tablero 5", locacion_id=sector.id)
  existing = device_factory(name="Tablero 5-PLC", location_id=loc.id, part_number="6ES7-1")

  csv_content = (
    "device_name,hostname,ubicacion,locacion,instalacion,tipo_activo,modelo,marca,detalle,"
    "interfaz,ip_address,mac_address,subred,es_primaria,descripcion_interfaz\n"
    "Tablero 5-PLC,,FDP,FDP:PAD1,Tablero 5,,ET200-NUEVO,Siemens,,eth0,10.10.20.5,,,Si,\n"
    "Equipo Nuevo,,FDP,FDP:PAD1,Tablero 5,,,,,eth0,10.10.20.7,,,Si,\n"
  )
  response = _upload_csv(client, admin_headers, "devices_report", csv_content)
  assert response.status_code == 200
  assert response.json()["imported_count"] == 2

  updated = client.get(f"/api/devices/{existing.id}", headers=admin_headers).json()
  assert updated["model"] == "ET200-NUEVO"
  assert updated["part_number"] == "6ES7-1"  # la columna no vino: no se borra

  all_devices = client.get("/api/devices", headers=admin_headers).json()
  names = [d["name"] for d in all_devices]
  assert "Equipo Nuevo" in names

  # el CSV no tiene columna 'monitoreo_habilitado': el equipo nuevo debe
  # quedar con el default (habilitado), y el existente no debe cambiar
  nuevo = next(d for d in all_devices if d["name"] == "Equipo Nuevo")
  assert nuevo["monitoring_enabled"] is True


def test_import_devices_report_sets_monitoring_enabled(
  client, admin_headers, location_factory, sector_factory, instalacion_factory
):
  loc = location_factory(name="FDP")
  sector = sector_factory(name="FDP:PAD1", location_id=loc.id)
  instalacion_factory(name="Tablero 5", locacion_id=sector.id)

  csv_content = (
    "device_name,ubicacion,locacion,instalacion,monitoreo_habilitado,interfaz,ip_address,es_primaria\n"
    "ConMonitoreo,FDP,FDP:PAD1,Tablero 5,Si,eth0,10.10.20.8,Si\n"
    "SinMonitoreo,FDP,FDP:PAD1,Tablero 5,No,eth0,10.10.20.9,Si\n"
  )
  response = _upload_csv(client, admin_headers, "devices_report", csv_content)
  assert response.status_code == 200
  assert response.json()["imported_count"] == 2

  all_devices = client.get("/api/devices", headers=admin_headers).json()
  by_name = {d["name"]: d for d in all_devices}
  assert by_name["ConMonitoreo"]["monitoring_enabled"] is True
  assert by_name["SinMonitoreo"]["monitoring_enabled"] is False


def test_import_devices_report_preserves_monitoring_flag_when_column_missing(
  client, admin_headers, device_factory
):
  """Reimportar un export viejo (sin la columna monitoreo_habilitado) no
  debe tocar el estado de monitoreo de un equipo que ya existia."""
  device_factory(name="YaDeshabilitado", monitoring_enabled=False)

  csv_content = "device_name,modelo\nYaDeshabilitado,NuevoModelo\n"
  response = _upload_csv(client, admin_headers, "devices_report", csv_content)
  assert response.status_code == 200

  updated = client.get("/api/devices", headers=admin_headers).json()
  device = next(d for d in updated if d["name"] == "YaDeshabilitado")
  assert device["model"] == "NuevoModelo"
  assert device["monitoring_enabled"] is False


def test_import_devices_report_accepts_name_as_device_name_alias(client, admin_headers):
  """Compatibilidad: un CSV con columna 'name' (export crudo de 'devices')
  en vez de 'device_name' debe seguir funcionando."""
  csv_content = "name,ip_address,interfaz\nEquipoViejoCSV,10.0.0.5,eth0\n"
  response = _upload_csv(client, admin_headers, "devices_report", csv_content)
  assert response.status_code == 200
  assert response.json()["imported_count"] == 1

  all_devices = client.get("/api/devices", headers=admin_headers).json()
  assert any(d["name"] == "EquipoViejoCSV" for d in all_devices)


def test_import_devices_report_unmatched_location_is_warning_not_error(client, admin_headers):
  csv_content = (
    "device_name,ubicacion,locacion,instalacion\n"
    "EquipoSinUbicacion,ZonaInexistente,SectorInexistente,InstalacionInexistente\n"
  )
  preview = _upload_csv(client, admin_headers, "devices_report", csv_content, endpoint="import/preview")
  assert preview.status_code == 200
  body = preview.json()
  assert body["errors"] == 0
  assert body["warnings"] == 1
  assert body["items"][0]["status"] == "warning"


def test_reimporting_unmodified_export_is_idempotent(
  client, admin_headers, device_factory, interface_factory
):
  device = device_factory(name="Idempotente")
  interface_factory(device.id, name="eth0", ip_address="10.0.0.9", is_primary=True)

  export_response = client.post(
    "/api/import-export/export",
    headers=admin_headers,
    data={"entity_type": "devices_report", "format": "csv"},
  )
  filename = export_response.json()["filename"]
  csv_content = client.get(f"/api/import-export/download/{filename}", headers=admin_headers).text

  for _ in range(2):
    response = _upload_csv(client, admin_headers, "devices_report", csv_content)
    assert response.status_code == 200

  all_devices = client.get("/api/devices", headers=admin_headers).json()
  matching = [d for d in all_devices if d["name"] == "Idempotente"]
  assert len(matching) == 1
  assert len(matching[0]["interfaces"]) == 1


def test_export_credentials_csv_readable_and_not_stored_on_disk(
  client, admin_headers, regular_headers, db_session, subnet_factory,
  device_factory, interface_factory, credential_factory
):
  import os
  from app.models.audit_log import AuditLog

  subnet = subnet_factory(name="SUB-OT", cidr="10.50.0.0/24")
  device = device_factory(name="PLC-Ñandú")
  interface_factory(device.id, name="eth0", ip_address="10.50.0.5", subnet_id=subnet.id, is_primary=True)
  credential_factory(device.id, username="operador", password="Clave;con,coma")
  device_factory(name="SinCredenciales")

  before = set(os.listdir("exports")) if os.path.isdir("exports") else set()
  response = client.get("/api/import-export/export/credentials", headers=admin_headers)
  assert response.status_code == 200
  assert "attachment" in response.headers["content-disposition"]
  after = set(os.listdir("exports")) if os.path.isdir("exports") else set()
  assert after == before  # nada en disco

  text = response.content.decode("utf-8-sig")
  assert text.splitlines()[0].startswith("Dispositivo;Hostname;")
  rows = list(csv.DictReader(io.StringIO(text), delimiter=";"))
  assert len(rows) == 1
  row = rows[0]
  assert row["Dispositivo"] == "PLC-Ñandú"
  assert row["IP"] == "10.50.0.5"
  assert row["Subred"] == "SUB-OT (10.50.0.0/24)"
  assert row["Usuario"] == "operador"
  assert row["Contrasena"] == "Clave;con,coma"

  assert db_session.query(AuditLog).filter(
    AuditLog.action == "EXPORT", AuditLog.resource_type == "credential"
  ).count() == 1

  forbidden = client.get("/api/import-export/export/credentials", headers=regular_headers)
  assert forbidden.status_code == 403


def test_export_then_reimport_roundtrip_with_semicolon_and_bom(
  client, admin_headers, db_session, location_factory, device_factory
):
  from app.models.user import Device

  loc = location_factory(name="Planta Ñ")
  device_factory(name="PLC-RT", location_id=loc.id, model="S7-1200", brand="Siemens",
                 part_number="6ES7-OLD")

  export_response = client.post(
    "/api/import-export/export",
    headers=admin_headers,
    data={"entity_type": "devices_report", "format": "csv"},
  )
  filename = export_response.json()["filename"]
  raw = client.get(f"/api/import-export/download/{filename}", headers=admin_headers).content
  assert raw.startswith(b"\xef\xbb\xbf")  # BOM

  # Reimportar el archivo tal cual, cambiando el modelo
  edited = raw.decode("utf-8-sig").replace("S7-1200", "S7-1500").replace(
    "6ES7-OLD", "6ES7-NEW").encode("utf-8-sig")
  response = _upload_csv(client, admin_headers, "devices_report", edited)
  assert response.status_code == 200, response.text

  db_session.expire_all()
  devices = db_session.query(Device).filter(Device.name == "PLC-RT").all()
  assert len(devices) == 1  # actualizo, no duplico
  assert (devices[0].model, devices[0].part_number) == ("S7-1500", "6ES7-NEW")


# ========== IMPORTACION DE CREDENCIALES ==========

def _stored_password(db_session, device_id, username):
  from app.core.tenancy import decrypt_for_tenant
  from app.models.user import Credential

  db_session.expire_all()
  cred = db_session.query(Credential).filter_by(device_id=device_id, username=username).one()
  return decrypt_for_tenant(db_session, cred.password), cred


def test_credentials_export_reimport_roundtrip(
  client, admin_headers, db_session, device_factory, interface_factory, credential_factory
):
  """El CSV que genera el export se puede volver a importar tal cual."""
  from app.models.audit_log import AuditLog
  from app.models.user import Credential

  plc = device_factory(name="PLC-Ñandú")
  interface_factory(plc.id, name="eth0", ip_address="10.50.0.5", is_primary=True)
  credential_factory(plc.id, username="operador", password="Clave;con,coma")
  exported = client.get("/api/import-export/export/credentials", headers=admin_headers).content

  # se borra y se cambia, y la importacion lo restaura
  db_session.query(Credential).delete()
  db_session.commit()
  response = _upload_csv(client, admin_headers, "credentials", exported)
  assert response.status_code == 200, response.text
  assert response.json()["imported_count"] == 1
  password, _ = _stored_password(db_session, plc.id, "operador")
  assert password == "Clave;con,coma"

  # reimportar actualiza en lugar de duplicar
  again = _upload_csv(client, admin_headers, "credentials", exported).json()
  assert "1 actualizadas" in again["message"]
  assert db_session.query(Credential).count() == 1
  assert db_session.query(AuditLog).filter_by(action="IMPORT", resource_type="credential").count() == 2


def test_credentials_import_stores_encrypted_and_preview_hides_password(
  client, admin_headers, db_session, device_factory
):
  from sqlalchemy import text

  router = device_factory(name="RTR-1")
  csv_content = "device;username;password;description\nRTR-1;admin;S3creta!;acceso local\n"

  preview = _upload_csv(client, admin_headers, "credentials", csv_content, endpoint="import/preview")
  assert preview.status_code == 200
  assert "S3creta!" not in preview.text  # la previsualizacion no devuelve contrasenas
  assert preview.json()["valid_rows"] == 1

  response = _upload_csv(client, admin_headers, "credentials", csv_content)
  assert "S3creta!" not in response.text
  password, cred = _stored_password(db_session, router.id, "admin")
  assert password == "S3creta!" and cred.description == "acceso local"
  raw = db_session.execute(text("SELECT password FROM credentials")).scalar()
  assert raw != "S3creta!"  # cifrada en la base


def test_credentials_import_reports_row_problems(
  client, admin_headers, db_session, device_factory, interface_factory
):
  first = device_factory(name="SW-A")
  interface_factory(first.id, ip_address="10.0.0.1")
  second = device_factory(name="SW-A")
  interface_factory(second.id, ip_address="10.0.0.2")

  csv_content = (
    "Dispositivo;IP;Usuario;Contrasena\n"
    "NO-EXISTE;;u;p\n"
    "SW-A;;u;p\n"                       # nombre repetido sin IP
    "SW-A;10.0.0.2;u;p\n"               # desempata por IP
    "SW-A;10.0.0.1;u;<no se pudo descifrar>\n"
  )
  preview = _upload_csv(client, admin_headers, "credentials", csv_content, endpoint="import/preview").json()
  messages = [item["message"] for item in preview["items"]]
  assert preview["errors"] == 3 and preview["valid_rows"] == 1
  assert "no existe" in messages[0]
  assert "indicar su IP" in messages[1]
  assert "no se pudo descifrar" in messages[3]

  _upload_csv(client, admin_headers, "credentials", csv_content)
  password, _ = _stored_password(db_session, second.id, "u")
  assert password == "p"


def test_credentials_import_admin_only_and_no_generic_export(client, admin_headers, regular_headers):
  csv_content = "Dispositivo;Usuario;Contrasena\nX;u;p\n"
  assert _upload_csv(client, regular_headers, "credentials", csv_content).status_code == 403
  generic = client.post(
    "/api/import-export/export", headers=admin_headers,
    data={"entity_type": "credentials", "format": "csv"},
  )
  assert generic.status_code == 400

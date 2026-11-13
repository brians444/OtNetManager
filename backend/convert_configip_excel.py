"""
Convierte exports/configIP.xlsx (hojas RED, Red electrica, LT1N) en los CSV
que acepta la pantalla de Importacion masiva, resolviendo automaticamente
duplicados y datos invalidos.

Reglas aplicadas:
  - Un equipo = filas con Instalacion + Nombre dominio + Descripcion + Equipo
    identicos. Si ademas tienen distinta IP, se interpretan como varias
    interfaces/NICs del mismo equipo.
  - Se excluyen filas sin IP (encabezados de seccion), con IP invalida (ej.
    el texto "NA"), con nombre placeholder conocido ("Aca hay algo que
    responde"), o cuya IP ya fue usada por otra fila (duplicado exacto o
    IP repetida entre equipos distintos). Todo lo excluido queda listado en
    convertido_filas_revision.csv con el motivo.

Hay que correr las 3 fases EN ORDEN, importando cada CSV generado desde la
UI (Configuracion > Importacion masiva) antes de generar el siguiente, ya
que cada fase busca en la base los IDs creados por la fase anterior.

  cd backend
  python convert_configip_excel.py instalaciones
  python convert_configip_excel.py devices
  python convert_configip_excel.py interfaces

Los CSV se escriben en exports/. Revisar convertido_*_sin_match.csv despues
de cada fase: indican Locaciones/Instalaciones/Equipos que no se pudieron
resolver y que deben corregirse (en el Excel o creando el registro
correspondiente) antes de reintentar.
"""
import argparse
import csv
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

import openpyxl

sys.path.insert(0, str(Path(__file__).parent))

from app.core.database import SessionLocal
from app.models.user import Device, Instalacion, Location, Sector, Subnet

BACKEND_DIR = Path(__file__).parent
EXCEL_PATH = BACKEND_DIR / ".." / "exports" / "configIP.xlsx"
OUT_DIR = BACKEND_DIR / ".." / "exports"
SHEETS = ["RED", "Red electrica", "LT1N"]
DEFAULT_LOCATION_NAME = "FDP"
JUNK_NAMES = {
  "aca hay algo que responde",
  "algo responde",
  "hay algo que responde ping, pero no se sabe que es",
}

Row = dict[str, Any]


def norm(value: Any) -> str:
  if value is None:
    return ""
  return str(value).strip()


def is_valid_ip(ip: str) -> bool:
  parts = ip.split(".")
  if len(parts) != 4:
    return False
  return all(p.isdigit() and 0 <= int(p) <= 255 for p in parts)


def read_rows() -> list[Row]:
  """Lee las 3 hojas del Excel y devuelve una fila normalizada por cada fila de datos."""
  wb = openpyxl.load_workbook(EXCEL_PATH, data_only=True, read_only=True)
  rows_out = []
  for sheet_name in SHEETS:
    ws = wb[sheet_name]
    raw_rows = list(ws.iter_rows(values_only=True))
    header = [norm(h) for h in raw_rows[0]]
    idx = {h: i for i, h in enumerate(header) if h}

    def col(row: tuple, name: str) -> str:
      i = idx.get(name)
      return norm(row[i]) if i is not None and i < len(row) else ""

    for excel_row_num, row in enumerate(raw_rows[1:], start=2):
      rows_out.append({
        "sheet": sheet_name,
        "excel_row": excel_row_num,
        "locacion": col(row, "Locación"),
        "instalacion": col(row, "Instalación (Tablero/Rack/Nombre VM)"),
        "nombre_dominio": col(row, "NOMBRE EQUIPO DOMINIO"),
        "descripcion": col(row, "DESCRIPCION"),
        "equipo": col(row, "EQUIPO"),
        "item_id": col(row, "ITEM ID"),
        "vlan": col(row, "V-LAN"),
        "switch": col(row, "SWITCH"),
        "puerto_switch": col(row, "PUERTO SWITCH"),
        "ip": col(row, "IP"),
        "mask": col(row, "MASK"),
        "gateway": col(row, "GATEGAY"),
        "red_cidr": col(row, "RED"),
        "comentario": col(row, "COMENTARIO"),
        "comentario2": col(row, "COMENTARIO 2"),
      })
  return rows_out


def device_key(r: Row) -> tuple[str, ...]:
  """Identidad del equipo. Si hay Nombre dominio (hostname), ese nombre ya
  identifica al equipo de forma inequivoca: no hay que exigir tambien que
  coincida la Descripcion, porque filas del mismo servidor con distinto
  puerto ("Servidor Puerto 1", "Servidor Puerto 2", ...) tienen Descripcion
  distinta y son el mismo equipo, no equipos distintos."""
  if r["nombre_dominio"]:
    return (r["instalacion"].lower(), r["nombre_dominio"].lower())
  return (r["instalacion"].lower(), r["descripcion"].lower(), r["equipo"].lower())


def device_name(r: Row) -> str:
  if r["nombre_dominio"]:
    return r["nombre_dominio"]
  label = r["descripcion"] or r["equipo"]
  if r["instalacion"] and label:
    return f"{r['instalacion']} - {label}"
  return r["instalacion"] or label or f"SIN_NOMBRE_FILA_{r['excel_row']}"


def classify_rows(rows: list[Row]) -> tuple[list[Row], list[Row]]:
  """Separa filas usables de las que hay que excluir, con el motivo."""
  stage1_valid = []
  excluded = []
  for r in rows:
    if not r["ip"]:
      continue  # fila sin IP: encabezado de seccion, se ignora en silencio
    if not is_valid_ip(r["ip"]):
      excluded.append({**r, "_motivo": f"IP no valida: '{r['ip']}'"})
      continue
    if r["instalacion"].lower() in JUNK_NAMES or r["nombre_dominio"].lower() in JUNK_NAMES:
      excluded.append({**r, "_motivo": "Nombre de equipo es un placeholder/comentario, no un equipo real"})
      continue
    if not any(device_key(r)):
      excluded.append({
        **r,
        "_motivo": "Fila sin Instalacion/Nombre/Descripcion/Equipo (probable reserva de IP, no un equipo real)",
      })
      continue
    stage1_valid.append(r)

  # Orden estable por aparicion en el excel, para que al deduplicar por IP
  # siempre se conserve la primera fila vista y se excluyan las repetidas.
  stage1_valid.sort(key=lambda r: (SHEETS.index(r["sheet"]), r["excel_row"]))

  seen_ip: dict[str, tuple[tuple, int]] = {}
  valid = []
  for r in stage1_valid:
    key = device_key(r)
    ip = r["ip"]
    if ip in seen_ip:
      owner_key, owner_row = seen_ip[ip]
      if owner_key == key:
        motivo = f"Fila duplicada exacta (mismo equipo, misma IP, ver fila {owner_row})"
      else:
        motivo = f"IP ya usada por otro equipo distinto en la fila {owner_row}"
      excluded.append({**r, "_motivo": motivo})
      continue
    seen_ip[ip] = (key, r["excel_row"])
    valid.append(r)

  return valid, excluded


def write_csv(path: Path, rows: list[dict], fieldnames: list[str]) -> None:
  with open(path, "w", newline="", encoding="utf-8") as f:
    writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
    writer.writeheader()
    writer.writerows(rows)
  print(f"  -> {path} ({len(rows)} filas)")


def write_excluded_report(excluded: list[Row]) -> None:
  write_csv(
    OUT_DIR / "convertido_filas_revision.csv",
    excluded,
    ["sheet", "excel_row", "instalacion", "nombre_dominio", "descripcion",
     "equipo", "ip", "_motivo"],
  )


def load_sector_lookup(db) -> tuple[dict[str, int], dict[str, int]]:
  by_desc, by_name_suffix = {}, {}
  for s in db.query(Sector).all():
    if s.description:
      by_desc[s.description.strip().lower()] = s.id
    if ":" in s.name:
      by_name_suffix[s.name.split(":")[-1].strip().lower()] = s.id
  return by_desc, by_name_suffix


def match_sector(locacion_text: str, by_desc: dict, by_name_suffix: dict) -> int | None:
  if not locacion_text:
    return None
  key = locacion_text.lower()
  if key in by_desc:
    return by_desc[key]
  return by_name_suffix.get(key.replace(" ", ""))


def phase_instalaciones(rows: list[Row]) -> None:
  valid, excluded = classify_rows(rows)

  db = SessionLocal()
  by_desc, by_name_suffix = load_sector_lookup(db)
  db.close()

  seen: dict[str, dict] = {}
  unmatched: dict[str, int] = defaultdict(int)
  for r in valid:
    if not r["instalacion"]:
      continue
    sector_id = match_sector(r["locacion"], by_desc, by_name_suffix)
    if sector_id is None and r["locacion"]:
      unmatched[r["locacion"]] += 1
    key = r["instalacion"].lower()
    if key not in seen:
      seen[key] = {
        "name": r["instalacion"],
        "locacion_id": sector_id if sector_id is not None else "",
        "description": r["locacion"],
        "_sheet": r["sheet"],
      }

  out_rows = list(seen.values())
  write_csv(
    OUT_DIR / "convertido_instalaciones.csv",
    out_rows,
    ["name", "locacion_id", "description", "_sheet"],
  )
  write_excluded_report(excluded)
  if unmatched:
    write_csv(
      OUT_DIR / "convertido_sectores_sin_match.csv",
      [{"locacion_texto": k, "cantidad_filas": v} for k, v in unmatched.items()],
      ["locacion_texto", "cantidad_filas"],
    )
    print(f"AVISO: {len(unmatched)} valores de 'Locacion' sin Sector equivalente en la base.")
  sin_sector = sum(1 for r in out_rows if r["locacion_id"] == "")
  print(f"Instalaciones unicas: {len(out_rows)} | sin sector asignado: {sin_sector}")


def phase_devices(rows: list[Row]) -> None:
  valid, excluded = classify_rows(rows)

  db = SessionLocal()
  by_desc, by_name_suffix = load_sector_lookup(db)
  instalaciones = {i.name.strip().lower(): i.id for i in db.query(Instalacion).all()}
  location = db.query(Location).filter(Location.name == DEFAULT_LOCATION_NAME).first()
  db.close()

  if location is None:
    print(f"ERROR: no existe Location '{DEFAULT_LOCATION_NAME}' en la base.")
    sys.exit(1)

  groups: dict[tuple, list[Row]] = defaultdict(list)
  for r in valid:
    groups[device_key(r)].append(r)

  out_rows = []
  unmatched_sectors: dict[str, int] = defaultdict(int)
  unmatched_instalaciones: dict[str, int] = defaultdict(int)
  for key, group_rows in groups.items():
    r = group_rows[0]
    sector_id = match_sector(r["locacion"], by_desc, by_name_suffix)
    if sector_id is None and r["locacion"]:
      unmatched_sectors[r["locacion"]] += 1
    instalacion_id = instalaciones.get(r["instalacion"].lower()) if r["instalacion"] else None
    if instalacion_id is None and r["instalacion"]:
      unmatched_instalaciones[r["instalacion"]] += 1
    descripciones = ", ".join(dict.fromkeys(x["descripcion"] for x in group_rows if x["descripcion"]))
    equipos = ", ".join(dict.fromkeys(x["equipo"] for x in group_rows if x["equipo"]))
    out_rows.append({
      "name": device_name(r),
      "hostname": r["nombre_dominio"],
      "location_id": location.id,
      "sector_id": sector_id if sector_id is not None else "",
      "instalacion_id": instalacion_id if instalacion_id is not None else "",
      "detail": descripciones,
      "model": equipos,
      "_device_key": "|".join(key),
      "_sheet": r["sheet"],
      "_excel_rows": ",".join(str(x["excel_row"]) for x in group_rows),
    })

  write_csv(
    OUT_DIR / "convertido_devices.csv",
    out_rows,
    ["name", "hostname", "location_id", "sector_id", "instalacion_id", "detail",
     "model", "_device_key", "_sheet", "_excel_rows"],
  )
  write_excluded_report(excluded)
  if unmatched_sectors:
    write_csv(
      OUT_DIR / "convertido_sectores_sin_match.csv",
      [{"locacion_texto": k, "cantidad_filas": v} for k, v in unmatched_sectors.items()],
      ["locacion_texto", "cantidad_filas"],
    )
  if unmatched_instalaciones:
    write_csv(
      OUT_DIR / "convertido_instalaciones_sin_match.csv",
      [{"instalacion_texto": k, "cantidad": v} for k, v in unmatched_instalaciones.items()],
      ["instalacion_texto", "cantidad"],
    )
    print(
      f"AVISO: {len(unmatched_instalaciones)} instalaciones sin ID todavia. "
      "Ya importaste convertido_instalaciones.csv?"
    )
  print(f"Equipos unicos (devices): {len(out_rows)}")


def phase_interfaces(rows: list[Row]) -> None:
  valid, excluded = classify_rows(rows)

  db = SessionLocal()
  devices = {d.name.strip().lower(): d.id for d in db.query(Device).all()}
  subnets = {s.subnet.strip(): s.id for s in db.query(Subnet).all() if s.subnet}
  db.close()

  groups: dict[tuple, list[Row]] = defaultdict(list)
  for r in valid:
    groups[device_key(r)].append(r)

  out_rows = []
  unmatched_devices: dict[str, int] = defaultdict(int)
  for group_rows in groups.values():
    name = device_name(group_rows[0])
    dev_id = devices.get(name.lower())
    if dev_id is None:
      unmatched_devices[name] += 1
      continue
    for i, r in enumerate(group_rows):
      if_name = r["vlan"] or r["item_id"] or f"IF{i + 1}"
      desc_parts = []
      if r["switch"]:
        desc_parts.append(f"Switch: {r['switch']}")
      if r["puerto_switch"]:
        desc_parts.append(f"Puerto: {r['puerto_switch']}")
      if r["mask"]:
        desc_parts.append(f"Mascara: {r['mask']}")
      if r["gateway"]:
        desc_parts.append(f"Gateway: {r['gateway']}")
      if r["red_cidr"]:
        desc_parts.append(f"Red: {r['red_cidr']}")
      if r["item_id"]:
        desc_parts.append(f"Item ID: {r['item_id']}")
      if r["comentario"]:
        desc_parts.append(r["comentario"])
      if r["comentario2"]:
        desc_parts.append(r["comentario2"])
      out_rows.append({
        "device_id": dev_id,
        "name": if_name,
        "ip_address": r["ip"],
        "is_primary": "true" if i == 0 else "false",
        "description": " | ".join(desc_parts),
        "subnet_id": subnets.get(r["red_cidr"], "") if r["red_cidr"] else "",
        "_sheet": r["sheet"],
        "_excel_row": r["excel_row"],
      })

  write_csv(
    OUT_DIR / "convertido_interfaces.csv",
    out_rows,
    ["device_id", "name", "ip_address", "is_primary", "description", "subnet_id",
     "_sheet", "_excel_row"],
  )
  write_excluded_report(excluded)
  if unmatched_devices:
    write_csv(
      OUT_DIR / "convertido_devices_sin_match.csv",
      [{"device_name": k, "cantidad_filas": v} for k, v in unmatched_devices.items()],
      ["device_name", "cantidad_filas"],
    )
    print(
      f"AVISO: {len(unmatched_devices)} equipos sin ID todavia. "
      "Ya importaste convertido_devices.csv?"
    )
  print(f"Interfaces generadas: {len(out_rows)}")


PHASES = {
  "instalaciones": phase_instalaciones,
  "devices": phase_devices,
  "interfaces": phase_interfaces,
}


def main() -> None:
  parser = argparse.ArgumentParser(description=__doc__)
  parser.add_argument("phase", choices=list(PHASES.keys()))
  args = parser.parse_args()

  if not EXCEL_PATH.exists():
    print(f"No se encontro el Excel en {EXCEL_PATH.resolve()}")
    sys.exit(1)

  rows = read_rows()
  print(f"Filas leidas de {', '.join(SHEETS)}: {len(rows)}")
  PHASES[args.phase](rows)


if __name__ == "__main__":
  main()

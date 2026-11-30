"""Base de demostracion con datos ficticios (para capturas del README, demos
y pruebas manuales). No toca la base ni el config.yaml reales.

Uso (desde backend/):
  python seed_demo.py            # crea config.demo.yaml y ipcontroller_demo.db
  python seed_demo.py --reset    # borra la base demo y la vuelve a generar

Despues, para levantar el backend contra la demo:
  set IPCONTROL_CONFIG=config.demo.yaml      (PowerShell: $env:IPCONTROL_CONFIG="config.demo.yaml")
  uvicorn app.main:app --port 8006

Usuarios: admin / Demo1234!  -  operador / Demo1234!  -  lectura / Demo1234!
Todos los nombres, IPs, MACs y credenciales son inventados. El monitoreo queda
deshabilitado para que el scheduler no haga ping a IPs que no existen: el
historial de estado y las alertas se generan aca.
"""
import argparse
import os
import random
import secrets
import sys
from datetime import datetime, timedelta
from pathlib import Path

import yaml

BACKEND_DIR = Path(__file__).resolve().parent
DEMO_CONFIG = BACKEND_DIR / "config.demo.yaml"
DEMO_DB_NAME = "ipcontroller_demo"
DEMO_PASSWORD = "Demo1234!"

# Siempre los mismos datos: las capturas salen iguales en cada corrida
rng = random.Random(42)


def write_demo_config() -> None:
  """config.demo.yaml a partir de la plantilla, con secretos propios, SQLite
  y HTTP (sin certificado). Si ya existe se reutiliza."""
  if DEMO_CONFIG.exists():
    return
  config = yaml.safe_load((BACKEND_DIR / "config.yaml.example").read_text(encoding="utf-8"))
  config["database"].update({"type": "sqlite", "name": DEMO_DB_NAME})
  config["security"]["jwt"]["secret_key"] = secrets.token_hex(32)
  config["security"]["encryption"]["key"] = secrets.token_urlsafe(32)
  config["server"].update({"ssl_keyfile": "", "ssl_certfile": ""})
  DEMO_CONFIG.write_text(yaml.safe_dump(config, sort_keys=False, allow_unicode=True), encoding="utf-8")
  print(f"Config demo creada: {DEMO_CONFIG.name}")


def migrate() -> None:
  from alembic import command
  from alembic.config import Config

  cfg = Config(str(BACKEND_DIR / "alembic.ini"))
  cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
  command.upgrade(cfg, "head")


# ========== DATOS ==========

PLANTS = [
  {
    "name": "Planta Norte", "description": "Planta de tratamiento de crudo",
    "sectors": {
      "PN-Proceso": ["Tablero MCC-01", "Tablero PLC-02", "Sala de bombas"],
      "PN-Utilidades": ["Compresores", "Generacion electrica"],
      "PN-Sala de control": ["Sala de control principal"],
    },
    "subnets": [("PN-Control", "10.20.10.0/24", "Control"), ("PN-Supervision", "10.20.20.0/24", "Supervision")],
  },
  {
    "name": "Planta Sur", "description": "Estacion de compresion de gas",
    "sectors": {
      "PS-Compresion": ["Turbocompresor TC-1", "Turbocompresor TC-2"],
      "PS-Medicion": ["Puente de medicion"],
    },
    "subnets": [("PS-Control", "10.30.10.0/24", "Control"), ("PS-Seguridad", "10.30.50.0/25", "Seguridad")],
  },
  {
    "name": "Yacimiento Este", "description": "Pozos y baterias remotas",
    "sectors": {
      "YE-Bateria 1": ["Locacion pozo YE-101", "Locacion pozo YE-102"],
      "YE-Bateria 2": ["Locacion pozo YE-201"],
    },
    "subnets": [("YE-Telemetria", "172.20.40.0/24", "Campo")],
  },
]

ASSET_TYPES = [
  ("PLC", "Controlador logico programable", [("Siemens", "S7-1500"), ("Siemens", "S7-1200"), ("Schneider", "M580")]),
  ("HMI", "Panel de operador", [("Siemens", "TP1200 Comfort"), ("Schneider", "Magelis HMIGTO")]),
  ("RTU", "Unidad terminal remota", [("ABB", "RTU560"), ("Emerson", "ROC800")]),
  ("Servidor", "Servidor SCADA / historico", [("Dell", "PowerEdge R650"), ("HPE", "ProLiant DL360")]),
  ("Estacion de trabajo", "Puesto de operacion o ingenieria", [("Dell", "Precision 3660"), ("HP", "Z2 G9")]),
  ("Variador", "Variador de velocidad", [("ABB", "ACS880"), ("Danfoss", "VLT FC 302")]),
  ("Gateway", "Conversor de protocolos", [("Moxa", "MGate 5105"), ("HMS", "Anybus X-gateway")]),
  ("Camara", "Camara IP", [("Axis", "P1468-LE"), ("Hikvision", "DS-2CD2T47")]),
]

NETWORK_LEVELS = [
  ("Campo", "Nivel 0-1: instrumentos, RTU y equipos remotos"),
  ("Control", "Nivel 1-2: PLC, HMI y variadores"),
  ("Supervision", "Nivel 2-3: SCADA, historicos y estaciones"),
  ("Seguridad", "Sistemas instrumentados de seguridad y CCTV"),
]

# Tipo de equipo -> nivel de red donde vive (nombre de subred por sufijo)
TYPE_LEVEL = {
  "PLC": "Control", "HMI": "Control", "Variador": "Control", "Gateway": "Control",
  "RTU": "Campo", "Servidor": "Supervision", "Estacion de trabajo": "Supervision",
  "Camara": "Seguridad",
}

NOTES = [
  "Se actualizo el firmware a la ultima version estable del fabricante.",
  "Cambio de fuente de alimentacion por falla intermitente.",
  "Revisar cableado del puerto 2: CRC errors en el switch.",
  "Respaldo del proyecto subido al repositorio de ingenieria.",
  "Pendiente: migrar a la VLAN de control segregada.",
]

OFFLINE_DEVICES = {"RTU-YE-201", "CAM-PS-02", "HMI-PN-03"}


def mac(n: int) -> str:
  return "02:4F:54:" + ":".join(f"{b:02X}" for b in n.to_bytes(3, "big"))


def seed() -> None:
  from app.core.database import SessionLocal
  from app.core.security import encrypt_sensitive_data, get_password_hash
  from app.models.audit_log import AuditLog
  from app.models.device_note import DeviceNote
  from app.models.monitoring import Alert, DeviceStatusHistory, MonitoringConfig
  from app.models.permissions import Role, user_roles
  from app.models.user import (
    AssetType, Credential, Device, DeviceInterface, Instalacion, Location,
    NetworkLevel, Sector, Subnet, Switch, SwitchPort, User, Vlan,
  )
  from app.utils.network import get_subnet_info
  from create_admin import seed_roles

  db = SessionLocal()
  try:
    if db.query(Device).count():
      print("La base demo ya tiene datos (usa --reset para regenerarla).")
      return

    seed_roles(db)
    db.commit()

    # Usuarios
    users = {}
    for username, is_admin, role, email in (
      ("admin", True, "super_admin", "admin@demo.local"),
      ("operador", False, "operator", "operador@demo.local"),
      ("lectura", False, "viewer", "lectura@demo.local"),
    ):
      user = User(username=username, email=email, is_admin=is_admin, is_active=True,
                  hashed_password=get_password_hash(DEMO_PASSWORD))
      db.add(user)
      db.flush()
      role_row = db.query(Role).filter(Role.name == role).first()
      if role_row:
        db.execute(user_roles.insert().values(user_id=user.id, role_id=role_row.id))
      users[username] = user
    admin = users["admin"]

    # Catalogos
    levels = {}
    for name, desc in NETWORK_LEVELS:
      levels[name] = NetworkLevel(name=name, description=desc)
      db.add(levels[name])
    types = {}
    for name, desc, _ in ASSET_TYPES:
      types[name] = AssetType(name=name, description=desc)
      db.add(types[name])
    db.flush()

    # Ubicaciones, sectores, instalaciones y subredes
    plants = []
    for plant in PLANTS:
      loc = Location(name=plant["name"], description=plant["description"])
      db.add(loc)
      db.flush()
      instalaciones = []
      for sector_name, inst_names in plant["sectors"].items():
        sector = Sector(name=sector_name, location_id=loc.id, description=f"Sector {sector_name[3:]}")
        db.add(sector)
        db.flush()
        for inst_name in inst_names:
          inst = Instalacion(name=inst_name, locacion_id=sector.id)
          db.add(inst)
          db.flush()
          instalaciones.append((sector, inst))
      subnets = {}
      for name, cidr, level in plant["subnets"]:
        info = get_subnet_info(cidr)
        base = cidr.rsplit(".", 1)[0]
        subnet = Subnet(
          name=name, subnet=cidr, location_id=loc.id, network_level_id=levels[level].id,
          default_gateway=f"{base}.1", netmask=info["netmask"], max_devices=info["total_hosts"] - 1,
        )
        db.add(subnet)
        db.flush()
        subnets[level] = {"subnet": subnet, "base": base, "next": 10}
      plants.append({"loc": loc, "instalaciones": instalaciones, "subnets": subnets})

    # VLANs y switches
    vlans = {}
    vlan_number = 100
    for plant in plants:
      for level, net in plant["subnets"].items():
        vlan = Vlan(vlan_number=vlan_number, name=f"{level}-{plant['loc'].name.split()[-1]}",
                    subnet_id=net["subnet"].id, description=f"VLAN de {level.lower()}")
        db.add(vlan)
        vlans[net["subnet"].id] = vlan
        vlan_number += 10
    switches = {}
    for plant in plants:
      first = next(iter(plant["subnets"].values()))
      tag = "".join(w[0] for w in plant["loc"].name.split())
      sw = Switch(name=f"SW-{tag}-CORE", ip_address=f"{first['base']}.2", model="Cisco IE-4010",
                  location_id=plant["loc"].id, description="Switch industrial de distribucion")
      db.add(sw)
      switches[plant["loc"].id] = sw
    db.flush()

    # Dispositivos
    devices = []
    counter = 0
    per_type = {}
    for plant in plants:
      tag = "".join(w[0] for w in plant["loc"].name.split())
      for type_name, _, models in ASSET_TYPES:
        level = TYPE_LEVEL[type_name]
        # Sin subred de ese nivel, el equipo va a la primera de la planta;
        # servidores y estaciones solo donde hay red de supervision
        net = plant["subnets"].get(level) or next(iter(plant["subnets"].values()))
        how_many = {"PLC": 3, "HMI": 3, "Variador": 2, "RTU": 3, "Camara": 2}.get(type_name, 1)
        if level == "Supervision" and level not in plant["subnets"]:
          how_many = 0
        for _ in range(how_many):
          prefix = {"Estacion de trabajo": "EWS", "Servidor": "SRV", "Variador": "VFD",
                    "Gateway": "GW", "Camara": "CAM"}.get(type_name, type_name.upper())
          per_type[(prefix, tag)] = per_type.get((prefix, tag), 0) + 1
          name = f"{prefix}-{tag}-{per_type[(prefix, tag)]:02d}"
          if tag == "YE" and prefix == "RTU":
            name = f"RTU-YE-{[101, 102, 201][per_type[(prefix, tag)] - 1]}"
          brand, model = rng.choice(models)
          sector, inst = rng.choice(plant["instalaciones"])
          device = Device(
            name=name, hostname=name.lower(), location_id=plant["loc"].id, sector_id=sector.id,
            instalacion_id=inst.id, asset_type=types[type_name].id, brand=brand, model=model,
            detail=f"{types[type_name].description} en {inst.name}", created_by=admin.id,
          )
          db.add(device)
          db.flush()
          counter += 1
          ip = f"{net['base']}.{net['next']}"
          net["next"] += rng.choice((1, 1, 2))
          iface = DeviceInterface(device_id=device.id, name="eth0", ip_address=ip, mac_address=mac(counter),
                                  subnet_id=net["subnet"].id, is_primary=True)
          db.add(iface)
          db.flush()
          ifaces = [iface]
          if type_name == "Servidor":
            ifaces.append(DeviceInterface(device_id=device.id, name="iDRAC", mac_address=mac(counter + 500),
                                          description="Gestion fuera de banda"))
            db.add(ifaces[-1])
          db.add(SwitchPort(switch_id=switches[plant["loc"].id].id, port_number=f"Gi1/{counter % 24 + 1}",
                            vlan_id=vlans[net["subnet"].id].id, interface_id=iface.id))
          if type_name in ("PLC", "HMI", "RTU", "Gateway", "Variador"):
            db.add(Credential(device_id=device.id, username="mantenimiento",
                              password=encrypt_sensitive_data(secrets.token_urlsafe(10)),
                              description="Usuario de mantenimiento"))
          devices.append((device, iface))
    db.flush()

    # Historial de estado (7 dias, cada 2 horas) y alertas
    now = datetime.utcnow().replace(minute=0, second=0, microsecond=0)
    monitoring = db.query(MonitoringConfig).first() or MonitoringConfig()
    monitoring.enabled = False
    db.add(monitoring)
    for device, iface in devices:
      flaky = rng.random() < 0.15
      for step in range(7 * 12, -1, -1):
        offline = device.name in OFFLINE_DEVICES and step < 3 or flaky and rng.random() < 0.08
        db.add(DeviceStatusHistory(
          interface_id=iface.id, status="offline" if offline else "online",
          latency_ms=None if offline else round(rng.uniform(0.4, 9.0), 1),
          checked_at=now - timedelta(hours=2 * step),
        ))
    alert_specs = [
      ("RTU-YE-201", "critical", "active", 5), ("CAM-PS-02", "warning", "active", 4),
      ("HMI-PN-03", "warning", "acknowledged", 6), ("PLC-PS-02", "critical", "resolved", 30),
      ("VFD-PN-01", "info", "resolved", 50),
    ]
    by_name = {d.name: (d, i) for d, i in devices}
    for name, severity, status, hours_ago in alert_specs:
      if name not in by_name:
        continue
      device, iface = by_name[name]
      created = now - timedelta(hours=hours_ago)
      alert = Alert(interface_id=iface.id, title=f"{device.name} sin respuesta", severity=severity,
                    status=status, created_at=created,
                    message=f"{iface.ip_address} no responde al ping desde hace 3 chequeos")
      if status in ("acknowledged", "resolved"):
        alert.acknowledged_by, alert.acknowledged_at = users["operador"].id, created + timedelta(minutes=20)
      if status == "resolved":
        alert.resolved_by, alert.resolved_at = users["operador"].id, created + timedelta(hours=2)
      db.add(alert)

    # Notas y actividad
    for (device, _), content in zip(rng.sample(devices, len(NOTES)), NOTES):
      db.add(DeviceNote(device_id=device.id, user_id=users["operador"].id, username="operador", content=content))
    for i, (device, _) in enumerate(rng.sample(devices, 12)):
      action = "CREATE" if i % 3 == 0 else "UPDATE"
      db.add(AuditLog(
        user_id=admin.id if i % 2 else users["operador"].id, username="admin" if i % 2 else "operador",
        action=action, resource_type="device", resource_id=device.id, resource_name=device.name,
        details={"changes": [{"field": "detail", "old_value": None, "new_value": device.detail}]}
        if action == "UPDATE" else {"name": device.name}, created_at=now - timedelta(minutes=37 * i + 5),
      ))

    db.commit()
    print(f"Base demo lista: {len(devices)} dispositivos en {len(plants)} ubicaciones.")
    print(f"Usuarios: admin / operador / lectura (clave {DEMO_PASSWORD})")
  finally:
    db.close()


def main() -> None:
  parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
  parser.add_argument("--reset", action="store_true", help="borra la base demo antes de generarla")
  args = parser.parse_args()

  write_demo_config()
  # Antes de importar app: settings se lee una sola vez al importar
  os.environ["IPCONTROL_CONFIG"] = str(DEMO_CONFIG)
  sys.path.insert(0, str(BACKEND_DIR))

  db_file = BACKEND_DIR / f"{DEMO_DB_NAME}.db"
  if args.reset and db_file.exists():
    db_file.unlink()
    print(f"Base demo borrada: {db_file.name}")
  migrate()
  seed()


if __name__ == "__main__":
  main()

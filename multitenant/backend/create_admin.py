"""Prepara una instalacion nueva: crea un tenant con su administrador, que
tambien queda como administrador de plataforma (puede crear mas tenants).

Desde backend/, con la base ya migrada:  python create_admin.py"""
import sys
from getpass import getpass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from sqlalchemy.orm import Session  # noqa: E402

from app.core.database import SessionLocal  # noqa: E402
from app.core.provisioning import create_tenant, create_user, identity_conflict  # noqa: E402
from app.core.security import get_password_hash  # noqa: E402
from app.core.tenancy import context  # noqa: E402
from app.models.tenant import Tenant  # noqa: E402

MIN_PASSWORD = 8


def create_first_admin(
  db: Session, tenant_name: str, username: str, email: str, password: str
) -> None:
  if db.query(Tenant.id).filter(Tenant.name == tenant_name).first():
    raise ValueError(f"Ya existe el tenant '{tenant_name}'")
  if identity_conflict(db, username=username, email=email):
    raise ValueError("El usuario o el email ya existen")
  if len(password) < MIN_PASSWORD:
    raise ValueError(f"La contrasena debe tener al menos {MIN_PASSWORD} caracteres")
  tenant = create_tenant(db, tenant_name)
  with context(db, tenant_id=tenant.id):
    create_user(
      db, username, email, get_password_hash(password), is_admin=True, is_platform_admin=True
    )
  db.commit()


def main() -> int:
  answers = (
    input("Nombre de la empresa: ").strip(), input("Usuario administrador: ").strip(),
    input("Email: ").strip(), getpass("Contrasena (minimo 8 caracteres): "),
  )
  with SessionLocal() as db:
    try:
      create_first_admin(db, *answers)
    except ValueError as e:
      print(f"ERROR: {e}")
      return 1
  print(f"Listo: '{answers[1]}' administra '{answers[0]}' y la plataforma.")
  return 0


if __name__ == "__main__":
  sys.exit(main())

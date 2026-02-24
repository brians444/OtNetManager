import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))

from app.core.database import SessionLocal
from app.crud.crud import get_user_by_username, get_user_by_email
from app.core.security import get_password_hash
from app.models.user import User
from app.models.permissions import Permission, Role, user_roles, DEFAULT_PERMISSIONS, DEFAULT_ROLES


def seed_roles(db) -> None:
  """Crea permisos y roles por defecto si no existen."""
  perm_map = {}
  for pdata in DEFAULT_PERMISSIONS:
    existing = db.query(Permission).filter(Permission.name == pdata["name"]).first()
    if not existing:
      perm = Permission(**pdata)
      db.add(perm)
      db.flush()
      perm_map[pdata["name"]] = perm
    else:
      perm_map[pdata["name"]] = existing

  for role_name, role_data in DEFAULT_ROLES.items():
    existing = db.query(Role).filter(Role.name == role_name).first()
    if not existing:
      role = Role(
        name=role_name,
        description=role_data["description"],
        is_system=role_data.get("is_system", 0)
      )
      for pname in role_data["permissions"]:
        if pname in perm_map:
          role.permissions.append(perm_map[pname])
      db.add(role)
      print(f"  Rol creado: {role_name}")
    else:
      print(f"  Rol ya existente: {role_name}")

  db.commit()
  print("Roles y permisos listos.\n")


def create_admin_user():
  db = SessionLocal()
  try:
    print("Inicializando roles y permisos por defecto...")
    seed_roles(db)

    username = input("Enter admin username: ")
    email = input("Enter admin email: ")
    password = input("Enter admin password (min 8 characters): ")

    if len(password) < 8:
      print("Password must be at least 8 characters long")
      return

    existing_username = get_user_by_username(db, username=username)
    if existing_username:
      print("Username already exists")
      return

    existing_email = get_user_by_email(db, email=email)
    if existing_email:
      print("Email already exists")
      return

    hashed_password = get_password_hash(password)
    user = User(
      username=username,
      email=email,
      hashed_password=hashed_password,
      is_admin=True,
      is_active=True
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    # Assign super_admin role
    super_admin_role = db.query(Role).filter(Role.name == "super_admin").first()
    if super_admin_role:
      db.execute(user_roles.insert().values(user_id=user.id, role_id=super_admin_role.id))
      db.commit()

    print(f"Admin user created successfully: {user.username} (ID: {user.id})")
  finally:
    db.close()

if __name__ == "__main__":
  create_admin_user()

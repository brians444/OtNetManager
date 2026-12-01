"""Quita el doble factor (TOTP) de un usuario, desde el servidor.

Es la recuperacion de ultimo recurso: sirve aunque no quede ningun
administrador que pueda entrar a la web (p. ej. el unico admin perdio el
telefono). Quien puede correr esto ya tiene acceso a la base y a config.yaml,
asi que no abre ninguna puerta nueva. Queda registrado en la auditoria.

Desde backend/ (o con reset-2fa.bat en la carpeta de instalacion):
  python reset_2fa.py              # lista los usuarios con doble factor y pregunta
  python reset_2fa.py <usuario>
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from app.core.database import SessionLocal  # noqa: E402
from app.core.two_factor import audit, disable  # noqa: E402
from app.models.user import User  # noqa: E402


def reset(db, username: str) -> bool:
  user = db.query(User).filter(User.username == username).first()
  if user is None:
    print(f"ERROR: no existe el usuario '{username}'.")
    return False
  if not user.totp_enabled and not user.totp_secret:
    print(f"'{username}' no tiene doble factor: no hay nada que quitar.")
    return True
  disable(user)
  audit(db, "2FA_RESET", user, details={"origen": "reset_2fa.py"})
  db.commit()
  print(f"Listo: '{username}' ya puede entrar solo con su contrasena.")
  print("Puede volver a activar el doble factor desde 'Seguridad' en la web.")
  return True


def main(argv: list) -> int:
  db = SessionLocal()
  try:
    if len(argv) > 1:
      username = argv[1]
    else:
      enrolled = db.query(User).filter(User.totp_enabled.is_(True)).order_by(User.username).all()
      if not enrolled:
        print("Ningun usuario tiene el doble factor activo.")
        return 0
      print("Usuarios con doble factor activo:")
      for user in enrolled:
        print(f"  - {user.username}{' (admin)' if user.is_admin else ''}")
      username = input("Usuario al que se le quita el doble factor: ").strip()
      if not username:
        return 1
    return 0 if reset(db, username) else 1
  finally:
    db.close()


if __name__ == "__main__":
  sys.exit(main(sys.argv))

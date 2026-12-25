"""Rota security.encryption.key, la clave maestra que protege la de cada tenant.

Con el backend detenido, desde backend/:
  python rotate_encryption_key.py            # rota siempre
  python rotate_encryption_key.py --if-weak  # solo si la clave es conocida

Deja una copia del config en config_pre-rotation_*.yaml; esa
copia tiene la clave vieja, borrarla despues de verificar que todo funciona.
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from app.core.config import get_config_path, settings  # noqa: E402
from app.core.database import SessionLocal  # noqa: E402
from app.core.security import is_weak_encryption_key  # noqa: E402
from app.utils.key_rotation import KeyRotationError, rotate_encryption_key  # noqa: E402


def main() -> int:
  parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
  parser.add_argument("--if-weak", action="store_true", help="rotar solo si la clave actual es debil")
  args = parser.parse_args()

  if args.if_weak and not is_weak_encryption_key(settings.security.encryption.key):
    print("   Encryption key OK (no rotation needed).")
    return 0

  db = SessionLocal()
  try:
    count = rotate_encryption_key(db, get_config_path())
  except KeyRotationError as e:
    print(f"ERROR: {e}")
    return 1
  finally:
    db.close()
  print(f"   Encryption key rotated: {count} tenant key(s) re-encrypted.")
  return 0


if __name__ == "__main__":
  sys.exit(main())

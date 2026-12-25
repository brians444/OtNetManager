"""
Generate a self-signed TLS certificate for OT Network Manager.
Uses the `cryptography` library (already in requirements.txt).

Outputs:
  backend/ssl/server.key  — RSA-2048 private key (kept if it already exists)
  backend/ssl/server.crt  — Self-signed certificate (10 years)

SAN entries: localhost, 127.0.0.1, and the detected server IP.
"""
import hashlib
import ipaddress
import os
import socket
import datetime
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID


def detect_server_ip() -> str:
  """Return the first non-loopback IPv4 address, or 127.0.0.1."""
  try:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
      s.connect(("8.8.8.8", 80))
      return s.getsockname()[0]
  except Exception:
    return "127.0.0.1"


def generate_cert(output_dir: Path) -> None:
  output_dir.mkdir(parents=True, exist_ok=True)
  key_path = output_dir / "server.key"
  crt_path = output_dir / "server.crt"

  # Los colectores reconocen al servidor por esta clave: si cambiara al renovar
  # el certificado habria que dar de alta a todos de nuevo
  if key_path.exists():
    key = serialization.load_pem_private_key(key_path.read_bytes(), password=None)
  else:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)

  # Build subject / issuer
  name = x509.Name([
    x509.NameAttribute(NameOID.COMMON_NAME, "OtNetworkManager"),
    x509.NameAttribute(NameOID.ORGANIZATION_NAME, "OT Network Manager"),
  ])

  server_ip = detect_server_ip()

  # SAN: DNS + IP entries
  san_entries = [
    x509.DNSName("localhost"),
    x509.IPAddress(ipaddress.IPv4Address("127.0.0.1")),
  ]
  if server_ip != "127.0.0.1":
    try:
      san_entries.append(x509.IPAddress(ipaddress.IPv4Address(server_ip)))
    except ValueError:
      pass

  now = datetime.datetime.utcnow()
  cert = (
    x509.CertificateBuilder()
    .subject_name(name)
    .issuer_name(name)
    .public_key(key.public_key())
    .serial_number(x509.random_serial_number())
    .not_valid_before(now)
    .not_valid_after(now + datetime.timedelta(days=3650))
    .add_extension(x509.SubjectAlternativeName(san_entries), critical=False)
    .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
    .sign(key, hashes.SHA256())
  )

  # Write private key
  key_path.write_bytes(
    key.private_bytes(
      encoding=serialization.Encoding.PEM,
      format=serialization.PrivateFormat.TraditionalOpenSSL,
      encryption_algorithm=serialization.NoEncryption(),
    )
  )

  # Write certificate
  crt_path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))

  # Huella que usan los colectores: de la clave publica, no del certificado
  public_key = key.public_key().public_bytes(
    serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
  fingerprint = hashlib.sha256(public_key).hexdigest()
  print(f"Certificate generated:")
  print(f"  Key:  {key_path}")
  print(f"  Cert: {crt_path}")
  print(f"  SAN:  localhost, 127.0.0.1{', ' + server_ip if server_ip != '127.0.0.1' else ''}")
  print(f"  Collector fingerprint: {fingerprint}")
  print()
  print("To enable HTTPS, set in config.yaml:")
  print(f"  ssl_keyfile: \"{key_path.resolve()}\"")
  print(f"  ssl_certfile: \"{crt_path.resolve()}\"")


if __name__ == "__main__":
  script_dir = Path(__file__).parent
  ssl_dir = script_dir / "ssl"
  generate_cert(ssl_dir)

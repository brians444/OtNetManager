"""PostgreSQL descartable para los tests: crea un cluster en una carpeta
temporal, en un puerto libre, y lo borra al terminar. No usa ni toca ningun
PostgreSQL instalado, solo sus ejecutables (15 o superior), que busca en
PG_BIN, en el PATH y en las carpetas habituales."""
import os
import shutil
import socket
import subprocess
import tempfile
from pathlib import Path

SUPERUSER = "postgres"
APP_USER = "app"
DB_NAME = "pruebas"


def _bin_dir() -> Path:
  suffix = ".exe" if os.name == "nt" else ""
  candidates = [Path(os.environ["PG_BIN"])] if os.environ.get("PG_BIN") else []
  on_path = shutil.which("initdb")
  if on_path:
    candidates.append(Path(on_path).parent)
  roots = [Path(r"C:\Program Files\PostgreSQL"), Path("/usr/lib/postgresql")]
  for root in filter(Path.is_dir, roots):
    versions = [d for d in root.iterdir() if d.name.isdigit()]
    candidates += [d / "bin" for d in sorted(versions, key=lambda d: int(d.name), reverse=True)]
  for candidate in candidates:
    if (candidate / f"initdb{suffix}").is_file():
      return candidate
  raise RuntimeError("Los tests necesitan PostgreSQL 15+ instalado (o PG_BIN con su carpeta bin)")


class TemporaryPostgres:
  def __init__(self) -> None:
    self._bin = _bin_dir()
    self._dir = Path(tempfile.mkdtemp(prefix="ipcontroller-pg-"))
    self._data = self._dir / "data"
    with socket.socket() as probe:
      probe.bind(("127.0.0.1", 0))
      self.port = probe.getsockname()[1]
    self._run("initdb", "-D", self._data, "-U", SUPERUSER, "-A", "trust", "-E", "UTF8", "--no-sync")
    # Sin fsync: los datos se tiran al terminar
    options = f"-p {self.port} -c listen_addresses=127.0.0.1 -c fsync=off -c full_page_writes=off"
    if os.name != "nt":
      options += f" -k {self._dir}"
    self._run("pg_ctl", "-D", self._data, "-l", self._dir / "log.txt", "-o", options, "-w", "start")

  def _run(self, tool: str, *args) -> None:
    # Salida a un archivo: el servidor hereda los descriptores y con un pipe
    # subprocess esperaria para siempre
    with open(self._dir / f"{tool}.txt", "w+") as output:
      result = subprocess.run(
        [str(self._bin / tool), *map(str, args)], stdout=output, stderr=subprocess.STDOUT
      )
      if result.returncode != 0:
        output.seek(0)
        raise RuntimeError(f"{tool} fallo:\n{output.read()}")

  def url(self, user: str = SUPERUSER, database: str = DB_NAME) -> str:
    return f"postgresql+psycopg2://{user}@127.0.0.1:{self.port}/{database}"

  def stop(self) -> None:
    try:
      self._run("pg_ctl", "-D", self._data, "-m", "immediate", "-w", "stop")
    finally:
      shutil.rmtree(self._dir, ignore_errors=True)

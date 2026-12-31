# Cómo iniciar la versión multi-tenant (desarrollo, Windows)

Comandos de PowerShell. Las rutas son las de la PC de desarrollo.

## 1. Preparar todo (una sola vez)

### Base de datos

Requiere PostgreSQL 15 o superior. Pide la contraseña de `postgres`:

```powershell
psql -U postgres -c "CREATE ROLE ipcontroller_app LOGIN PASSWORD 'ELEGI_UNA_CLAVE'"
psql -U postgres -c "CREATE DATABASE ipcontroller_mt OWNER ipcontroller_app"
```

### Backend

```powershell
cd D:\Proyectos\ipControlller\multitenant\backend
python -m venv venv
.\venv\Scripts\activate
pip install -r requirements.txt -c constraints.txt
python generate_cert.py
copy config.yaml.example config.yaml

# Generan las dos claves que van en config.yaml
python -c "import secrets; print(secrets.token_hex(32))"
python -c "import secrets; print(secrets.token_urlsafe(32))"
notepad config.yaml
```

Completar en `config.yaml`:

- `database.password`: la clave elegida al crear `ipcontroller_app`.
- `security.jwt.secret_key`: la primera clave generada.
- `security.encryption.key`: la segunda.
- `server.ssl_keyfile: "ssl/server.key"` y `server.ssl_certfile: "ssl/server.crt"`.

Crear las tablas y el primer administrador:

```powershell
alembic upgrade head
python create_admin.py
```

### Frontend

```powershell
cd D:\Proyectos\ipControlller\multitenant\frontend
npm install
Set-Content .env.local "NEXT_PUBLIC_API_URL=https://localhost:8006" -Encoding ascii
```

## 2. Iniciar (cada vez, en dos consolas)

Backend:

```powershell
cd D:\Proyectos\ipControlller\multitenant\backend
.\venv\Scripts\activate
uvicorn app.main:app --host 0.0.0.0 --port 8006 --ssl-keyfile ssl/server.key --ssl-certfile ssl/server.crt
```

Frontend:

```powershell
cd D:\Proyectos\ipControlller\multitenant\frontend
npm run dev
```

La primera vez, abrir https://localhost:8006/api/health y aceptar el aviso del
certificado; si no, la web no llega al backend. Después, http://localhost:3000.

Si `git pull` trajo migraciones nuevas: `alembic upgrade head` antes de iniciar.

## 3. Compilar el colector

```powershell
cd D:\Proyectos\ipControlller\multitenant\collector
.\compilar.bat
```

Deja `collector.exe` y `collector-server2012.exe` en `dist`. En Linux:
`sh compilar.sh`. `dist` no está en git.

## 4. Usar el colector

En la web, **Colectores → Nuevo colector** muestra el comando con el código.
Ejecutarlo como administrador y dejar `correr` abierto:

```powershell
cd D:\Proyectos\ipControlller\multitenant\collector\dist
.\collector.exe alta localhost:8006 --codigo XXXX-... --redes "192.168.0.0/24"
.\collector.exe correr
```

Si el colector va en otro equipo:

- En el comando de alta, cambiar `localhost` por la IP de esta PC.
- En Server 2012, usar `collector-server2012.exe`.
- Permitir el puerto en el firewall de esta PC (consola de administrador):

```powershell
New-NetFirewallRule -DisplayName "IP Controller 8006" -Direction Inbound -Protocol TCP -LocalPort 8006 -Action Allow
```

## 5. Tests

```powershell
# Backend: levanta su propio PostgreSQL temporal, no toca la base real
cd D:\Proyectos\ipControlller\multitenant\backend
python -m pytest

# Con colectores reales (corte de red y relevo)
$env:COLLECTOR_BIN = "../collector/dist/collector.exe"
python -m pytest -s tests/test_collector_e2e.py

cd ..\frontend;  npm run check
cd ..\collector; cargo test -- --include-ignored
```

## No perder

- `backend\config.yaml`: sin su clave de cifrado no se recuperan las contraseñas
  de los equipos.
- `backend\ssl\server.key`: los colectores reconocen al servidor por ella; si
  cambia, hay que repetir todas las altas.

Los dos están fuera de git: guardar una copia aparte.

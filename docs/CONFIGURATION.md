# OT Network Manager — Configuration Reference

| File | What it configures | When changes apply |
|---|---|---|
| `app\backend\config.yaml` | Database, secrets, port, CORS, rate limit | After restarting the backend |
| `app\frontend\public\runtime-config.js` | Backend URL used by the web interface | On the next page reload |

`install.bat` creates both files. Updates keep `config.yaml` unchanged and
re-detect the backend URL (see *INSTALLATION_GUIDE.md*).

---

## config.yaml

```yaml
database:
  type: sqlite
  host: localhost
  port: 5432
  user: postgres
  password: ""
  name: ipcontroller

security:
  jwt:
    secret_key: "<random>"
    algorithm: "HS256"
    access_token_expire_minutes: 15
    refresh_token_expire_days: 7
  encryption:
    key: "<random>"

server:
  host: 0.0.0.0
  port: 8006
  ssl_keyfile: "C:\\OtNetworkManager\\app\\backend\\ssl\\server.key"
  ssl_certfile: "C:\\OtNetworkManager\\app\\backend\\ssl\\server.crt"
  cors_origins:
    - "http://localhost:3000"
    - "http://127.0.0.1:3000"
    - "http://<server-ip>:3000"
  trusted_proxies: []

rate_limit:
  requests_per_minute: 100
```

### database

| Key | Description |
|---|---|
| `type` | `sqlite` (default) or `postgresql` |
| `name` | SQLite: file name without `.db`, stored in `app\backend\`. PostgreSQL: database name. |
| `host`, `port`, `user`, `password` | PostgreSQL connection only. Ignored for SQLite. |

### security

| Key | Description |
|---|---|
| `jwt.secret_key` | Signs session tokens. Changing it logs every user out; nothing else is lost. |
| `jwt.access_token_expire_minutes` | Session token lifetime (default 15). It is renewed automatically while the refresh token is valid. |
| `jwt.refresh_token_expire_days` | How long a user stays logged in without typing the password again (default 7). |
| `encryption.key` | Encrypts the device passwords and the users' two-factor secrets (Fernet: AES-128-CBC + HMAC-SHA256). **Never edit it by hand**: the stored passwords could no longer be decrypted and two-factor sign-in would fail. Use `rotate_encryption_key.py` (see below). |

### server

| Key | Description |
|---|---|
| `host` | Listen address. `0.0.0.0` means every network interface. |
| `port` | API port (default 8006). The start scripts and services use 8006: if you change it, update them as well. |
| `ssl_keyfile`, `ssl_certfile` | Informational. The start scripts and services always use `app\backend\ssl\server.key` and `server.crt`, and enable HTTPS when both files exist. |
| `cors_origins` | Addresses from which the web interface is opened. Add every URL users type in the browser, for example `http://ot-server:3000`. |
| `trusted_proxies` | IPs of reverse proxies (for example nginx) allowed to send the real client IP in `X-Forwarded-For`. Empty by default: the backend uses the IP of the connection. See *Remote access through a reverse proxy* in INSTALLATION_GUIDE.md. |

### rate_limit

| Key | Description |
|---|---|
| `requests_per_minute` | Maximum API requests per minute per client IP. |

---

## Backend URL of the frontend

`runtime-config.js` holds a single value:

```js
window.__RUNTIME_CONFIG__ = {
  apiUrl: "https://192.168.1.50:8006",
};
```

Change it with `C:\OtNetworkManager\set-backend-url.bat` rather than editing it
by hand. The file is served without cache, so browsers pick up the new URL on
the next reload, with no rebuild or restart. The current URL is shown on the
login page.

The URL scheme must match the backend: `https://` when `app\backend\ssl\`
holds a certificate (the default), `http://` otherwise.

## Frontend service environment

`install-service.bat` sets these variables in the NSSM service:

| Variable | Default | Description |
|---|---|---|
| `PORT` | `3000` | Web interface port |
| `HOSTNAME` | `0.0.0.0` | Listen address |

To change the port: `nssm edit OtNetworkManager-Frontend`, change `PORT` under
*Environment*, add the new origin to `cors_origins` and restart both services.

---

## Rotating the encryption key

Generates a new `encryption.key` and re-encrypts every stored device password
and two-factor secret. It is all or nothing: if a single one cannot be
decrypted, nothing is changed.

```bat
net stop OtNetworkManager-Backend
cd C:\OtNetworkManager\app\backend
..\..\runtime\python\python.exe rotate_encryption_key.py
net start OtNetworkManager-Backend
```

- `--if-weak` rotates only when the current key is a known value. Updates run
  it automatically.
- It leaves a copy of the previous configuration in
  `config_pre-rotation_<date>.yaml`. That copy contains the **old key**: delete
  it once you have checked that the credentials can be read.

## Switching to PostgreSQL

1. Install PostgreSQL (a separate installation) and create the database:
   `CREATE DATABASE ipcontroller;`
2. Set `database.type: postgresql` and the connection details in
   `config.yaml`. The driver (`psycopg2`) is already included.
3. Create the tables:

   ```bat
   cd C:\OtNetworkManager\app\backend
   ..\..\runtime\python\python.exe -m alembic upgrade head
   ```

4. Restart the backend.

To move existing data from SQLite, use *Configuration → Database* in the web
interface: it copies the data and lets you keep both databases in sync during
the switch.

## Security checklist

- `install.bat` generates random secrets. Never copy `config.yaml` between
  installations.
- Back up **the database and `config.yaml` together**: without the encryption
  key, the device passwords in a backup are useless.
- Keep `cors_origins` limited to the addresses that are really used.
- The backend warns in `logs\backend-stderr.log` when it starts with a known
  encryption key.

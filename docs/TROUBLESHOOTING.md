# OT Network Manager — Troubleshooting

Logs are in `C:\OtNetworkManager\logs\`. Each file rotates at 10 MB.

| File | Contents |
|---|---|
| `backend-stderr.log` | API errors, migrations, security warnings |
| `backend-stdout.log` | API requests |
| `frontend-stderr.log` / `frontend-stdout.log` | Web interface server |

---

## Access and login

### The login page says "No se puede conectar al backend"

The browser cannot reach the API. Check these in order:

1. **Certificate not accepted.** This is the most common cause, especially
   after a new installation. Press **Abrir API** on the login page, or open
   `https://<server-ip>:8006/api/health`, accept the warning and press
   **Reintentar conexión**. Every browser on every computer has to accept it
   once.
2. **Backend stopped.** `sc query OtNetworkManager-Backend` should show
   `RUNNING`. Otherwise, check `backend-stderr.log`.
3. **Firewall.** Port 8006 must be open as well as 3000: the browser talks to
   the API directly.
4. **Wrong URL.** The login page shows the URL in use under the error. Fix it
   with `set-backend-url.bat`.
5. **Access through a reverse proxy (nginx).** If the pages load through the
   proxy but the login page cannot reach the backend, the proxy is forwarding
   only the web interface. The proxy also has to forward `/api/` and `/ws`, and
   serve a `runtime-config.js` that points at the proxy. See *Remote access
   through a reverse proxy* in INSTALLATION_GUIDE.md.

### The application kept showing screens without asking for a login

That happened in versions before this fix, with a session saved in the browser
from an earlier installation and an unreachable backend. Now the application
checks the session with the backend before showing anything, and redirects to
the login page when it cannot. If an old version is still installed, clear the
site data in the browser (`F12 → Application → Clear site data`) or open it in
a private window.

### Lost phone, or the two-factor code is always rejected

- **Codes rejected** although the app shows them: check the clock of the phone
  and of the server. Codes last 30 seconds and the server accepts one period of
  difference.
- **Lost phone**: another administrator removes the user's two-factor from
  *Usuarios*. If there is no other administrator, run on the server, as
  Administrator:

  ```bat
  C:\OtNetworkManager\reset-2fa.bat <username>
  ```

  Without a username it lists the users that have two-factor enabled. The user
  then signs in with the password only and can enable it again. Both ways are
  recorded in the audit log (`2FA_RESET`).
- **"Este servidor no puede verificar tu doble factor"**: the two-factor
  secrets are encrypted with the key in `config.yaml`, which was replaced. Use
  `reset-2fa.bat` as above, or restore the original `config.yaml`.

### The browser shows CORS errors (F12 → Console)

The address used in the browser is not in `cors_origins`. Add it to
`app\backend\config.yaml` exactly as it is typed, including the port:

```yaml
cors_origins:
  - "http://localhost:3000"
  - "http://ot-server:3000"
```

Then restart the backend.

### "Usuario o contraseña inválidos" for a user who exists

- Check that the user is active (*Users* page, as an administrator).
- The login accepts at most 10 attempts per minute from the same IP. After
  that it answers with an error for the rest of the minute.
- To create another administrator: `create-admin.bat`.

---

## Installation and updates

### "This script must be run as Administrator"

Right-click the `.bat` file and choose *Run as administrator*, or run it from
a Command Prompt opened as Administrator.

### "Could not rotate the encryption key"

During an update, the installer found a weak key and some stored password
could not be decrypted with it. Nothing was changed: the database and
`config.yaml` are as they were.

- If `config.yaml` was replaced by hand, restore the one that was used to save
  the passwords.
- If those credentials are no longer needed, delete them from the interface and
  run `install.bat` again.
- If the message names users' two-factor, remove it with `reset-2fa.bat
  <username>` and run `install.bat` again.

### Python dependency installation fails ("No matching distribution found")

- Check that `runtime\python-wheels\` contains the `.whl` files.
- The bundle must be built on 64-bit Windows, the same architecture as the
  server.

### A migration fails

1. Read the error in the installer output or in `backend-stderr.log`.
2. The database copy taken before migrating is in
   `app\backend\backups\<name>_pre-update_<date>.db`. To go back, stop the
   services and copy it over `app\backend\ipcontroller.db`.

### "Module not found" errors in the backend

`runtime\python\python311._pth` must contain:

```
python311.zip
.
import site
Lib\site-packages
```

---

## Services

### The backend or frontend does not start / port already in use

```bat
netstat -ano | findstr :8006
netstat -ano | findstr :3000
```

The last column is the PID of the process using the port (`tasklist /FI "PID eq <pid>"`
shows which program it is). Stop that process, or change the port (see
*CONFIGURATION.md*).

### The services do not start after a reboot

```bat
sc query OtNetworkManager-Backend
sc query OtNetworkManager-Frontend
net start OtNetworkManager-Backend
net start OtNetworkManager-Frontend
```

If they stop right after starting, the cause is in the `*-stderr.log` files.

### "attempt to write a readonly database" (login fails at the 2FA step)

The backend can read the SQLite database but not write it. This happens when it is
started from a console (`start.bat`) **without** "Run as administrator": `install.bat`
runs as Administrator, so the database belongs to the Administrators group, and a
regular user cannot modify it. The Windows service runs as LocalSystem and is not
affected. `start.bat` checks this before starting and shows a warning.

Fix it with any of these:

1. Use the service: `net start OtNetworkManager-Backend` (as Administrator).
2. Start `start.bat` with "Run as administrator".
3. Give the user that starts the backend write access (as Administrator):
   ```bat
   icacls "C:\OtNetworkManager\app\backend" /grant "DOMAIN\user":(OI)(CI)M
   attrib -R "C:\OtNetworkManager\app\backend\*.db"
   ```

---

## Performance

- SQLite is fine for small and medium installations. For many concurrent users
  or very large inventories, switch to PostgreSQL (see *CONFIGURATION.md*).
- Monitoring pings every device periodically. With hundreds of devices, raise
  the interval in *Monitoring → Configuration*.

## Reporting a problem

Open an issue in the project repository, attaching the relevant lines from
`backend-stderr.log`: https://github.com/brians444/OtNetManager/issues

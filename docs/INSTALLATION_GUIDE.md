# OT Network Manager — Installation Guide

Offline installation on Windows. The target server needs no internet access:
the ZIP bundle includes Python, Node.js, every dependency and NSSM (the service
manager).

| | |
|---|---|
| **Operating system** | Windows Server 2016 / Windows 10 64-bit or later |
| **Memory** | 2 GB minimum, 4 GB recommended |
| **Disk** | 500 MB free, plus room for the database and its backups |
| **Permissions** | Administrator, for the installation and the services |
| **Ports** | 3000 (web interface) and 8006 (API) |

---

## 1. Install

1. Copy `OtNetworkManager.zip` to the server and extract it to a temporary
   folder, for example `C:\Temp\`.
2. Open a **Command Prompt as Administrator** (search for `cmd`, right-click,
   *Run as administrator*).
3. Run the installer:

   ```bat
   cd C:\Temp\OtNetworkManager\scripts
   install.bat
   ```

4. Accept the default directory (`C:\OtNetworkManager`) or type another one.

The installer:

- copies the runtimes and the application,
- installs the Python dependencies from the bundled wheels,
- generates `config.yaml` with random secrets,
- creates or migrates the database,
- generates a self-signed certificate, so the API runs on **HTTPS**,
- points the frontend at `https://<server-ip>:8006`.

When it finishes, it prints the detected server IP and the backend URL.

## 2. Create the first administrator

```bat
C:\OtNetworkManager\create-admin.bat
```

Enter a username, an email and a password of at least 8 characters. Internal
domains such as `operator@plant.local` are accepted.

### Roles and permissions

Administrators can do everything. Any other user needs a role, assigned under
*Roles y Permisos* → *Asignar Roles*:

| Role | Can |
|---|---|
| `viewer` | Read only. |
| `operator` | Create and edit devices, manage locations, sectors and installations, acknowledge alerts, ping. Cannot delete devices or change subnets. |
| `admin` | Everything on devices and subnets, credentials, import/export, scans. |

**A non-admin user without a role can only read.** The roles can be edited, and
new ones created, from the same page.

### Two-factor authentication

Each user can enable it under **Seguridad** (user menu) by scanning a QR code
with Google Authenticator, Microsoft Authenticator or a similar app. It works
without internet; the server clock must be correct (±30 seconds).

To make it **mandatory**, edit a role and tick *Exigir doble factor*. A user
with that role who has not set it up yet can only open *Seguridad* until they
do, and cannot disable it afterwards.

Losing the phone never makes the data inaccessible: two-factor only protects
the sign-in. To get back in:

1. **Another administrator** removes it from *Usuarios* (shield button on the
   user's row).
2. **From the server**, when no other administrator is available:

   ```bat
   C:\OtNetworkManager\reset-2fa.bat <username>
   ```

3. `create-admin.bat` still creates a new administrator from the server.

Keep at least two administrators: the *Usuarios* page warns when there is only
one.

## 3. Start the application

| Method | Command | When to use it |
|---|---|---|
| Windows services | `C:\OtNetworkManager\install-service.bat` | Production: starts on boot, with log rotation |
| Manual | `C:\OtNetworkManager\start.bat` (stop with `stop.bat`) | Quick tests: opens two console windows |

The services are named `OtNetworkManager-Backend` and
`OtNetworkManager-Frontend`.

## 4. First access: accept the certificate

The API uses a **self-signed certificate**. Browsers block it until someone
accepts it, and until then the frontend cannot reach the backend: the login
page shows *"No se puede conectar al backend"*.

On **each computer and browser** that will use the application:

1. Open `https://<server-ip>:8006/api/health`. When it cannot connect, the
   login page shows an **Abrir API** button that opens exactly that address.
2. Accept the warning (*Advanced → Continue to site*). The page shows
   `{"status":"healthy", ...}`.
3. Go back to `http://<server-ip>:3000` and press **Reintentar conexión**.

The certificate is valid for 10 years and **is kept across updates**: it only
has to be accepted again if it is regenerated (see
[Changing the server IP](#changing-the-server-ip)).

## 5. Firewall

To use the application from other computers, open both ports. The browser
talks directly to the API, so 8006 is needed too, not only 3000.

```bat
netsh advfirewall firewall add rule name="OT Network Manager Web" dir=in action=allow protocol=TCP localport=3000
netsh advfirewall firewall add rule name="OT Network Manager API" dir=in action=allow protocol=TCP localport=8006
```

## 6. Remote access through a reverse proxy (nginx)

Use this when users outside the plant network reach the application through a
proxy server, for example nginx on a DMZ host. In the examples:

- `<proxy-host>` is the address users type in the browser, for example
  `ot.example.com` or the public IP of the proxy.
- `<server-ip>` is the server where OT Network Manager is installed.

Proxying only the web interface is not enough. The pages load, but the browser
then calls the API at the address in `runtime-config.js` (`https://<server-ip>:8006`),
which remote users cannot reach. The proxy has to forward the API and the live
updates too, and give remote users a `runtime-config.js` that points at the
proxy:

```nginx
server {
    listen 443 ssl;
    server_name <proxy-host>;

    ssl_certificate     /path/to/cert.pem;
    ssl_certificate_key /path/to/key.pem;

    # Remote users call the API through the proxy (same origin, no CORS).
    # The file on the server is not changed: internal users are not affected.
    location = /runtime-config.js {
        default_type application/javascript;
        add_header Cache-Control "no-store";
        return 200 'window.__RUNTIME_CONFIG__ = { apiUrl: "https://<proxy-host>" };';
    }

    # API
    location /api/ {
        proxy_pass https://<server-ip>:8006;
        proxy_ssl_verify off;           # the API certificate is self-signed
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto https;
        client_max_body_size 20m;       # CSV imports and backups
    }

    # Live updates (WebSocket)
    location /ws {
        proxy_pass https://<server-ip>:8006;
        proxy_ssl_verify off;
        proxy_http_version 1.1;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection "upgrade";
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_read_timeout 3600s;
    }

    # Web interface
    location / {
        proxy_pass http://<server-ip>:3000;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto https;
    }
}
```

- The `apiUrl` must be exactly the address users type, with the port if
  they type one (for example `https://<proxy-host>:8443`).
- Remote users do not accept the API certificate (step 4): the browser only
  sees the proxy certificate.
- Do not use `set-backend-url.bat` for this. It changes the API URL for
  internal users too.
- Firewall: from outside to the proxy, only 443. From the proxy to the
  server, 3000 and 8006.

**Real client IP.** Without further setup the backend sees every remote user
with the proxy's IP. The audit log then records the proxy as the origin, and
all remote users share one login attempt limit. To use the real IP, add the
proxy's IP to `trusted_proxies` in `app\backend\config.yaml` and restart the
backend:

```yaml
server:
  trusted_proxies:
    - "<proxy-ip>"
```

The backend reads `X-Forwarded-For` only on connections from those IPs, so
nobody else can fake their address. `config.yaml` is kept on updates.

**Check it from outside:**

1. Open `https://<proxy-host>/runtime-config.js`. It must show
   `apiUrl: "https://<proxy-host>"`.
2. Open `https://<proxy-host>`. The login page shows the version (for example `v2.0.1`)
   when it reaches the backend.
3. Sign in and open *Auditoría*. The login entry must show the user's IP, not
   the proxy's.

---

## Updating to a new version

1. Stop the application: `stop.bat`, or `net stop OtNetworkManager-Backend`
   and `net stop OtNetworkManager-Frontend`.
2. Run `install.bat` from the new bundle on the same directory and answer `y`
   to *Overwrite?*.
3. Start the application again.

What the update does with your data:

| Item | During an update |
|---|---|
| Database | **Kept.** A copy is saved first to `app\backend\backups\<name>_pre-update_<date>.db`, then the migrations run. |
| `config.yaml` | **Kept**, including the encryption key of the device credentials. |
| HTTPS certificate | **Kept**: browsers do not need to accept it again. |
| Weak encryption key | **Rotated.** Installations made on Windows PowerShell 5.1 got a fixed key that was the same everywhere. The update generates a new one and re-encrypts the credentials. |
| Frontend backend URL | **Re-detected** from the server IP. If you had set another URL with `set-backend-url.bat`, run it again. |

> If the key rotation fails, the installer stops before starting anything and
> nothing is changed. See *TROUBLESHOOTING.md*.

> **Updating an installation from before December 2026:** permissions are now enforced.
> Non-admin users **without a role become read only**. Before or right after
> the update, assign them a role (usually `operator`) under *Roles y Permisos*
> → *Asignar Roles*. Users that already had a role keep it.

## Changing the server IP

1. Point the frontend at the new address with
   `C:\OtNetworkManager\set-backend-url.bat`. No restart is needed: it applies
   on the next page reload.
2. Add the new origin (`http://<new-ip>:3000`) to `cors_origins` in
   `app\backend\config.yaml` and restart the backend.
3. The certificate includes the old IP. To issue a new one, delete
   `app\backend\ssl\`, run `install.bat` again (as an update) and accept the
   new certificate in every browser.

## Uninstalling

1. Run `uninstall-service.bat` if the services were installed.
2. Back up `app\backend\*.db` and `app\backend\config.yaml` if you may need the
   data again. Without that `config.yaml`, the stored device passwords cannot
   be decrypted.
3. Delete the installation directory (for example `C:\OtNetworkManager`).

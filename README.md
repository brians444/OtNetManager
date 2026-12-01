# OT Network Manager

A comprehensive web-based platform for managing OT/IT network infrastructure: devices, subnets, IP addresses, monitoring, and more. Includes offline deployment support for air-gapped Windows environments.

![Dashboard](.screenshots/dashboard.png)

| Devices | IPAM |
|---|---|
| ![Devices](.screenshots/devices.png) | ![IPAM](.screenshots/ipam.png) |
| **Subnets** | **Monitoring** |
| ![Subnets](.screenshots/subnets.png) | ![Monitoring](.screenshots/monitoring.png) |
| **Alerts** | **Switches & VLANs** |
| ![Alerts](.screenshots/alerts.png) | ![Switches and VLANs](.screenshots/switches-vlans.png) |
| **Login** | **Locations** |
| ![Login](.screenshots/login.png) | ![Locations](.screenshots/locations.png) |

<sub>Screenshots taken with the fictitious demo data from `backend/seed_demo.py` (see [Demo data](#demo-data)).</sub>

## Features

### Device Management
- Full CRUD for network devices with detailed attributes (name, brand, model, serial, detail)
- Multiple network interfaces per device with IP, MAC, subnet, netmask, gateway
- Credential management per device (encrypted at rest with Fernet)
- Device notes with owner/admin permissions
- Device change history timeline with field-level diffs from audit logs

### IPAM (IP Address Management)
- Visual IP grid/table per subnet showing all addresses in the CIDR range
- Status indicators: used, free, gateway, network, broadcast
- Integrated ping scan with online/offline status and latency
- Quick device creation directly from free IPs with pre-filled data
- Automatic table view for large subnets (>1024 IPs)

### Network Hierarchy
- Locations (Ubicaciones) > Sectors (Locaciones) > Installations (Instalaciones)
- Subnets linked to locations and network levels
- Devices assigned to installations

### Subnets & Network Levels
- Subnet management with CIDR notation, VLAN, gateway, DNS
- Configurable network levels for hierarchical organization
- Usage statistics and occupation metrics

### Switches & VLANs
- Switch management with port tracking
- VLAN configuration and assignment
- Switch port to device interface mapping

### Monitoring & Alerts
- Ping-based device monitoring with configurable intervals
- Device status history tracking (online/offline/degraded)
- Alert system with configurable thresholds and notifications
- Dashboard with real-time status overview

### Dashboard
- Network statistics: total devices, subnets, locations
- Device status distribution charts (recharts)
- Recent activity and alerts overview

### Global Search
- Keyboard shortcut (Ctrl+K) to search across all entities
- Searches devices, interfaces, subnets, locations, switches

### Backup System
- Manual and scheduled automatic backups
- Backup history with download capability
- Configurable retention and scheduling via APScheduler

### Import/Export
- CSV import/export for devices with interface data
- Bulk operations support

### Network Scan
- Scan subnets to discover active hosts
- Quick-add discovered devices directly from scan results

### Security & Auth
- JWT authentication (access tokens 15 min, refresh tokens 7 days)
- Optional two-factor authentication per user (TOTP: Google/Microsoft
  Authenticator, works offline), with recovery by another admin or from the
  server (`reset-2fa.bat`)
- Role-based access control with granular permissions
- User management with admin/operator roles
- Rate limiting (100 req/min)
- CORS configured for frontend origin

### Internationalization (i18n)
- Full Spanish and English support
- Client-side language switching with React Context
- All pages, components, and messages translated
- Dynamic date formatting with date-fns locale

### Real-time Updates
- WebSocket connection for live notifications
- Automatic TanStack Query cache invalidation on changes

### Audit
- Complete audit log of all create/update/delete operations
- User, action, entity, timestamp, and field-level changes tracked

## Tech Stack

### Backend
- **Python 3.11+** with FastAPI
- **SQLAlchemy** ORM + **Alembic** migrations
- **SQLite** (dev) / **PostgreSQL** (prod)
- **APScheduler** for background jobs (monitoring, backups, cleanup)
- **JWT** authentication + **AES-256-GCM** credential encryption
- **WebSocket** support for real-time updates
- **PyYAML** configuration

### Frontend
- **Next.js 14** with App Router (standalone output mode)
- **TypeScript**
- **TanStack Query** for data fetching and caching
- **shadcn/ui** + **Tailwind CSS** for UI
- **Recharts** for dashboard charts
- **date-fns** for date formatting

## Quick Start

### Development Setup

#### Backend

```bash
cd backend
python -m venv venv
source venv/bin/activate  # Windows: venv\Scripts\activate
pip install -r requirements.txt
alembic upgrade head
python create_admin.py  # Create initial admin user
uvicorn app.main:app --reload --host 0.0.0.0 --port 8006
```

#### Frontend

```bash
cd frontend
npm install
cp .env.local.example .env.local  # Configure API URL
npm run dev
```

Open http://localhost:3000 in your browser.

#### Demo data

`backend/seed_demo.py` creates a separate SQLite database with fictitious data
(3 sites, 44 devices, subnets, VLANs, switches, a week of ping history, alerts
and notes). It never touches `config.yaml` or the real database:

```bash
cd backend
python seed_demo.py              # add --reset to regenerate it
# Run the backend against it (PowerShell: $env:IPCONTROL_CONFIG="config.demo.yaml")
IPCONTROL_CONFIG=config.demo.yaml uvicorn app.main:app --port 8006
```

Users: `admin`, `operador` and `lectura`, all with password `Demo1234!`.

To regenerate the README screenshots, start the frontend too (`npm run dev`)
and run `python tools/screenshots.py` with the backend venv, after
`pip install playwright`. It uses the installed Microsoft Edge.

### Offline Installation (Windows)

For deploying on Windows servers without internet access (air-gapped/OT networks):

1. **On a dev machine with internet**, run the bundle builder:

   ```bat
   build-bundle.bat
   ```

   This downloads Python 3.11 embeddable, Node.js 20 LTS portable, NSSM, all Python wheels, and builds the frontend standalone — producing `build\OtNetworkManager.zip` (~70 MB).

2. **Copy the ZIP** to the target Windows server (USB, network share, etc.).

3. **Extract and install** (as Administrator):

   ```bat
   cd OtNetworkManager\scripts
   install.bat
   ```

4. **Create an admin user**:

   ```bat
   C:\OtNetworkManager\create-admin.bat
   ```

5. **Start the application**:

   ```bat
   C:\OtNetworkManager\start.bat                 REM Manual start
   C:\OtNetworkManager\install-service.bat        REM Or install as Windows services
   ```

6. **Accept the HTTPS certificate**: the API uses a self-signed certificate. Open
   `https://<server-ip>:8006/api/health` once in each browser and accept it
   (the login page has an *Abrir API* button for this).

To update, run the new bundle's `install.bat` over the existing installation:
the database (backed up first), `config.yaml` and the certificate are kept.

See [`docs/INSTALLATION_GUIDE.md`](docs/INSTALLATION_GUIDE.md) for detailed instructions and firewall configuration,
[`docs/CONFIGURATION.md`](docs/CONFIGURATION.md) for every setting, and
[`docs/TROUBLESHOOTING.md`](docs/TROUBLESHOOTING.md) for common problems.

## Configuration

- **Backend**: `backend/config.yaml` (database, JWT, CORS, rate limiting, backup settings)
- **Frontend**: `frontend/.env.local` with `NEXT_PUBLIC_API_URL` in development; installed copies read `public/runtime-config.js` (change it with `set-backend-url.bat`)
- **Alternative config file**: set `IPCONTROL_CONFIG` to load another YAML (relative paths are resolved from `backend/`)
- **API Docs**: `/api/docs` (Swagger) and `/api/redoc`

## Project Structure

```
OtNetworkManager/
├── backend/
│   ├── app/
│   │   ├── api/           # FastAPI route handlers
│   │   │   ├── auth.py          # Authentication endpoints
│   │   │   ├── devices.py       # Device CRUD
│   │   │   ├── subnets.py       # Subnets + IPAM endpoints
│   │   │   ├── monitoring.py    # Ping monitoring
│   │   │   ├── alerts.py        # Alert management
│   │   │   ├── backups.py       # Backup operations
│   │   │   ├── dashboard.py     # Dashboard stats
│   │   │   ├── search.py        # Global search
│   │   │   ├── network_scan.py  # Network discovery
│   │   │   ├── device_notes.py  # Device notes
│   │   │   ├── device_history.py # Change history
│   │   │   ├── ws.py            # WebSocket endpoint
│   │   │   └── ...              # locations, roles, switches, vlans, etc.
│   │   ├── models/        # SQLAlchemy models
│   │   ├── schemas/       # Pydantic request/response schemas
│   │   ├── core/          # Config, security, database, scheduler
│   │   ├── crud/          # Database operations
│   │   └── utils/         # Network utilities (ping, scan)
│   ├── alembic/           # Database migrations
│   ├── config.yaml        # Application configuration
│   └── requirements.txt
├── frontend/
│   ├── src/
│   │   ├── app/           # Next.js App Router pages
│   │   │   ├── dashboard/       # Dashboard
│   │   │   ├── devices/         # Device management
│   │   │   ├── subnets/         # Subnet management
│   │   │   ├── ipam/            # IP Address Management
│   │   │   ├── monitoring/      # Device monitoring
│   │   │   ├── alerts/          # Alert management
│   │   │   ├── network-scan/    # Network discovery
│   │   │   ├── switches-vlans/  # Switch & VLAN management
│   │   │   └── ...              # locations, users, roles, audit, config, etc.
│   │   ├── components/    # React components (shadcn/ui based)
│   │   ├── i18n/          # Internationalization (es.json, en.json)
│   │   ├── lib/           # API client, services, hooks
│   │   └── types/         # TypeScript type definitions
│   ├── next.config.js     # Next.js config (standalone output)
│   ├── package.json
│   └── .env.local         # Environment configuration
├── scripts/               # Offline installation & service scripts
│   ├── install.bat              # Offline installer (run as Admin)
│   ├── start.bat                # Start backend + frontend manually
│   ├── stop.bat                 # Stop all services
│   ├── install-service.bat      # Register as Windows services (NSSM)
│   ├── uninstall-service.bat    # Remove Windows services
│   ├── create-admin.bat         # Create admin user
│   └── reset-2fa.bat            # Remove a user's two-factor (lost phone)
├── docs/                  # Offline deployment documentation
│   ├── INSTALLATION_GUIDE.md
│   ├── TROUBLESHOOTING.md
│   └── CONFIGURATION.md
└── build-bundle.bat       # Bundle builder (run on dev machine with internet)
```

## Security

- JWT access tokens expire after 15 minutes with automatic refresh
- Optional TOTP two-factor authentication; the secret is stored encrypted and
  each code is accepted only once
- Device credentials encrypted with Fernet (AES-128-CBC + HMAC-SHA256); key rotation with `backend/rotate_encryption_key.py`
- Role-based access control with configurable permissions
- Audit trail for all data modifications
- Rate limiting: 100 requests per minute
- CORS restricted to configured origins

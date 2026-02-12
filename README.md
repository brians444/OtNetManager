# OT Network Manager

A comprehensive web-based platform for managing OT/IT network infrastructure: devices, subnets, IP addresses, monitoring, and more.

## Features

### Device Management
- Full CRUD for network devices with detailed attributes (name, brand, model, serial, detail)
- Multiple network interfaces per device with IP, MAC, subnet, netmask, gateway
- Credential management per device (AES-256-GCM encrypted)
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
- **Next.js 14** with App Router
- **TypeScript**
- **TanStack Query** for data fetching and caching
- **shadcn/ui** + **Tailwind CSS** for UI
- **Recharts** for dashboard charts
- **date-fns** for date formatting

## Quick Start

### Backend

```bash
cd backend
python -m venv venv
source venv/bin/activate  # Windows: venv\Scripts\activate
pip install -r requirements.txt
alembic upgrade head
python create_admin.py  # Create initial admin user
uvicorn app.main:app --reload --host 0.0.0.0 --port 8005
```

### Frontend

```bash
cd frontend
npm install
cp .env.local.example .env.local  # Configure API URL
npm run dev
```

Open http://localhost:3000 in your browser.

## Configuration

- **Backend**: `backend/config.yaml` (database, JWT, CORS, rate limiting, backup settings)
- **Frontend**: `frontend/.env.local` with `NEXT_PUBLIC_API_URL`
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
└── frontend/
    ├── src/
    │   ├── app/           # Next.js App Router pages
    │   │   ├── dashboard/       # Dashboard
    │   │   ├── devices/         # Device management
    │   │   ├── subnets/         # Subnet management
    │   │   ├── ipam/            # IP Address Management
    │   │   ├── monitoring/      # Device monitoring
    │   │   ├── alerts/          # Alert management
    │   │   ├── network-scan/    # Network discovery
    │   │   ├── switches-vlans/  # Switch & VLAN management
    │   │   └── ...              # locations, users, roles, audit, config, etc.
    │   ├── components/    # React components (shadcn/ui based)
    │   ├── i18n/          # Internationalization (es.json, en.json)
    │   ├── lib/           # API client, services, hooks
    │   └── types/         # TypeScript type definitions
    ├── package.json
    └── .env.local         # Environment configuration
```

## Security

- JWT access tokens expire after 15 minutes with automatic refresh
- Device credentials encrypted with AES-256-GCM
- Role-based access control with configurable permissions
- Audit trail for all data modifications
- Rate limiting: 100 requests per minute
- CORS restricted to configured origins

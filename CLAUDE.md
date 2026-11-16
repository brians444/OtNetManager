# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Build and Run Commands

### Backend (Python/FastAPI)
```bash
cd backend
python -m venv venv
venv\Scripts\activate  # Windows
pip install -r requirements.txt
alembic upgrade head
uvicorn app.main:app --reload --host 0.0.0.0 --port 8006
```

### Frontend (Next.js)
```bash
cd frontend
npm install
npm run dev
npm run lint
npx tsc --noEmit
```

### Database Migrations
```bash
cd backend
alembic revision --autogenerate -m "description"
alembic upgrade head
```

### Create Admin User
```bash
cd backend
python create_admin.py
```

### Offline Bundle (Windows)
```bat
REM On dev machine with internet:
build-bundle.bat
REM Produces build\OtNetworkManager.zip (~70 MB)

REM On target server (no internet, as Admin):
scripts\install.bat
```

## Architecture Overview

**Full-stack OT/IT network device management system** with:
- **Backend**: FastAPI + SQLAlchemy + Alembic (Python 3.11+)
- **Frontend**: Next.js 16 (App Router) + React 19 + TypeScript + TanStack Query + shadcn/ui + Tailwind CSS
- **Database**: SQLite (dev) or PostgreSQL (prod)
- **Auth**: JWT with access tokens (15 min) and refresh tokens (7 days)
- **Encryption**: Fernet (AES-128-CBC + HMAC-SHA256) for device credentials; key
  derived with SHA-256 from `security.encryption.key` (see `app/core/security.py`)
- **Deployment**: Offline Windows bundle with Python embeddable + Node.js portable + NSSM services

### Key Directories
- `backend/app/api/` - FastAPI route handlers
- `backend/app/core/` - Config, security, database, dependencies
- `backend/app/models/` - SQLAlchemy models
- `backend/app/schemas/` - Pydantic request/response schemas
- `backend/app/crud/` - Database operations
- `frontend/src/app/` - Next.js App Router pages
- `frontend/src/components/` - React components (shadcn/ui based)
- `frontend/src/lib/` - API client and services (api.ts, services.ts)
- `frontend/src/types/` - TypeScript type definitions
- `scripts/` - Offline installation and Windows service scripts
- `docs/` - Offline deployment documentation

### Data Models
User, Device, Credential, Location, Sector, Subnet, AssetType, NetworkLevel

## Code Style

### Python
- **2 spaces for indentation** (project convention)
- Max 88 character line length
- Type hints required on all functions
- Absolute imports from `app` package

### TypeScript/React
- `"use client";` directive for components using hooks
- TanStack Query for all API calls with query keys as arrays
- shadcn/ui components with Tailwind CSS
- Absolute imports with `@/` alias

## Important Patterns

### Backend Authentication
```python
from app.core.deps import get_current_user, get_current_active_user, get_current_admin_user
# Use as: Depends(get_current_user) or Depends(get_current_admin_user)
```

### Backend Database Operations
```python
from app.core.database import get_db
# Use as: db: Session = Depends(get_db)
```

### Backend Security
```python
from app.core.security import get_password_hash, verify_password, encrypt_sensitive_data
```

### Frontend Data Fetching
```typescript
import { useQuery, useMutation } from "@tanstack/react-query";
import { deviceService } from "@/lib/services";
// Invalidate after mutations: queryClient.invalidateQueries({ queryKey: ["devices"] })
```

### Frontend API Client
The API client in `src/lib/api.ts` handles token refresh automatically on 401 responses.

### Backend URL (runtime config)
Always get the backend URL with `getApiUrl()` from `@/lib/config` — never read
`process.env.NEXT_PUBLIC_API_URL` directly. `getApiUrl()` prefers
`window.__RUNTIME_CONFIG__.apiUrl`, defined in `public/runtime-config.js` (loaded
synchronously in `layout.tsx`, served with `Cache-Control: no-store`), and falls
back to the build-time env var. Call it at request time, not at module load.

Why: `/_next/static` chunks are cached as `immutable` and their hashed names are
computed before `install.bat` patches the URL into them, so browsers that visited
a previous install kept a stale URL ("backend unavailable", works in incognito).
WebSocket scheme (`ws`/`wss`) follows the backend URL scheme, not the page's.

### Frontend Build
`next.config.js` uses `output: 'standalone'` for self-contained production builds (required for offline deployment).

## Configuration

- Backend: `backend/config.yaml` (database, JWT, CORS, rate limiting)
- Frontend (dev): `frontend/.env.local` with `NEXT_PUBLIC_API_URL`
- Frontend (installed): `app\frontend\public\runtime-config.js` — written by
  `install.bat`; change it later with `set-backend-url.bat` (applies on F5, no
  restart needed)
- API docs: `/api/docs` (Swagger) and `/api/redoc`
- Offline deployment: see `docs/CONFIGURATION.txt`

## Offline Deployment

The project supports fully offline installation on Windows Server 2016+ / Windows 10 64-bit:

- `build-bundle.bat` — Downloads all runtimes and dependencies, builds frontend, packages ZIP
- `scripts/install.bat` — Installs from ZIP without internet (copies runtime, installs wheels, generates config, runs migrations)
- `scripts/install-service.bat` — Registers NSSM Windows services with auto-start and log rotation
- Backend runs on port **8006**, frontend on port **3000**
- `install.bat` generates a self-signed cert, so the backend runs on **HTTPS**
  while the frontend stays on HTTP; the cert is regenerated on every fresh install
- `scripts/set-backend-url.bat` — Rewrites `runtime-config.js` with a new backend URL

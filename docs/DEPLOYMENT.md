# Deployment & Operations Guide — CARBONLEDGER AI

This guide documents verified local production-like deployment via Docker Compose and manual platform deployment configurations prepared in [render.yaml](file:///C:/Users/Hp/CARBONLEDGER%20AI/render.yaml) (FastAPI backend) and [vercel.json](file:///C:/Users/Hp/CARBONLEDGER%20AI/frontend/vercel.json) (React/Vite frontend).

> **Important**: External Render and Vercel accounts were not provisioned in this workspace. All external cloud steps below are exact manual runbooks ready for execution, rather than claimed live deployments.

---

## 1. Deployment Readiness Checklist

| Area | Verification Status | Implementation Details |
|---|---|---|
| **Frontend build (`npm run build`)** | Verified | `tsc && vite build` succeeds; production bundles omit `http://localhost:8000` and source maps (`sourcemap: mode !== 'production'`). |
| **Backend startup command** | Verified | `uvicorn main:app --host 0.0.0.0 --port ${PORT:-8000}` (zero `--reload` in production containers). |
| **PostgreSQL & pooling** | Verified | `database.py` applies `pool_pre_ping=True`, `pool_size`, `max_overflow`, `pool_recycle`, `pool_timeout`, and `connect_timeout=5`. |
| **Alembic migrations** | Verified | 6 linear revisions (`92e5ed24e63a` -> `b3e7f1c2d904 (head)`). Verified clean upgrade -> seed -> reset cycle. Migrations run explicitly rather than inside app startup. |
| **Auth & JWT validation** | Verified | Server-side Supabase RS256/ES256 JWKS and HS256 verification; production validator fails startup on weak `SECRET_KEY` or missing verifier. |
| **CORS & production docs** | Verified | `main.py` disables `/docs`, `/redoc`, `/openapi.json` when `ENVIRONMENT=production`; wildcard `*` CORS blocked in production config. |
| **Private storage & downloads** | Verified | Organization-scoped `LocalStorageBackend` (`{base}/{org_id}/{file_id}/...`) with `is_relative_to()` traversal protection and authenticated download headers (`X-Content-Type-Options: nosniff`, `Cache-Control: no-store`). |
| **Health & readiness probes** | Verified | Public `GET /api/health` and `GET /api/health/ready` (returns HTTP `503` when DB check fails). |
| **Logging & error safety** | Verified | JSON `structlog` logs in production; unhandled exceptions return generic `INTERNAL_SERVER_ERROR` JSON without tracebacks in HTTP responses. |
| **Nexus AI integration** | Verified offline | Server-side `NexusClient` with retry/backoff, `nova-micro` fallback chain, configurable `TTS_PROVIDER` fallback, and no AI emissions math. |
| **CI & Automated QA** | Verified | Secret scan (`sk-...`), backend `pytest` (`119 passed`), core coverage `85.73%`, frontend Vitest (`20 passed`), lint & build passing. |

---

## 2. Local Production-Like Setup (Docker Compose on Windows PowerShell)

Docker CLI (`29.9.2`) and Compose (`v5.6.1`) definitions are validated via `docker compose config --quiet`. Ensure Docker Desktop is running before executing image builds.

1. **Create root `.env` from template** (repo root):
   ```powershell
   Copy-Item .env.example .env
   # Edit .env: set strong POSTGRES_PASSWORD, SECRET_KEY (>=32 chars), and SUPABASE_JWT_SECRET (>=32 chars)
   ```

2. **Build and start PostgreSQL, FastAPI Backend, and Nginx Frontend**:
   ```powershell
   docker compose build
   docker compose up -d
   ```

3. **Run Alembic database migrations explicitly** (decoupled from container startup to avoid concurrent migration races):
   ```powershell
   docker compose exec backend alembic upgrade head
   ```

4. **Verify running services**:
   ```powershell
   Invoke-RestMethod -Uri http://127.0.0.1:8000/api/health/ready
   (Invoke-WebRequest -Uri http://localhost:8080 -UseBasicParsing).StatusCode
   ```
   - Frontend (Nginx + `/api` proxy): `http://localhost:8080`
   - Backend API health: `http://127.0.0.1:8000/api/health`

5. **Optional synthetic demo seeding & safe cleanup**:
   ```powershell
   docker compose exec backend python /app/scripts/demo_seed.py # Or run from local backend\.venv against Compose DB port 5432
   ```
   From local `backend\` pointing to Compose Postgres (`localhost:5432`):
   ```powershell
   $env:DATABASE_URL = "postgresql://carbonledger:<your-postgres-password>@localhost:5432/carbonledger"
   .\.venv\Scripts\python ..\scripts\demo_seed.py
   ```

6. **Stop containers cleanly (preserves volumes)**:
   ```powershell
   docker compose down
   ```

---

## 3. Database Deployment, Migrations & Backups

### Migration Safety Rules
- **Never run `Base.metadata.drop_all()`** in production.
- **Never rely on `migrations/init.sql`** (removed from `docker-compose.yml` because Alembic manages all tables cleanly from revision `92e5ed24e63a` through `b3e7f1c2d904`).
- Run `alembic upgrade head` once per deployment (e.g. Render `preDeployCommand: alembic upgrade head` or CI release job) before new web workers receive traffic.

### Backup & Restore Procedures (PostgreSQL)
Before every schema migration in production:
```powershell
# Logical custom-format backup (safe restore with pg_restore)
pg_dump --format=custom --no-owner --no-acl "$env:DATABASE_URL" -f "backup_carbonledger_$(Get-Date -Format 'yyyyMMdd_HHmm').dump"

# Restore into a fresh recovery database
pg_restore --clean --if-exists --no-owner --dbname="$env:RECOVERY_DATABASE_URL" "backup_carbonledger_YYYYMMDD_HHMM.dump"
```
Also back up the persistent evidence/report volume (`/var/data/uploads` on Render or Docker `carbonledger_backend_uploads`) synchronously with database snapshots so stored file paths stay consistent with PostgreSQL `evidence_files` and `report_artifacts` rows.

---

## 4. Backend Deployment (Render)

[render.yaml](file:///C:/Users/Hp/CARBONLEDGER%20AI/render.yaml) configures the FastAPI web service (`rootDir: backend`):

- **Runtime**: Python `3.12.10`
- **Build Command**: `pip install -r requirements.txt`
- **Pre-Deploy Migration Command**: `alembic upgrade head`
- **Start Command**: `uvicorn main:app --host 0.0.0.0 --port $PORT`
- **Health Check Path**: `/api/health/ready`
- **Persistent Private Disk**: mounted at `/var/data/uploads` (`LOCAL_STORAGE_PATH=/var/data/uploads`)

### Manual Render Setup Steps
1. Provision a managed PostgreSQL instance (Render Postgres or Supabase Postgres) and enable automated daily backups.
2. Create a Render Web Service from this GitHub repository (or Blueprint from `render.yaml`).
3. Set secret environment variables in Render Dashboard (**never in Git**):
   - `ENVIRONMENT=production`
   - `DEBUG=false`
   - `DATABASE_URL=<managed-postgres-connection-string>`
   - `SECRET_KEY=<random-64-char-hex-secret>`
   - `SUPABASE_JWT_SECRET=<supabase-jwt-secret>` (and/or `SUPABASE_JWKS_URL`)
   - `CORS_ORIGINS=https://<your-vercel-app>.vercel.app`
   - `NEXUS_API_KEY=<server-side-nexus-api-key>`
4. Deploy and verify `GET https://<your-render-service>.onrender.com/api/health/ready` returns HTTP `200` with `"database": "ok"`.

> **Scaling Note**: Because `STORAGE_BACKEND=local` persists files on the Render persistent disk, run the Render service as a single web instance (`--workers 1..2` sharing `/var/data/uploads`) until an S3/Supabase Object Storage client is implemented in `storage.py`.

---

## 5. Frontend Deployment (Vercel)

[frontend/vercel.json](file:///C:/Users/Hp/CARBONLEDGER%20AI/frontend/vercel.json) enables nested client-side SPA routing (`/(.*) -> /index.html`) and strict HTTP headers (`X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`).

### Manual Vercel Setup Steps
1. Import this GitHub repository in Vercel and set **Root Directory** to `frontend`.
2. Verify build settings:
   - **Framework Preset**: Vite
   - **Build Command**: `npm run build`
   - **Output Directory**: `dist`
3. Add **only public frontend variables** under Vercel Environment Variables:
   - `VITE_API_BASE_URL=https://<your-render-service>.onrender.com`
   - `VITE_APP_NAME=CarbonLedger AI`
   - `VITE_APP_VERSION=0.1.0`
4. Deploy to Vercel, copy the deployed `https://...vercel.app` URL into the Render backend `CORS_ORIGINS` setting, and re-verify:
   - Nested route refresh (e.g. `/ledger`, `/analytics`, `/reports`) renders without HTTP `404`.
   - Logged-out access prompts `Sign In Required` / `Connect Session Token`.
   - Login + `GET /api/organizations` succeeds cleanly over HTTPS without CORS errors.

---

## 6. Storage, Privacy & Retention Policy

- **Private-by-Default Access**: Evidence uploads (`evidence.py`), generated PDF/XLSX audit reports (`reports.py`), and voice MP3/WAV summaries (`reports.py`) are NEVER exposed via static `/uploads` routes or public buckets.
- **Organization Isolation**: Every download endpoint (`/api/organizations/{org_id}/evidence/{file_id}/download`, `/api/reports/{report_id}/download/pdf`, `/api/reports/{report_id}/download/xlsx`, `/api/reports/{report_id}/voice-summary/download`) enforces Bearer JWT authentication and DB-backed organization membership (`require_any_member` / `_get_report_with_rbac`) and sends `Cache-Control: no-store` and `X-Content-Type-Options: nosniff`.
- **Short-Lived Signed URLs**: Not used with `LocalStorageBackend`; FastAPI streams authorized binary bytes after RBAC verification. If migrating to Supabase Storage later, short-lived signed URLs should replace backend proxying.
- **Data Hygiene**: Never store file contents in logs. Keep test uploads (`test_storage_*`, `backend/uploads/`) excluded in `.gitignore` and separate from customer volumes.
- **Retention & Soft Deletion**: `evidence_files` supports soft deletion (`is_deleted=True`) to preserve audit traceability; permanent deletion removes only targeted demo records via `scripts/demo_reset.py`.

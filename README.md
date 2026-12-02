# CarbonLedger AI

> **Auditable, evidence-driven GHG carbon accounting.**
> **AI extracts. Python calculates. Humans approve.**

CarbonLedger AI turns raw operational documents — electricity bills (PDF/scan), diesel receipts (images), supplier spreadsheets (CSV/XLSX), and audio voice notes — into traceable Scope 1, Scope 2, and Scope 3 emissions inventories, complete with missing-evidence gap detection, two-person approval workflows, PDF/Excel audit packs, grounded AI narratives, and ~60-second spoken executive summaries.

---

## Problem Statement

Corporate carbon reporting routinely breaks down on auditability:
- Utility bills, fuel invoices, and supplier declarations arrive across inconsistent PDFs, rotated photos, CSVs, and voice notes.
- Spreadsheets overwrite original figures and silently estimate missing months without preserving provenance.
- Sending raw activity logs to an LLM for calculation produces unrepeatable floating-point hallucinations and unverified emission factors.

**CarbonLedger AI solves this by enforcing strict architectural isolation:**
1. **AI (`NexusClient`) extracts structured values and drafts grounded text only** — never carbon arithmetic or invented emission factors.
2. **Deterministic Python (`Decimal`, `ROUND_HALF_UP`)** performs all unit conversions, versioned factor lookups, Scope 1/2/3 classifications, and emissions calculations.
3. **Analysts and Auditors review, resolve explicit evidence gaps, and finalize immutable snapshots** before audit reports are issued.

---

## Key Features

- **Multimodal Private Evidence Intake**: Validated PDF, scanned PDF, JPG/PNG/WEBP, XLSX/CSV, and WAV/MP3/M4A uploads (`50 MB` limit, magic-byte validation, SHA-256 tamper hashes, org-scoped private storage).
- **Nexus AI Extraction & Provenance Ledger**: Extracts quantities, units, dates, suppliers, and exact page/row/image locators; preserves immutable raw numbers alongside analyst corrections (`activity_revisions`).
- **Deterministic Unit Normalization**: Converts energy (`MWh -> kWh`), volume (`kL/m³ -> litres`), distance (`miles -> km`), and mass (`tonnes -> kg`) in `Decimal` with density gating and full `conversion_logs`.
- **Versioned Emission Factor Registry**: CSV/XLSX upload, validation, approval lifecycle, and deterministic matching with strict ambiguity/expiry rejection.
- **Deterministic Calculation Engine**: Auditable formula strings, factor version pinning, calculation logs, and automatic staleness marking when ledger or factor versions change.
- **Evidence Gap Detection & Analyst-to-Auditor Workflow**: Detects missing periods, missing locators, unverified records, or missing factors without silent estimation; enforces `DRAFT -> GAP_REVIEW -> SUBMITTED -> UNDER_REVIEW -> CHANGES_REQUESTED / APPROVED -> FINALIZED`.
- **Scope 1 / 2 / 3 Analytics & Intensity KPIs**: Rule-based GHG Scope 1/2/3 classification (plus Scope 3 Category 1–15 configs), reporting period comparisons, and verified intensity denominators.
- **Audit PDF, 8-Sheet Excel, Grounded Narrative & 60s Voice Summary**: Exports ReportLab PDF + openpyxl workbooks reconciled to frozen `ReportSnapshot` totals (automatically watermarked **DRAFT** for unapproved/stale periods), numeric-verified AI commentary, and configurable spoken summaries.

---

## Architecture & Data Flow

```mermaid
flowchart LR
    A["Evidence Upload\nPDF / Image / CSV / XLSX / Audio"] -->|SHA-256 + Private Storage| B["Nexus AI Extraction\n(Structured JSON + Locator)"]
    B --> C["Deterministic Normalization\n& Source Ledger (Decimal)"]
    C --> D["Approved Factor Registry\n+ Deterministic Calculator"]
    D --> E["Evidence Gap Detector\n(Zero Silent Estimation)"]
    E --> F["Analyst -> Auditor Approval\n(Immutable WorksheetSnapshot)"]
    F --> G["PDF Audit Pack + 8-Sheet XLSX\n+ Grounded Narrative + 60s Audio"]
```

Detailed diagrams and module contracts live in [docs/ARCHITECTURE.md](./docs/ARCHITECTURE.md) and [ARCHITECTURE.md](./ARCHITECTURE.md).

---

## Technology Stack

| Layer | Technologies |
|---|---|
| **Frontend** | React 18, TypeScript, Vite 5, Tailwind CSS, TanStack Query, React Router, Recharts, Vitest |
| **Backend** | Python 3.12, FastAPI, SQLAlchemy 2, Alembic, Pydantic Settings, PyMuPDF, openpyxl, ReportLab, Pillow, httpx, structlog |
| **Database** | PostgreSQL 16 (production / Docker) & SQLite (isolated CI/local test runs) |
| **Auth** | Supabase JWT (`RS256`/`ES256` JWKS & `HS256`), DB-backed organization RBAC (`admin`, `analyst`, `auditor`) |
| **AI & Audio** | Server-side Navigate Labs Nexus API (`/v1/chat/completions`, `/audio/speech`) + external OpenAI-compatible/disabled TTS fallback |
| **CI & Deployment** | GitHub Actions, Docker + Compose + Nginx, Render ([render.yaml](./render.yaml)), Vercel ([frontend/vercel.json](./frontend/vercel.json)) |

---

## Repository Layout

- [backend/](./backend/) — FastAPI API, Alembic migrations (`6` linear revisions to `b3e7f1c2d904`), deterministic services, pytest suite, `Dockerfile`
- [frontend/](./frontend/) — React + TypeScript UI, Vitest integration tests, Nginx SPA container config, `vercel.json`
- [datasets/demo/](./datasets/demo/README.md) — Synthetic utility bills, fuel receipts, supplier CSV, and `TEST_FIXTURE_ONLY` emission factors
- [scripts/](./scripts/) — Windows helper (`dev.ps1`), safe `demo_seed.py`, and guarded `demo_reset.py`
- [docs/](./docs/) — [DEPLOYMENT.md](./docs/DEPLOYMENT.md), [ENVIRONMENT.md](./docs/ENVIRONMENT.md), [ARCHITECTURE.md](./docs/ARCHITECTURE.md), [DEMO_SCRIPT.md](./docs/DEMO_SCRIPT.md)
- [TESTING.md](./TESTING.md) — Windows PowerShell testing & coverage commands

---

## Local Setup (Windows PowerShell)

### Option A — Local Python + Node + PostgreSQL

1. **Start PostgreSQL**:
   ```powershell
   docker compose up postgres -d
   ```
2. **Backend environment & migrations**:
   ```powershell
   cd backend
   python -m venv .venv
   .\.venv\Scripts\python -m pip install -r requirements.txt
   .\.venv\Scripts\python -m pip install -r requirements-dev.txt
   Copy-Item .env.example .env
   # Edit backend/.env with DATABASE_URL, SUPABASE_JWT_SECRET, and optional NEXUS_API_KEY
   .\.venv\Scripts\python -m alembic upgrade head
   .\.venv\Scripts\python -m uvicorn main:app --reload --port 8000
   ```
3. **Frontend dev server** (new terminal):
   ```powershell
   cd frontend
   npm install
   Copy-Item .env.example .env.local
   npm run dev
   ```
   Open `http://localhost:5173` (frontend) and `http://127.0.0.1:8000/api/health` (backend health).

### Option B — Production-Like Docker Compose Stack

```powershell
Copy-Item .env.example .env
# Edit root .env with strong POSTGRES_PASSWORD, SECRET_KEY (>=32 chars), and SUPABASE_JWT_SECRET (>=32 chars)
docker compose build
docker compose up -d
docker compose exec backend alembic upgrade head
```
Open `http://localhost:8080` (Nginx SPA + `/api` proxy). See [docs/DEPLOYMENT.md](./docs/DEPLOYMENT.md) for Render/Vercel deployment instructions and backup/restore runbooks.

---

## Environment Configuration & Nexus AI Setup

- **All environment variables and production validation rules**: see [docs/ENVIRONMENT.md](./docs/ENVIRONMENT.md).
- **Nexus API Configuration**:
  - Credentials (`NEXUS_API_KEY`, `NEXUS_BASE_URL`, `NEXUS_EXTRACTION_MODEL`, `NEXUS_AUDIO_MODEL`, `NEXUS_TTS_MODEL`) live **exclusively on the backend**. Never expose `NEXUS_API_KEY` via `VITE_*`.
  - Automated test suites mock all Nexus calls by default (`RUN_LIVE_NEXUS_TESTS=0`). Live provider calls require valid server-side credentials.
  - When TTS is unsupported or unavailable, set `TTS_PROVIDER=openai_compatible` or `TTS_PROVIDER=disabled`.

---

## Database Migrations

```powershell
cd backend
.\.venv\Scripts\python -m alembic current
.\.venv\Scripts\python -m alembic upgrade head
```
Migrations are intentionally separated from container startup so multiple workers never race on DDL.

---

## Testing & Quality Assurance

Run all offline checks on Windows PowerShell (complete instructions in [TESTING.md](./TESTING.md)):

```powershell
# Backend tests & >=80% core engine coverage gate (live Nexus skipped)
cd backend
.\.venv\Scripts\python -m pytest tests -m "not live_nexus" `
  --cov=app.services.normalization `
  --cov=app.services.factor_matcher `
  --cov=app.services.calculation_engine `
  --cov=app.services.approval_workflow `
  --cov=app.services.scope_classifier `
  --cov-report=term-missing `
  --cov-fail-under=80

# Backend critical syntax / undefined-name lint
.\.venv\Scripts\python -m flake8 app/ main.py --select=E9,F63,F7,F82 --show-source --statistics

# Frontend lint, TypeScript check, Vitest, and production build
cd ..\frontend
npm run lint
npm run type-check
npm test
npm run build
```

---

## Security & Privacy Notes

- **Tenant & RBAC Enforcement**: Server-side JWT verification plus PostgreSQL `organization_memberships` checks (`401`/`403` isolation tests in `test_auth_rbac.py`).
- **Private Evidence & Reports**: Uploads, PDFs, workbooks, and voice summaries are stored under organization-scoped paths with traversal prevention (`is_relative_to()`), authenticated download routes, `X-Content-Type-Options: nosniff`, and `Cache-Control: no-store`.
- **Production Fail-Safes**: `ENVIRONMENT=production` fails startup if `DEBUG=true`, `SECRET_KEY` is weak/default (`<32` chars or `CHANGE_ME`), `CORS_ORIGINS` uses `*`, or JWT verification is unconfigured.

---

## Hackathon Demo & Safe Reset

Follow the 4–5 minute walkthrough in [docs/DEMO_SCRIPT.md](./docs/DEMO_SCRIPT.md) using the synthetic artifacts in [datasets/demo/](./datasets/demo/README.md).

```powershell
# Seed isolated synthetic demo org ("greengrid-synthetic-demo") from backend\
.\.venv\Scripts\python ..\scripts\demo_seed.py

# Safely remove ONLY the synthetic demo org after presenting
.\.venv\Scripts\python ..\scripts\demo_reset.py --confirm-demo-reset
```

---

## Delivery Status (Phases 1–12)

| Phases | Scope | Status |
|---|---|---|
| **1–2** | Foundation architecture, PostgreSQL/Alembic schema, Supabase JWT & org RBAC | Complete |
| **3–4** | Private multimodal upload (PDF/image/XLSX/CSV/audio) & server-side Nexus AI extraction | Complete |
| **5–6** | Auditable Source Ledger, Decimal unit normalization, versioned factor registry & calculator | Complete |
| **7–8** | Evidence gap detection (no silent estimation), approval workflow, & React/TypeScript UI | Complete |
| **9–10** | Scope 1/2/3 classification & analytics, PDF/8-sheet XLSX reports, AI narrative & 60s voice summary | Complete |
| **11–12** | Automated QA/E2E/coverage (`85.73%` core), Docker/Render/Vercel configs, synthetic demo & docs | Complete |

---

## Known Limitations

- **Regulatory Disclaimer**: CarbonLedger AI maintains audit traceability and prevents silent gap estimation, but it does not automatically certify or guarantee regulatory compliance; organizations must supply/approve official emission factors.
- **Single-Node Storage Backend**: `LocalStorageBackend` persists files on disk (`LOCAL_STORAGE_PATH`); multi-replica horizontal backend scaling requires wiring an external object store (e.g., Supabase Storage / S3) in `storage.py`.
- **Local Windows Type-Check Environment**: On Windows hosts with Application Control blocking native `.pyd` extensions, `mypy`'s `mypyc` module (`semanal_shared`) is blocked locally and runs on Linux CI (`ubuntu-latest`).
- **Cloud Deployment Status**: [render.yaml](./render.yaml) and [frontend/vercel.json](./frontend/vercel.json) are configured and ready, but live Render/Vercel deployment URLs have not yet been provisioned/verified externally.

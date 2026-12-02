# Testing & Quality Assurance Guide — CARBONLEDGER AI

This document describes how to install test dependencies, configure an isolated test environment, run all automated test suites and quality checks on **Windows PowerShell**, and generate coverage reports for CARBONLEDGER AI.

> **Design Rule Tested Across Every Suite**
> - **AI extracts; Python calculates; Humans approve.**
> - Automated tests NEVER require a live paid Nexus API call by default (mocked responses are used everywhere).
> - Automated tests NEVER modify production data or seed test fixtures into production emission factor tables.

---

## 1. Install Test Dependencies (Windows PowerShell)

### Backend

From the repository root:

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\python -m pip install --upgrade pip
.\.venv\Scripts\python -m pip install -r requirements.txt
.\.venv\Scripts\python -m pip install -r requirements-dev.txt
```

`requirements-dev.txt` includes `pytest`, `pytest-cov`, `flake8`, `mypy`, `httpx`, `reportlab`, and `openpyxl`.

### Frontend

```powershell
cd frontend
npm ci
```

Vitest (`vitest`), React Testing Library (`@testing-library/react`), `@testing-library/jest-dom`, `jsdom`, `eslint`, and `typescript` are defined in `frontend/package.json`.

---

## 2. Configure the Test Environment

All backend automated suites use isolated SQLite test databases (`test_phase6.db`, `test_qa.db`, `test_e2e_demo.db`, `test_alembic_cycle.db`, etc.) and isolated local test storage folders (`test_storage_*`).

Default test environment variables are automatically initialized inside each suite, or can be set explicitly in PowerShell:

```powershell
$env:ENVIRONMENT = "test"
$env:SUPABASE_JWT_SECRET = "super-secret-test-key-32-chars-long!!"
$env:SUPABASE_JWT_AUDIENCE = "authenticated"
$env:RUN_LIVE_NEXUS_TESTS = "0"
```

Never commit real `.env` files, `NEXUS_API_KEY`, or production JWT secrets.

---

## 3. Run Backend Tests

From `backend\`:

### Run all automated offline tests (recommended default)

```powershell
.\.venv\Scripts\python -m pytest tests -m "not live_nexus" -v
```

### Run focused suites by area

- **Unit normalization, ledger provenance & duplicate detection:**
  ```powershell
  .\.venv\Scripts\python -m pytest tests/test_ledger_and_normalization.py -v
  ```
- **Emission factor matching & deterministic calculation engine:**
  ```powershell
  .\.venv\Scripts\python -m pytest tests/test_factors_and_calculations.py -v
  ```
- **Evidence intake, Nexus mocked extraction & resilience:**
  ```powershell
  .\.venv\Scripts\python -m pytest tests/test_evidence_intake.py tests/test_nexus_extraction.py -m "not live_nexus" -v
  ```
- **Auth, RBAC, tenant isolation & security QA edge cases:**
  ```powershell
  .\.venv\Scripts\python -m pytest tests/test_auth_rbac.py tests/test_qa_comprehensive.py -v
  ```
- **Gap detection, approvals, Scope 1/2/3 analytics & Phase 10 reports/narrative/voice:**
  ```powershell
  .\.venv\Scripts\python -m pytest tests/test_gaps_and_approval_workflow.py tests/test_scope_classification_and_analytics.py tests/test_reports_narrative_and_voice.py -v
  ```
- **Alembic migration upgrade -> downgrade -> re-upgrade cycle:**
  ```powershell
  .\.venv\Scripts\python -m pytest tests/test_migration.py -v
  ```

---

## 4. Run Backend Linting & Type Checks

From `backend\`:

```powershell
.\.venv\Scripts\python -m flake8 app/ main.py --select=E9,F63,F7,F82 --show-source --statistics
.\.venv\Scripts\python -m flake8 app/ main.py --max-line-length=120 --count --statistics
.\.venv\Scripts\python -m mypy app/ main.py --ignore-missing-imports
```

*(Note: on Windows hosts enforcing Application Control / Smart App Control policies on native Python `.pyd` extensions, `mypy`'s compiled `mypyc` module `semanal_shared` may be blocked locally; CI runs `mypy` on `ubuntu-latest`.)*

---

## 5. Run the End-to-End (E2E) Auditable Demo Test

Verifies the complete 14-step lifecycle purely through FastAPI REST endpoints (org creation -> synthetic 12.5 MWh bill PDF -> mocked Nexus extraction -> locator & MWh->kWh deterministic conversion -> test-fixture factor upload/approval -> calculation -> missing-period gap detection without estimation -> Auditor approval -> PDF & Excel generation & verification):

```powershell
cd backend
.\.venv\Scripts\python -m pytest -m e2e -v
```

*(Note: test-fixture factors in `test_e2e_audit_demo.py` are clearly labeled `TEST_FIXTURE_ONLY` in an isolated test SQLite database and never enter production data.)*

---

## 6. Generate Backend Coverage Reports

### Critical Core Engine Coverage (>= 80% Enforced Target)

Covers unit normalization, factor matching, deterministic calculations, gap/approval workflow, and deterministic Scope 1/2/3 classification:

```powershell
cd backend
.\.venv\Scripts\python -m pytest tests -m "not live_nexus" `
  --cov=app.services.normalization `
  --cov=app.services.factor_matcher `
  --cov=app.services.calculation_engine `
  --cov=app.services.approval_workflow `
  --cov=app.services.scope_classifier `
  --cov-report=term-missing `
  --cov-fail-under=80
```

### Overall Backend Application Coverage (Separate Report)

```powershell
cd backend
.\.venv\Scripts\python -m pytest tests -m "not live_nexus" --cov=app --cov-report=term-missing
```

---

## 7. Run Frontend Tests, Linting, Type-Checking & Build

From `frontend\`:

```powershell
npm run lint
npm run type-check
npm test
npm run build
```

Individual `package.json` scripts:
- `npm test` -> `vitest run` (renders full React routes via `MemoryRouter`, TanStack Query, and mocked backend JSON responses without fabricated production data)
- `npm run test:watch` -> interactive Vitest watch mode
- `npm run lint` -> `eslint . --ext ts,tsx --report-unused-disable-directives --max-warnings 0`
- `npm run type-check` -> `tsc --noEmit`
- `npm run build` -> `tsc && vite build`

---

## 8. Run Optional Live Nexus Integration Smoke Test

Live calls against Navigate Labs Nexus are **disabled by default** so automated tests and CI never depend on external paid quotas. To run manually:

```powershell
cd backend
$env:RUN_LIVE_NEXUS_TESTS = "1"
$env:NEXUS_API_KEY = "<your-server-side-nexus-api-key>"
.\.venv\Scripts\python -m pytest -m live_nexus -v
```

Clear the variables afterward:

```powershell
Remove-Item Env:RUN_LIVE_NEXUS_TESTS -ErrorAction SilentlyContinue
Remove-Item Env:NEXUS_API_KEY -ErrorAction SilentlyContinue
```

---

## 9. Interpreting Test & CI Results

| Check | Pass Criteria | What a Failure Means |
|---|---|---|
| Core coverage (`>= 80%`) | Exit code `0` | Critical calculation, conversion, matching, classification, or workflow branches lack automated assertions |
| `test_e2e_audit_demo.py` | Exit code `0` | Regression in cross-phase handoffs (intake -> ledger -> factor -> calc -> gaps -> approvals -> PDF/XLSX) |
| `test_auth_rbac.py` & cross-tenant tests | All `401`/`403` assertions pass | Authorization boundary or tenant isolation regression — treat as critical security bug |
| `test_migration.py` | All 3 tests pass (`upgrade`, `downgrade`, `reupgrade`) | Breaking Alembic schema change or SQLite/PostgreSQL DDL incompatibility |
| `npm run lint && npm run type-check && npm test && npm run build` | Exit code `0` with 0 ESLint warnings | UI state bug, broken TypeScript contract against backend schemas, or build regression |
| `.github/workflows/ci.yml` | All jobs green | Secret leak (`sk-...`), backend lint/test/coverage failure, or frontend QA failure |

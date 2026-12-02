# Architecture Overview — CARBONLEDGER AI

CarbonLedger AI is an auditable, evidence-driven carbon accounting platform built on a strict separation of responsibilities:

> **AI extracts. Python calculates. Humans approve.**
> - AI (`NexusClient`) extracts structured values and drafts grounded narratives only.
> - Deterministic Python (`Decimal` arithmetic) performs all unit normalization, factor matching, emissions math, and Scope 1/2/3 rule classification.
> - Humans (Analyst -> Auditor) verify evidence, resolve flagged gaps, and issue immutable approvals before final report sign-off.

---

## 1. System Architecture Diagram

```mermaid
flowchart LR
    U["Browser (React + TypeScript + Vite)"] -->|HTTPS + Bearer JWT| API["FastAPI Backend (/api/*)"]
    API -->|Verify JWKS / HS256 JWT| AUTH["Auth & DB RBAC (auth.py)"]
    AUTH -->|SQLAlchemy 2 + Pool| PG[("PostgreSQL 16 + Alembic")]
    API -->|Upload / Download| ST["Private Storage (/app/uploads/{org_id}/{file_id})"]
    API -->|Server-Side Key| NEX["Navigate Labs Nexus API (/v1/chat/completions, /audio/speech)"]
    API -->|Deterministic Decimal Engine| CALC["Normalization + FactorMatcher + CalculationEngine + ScopeClassifier"]
    CALC --> PG
    API -->|Immutable Snapshot| REP["ReportLab PDF + openpyxl 8-Sheet XLSX + Voice Summary"]
    REP --> ST
```

---

## 2. Backend Layers (`backend/app/`)

| Layer | Key Modules | Responsibility |
|---|---|---|
| **API Routers** | `organizations.py`, `reporting_periods.py`, `evidence.py`, `activities.py`, `factors.py`, `calculations.py`, `gaps.py`, `worksheets.py`, `analytics.py`, `reports.py`, `health.py` | REST endpoints, request schema validation, tenant & RBAC dependency guards |
| **Core & Security** | `config.py`, `database.py`, `auth.py`, `exceptions.py`, `logging.py` | Environment settings & production fail-safes, SQLAlchemy engine/pooling, Supabase JWT verification, `organization_memberships` RBAC, structured JSON logs |
| **Multimodal Intake & AI** | `file_validator.py`, `intake_service.py`, `parsers/*`, `extractors/*`, `nexus_client.py`, `extraction_service.py` | Magic-byte/size validation (`50 MB`), SHA-256 hashing, PDF/OCR/Image/XLSX/CSV/Audio parsing, server-side Nexus API calls |
| **Source Ledger & Normalization** | `normalization.py`, `provenance.py`, `duplicate_detector.py` | `UnitConversionRegistry` (`ROUND_HALF_UP`, `Decimal`), immutable raw values + revision logs, duplicate flagging |
| **Factors & Calculation Engine** | `factor_registry.py`, `factor_matcher.py`, `calculation_engine.py` | Versioned CSV/XLSX emission factor sets, deterministic activity-to-factor matching, auditable calculation logs & formula strings |
| **Gaps & Approval Workflow** | `evidence_gap_detector.py`, `approval_workflow.py` | Missing evidence/period/factor/unverified checks (no silent gap filling), `DRAFT -> GAP_REVIEW -> SUBMITTED -> UNDER_REVIEW -> CHANGES_REQUESTED/APPROVED -> FINALIZED` state machine |
| **Scope 1/2/3 & Analytics** | `scope_classifier.py`, `carbon_analytics.py` | Deterministic GHG Scope 1/2/3 + Scope 3 Category (1–15) rules, facility/period comparisons, verified denominator intensity KPIs |
| **Audit Reporting & Summaries** | `report_generator.py`, `workbook_generator.py`, `narrative_generator.py`, `voice_summary.py` | Frozen `ReportSnapshot`, ReportLab PDF, 8-sheet openpyxl workbook, grounded AI narrative verification, ~60s spoken audio summary |

---

## 3. Database Schema & Migrations (`backend/alembic/versions/`)

All tables are created and versioned exclusively via Alembic:

1. `92e5ed24e63a` — Core organizations, users, memberships, facilities, reporting periods, baseline evidence/factor tables
2. `1647a2f5d769` — Source ledger, `activity_revisions`, and `conversion_logs`
3. `4a9c8e21b7d3` — Versioned `emission_factor_sets`, `emission_factors`, `calculation_runs`, `calculation_results`, `calculation_logs`
4. `7c2d9a4f1b08` — `evidence_gaps`, `gap_resolutions`, `worksheet_versions`, `approval_requests`, `approval_decision_records`, `workflow_events`
5. `9e4b1c8d3a21` — `scope_classification_rules`, `reporting_boundary_settings`, `scope3_category_configs`, `activity_scope_classifications`, `emissions_intensity_metrics`, `emissions_analytics_snapshots`
6. `b3e7f1c2d904` — `report_snapshots`, `reports`, `report_artifacts`, `report_narratives`, `report_voice_summaries`, `report_approvals`

---

## 4. Security & Tenant Isolation Boundaries

- **Authentication**: Every protected endpoint requires a verified Supabase JWT (`RS256`/`ES256` JWKS or `HS256`).
- **RBAC**: Roles (`admin`, `analyst`, `auditor`) are resolved solely from `organization_memberships` in PostgreSQL; client JWT `role` claims are ignored.
- **No Frontend Arithmetic or Secrets**: All calculations execute server-side in Python `Decimal`; `NEXUS_API_KEY` never leaves the backend environment.
- **Private Downloads**: Stored evidence, PDF/XLSX reports, and audio summaries require authenticated organization membership on every download call.

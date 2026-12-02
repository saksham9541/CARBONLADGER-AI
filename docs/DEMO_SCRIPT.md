# Hackathon Demo Script (4–5 Minutes) — CARBONLEDGER AI

> **Core Message**: *CarbonLedger AI is not an AI chatbot guessing carbon numbers. **AI extracts; Python calculates; Humans approve.** Every single kilogram of CO2e traces back to a hash-verified source document and a versioned emission factor.*

> **Important Disclosure**: All invoices, facility names (`GreenGrid Textiles [SYNTHETIC DEMO]`), and emission factors (`TEST_FIXTURE_ONLY`) in this walkthrough are **100% synthetic demonstration data**. CarbonLedger AI provides audit-ready traceability and workflow controls, not an automated regulatory compliance guarantee.

---

## Pre-Demo Preparation (2 Minutes Before Stage)

1. Start local services (or open deployed URLs):
   - Backend running on `http://127.0.0.1:8000` (`/api/health` -> `ok`)
   - Frontend running on `http://localhost:5173` (or Docker Nginx `http://localhost:8080`)
2. Have synthetic files ready in [datasets/demo/](file:///C:/Users/Hp/CARBONLEDGER%20AI/datasets/demo/README.md):
   - `synthetic_electricity_bill_jan2026.pdf` (`12.5 MWh` synthetic bill)
   - `synthetic_diesel_invoice_feb2026.jpg` (`420 litres` synthetic fuel receipt)
   - `synthetic_supplier_declaration_mar2026.csv` (`2.4 tonnes` synthetic steel logistics)
   - `test_emission_factors_demo.csv` (`TEST_FIXTURE_ONLY` factor set)
3. (Optional) Pre-seed `GreenGrid Textiles [SYNTHETIC DEMO]` via `scripts/demo_seed.py` if demonstrating a completed Q1 period + Q2 missing-period gap immediately.

---

## Live Demo Flow (4:30 Total)

### Step 1 — Frame the Sustainability Analyst's Problem *(0:00 – 0:35)*
- Explain why spreadsheets & generic LLMs fail ESG audits:
  1. Invoices arrive as PDFs, rotated photos, CSVs, and voice notes.
  2. LLMs hallucinate unit conversions and invent emission factors.
  3. Auditors reject numbers without source page/row provenance or missing-period transparency.

### Step 2 — Upload Synthetic Electricity Bill & Inspect Extraction *(0:35 – 1:15)*
- Open **Evidence Management** and upload `synthetic_electricity_bill_jan2026.pdf` (**Synthetic Demo Data**).
- Point out:
  - SHA-256 hash stored at upload; original file stored privately per `org_id`.
  - Run **Extract with AI** (Nexus adapter or mocked demo response): show extracted `12.5 MWh` (**AI-Extracted Value**) side-by-side with exact `source_locator` (`page:1`) and original file preview.

### Step 3 — Deterministic Normalization & Source Ledger *(1:15 – 1:50)*
- Open **Source Ledger**:
  - Highlight immutable original value (`12.5 MWh`) vs **Deterministic Normalized Value** (`12500.000000 kWh`) computed exclusively in Python `Decimal`.
  - Note **Analyst-Verified Status** (`VERIFIED` + revision audit trail preserving original values if corrected).

### Step 4 — Versioned Test Emission Factor & Calculation Engine *(1:50 – 2:30)*
- Open **Emission Factors**: upload/show `test_emission_factors_demo.csv`, pointing out the explicit **`TEST_FIXTURE_ONLY`** label and `APPROVED` version lock (`DEMO-2026.1`).
- Open **Calculation Worksheet** and run/show deterministic calculation:
  - `12500.000000 kWh x 0.750000 kg CO2e/kWh = 9375.000000 kg CO2e` (**Deterministic Calculated Value**)
  - Combined Q1 Scope 1/2/3 total with full formula string, factor ID/version, and rounding trace.

### Step 5 — Honest Gap Detection (No Silent Estimation!) *(2:30 – 3:05)*
- Switch to **FY 2026 Q2 [MISSING PERIOD DEMO]** (or **Approval Review -> Evidence Gaps**):
  - Show the `HIGH` severity gap: `Missing FY 2026 Q2 Evidence Coverage [DEMO GAP]` (**Missing / Unverified Data**).
  - Emphasize: CarbonLedger AI **refuses to silently estimate missing months** and blocks final approval until evidence is uploaded or an authorized exception is documented.

### Step 6 — Analyst-to-Auditor Approval & Audit Artifacts *(3:05 – 4:00)*
- Return to **FY 2026 Q1 [SYNTHETIC DEMO]** in **Approval Review**:
  - Walk through the audited state machine (`SUBMITTED -> UNDER_REVIEW -> APPROVED -> FINALIZED`) showing RBAC separation between Analyst and Auditor.
- Open **Reports**:
  - Download **PDF Audit Report** and **8-Sheet Excel Workbook** — show that every summary figure matches the worksheet and frozen snapshot (`ReportSnapshot`), and unapproved periods are automatically watermarked **DRAFT**.

### Step 7 — Grounded AI Narrative & ~60-Second Voice Summary *(4:00 – 4:30)*
- Show the generated **Management Narrative** (every numeric claim validated back to snapshot metrics) and **60-Second Spoken Executive Summary** audio/transcript.
- Close cleanly: *"Every figure on screen has an unbroken cryptographic and SQL trace back to original evidence, unit conversion logs, and a versioned factor."*

---

## Safe Post-Demo Cleanup

To delete **only** the synthetic demo organization while keeping schema and real workspace data untouched (from `backend\`):

```powershell
.\.venv\Scripts\python ..\scripts\demo_reset.py --confirm-demo-reset
# Type: RESET DEMO
```

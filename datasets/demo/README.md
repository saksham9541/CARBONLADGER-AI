# Synthetic Demo Dataset (`datasets/demo/`)

> **IMPORTANT NOTICE**
> Every file in this folder is **100% synthetic demonstration data** created for hackathon walkthroughs and local verification.
> - Documents represent fictitious utilities and suppliers (`GridNova Synthetic Utilities`, `MetroFuel Synthetic Depot`, `Apex Synthetic Logistics`).
> - `test_emission_factors_demo.csv` contains **test fixture emission factors** clearly tagged `TEST_FIXTURE_ONLY` — they must NEVER be used for regulatory compliance filings.

## Files Included

| File | Modality | Purpose in Demo |
|---|---|---|
| `synthetic_electricity_bill_jan2026.pdf` | Text PDF (A4) | Synthetic `12.5 MWh` purchased electricity invoice -> deterministic normalization to `12500.000000 kWh` (Scope 2) |
| `synthetic_diesel_invoice_feb2026.jpg` | Photographed JPEG | Synthetic `420 litres` stationary diesel invoice (Scope 1) |
| `synthetic_supplier_declaration_mar2026.csv` | Tabular CSV | Synthetic `2.4 tonnes` purchased steel logistics declaration -> deterministic normalization to `2400.000000 kg` (Scope 3) |
| `test_emission_factors_demo.csv` | Factor Registry CSV | User-provided synthetic test factors (`TEST_FIXTURE_ONLY`) for Scope 1, 2, and 3 |

## Seeding & Safe Demo Reset (Windows PowerShell)

From `backend\`:

```powershell
# 1. Generate/refresh synthetic binary files (PDF/JPG) and seed the isolated demo organization:
.\.venv\Scripts\python ..\scripts\demo_seed.py

# 2. Safely delete ONLY the demo organization ("greengrid-synthetic-demo") after the demo:
.\.venv\Scripts\python ..\scripts\demo_reset.py --confirm-demo-reset
```

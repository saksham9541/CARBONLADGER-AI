"""
CarbonLedger AI — Phase 11 End-to-End Auditable Demo Workflow Test
==================================================================
Executes the complete 14-step GHG inventory lifecycle exclusively via
authenticated FastAPI HTTP routes using synthetic evidence and explicitly
labeled test-fixture emission factors (never production factor data):

  1. Create test organization + Analyst + Auditor accounts
  2. Create Reporting Period 1 (covered Q1) and Reporting Period 2 (missing bill)
  3. Upload synthetic electricity bill PDF (12.5 MWh) for Period 1
  4. Extract activity via mocked Nexus AI response
  5. Verify evidence locator (page:1) and deterministic MWh -> kWh (12500 kWh)
  6. Upload & approve clearly marked TEST FIXTURE emission factor (0.82 kg CO2e/kWh)
  7. Calculate emissions via backend engine -> 10250 kg CO2e (10.25 t CO2e)
  8. Run gap scan on Period 2 with missing electricity bill
  9. Verify Period 2 flags MISSING_EVIDENCE gap
 10. Verify system NEVER estimates missing Period 2 emissions (0.00 t CO2e)
 11. Classify scope, resolve Period 1 scan, submit worksheet as Analyst
 12. Accept review, approve, and finalize worksheet as Auditor (Separation of Duties)
 13. Generate PDF & Excel audit report
 14. Verify report snapshot, PDF, XLSX, factor version, locator & approval history
"""

from __future__ import annotations

from decimal import Decimal
import io
import os
import sys
import time
import uuid
from unittest.mock import patch

import fitz
import pytest
from fastapi.testclient import TestClient
from jose import jwt
from openpyxl import load_workbook
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

E2E_SECRET = "super-secret-test-key-32-chars-long!!"
os.environ["SUPABASE_JWT_SECRET"] = E2E_SECRET
os.environ["SUPABASE_JWT_AUDIENCE"] = "authenticated"
os.environ["STORAGE_BACKEND"] = "local"
os.environ["LOCAL_STORAGE_PATH"] = "./test_storage_e2e"

from app.core.config import get_settings  # noqa: E402
from app.core.database import Base, get_db  # noqa: E402
from app.services.nexus_client import NexusClient  # noqa: E402
from main import app  # noqa: E402
from tests.fixtures.synthetic_evidence import generate_synthetic_text_pdf  # noqa: E402

_TEST_DB = "sqlite:///./test_e2e_demo.db"
_engine = create_engine(_TEST_DB, connect_args={"check_same_thread": False})
_TestSession = sessionmaker(autocommit=False, autoflush=False, expire_on_commit=False, bind=_engine)


def _override_get_db():
    db = _TestSession()
    try:
        yield db
    finally:
        db.close()


client = TestClient(app)


def create_jwt(user_id: uuid.UUID, email: str) -> str:
    now = int(time.time())
    payload = {
        "sub": str(user_id),
        "email": email,
        "aud": "authenticated",
        "iss": "supabase-e2e",
        "iat": now,
        "exp": now + 3600,
    }
    return jwt.encode(payload, E2E_SECRET, algorithm="HS256")


def auth_h(user_id: uuid.UUID, email: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_jwt(user_id, email)}"}


@pytest.fixture(autouse=True)
def setup_e2e_db():
    os.environ["SUPABASE_JWT_SECRET"] = E2E_SECRET
    os.environ["SUPABASE_JWT_AUDIENCE"] = "authenticated"
    os.environ["LOCAL_STORAGE_PATH"] = "./test_storage_e2e"
    get_settings.cache_clear()
    app.dependency_overrides[get_db] = _override_get_db
    Base.metadata.drop_all(bind=_engine)
    Base.metadata.create_all(bind=_engine)
    yield
    app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=_engine)


@pytest.mark.e2e
def test_end_to_end_auditable_emissions_workflow():
    admin_id = uuid.uuid4()
    analyst_id = uuid.uuid4()
    auditor_id = uuid.uuid4()

    admin_h = auth_h(admin_id, "admin@e2edemo.example")
    analyst_h = auth_h(analyst_id, "analyst@e2edemo.example")
    auditor_h = auth_h(auditor_id, "auditor@e2edemo.example")

    # 1. Create test organization and Analyst + Auditor members
    org_resp = client.post(
        "/api/organizations",
        json={"name": "E2E Synthetic Textiles Ltd", "slug": f"e2e-textiles-{uuid.uuid4().hex[:6]}", "country": "IN"},
        headers=admin_h,
    )
    assert org_resp.status_code == 201, org_resp.text
    org_id = org_resp.json()["id"]

    m_analyst = client.post(
        f"/api/organizations/{org_id}/members",
        json={"user_id": str(analyst_id), "email": "analyst@e2edemo.example", "role": "analyst"},
        headers=admin_h,
    )
    assert m_analyst.status_code == 201

    m_auditor = client.post(
        f"/api/organizations/{org_id}/members",
        json={"user_id": str(auditor_id), "email": "auditor@e2edemo.example", "role": "auditor"},
        headers=admin_h,
    )
    assert m_auditor.status_code == 201

    # Create Period 1 (covered Q1 single month/quarter check) & Period 2 (missing evidence)
    p1_resp = client.post(
        f"/api/organizations/{org_id}/reporting-periods",
        json={"name": "E2E Jan 2026", "start_date": "2026-01-01", "end_date": "2026-01-31"},
        headers=analyst_h,
    )
    assert p1_resp.status_code == 201, p1_resp.text
    period1_id = p1_resp.json()["id"]

    p2_resp = client.post(
        f"/api/organizations/{org_id}/reporting-periods",
        json={"name": "E2E Feb 2026 Missing", "start_date": "2026-02-01", "end_date": "2026-02-28"},
        headers=analyst_h,
    )
    assert p2_resp.status_code == 201
    period2_id = p2_resp.json()["id"]

    # 2. Upload synthetic PDF electricity bill containing 12.5 MWh
    pdf_bytes = generate_synthetic_text_pdf()
    up_resp = client.post(
        f"/api/organizations/{org_id}/evidence/upload",
        data={"period_id": period1_id},
        files={"file": ("jan_2026_electricity_bill.pdf", pdf_bytes, "application/pdf")},
        headers=analyst_h,
    )
    assert up_resp.status_code == 201, up_resp.text
    file_id = up_resp.json()["file"]["id"]

    # 3. Extract activity using mocked Nexus AI response (12.5 MWh on page 1)
    mocked_nexus = {
        "model_used": "nova-micro",
        "latency_ms": 120.0,
        "data": {
            "supplier_name": "BESCOM E2E Grid Utility",
            "account_or_invoice_number": "INV-E2E-12500",
            "billing_period_start": "2026-01-01",
            "billing_period_end": "2026-01-31",
            "quantity": 12.5,
            "unit": "MWh",
            "source_page": 1,
            "confidence": 0.96,
            "evidence_snippet": "Total Active Energy Consumption: 12.5 MWh",
        },
    }
    with patch.object(NexusClient, "is_configured", True), patch.object(
        NexusClient, "chat_completion", return_value=mocked_nexus
    ):
        ext_resp = client.post(
            f"/api/organizations/{org_id}/evidence/{file_id}/extract",
            headers=analyst_h,
        )
    assert ext_resp.status_code == 200, ext_resp.text

    # 4 & 5. Inspect ledger, verify locator, MWh -> kWh deterministic conversion, and mark Verified
    ledger_resp = client.get(
        f"/api/ledger?organization_id={org_id}&period_id={period1_id}",
        headers=analyst_h,
    )
    assert ledger_resp.status_code == 200
    items = ledger_resp.json()["items"]
    assert len(items) == 1
    act = items[0]
    act_id = act["id"]
    assert Decimal(str(act["original_quantity"])) == Decimal("12.5")
    assert act["original_unit"] == "MWh"
    assert Decimal(str(act["normalized_quantity"])) == Decimal("12500")
    assert act["normalized_unit"] == "kWh"
    assert "page" in (act["source_locator"] or "").lower()

    ver_resp = client.post(
        f"/api/activities/{act_id}/verify",
        json={"notes": "E2E verified meter statement"},
        headers=analyst_h,
    )
    assert ver_resp.status_code == 200, ver_resp.text

    # Deterministic multi-signal Scope 2 classification
    cls_resp = client.post(
        f"/api/activities/{act_id}/classify-scope",
        json={"ownership_control": "purchased_energy", "methodology": "Location-based"},
        headers=analyst_h,
    )
    assert cls_resp.status_code == 200
    assert cls_resp.json()["scope"] == "scope_2"

    # 6. Upload explicitly labeled TEST FIXTURE emission factor set (0.8200 kg CO2e / kWh) & approve
    csv_factor = (
        "factor_id,factor_name,activity_type,activity_unit,value,factor_unit,geography,scope,applicable_year,source_name,version\n"
        "EF-TEST-E2E,TEST_FIXTURE Grid Electricity Factor,electricity,kWh,0.82,kg CO2e / kWh,IN,2,2026,TEST_FIXTURE_ONLY,test-v1.0\n"
    ).encode("utf-8")

    fs_up = client.post(
        "/api/emission-factors/upload",
        data={
            "organization_id": org_id,
            "set_name": "TEST FIXTURE Factor Set (Do Not Use In Prod)",
            "source_name": "TEST_FIXTURE_ONLY",
            "version": "test-v1.0",
            "applicable_year": "2026",
            "geography": "IN",
            "ownership_scope": "organization",
        },
        files={"file": ("test_fixture_factors.csv", csv_factor, "text/csv")},
        headers=analyst_h,
    )
    assert fs_up.status_code == 201, fs_up.text
    factor_set_id = fs_up.json()["factor_set"]["id"]

    assert client.post(f"/api/emission-factor-sets/{factor_set_id}/validate", headers=analyst_h).status_code == 200
    assert client.post(
        f"/api/emission-factor-sets/{factor_set_id}/approve",
        json={"comments": "Approve test fixture factor set"},
        headers=admin_h,
    ).status_code == 200

    # 7. Run backend calculation engine on Period 1 -> 12500 * 0.82 = 10250 kg CO2e = 10.25 t CO2e
    calc_resp = client.post(
        "/api/calculations/run",
        json={"organization_id": org_id, "reporting_period_id": period1_id, "factor_set_id": factor_set_id},
        headers=analyst_h,
    )
    assert calc_resp.status_code == 201, calc_resp.text
    run_data = calc_resp.json()
    assert Decimal(str(run_data["total_emissions_kg_co2e"])) == Decimal("10250")
    assert Decimal(str(run_data["total_emissions_t_co2e"])) == Decimal("10.25")

    # 8, 9, 10. Scan Period 2 with missing electricity bill -> flagged as MISSING_EVIDENCE & never estimated
    gap_p2 = client.post(f"/api/reporting-periods/{period2_id}/gaps/scan", headers=analyst_h)
    assert gap_p2.status_code == 200, gap_p2.text
    p2_gaps = gap_p2.json()["gaps"]
    assert any(g["issue_type"] == "MISSING_EVIDENCE" for g in p2_gaps)

    p2_ov = client.get(
        f"/api/analytics/overview?organization_id={org_id}&reporting_period_id={period2_id}",
        headers=analyst_h,
    )
    assert p2_ov.status_code == 200
    assert Decimal(str(p2_ov.json()["total_emissions_t_co2e"])) == Decimal("0")
    assert p2_ov.json()["record_count"] == 0

    # 11 & 12. Scan Period 1 gaps (0 critical gaps), Submit as Analyst, Approve & Finalize as Auditor
    gap_p1 = client.post(f"/api/reporting-periods/{period1_id}/gaps/scan", headers=analyst_h)
    assert gap_p1.status_code == 200

    sub_resp = client.post(
        f"/api/worksheets/{period1_id}/submit",
        json={"note": "Period 1 ready for auditor sign-off"},
        headers=analyst_h,
    )
    assert sub_resp.status_code == 200, sub_resp.text
    ws_id = sub_resp.json()["id"]

    assert client.post(f"/api/worksheets/{ws_id}/accept-review", json={}, headers=auditor_h).status_code == 200
    assert (
        client.post(
            f"/api/worksheets/{ws_id}/approve",
            json={"comment": "Independent E2E audit approval"},
            headers=auditor_h,
        ).status_code
        == 200
    )
    fin_resp = client.post(
        f"/api/worksheets/{ws_id}/finalize",
        json={"comment": "Finalized E2E baseline"},
        headers=auditor_h,
    )
    assert fin_resp.status_code == 200
    assert fin_resp.json()["workflow_status"] == "FINALIZED"

    # 13 & 14. Generate PDF & Excel Report and verify complete provenance & math match
    rep_resp = client.post(
        "/api/reports/generate",
        json={
            "organization_id": org_id,
            "reporting_period_id": period1_id,
            "worksheet_version_id": ws_id,
            "title": "E2E Verified Q1 Audit Report",
        },
        headers=analyst_h,
    )
    assert rep_resp.status_code == 201, rep_resp.text
    rep = rep_resp.json()
    report_id = rep["id"]
    assert rep["is_draft_label"] is False
    assert rep["workflow_status"] == "FINALIZED"
    assert Decimal(str(rep["total_emissions_t_co2e"])) == Decimal("10.25")

    # Verify snapshot ties factor version, evidence locator, calculations, and approvals
    snap = client.get(f"/api/reports/{report_id}/snapshot", headers=auditor_h).json()["snapshot_data"]
    assert snap["emission_factors"][0]["version"] == "test-v1.0"
    assert snap["emission_factors"][0]["factor_name"] == "TEST_FIXTURE Grid Electricity Factor"
    assert any("page" in str(a.get("source_locator", "")).lower() for a in snap["activity_records"])
    assert any(d["action"] == "FINALIZE" for d in snap["approval_decisions"])

    # Verify downloadable PDF content matches exact figures
    pdf_dl = client.get(f"/api/reports/{report_id}/download/pdf", headers=auditor_h)
    assert pdf_dl.status_code == 200
    pdf_text = "\n".join(p.get_text() for p in fitz.open(stream=pdf_dl.content, filetype="pdf"))
    assert "E2E Verified Q1 Audit Report" in pdf_text
    assert "10.2500" in pdf_text
    assert "test-v1.0" in pdf_text
    assert "jan_2026_electricity_bill.pdf" in pdf_text
    assert "DRAFT — UNAPPROVED DATA" not in pdf_text
    assert "FINALIZED" in pdf_text

    # Verify downloadable Excel workbook calculations & authoritative numeric cells match 10250 / 10.25
    xlsx_dl = client.get(f"/api/reports/{report_id}/download/xlsx", headers=auditor_h)
    assert xlsx_dl.status_code == 200
    wb = load_workbook(io.BytesIO(xlsx_dl.content), data_only=False)
    ws_calc = wb["Calculations"]
    assert Decimal(str(ws_calc["L2"].value)) == Decimal("10250")
    assert Decimal(str(ws_calc["M2"].value)) == Decimal("10.25")

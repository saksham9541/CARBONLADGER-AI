"""
CarbonLedger AI — Phase 6 Emission Factor Registry & Calculation Engine Tests
=============================================================================
Tests (using synthetic test data only):
1. CSV & XLSX upload, preview, custom column mapping, and row validation errors.
2. Factor versioning lifecycle (draft -> validated -> approved -> archived) & immutability.
3. Exact Python Decimal multiplication, rounding policy, and gas-specific preservation.
4. Unit compatibility (e.g., litres vs kL factor denominator; incompatible dimension rejection).
5. Factor matching outcomes: MATCHED, MISSING_FACTOR, AMBIGUOUS_FACTOR, EXPIRED_FACTOR, UNAPPROVED_FACTOR, INCOMPATIBLE_UNIT.
6. Geography & reporting year mismatch diagnostics.
7. Manual factor selection for disambiguation with audit logging.
8. Unverified activity rejection vs. Admin-only authorized override.
9. Historical calculation preservation across factor version upgrades & archival.
10. Stale calculation marking & recalculation after activity changes.
11. End-to-end provenance chain (EvidenceFile -> SourceLocator -> NormalizationRule -> Factor -> Formula -> Run).
12. Strict multi-tenant isolation and RBAC enforcement.
"""

from __future__ import annotations

import io
import json
import os
import sys
import time
import uuid
from datetime import date
from decimal import Decimal

# Ensure backend root is on sys.path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

TEST_SECRET = "super-secret-test-key-32-chars-long!!"
os.environ["DATABASE_URL"] = "sqlite:///./test_phase6.db"
os.environ["SECRET_KEY"] = TEST_SECRET
os.environ["SUPABASE_JWT_SECRET"] = TEST_SECRET
os.environ["SUPABASE_JWT_AUDIENCE"] = "authenticated"
os.environ["ENVIRONMENT"] = "test"
os.environ["DEBUG"] = "false"
os.environ["LOCAL_STORAGE_PATH"] = "./test_storage_phase6"

from app.core.config import get_settings
get_settings.cache_clear()

import openpyxl
import pytest
from fastapi.testclient import TestClient
from jose import jwt
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.database import Base, get_db
from app.models.enums import MembershipStatus, UserRole
from app.models.organization import (
    Facility,
    Organization,
    OrganizationMembership,
    UserProfile,
)
from app.models.reporting_period import ReportingPeriod
from main import app
from tests.fixtures.synthetic_evidence import generate_synthetic_text_pdf

_TEST_DB = "sqlite:///./test_phase6.db"
_engine = create_engine(_TEST_DB, connect_args={"check_same_thread": False})
_TestSession = sessionmaker(autocommit=False, autoflush=False, bind=_engine)


def _override_get_db():
    db = _TestSession()
    try:
        yield db
    finally:
        db.close()


client = TestClient(app)


def create_test_jwt(user_id: uuid.UUID, email: str) -> str:
    now = int(time.time())
    payload = {
        "sub": str(user_id),
        "email": email,
        "aud": "authenticated",
        "iss": "supabase-test",
        "iat": now,
        "exp": now + 3600,
    }
    return jwt.encode(payload, TEST_SECRET, algorithm="HS256")


ORG_1_ID = uuid.UUID("11111111-1111-1111-1111-111111111111")
ORG_2_ID = uuid.UUID("22222222-2222-2222-2222-222222222222")
PERIOD_2026_ID = uuid.UUID("99999999-9999-9999-9999-999999999999")
PERIOD_2025_ID = uuid.UUID("77777777-7777-7777-7777-777777777777")
FACILITY_IN_ID = uuid.UUID("88888888-8888-8888-8888-888888888888")

ADMIN_1_ID = uuid.UUID("aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa")
ANALYST_1_ID = uuid.UUID("bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb")
AUDITOR_1_ID = uuid.UUID("cccccccc-cccc-cccc-cccc-cccccccccccc")
OUTSIDER_2_ID = uuid.UUID("dddddddd-dddd-dddd-dddd-dddddddddddd")


def auth_header(user_id: uuid.UUID, email: str) -> dict:
    return {"Authorization": f"Bearer {create_test_jwt(user_id, email)}"}


@pytest.fixture(autouse=True)
def setup_test_db():
    app.dependency_overrides[get_db] = _override_get_db
    Base.metadata.drop_all(bind=_engine)
    Base.metadata.create_all(bind=_engine)

    db: Session = _TestSession()
    try:
        org1 = Organization(id=ORG_1_ID, name="Synthetic Alpha Corp", slug="alpha-corp", country="IN")
        org2 = Organization(id=ORG_2_ID, name="Synthetic Beta Ltd", slug="beta-ltd", country="IN")
        db.add_all([org1, org2])
        db.flush()

        p2026 = ReportingPeriod(
            id=PERIOD_2026_ID,
            org_id=ORG_1_ID,
            name="FY 2026",
            start_date=date(2026, 1, 1),
            end_date=date(2026, 12, 31),
            status="draft",
        )
        p2025 = ReportingPeriod(
            id=PERIOD_2025_ID,
            org_id=ORG_1_ID,
            name="FY 2025",
            start_date=date(2025, 1, 1),
            end_date=date(2025, 12, 31),
            status="draft",
        )
        fac_in = Facility(
            id=FACILITY_IN_ID,
            org_id=ORG_1_ID,
            name="Synthetic Plant IN",
            code="IN-01",
            country="IN",
        )
        db.add_all([p2026, p2025, fac_in])

        db.add_all([
            UserProfile(id=ADMIN_1_ID, email="admin@alpha.com", full_name="Admin Alpha"),
            UserProfile(id=ANALYST_1_ID, email="analyst@alpha.com", full_name="Analyst Alpha"),
            UserProfile(id=AUDITOR_1_ID, email="auditor@alpha.com", full_name="Auditor Alpha"),
            UserProfile(id=OUTSIDER_2_ID, email="admin@beta.com", full_name="Admin Beta"),
        ])
        db.flush()

        db.add_all([
            OrganizationMembership(id=uuid.uuid4(), org_id=ORG_1_ID, user_id=ADMIN_1_ID, role=UserRole.ADMIN.value, status=MembershipStatus.ACTIVE.value),
            OrganizationMembership(id=uuid.uuid4(), org_id=ORG_1_ID, user_id=ANALYST_1_ID, role=UserRole.ANALYST.value, status=MembershipStatus.ACTIVE.value),
            OrganizationMembership(id=uuid.uuid4(), org_id=ORG_1_ID, user_id=AUDITOR_1_ID, role=UserRole.AUDITOR.value, status=MembershipStatus.ACTIVE.value),
            OrganizationMembership(id=uuid.uuid4(), org_id=ORG_2_ID, user_id=OUTSIDER_2_ID, role=UserRole.ADMIN.value, status=MembershipStatus.ACTIVE.value),
        ])
        db.commit()
    finally:
        db.close()

    yield

    app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=_engine)


def _create_verified_activity(
    activity_type: str = "electricity",
    quantity: str = "2.5",
    unit: str = "MWh",
    date_start: str = "2026-01-01",
    date_end: str = "2026-01-31",
    period_id: uuid.UUID = PERIOD_2026_ID,
    geography: str | None = None,
    scope: str | None = None,
    verify: bool = True,
) -> tuple[str, str]:
    pdf_bytes = generate_synthetic_text_pdf()
    up = client.post(
        f"/api/organizations/{ORG_1_ID}/evidence/upload",
        headers=auth_header(ANALYST_1_ID, "analyst@alpha.com"),
        files={"file": ("synthetic_bill.pdf", pdf_bytes, "application/pdf")},
    )
    assert up.status_code == 201, up.text
    file_id = up.json()["file"]["id"]

    act = client.post(
        "/api/activities",
        headers=auth_header(ANALYST_1_ID, "analyst@alpha.com"),
        json={
            "organization_id": str(ORG_1_ID),
            "evidence_file_id": file_id,
            "reporting_period_id": str(period_id),
            "facility_id": str(FACILITY_IN_ID),
            "activity_type": activity_type,
            "scope": scope,
            "geography": geography,
            "original_quantity": quantity,
            "original_unit": unit,
            "date_start": date_start,
            "date_end": date_end,
            "supplier_name": "Synthetic Utility Co",
            "invoice_number": f"SYN-{uuid.uuid4().hex[:6]}",
            "source_locator": "pdf:page=1",
            "source_text": f"Measured {quantity} {unit}",
        },
    )
    assert act.status_code == 201, act.text
    act_id = act.json()["id"]

    if verify:
        v = client.post(
            f"/api/activities/{act_id}/verify",
            headers=auth_header(ANALYST_1_ID, "analyst@alpha.com"),
            json={"notes": "Verified against synthetic bill"},
        )
        assert v.status_code == 200, v.text
    return act_id, file_id


def _upload_and_approve_csv_factors(
    csv_text: str,
    version: str = "1.0",
    year: int = 2026,
    geography: str = "IN",
    approve: bool = True,
) -> str:
    up = client.post(
        "/api/emission-factors/upload",
        headers=auth_header(ANALYST_1_ID, "analyst@alpha.com"),
        files={"file": (f"factors_v{version}.csv", csv_text.encode("utf-8"), "text/csv")},
        data={
            "organization_id": str(ORG_1_ID),
            "set_name": f"Synthetic Set v{version}",
            "source_name": "SYNTHETIC-REGISTRY",
            "version": version,
            "applicable_year": str(year),
            "geography": geography,
        },
    )
    assert up.status_code == 201, up.text
    set_id = up.json()["factor_set"]["id"]

    if approve:
        app_res = client.post(
            f"/api/emission-factor-sets/{set_id}/approve",
            headers=auth_header(ADMIN_1_ID, "admin@alpha.com"),
            json={"comments": "Approved synthetic test factors"},
        )
        assert app_res.status_code == 200, app_res.text
    return set_id


# ── 1. Factor Upload, Column Mapping & Validation Tests ───────
class TestFactorRegistryValidationAndVersioning:
    def test_xlsx_preview_custom_column_mapping_and_upload(self):
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.append(["Code", "Title", "Category", "EF_Num", "EF_Unit", "GHG_Scope", "Method"])
        ws.append(["SYN-ELEC-01", "Synthetic Grid Power", "electricity", "0.5000", "kg CO2e/kWh", "Scope 2", "Synthetic method A"])
        buf = io.BytesIO()
        wb.save(buf)
        xlsx_bytes = buf.getvalue()

        prev = client.post(
            "/api/emission-factors/preview",
            headers=auth_header(ANALYST_1_ID, "analyst@alpha.com"),
            files={"file": ("custom_headers.xlsx", xlsx_bytes, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        )
        assert prev.status_code == 200
        assert prev.json()["headers"] == ["Code", "Title", "Category", "EF_Num", "EF_Unit", "GHG_Scope", "Method"]

        mapping = {
            "factor_id": "Code",
            "factor_name": "Title",
            "activity_type": "Category",
            "factor_value": "EF_Num",
            "factor_unit": "EF_Unit",
            "scope": "GHG_Scope",
            "methodology": "Method",
        }
        up = client.post(
            "/api/emission-factors/upload",
            headers=auth_header(ANALYST_1_ID, "analyst@alpha.com"),
            files={"file": ("custom_headers.xlsx", xlsx_bytes, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
            data={
                "organization_id": str(ORG_1_ID),
                "set_name": "Custom Mapped XLSX Set",
                "source_name": "SYN-XLSX",
                "version": "1.0",
                "applicable_year": "2026",
                "geography": "IN",
                "column_mapping_json": json.dumps(mapping),
            },
        )
        assert up.status_code == 201, up.text
        data = up.json()
        assert data["factor_set"]["approval_status"] == "draft"
        assert len(data["factors"]) == 1
        assert Decimal(data["factors"][0]["factor_value"]) == Decimal("0.5000")
        assert data["factors"][0]["scope"] == "2"

    def test_invalid_spreadsheets_rejected_with_clear_errors(self):
        # Negative value without methodology permission
        bad_neg = (
            "factor_id,factor_name,activity_type,factor_value,factor_unit,scope\n"
            "SYN-01,Negative Fuel,diesel,-2.5,kg CO2e/litre,1\n"
        )
        r1 = client.post(
            "/api/emission-factors/upload",
            headers=auth_header(ANALYST_1_ID, "analyst@alpha.com"),
            files={"file": ("neg.csv", bad_neg.encode(), "text/csv")},
            data={
                "organization_id": str(ORG_1_ID),
                "set_name": "Bad Neg",
                "source_name": "SYN",
                "version": "1.0",
                "applicable_year": "2026",
                "geography": "IN",
            },
        )
        assert r1.status_code == 422

        # Unsupported unit & invalid scope & duplicate factor_id & bad dates
        bad_multi = (
            "factor_id,factor_name,activity_type,factor_value,factor_unit,scope,effective_from,effective_to\n"
            "SYN-01,Bad Unit,diesel,2.5,kg CO2e/furlongs,9,2026-12-31,2026-01-01\n"
            "SYN-01,Dup ID,diesel,2.5,kg CO2e/litre,1,2026-01-01,2026-12-31\n"
        )
        r2 = client.post(
            "/api/emission-factors/upload",
            headers=auth_header(ANALYST_1_ID, "analyst@alpha.com"),
            files={"file": ("bad.csv", bad_multi.encode(), "text/csv")},
            data={
                "organization_id": str(ORG_1_ID),
                "set_name": "Bad Multi",
                "source_name": "SYN",
                "version": "1.1",
                "applicable_year": "2026",
                "geography": "IN",
            },
        )
        assert r2.status_code == 422

    def test_factor_version_immutability(self):
        csv_v1 = (
            "factor_id,factor_name,activity_type,factor_value,factor_unit,scope\n"
            "SYN-ELEC-01,Grid Power,electricity,0.65,kg CO2e/kWh,2\n"
        )
        set_id = _upload_and_approve_csv_factors(csv_v1, version="1.0", approve=True)

        # Re-uploading identical source/version/year/geo must fail with 409 Conflict
        dup = client.post(
            "/api/emission-factors/upload",
            headers=auth_header(ANALYST_1_ID, "analyst@alpha.com"),
            files={"file": ("dup.csv", csv_v1.encode(), "text/csv")},
            data={
                "organization_id": str(ORG_1_ID),
                "set_name": "Overwrite Attempt",
                "source_name": "SYNTHETIC-REGISTRY",
                "version": "1.0",
                "applicable_year": "2026",
                "geography": "IN",
            },
        )
        assert dup.status_code == 409

        # Re-validating or re-approving approved set fails with 409 Conflict
        assert client.post(f"/api/emission-factor-sets/{set_id}/validate", headers=auth_header(ANALYST_1_ID, "analyst@alpha.com")).status_code == 409
        assert client.post(f"/api/emission-factor-sets/{set_id}/approve", headers=auth_header(ADMIN_1_ID, "admin@alpha.com")).status_code == 409


# ── 2. Deterministic Calculation & Matching Outcomes ──────────
class TestDeterministicCalculationAndMatching:
    def test_exact_decimal_calculation_and_unit_compatibility_and_provenance(self):
        # 2.5 MWh normalized -> 2500 kWh * 0.123456 kg CO2e/kWh = 308.64 kg CO2e
        # 1.5 kL normalized -> 1500 litres; factor is 2680 kg CO2e/kL -> converts 1500 litres -> 1.5 kL * 2680 = 4020 kg CO2e
        act_elec, file_elec = _create_verified_activity("electricity", "2.5", "MWh")
        act_diesel, file_diesel = _create_verified_activity("diesel", "1500", "litres")

        csv_factors = (
            "factor_id,factor_name,activity_type,factor_value,factor_unit,scope,source_reference\n"
            "SYN-ELEC,Synthetic Grid Factor,electricity,0.123456,kg CO2e/kWh,2,Synthetic Table 1\n"
            "SYN-DSL,Synthetic Diesel Factor,diesel,2680,kg CO2e/kL,1,Synthetic Table 2\n"
        )
        set_id = _upload_and_approve_csv_factors(csv_factors, version="1.0", approve=True)

        run_res = client.post(
            "/api/calculations/run",
            headers=auth_header(ANALYST_1_ID, "analyst@alpha.com"),
            json={
                "organization_id": str(ORG_1_ID),
                "reporting_period_id": str(PERIOD_2026_ID),
                "factor_set_id": set_id,
            },
        )
        assert run_res.status_code == 201, run_res.text
        run = run_res.json()
        assert run["status"] == "completed"
        assert run["matched_count"] == 2
        # 308.64 + 4020 = 4328.640000 kg CO2e
        assert Decimal(run["total_emissions_kg_co2e"]) == Decimal("4328.640000")
        assert Decimal(run["total_emissions_t_co2e"]) == Decimal("4.328640")
        assert Decimal(run["scope2_kg_co2e"]) == Decimal("308.640000")
        assert Decimal(run["scope1_kg_co2e"]) == Decimal("4020.000000")

        results = client.get(
            f"/api/calculations/{run['id']}/results",
            headers=auth_header(AUDITOR_1_ID, "auditor@alpha.com"),
        ).json()["items"]
        assert len(results) == 2

        elec_r = next(r for r in results if r["activity_record_id"] == act_elec)
        assert elec_r["calculation_status"] == "CALCULATED"
        assert elec_r["evidence_file_id"] == file_elec
        assert elec_r["source_locator"] == "pdf:page=1"
        assert elec_r["normalization_rule_id"] == "NORM_ENERGY_MWH_TO_KWH"
        assert elec_r["factor_version"] == "1.0"
        assert Decimal(elec_r["unrounded_emissions"]) == Decimal("308.64")

        diesel_r = next(r for r in results if r["activity_record_id"] == act_diesel)
        assert diesel_r["evidence_file_id"] == file_diesel
        assert Decimal(diesel_r["rounded_emissions"]) == Decimal("4020.000000")
        assert "NORM_VOLUME_LITRES_IDENTITY_TO_KL" in diesel_r["formula"]

    def test_missing_unapproved_expired_incompatible_geography_and_year_outcomes(self):
        # 1. Missing factor (natural_gas has no factor)
        act_missing, _ = _create_verified_activity("natural_gas", "100", "m3")
        # 2. Expired factor (effective_to = 2026-01-15, activity date = 2026-06-01)
        act_expired, _ = _create_verified_activity("diesel", "500", "litres", date_start="2026-06-01", date_end="2026-06-30")
        # 3. Incompatible unit (electricity activity in kWh vs factor in kg CO2e/tonne)
        act_incompat, _ = _create_verified_activity("electricity", "1000", "kWh")
        # 4. Geography mismatch (activity geography US, only IN factor exists)
        act_geo, _ = _create_verified_activity("freight", "100", "km", geography="US")
        # 5. Reporting year mismatch (period 2025, only 2026 factor exists)
        act_year, _ = _create_verified_activity("aviation", "200", "km", date_start="2025-03-01", date_end="2025-03-31", period_id=PERIOD_2025_ID)
        # 6. Unapproved draft factor (shipping only exists in draft set)
        act_unapproved, _ = _create_verified_activity("shipping", "10", "tonnes")

        approved_csv = (
            "factor_id,factor_name,activity_type,factor_value,factor_unit,scope,effective_from,effective_to\n"
            "SYN-DSL-EXP,Expired Diesel,diesel,2.5,kg CO2e/litre,1,2026-01-01,2026-01-15\n"
            "SYN-ELEC-BAD,Bad Unit Elec,electricity,1.2,kg CO2e/tonne,2,2026-01-01,2026-12-31\n"
            "SYN-FRT-IN,India Freight,freight,0.8,kg CO2e/km,3,2026-01-01,2026-12-31\n"
            "SYN-AV-26,Aviation 2026,aviation,0.4,kg CO2e/km,3,2026-01-01,2026-12-31\n"
        )
        _upload_and_approve_csv_factors(approved_csv, version="1.0", year=2026, geography="IN", approve=True)

        draft_csv = (
            "factor_id,factor_name,activity_type,factor_value,factor_unit,scope\n"
            "SYN-SHIP-DRAFT,Draft Shipping,shipping,0.05,kg CO2e/kg,3\n"
        )
        _upload_and_approve_csv_factors(draft_csv, version="1.0-draft", year=2026, geography="IN", approve=False)

        assert client.get(f"/api/activities/{act_missing}/factor-matches", headers=auth_header(ANALYST_1_ID, "analyst@alpha.com")).json()["outcome"] == "MISSING_FACTOR"
        assert client.get(f"/api/activities/{act_expired}/factor-matches", headers=auth_header(ANALYST_1_ID, "analyst@alpha.com")).json()["outcome"] == "EXPIRED_FACTOR"
        assert client.get(f"/api/activities/{act_incompat}/factor-matches", headers=auth_header(ANALYST_1_ID, "analyst@alpha.com")).json()["outcome"] == "INCOMPATIBLE_UNIT"
        assert client.get(f"/api/activities/{act_geo}/factor-matches", headers=auth_header(ANALYST_1_ID, "analyst@alpha.com")).json()["outcome"] == "MISSING_FACTOR"
        assert client.get(f"/api/activities/{act_year}/factor-matches", headers=auth_header(ANALYST_1_ID, "analyst@alpha.com")).json()["outcome"] == "MISSING_FACTOR"
        assert client.get(f"/api/activities/{act_unapproved}/factor-matches", headers=auth_header(ANALYST_1_ID, "analyst@alpha.com")).json()["outcome"] == "UNAPPROVED_FACTOR"

        # Running calculation across PERIOD_2026_ID produces zero fabricated emissions & logs all warnings
        run_res = client.post(
            "/api/calculations/run",
            headers=auth_header(ANALYST_1_ID, "analyst@alpha.com"),
            json={"organization_id": str(ORG_1_ID), "reporting_period_id": str(PERIOD_2026_ID)},
        )
        assert run_res.status_code == 201
        run_data = run_res.json()
        assert run_data["matched_count"] == 0
        assert Decimal(run_data["total_emissions_kg_co2e"]) == Decimal("0")
        assert run_data["status"] == "completed_with_warnings"

    def test_ambiguous_factor_and_manual_disambiguation(self):
        act_id, _ = _create_verified_activity("electricity", "1000", "kWh")

        ambig_csv = (
            "factor_id,factor_name,activity_type,factor_value,factor_unit,scope\n"
            "SYN-E1,Grid Market Based,electricity,0.40,kg CO2e/kWh,2\n"
            "SYN-E2,Grid Location Based,electricity,0.75,kg CO2e/kWh,2\n"
        )
        set_id = _upload_and_approve_csv_factors(ambig_csv, version="1.0", approve=True)

        # Should NOT silently choose first factor -> AMBIGUOUS_FACTOR
        match_res = client.get(
            f"/api/activities/{act_id}/factor-matches",
            headers=auth_header(ANALYST_1_ID, "analyst@alpha.com"),
        ).json()
        assert match_res["outcome"] == "AMBIGUOUS_FACTOR"
        assert len(match_res["candidates"]) == 2

        run_ambig = client.post(
            "/api/calculations/run",
            headers=auth_header(ANALYST_1_ID, "analyst@alpha.com"),
            json={"organization_id": str(ORG_1_ID), "reporting_period_id": str(PERIOD_2026_ID), "factor_set_id": set_id},
        ).json()
        assert run_ambig["ambiguous_count"] == 1
        assert run_ambig["matched_count"] == 0

        # Manually select candidate 2 (0.75 kg CO2e/kWh)
        chosen_uuid = next(c["id"] for c in match_res["candidates"] if c["factor_id"] == "SYN-E2")
        sel_res = client.post(
            f"/api/activities/{act_id}/select-factor",
            headers=auth_header(ANALYST_1_ID, "analyst@alpha.com"),
            json={"emission_factor_id": chosen_uuid, "reason": "Using location-based accounting per audit boundary"},
        )
        assert sel_res.status_code == 200
        assert sel_res.json()["outcome"] == "MATCHED"

        # Re-run calculation -> succeeds cleanly with 750 kg CO2e
        run_resolved = client.post(
            "/api/calculations/run",
            headers=auth_header(ANALYST_1_ID, "analyst@alpha.com"),
            json={"organization_id": str(ORG_1_ID), "reporting_period_id": str(PERIOD_2026_ID), "factor_set_id": set_id},
        ).json()
        assert run_resolved["matched_count"] == 1
        assert Decimal(run_resolved["total_emissions_kg_co2e"]) == Decimal("750")

    def test_unverified_activity_rejected_without_admin_override(self):
        act_id, _ = _create_verified_activity("electricity", "500", "kWh", verify=False)
        csv_f = (
            "factor_id,factor_name,activity_type,factor_value,factor_unit,scope\n"
            "SYN-E,Grid,electricity,0.5,kg CO2e/kWh,2\n"
        )
        set_id = _upload_and_approve_csv_factors(csv_f, version="1.0", approve=True)

        # Normal run skips/blocks unverified activity
        r1 = client.post(
            "/api/calculations/run",
            headers=auth_header(ANALYST_1_ID, "analyst@alpha.com"),
            json={"organization_id": str(ORG_1_ID), "reporting_period_id": str(PERIOD_2026_ID), "factor_set_id": set_id},
        ).json()
        assert r1["error_count"] == 1
        assert r1["matched_count"] == 0

        # Analyst cannot use allow_unverified_override -> 403
        r_forbid = client.post(
            "/api/calculations/run",
            headers=auth_header(ANALYST_1_ID, "analyst@alpha.com"),
            json={
                "organization_id": str(ORG_1_ID),
                "reporting_period_id": str(PERIOD_2026_ID),
                "factor_set_id": set_id,
                "allow_unverified_override": True,
                "override_reason": "Trying override",
            },
        )
        assert r_forbid.status_code == 403

        # Admin authorized override succeeds & logs warning
        r_admin = client.post(
            "/api/calculations/run",
            headers=auth_header(ADMIN_1_ID, "admin@alpha.com"),
            json={
                "organization_id": str(ORG_1_ID),
                "reporting_period_id": str(PERIOD_2026_ID),
                "factor_set_id": set_id,
                "allow_unverified_override": True,
                "override_reason": "Emergency provisional board preview",
            },
        )
        assert r_admin.status_code == 201
        assert r_admin.json()["matched_count"] == 1
        assert Decimal(r_admin.json()["total_emissions_kg_co2e"]) == Decimal("250")


# ── 3. Historical Preservation & Stale Recalculation Tests ────
class TestAuditContinuityAndRecalculation:
    def test_historical_results_preserved_on_factor_version_upgrade(self):
        _create_verified_activity("electricity", "1000", "kWh")

        csv_v1 = (
            "factor_id,factor_name,activity_type,factor_value,factor_unit,scope\n"
            "SYN-E,Grid v1,electricity,0.50,kg CO2e/kWh,2\n"
        )
        set_v1 = _upload_and_approve_csv_factors(csv_v1, version="1.0", approve=True)

        run1 = client.post(
            "/api/calculations/run",
            headers=auth_header(ANALYST_1_ID, "analyst@alpha.com"),
            json={"organization_id": str(ORG_1_ID), "reporting_period_id": str(PERIOD_2026_ID), "factor_set_id": set_v1},
        ).json()
        assert Decimal(run1["total_emissions_kg_co2e"]) == Decimal("500")

        # Archive v1.0 and approve v2.0 with updated factor 0.80
        assert client.post(f"/api/emission-factor-sets/{set_v1}/archive", headers=auth_header(ADMIN_1_ID, "admin@alpha.com")).status_code == 200
        csv_v2 = (
            "factor_id,factor_name,activity_type,factor_value,factor_unit,scope\n"
            "SYN-E,Grid v2,electricity,0.80,kg CO2e/kWh,2\n"
        )
        set_v2 = _upload_and_approve_csv_factors(csv_v2, version="2.0", approve=True)

        # Historical Run 1 MUST remain intact at 500 kg CO2e with v1.0
        hist_run1 = client.get(f"/api/calculations/{run1['id']}", headers=auth_header(AUDITOR_1_ID, "auditor@alpha.com")).json()
        assert Decimal(hist_run1["total_emissions_kg_co2e"]) == Decimal("500")
        hist_res1 = client.get(f"/api/calculations/{run1['id']}/results", headers=auth_header(AUDITOR_1_ID, "auditor@alpha.com")).json()["items"][0]
        assert hist_res1["factor_version"] == "1.0"
        assert Decimal(hist_res1["rounded_emissions"]) == Decimal("500")

        # New Run 2 uses v2.0 -> 800 kg CO2e
        run2 = client.post(
            "/api/calculations/run",
            headers=auth_header(ANALYST_1_ID, "analyst@alpha.com"),
            json={"organization_id": str(ORG_1_ID), "reporting_period_id": str(PERIOD_2026_ID), "factor_set_id": set_v2},
        ).json()
        assert Decimal(run2["total_emissions_kg_co2e"]) == Decimal("800")

    def test_activity_change_marks_prior_calculations_stale_and_allows_recalculation(self):
        # Create unverified activity, calculate via Admin override, then modify activity -> marked stale!
        act_id, _ = _create_verified_activity("electricity", "1000", "kWh", verify=False)
        csv_v1 = (
            "factor_id,factor_name,activity_type,factor_value,factor_unit,scope\n"
            "SYN-E,Grid,electricity,0.50,kg CO2e/kWh,2\n"
        )
        set_v1 = _upload_and_approve_csv_factors(csv_v1, version="1.0", approve=True)

        run1 = client.post(
            "/api/calculations/run",
            headers=auth_header(ADMIN_1_ID, "admin@alpha.com"),
            json={
                "organization_id": str(ORG_1_ID),
                "reporting_period_id": str(PERIOD_2026_ID),
                "factor_set_id": set_v1,
                "allow_unverified_override": True,
                "override_reason": "Initial draft calc",
            },
        ).json()
        assert Decimal(run1["total_emissions_kg_co2e"]) == Decimal("500")

        # Modify activity quantity from 1000 kWh to 1200 kWh
        patch = client.patch(
            f"/api/activities/{act_id}",
            headers=auth_header(ANALYST_1_ID, "analyst@alpha.com"),
            json={"quantity": "1200", "unit": "kWh", "reason": "Corrected meter reading"},
        )
        assert patch.status_code == 200

        # Run 1 & its results MUST now be marked stale!
        stale_run1 = client.get(f"/api/calculations/{run1['id']}", headers=auth_header(AUDITOR_1_ID, "auditor@alpha.com")).json()
        assert stale_run1["status"] == "stale"
        stale_res = client.get(f"/api/calculations/{run1['id']}/results", headers=auth_header(AUDITOR_1_ID, "auditor@alpha.com")).json()["items"][0]
        assert stale_res["is_stale"] is True
        assert "corrected" in stale_res["stale_reason"].lower()

        # Verify activity and recalculate -> fresh run has 600 kg CO2e and is_stale=False
        assert client.post(f"/api/activities/{act_id}/verify", headers=auth_header(ANALYST_1_ID, "analyst@alpha.com")).status_code == 200
        run2 = client.post(
            "/api/calculations/run",
            headers=auth_header(ANALYST_1_ID, "analyst@alpha.com"),
            json={"organization_id": str(ORG_1_ID), "reporting_period_id": str(PERIOD_2026_ID), "factor_set_id": set_v1},
        ).json()
        assert run2["status"] == "completed"
        assert Decimal(run2["total_emissions_kg_co2e"]) == Decimal("600")


# ── 4. Tenant Isolation & RBAC Tests ──────────────────────────
class TestPhase6TenantIsolationAndRBAC:
    def test_cross_tenant_isolation(self):
        act_id, _ = _create_verified_activity("electricity", "1000", "kWh")
        csv_f = (
            "factor_id,factor_name,activity_type,factor_value,factor_unit,scope\n"
            "SYN-E,Private Grid,electricity,0.5,kg CO2e/kWh,2\n"
        )
        set_id = _upload_and_approve_csv_factors(csv_f, version="1.0", approve=True)
        run = client.post(
            "/api/calculations/run",
            headers=auth_header(ANALYST_1_ID, "analyst@alpha.com"),
            json={"organization_id": str(ORG_1_ID), "reporting_period_id": str(PERIOD_2026_ID), "factor_set_id": set_id},
        ).json()

        outsider = auth_header(OUTSIDER_2_ID, "admin@beta.com")

        # Outsider cannot read/mutate Org 1 factor sets or factors
        assert client.get(f"/api/emission-factor-sets?organization_id={ORG_1_ID}", headers=outsider).status_code == 403
        assert client.get(f"/api/emission-factor-sets/{set_id}", headers=outsider).status_code == 403
        assert client.post(f"/api/emission-factor-sets/{set_id}/approve", headers=outsider).status_code == 403
        assert client.post(f"/api/emission-factor-sets/{set_id}/archive", headers=outsider).status_code == 403
        assert client.get(f"/api/emission-factors?organization_id={ORG_1_ID}", headers=outsider).status_code == 403

        # Outsider cannot run or read Org 1 calculations
        assert client.post("/api/calculations/run", headers=outsider, json={"organization_id": str(ORG_1_ID)}).status_code == 403
        assert client.get(f"/api/calculations?organization_id={ORG_1_ID}", headers=outsider).status_code == 403
        assert client.get(f"/api/calculations/{run['id']}", headers=outsider).status_code == 403
        assert client.get(f"/api/calculations/{run['id']}/results", headers=outsider).status_code == 403
        assert client.get(f"/api/calculations/{run['id']}/logs", headers=outsider).status_code == 403
        assert client.get(f"/api/activities/{act_id}/factor-matches", headers=outsider).status_code == 403

    def test_rbac_role_boundaries(self):
        csv_f = (
            "factor_id,factor_name,activity_type,factor_value,factor_unit,scope\n"
            "SYN-E,Grid,electricity,0.5,kg CO2e/kWh,2\n"
        )
        set_id = _upload_and_approve_csv_factors(csv_f, version="1.0", approve=False)

        auditor = auth_header(AUDITOR_1_ID, "auditor@alpha.com")
        analyst = auth_header(ANALYST_1_ID, "analyst@alpha.com")
        admin = auth_header(ADMIN_1_ID, "admin@alpha.com")

        # Auditor read-only on factors & calculations
        assert client.get(f"/api/emission-factor-sets/{set_id}", headers=auditor).status_code == 200
        assert client.post(f"/api/emission-factor-sets/{set_id}/validate", headers=auditor).status_code == 403
        assert client.post(f"/api/emission-factor-sets/{set_id}/approve", headers=auditor).status_code == 403
        assert client.post("/api/calculations/run", headers=auditor, json={"organization_id": str(ORG_1_ID)}).status_code == 403

        # Analyst can validate draft, CANNOT approve or archive
        assert client.post(f"/api/emission-factor-sets/{set_id}/validate", headers=analyst).status_code == 200
        assert client.post(f"/api/emission-factor-sets/{set_id}/approve", headers=analyst).status_code == 403
        assert client.post(f"/api/emission-factor-sets/{set_id}/archive", headers=analyst).status_code == 403

        # Admin CAN approve & archive
        assert client.post(f"/api/emission-factor-sets/{set_id}/approve", headers=admin).status_code == 200
        assert client.post(f"/api/emission-factor-sets/{set_id}/archive", headers=admin).status_code == 200

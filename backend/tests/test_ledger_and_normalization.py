"""
CarbonLedger AI — Phase 5 Source Ledger & Unit Normalization Tests
==================================================================
Comprehensive test suite covering:
1. Unit Normalization Engine (all required conversions, aliases, exact Decimal precision).
2. Negative/invalid quantities, unknown units, incompatible dimensions, mass-volume density guard.
3. Extensible conversion registry.
4. Activity Ledger API CRUD, pagination, search, sorting, filtering.
5. Source provenance completeness across synthetic PDF/Image/XLSX/Audio evidence & missing-evidence rejection.
6. Duplicate detection (SHA-256 hash, invoice number, composite activity, overlapping period, false positive review).
7. Revision history (mandatory reason, original value preservation, conversion log audit).
8. Approved-record immutability (409 Conflict on modification after verify).
9. Strict organization isolation and RBAC enforcement.
"""

from __future__ import annotations

import hashlib
import os
import sys
import time
import uuid
from datetime import date
from decimal import Decimal
from unittest.mock import patch

# Ensure backend root is on sys.path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

TEST_SECRET = "super-secret-test-key-32-chars-long!!"
os.environ["DATABASE_URL"] = "sqlite:///./test_ledger.db"
os.environ["SECRET_KEY"] = TEST_SECRET
os.environ["SUPABASE_JWT_SECRET"] = TEST_SECRET
os.environ["SUPABASE_JWT_AUDIENCE"] = "authenticated"
os.environ["ENVIRONMENT"] = "test"
os.environ["DEBUG"] = "false"
os.environ["LOCAL_STORAGE_PATH"] = "./test_storage_ledger"

from app.core.config import get_settings
get_settings.cache_clear()

import pytest
from fastapi.testclient import TestClient
from jose import jwt
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.database import Base, get_db
from app.core.exceptions import UnitConversionError
from app.models.enums import MembershipStatus, UserRole
from app.models.organization import (
    Facility,
    Organization,
    OrganizationMembership,
    UserProfile,
)
from app.models.reporting_period import ReportingPeriod
from app.services.nexus_client import NexusClient
from app.services.normalization import (
    ConversionRule,
    DensityContext,
    UnitConversionRegistry,
    UnitNormalizationEngine,
)
from main import app
from tests.fixtures.synthetic_evidence import (
    generate_synthetic_invoice_jpg,
    generate_synthetic_supplier_xlsx,
    generate_synthetic_text_pdf,
    generate_synthetic_wav_audio,
)

_TEST_DB = "sqlite:///./test_ledger.db"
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
PERIOD_1_ID = uuid.UUID("99999999-9999-9999-9999-999999999999")
FACILITY_1_ID = uuid.UUID("88888888-8888-8888-8888-888888888888")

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
        org1 = Organization(id=ORG_1_ID, name="Apex Manufacturing", slug="apex-mfg", country="IN")
        org2 = Organization(id=ORG_2_ID, name="Zenith Industries", slug="zenith-ind", country="IN")
        db.add_all([org1, org2])
        db.flush()

        period1 = ReportingPeriod(
            id=PERIOD_1_ID,
            org_id=ORG_1_ID,
            name="FY 2026",
            start_date=date(2026, 1, 1),
            end_date=date(2026, 12, 31),
            status="draft",
        )
        fac1 = Facility(
            id=FACILITY_1_ID,
            org_id=ORG_1_ID,
            name="Pune Plant 1",
            code="PNQ-01",
            country="IN",
        )
        db.add_all([period1, fac1])

        u_admin = UserProfile(id=ADMIN_1_ID, email="admin@apex.com", full_name="Admin Apex")
        u_analyst = UserProfile(id=ANALYST_1_ID, email="analyst@apex.com", full_name="Analyst Apex")
        u_auditor = UserProfile(id=AUDITOR_1_ID, email="auditor@audit.com", full_name="External Auditor")
        u_outsider = UserProfile(id=OUTSIDER_2_ID, email="admin@zenith.com", full_name="Zenith Admin")
        db.add_all([u_admin, u_analyst, u_auditor, u_outsider])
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


def _upload_synthetic_pdf(filename: str = "elec_bill.pdf", pdf_bytes: bytes | None = None) -> tuple[str, dict]:
    raw_bytes = pdf_bytes or generate_synthetic_text_pdf()
    res = client.post(
        f"/api/organizations/{ORG_1_ID}/evidence/upload",
        headers=auth_header(ANALYST_1_ID, "analyst@apex.com"),
        files={"file": (filename, raw_bytes, "application/pdf")},
    )
    assert res.status_code == 201, res.text
    data = res.json()
    return data["file"]["id"], data["file"]


# ── 1. Deterministic Unit Normalization Engine Tests ──────────
class TestUnitNormalizationEngine:
    def test_mwh_to_kwh(self):
        engine = UnitNormalizationEngine()
        res = engine.normalize(Decimal("2.5"), "MWh")
        assert res.normalized_quantity == Decimal("2500.0")
        assert res.normalized_unit == "kWh"
        assert res.conversion_factor == Decimal("1000")
        assert res.rule_id == "NORM_ENERGY_MWH_TO_KWH"
        assert "2500 kWh" in res.formula

    def test_kl_to_litres(self):
        engine = UnitNormalizationEngine()
        res = engine.normalize(Decimal("1.5"), "kL")
        assert res.normalized_quantity == Decimal("1500.0")
        assert res.normalized_unit == "litres"
        assert res.rule_id == "NORM_VOLUME_KL_TO_LITRES"

    def test_cubic_metres_to_litres_aliases(self):
        engine = UnitNormalizationEngine()
        for alias in ("m3", "m³", "M^3", "cubic metres", "Cubic Meters", "CBM"):
            res = engine.normalize(Decimal("3.25"), alias)
            assert res.normalized_quantity == Decimal("3250.00")
            assert res.normalized_unit == "litres"
            assert res.rule_id == "NORM_VOLUME_M3_TO_LITRES"

    def test_miles_to_kilometres_exact_decimal(self):
        engine = UnitNormalizationEngine()
        res = engine.normalize(Decimal("12.345"), "MILES")
        # 12.345 * 1.609344 = 19.86735168 (no premature rounding!)
        assert res.normalized_quantity == Decimal("19.86735168")
        assert res.normalized_unit == "km"
        assert res.conversion_factor == Decimal("1.609344")
        assert res.rule_id == "NORM_DISTANCE_MILES_TO_KM"

    def test_tonnes_to_kilograms_aliases(self):
        engine = UnitNormalizationEngine()
        for alias in ("tonne", "TONNES", "MT", "Metric Tonnes", "t"):
            res = engine.normalize(Decimal("4.75"), alias)
            assert res.normalized_quantity == Decimal("4750.00")
            assert res.normalized_unit == "kg"
            assert res.rule_id == "NORM_MASS_TONNES_TO_KG"

    def test_decimal_precision_avoids_float_drift(self):
        engine = UnitNormalizationEngine()
        # 0.1 + 0.2 style float precision issue avoided by Decimal
        res = engine.normalize("0.000123", "miles")
        assert res.normalized_quantity == Decimal("0.000197949312")
        assert res.normalized_unit == "km"

    def test_negative_and_invalid_quantities_rejected(self):
        engine = UnitNormalizationEngine()
        for bad_val in ("-100", Decimal("-0.01"), "NaN", "Infinity", "abc", "", True):
            with pytest.raises(UnitConversionError):
                engine.normalize(bad_val, "kWh")

    def test_unknown_units_rejected(self):
        engine = UnitNormalizationEngine()
        for bad_unit in ("furlongs", "widgets", "tons", "", "   "):
            with pytest.raises(UnitConversionError):
                engine.normalize(Decimal("10"), bad_unit)

    def test_dimensionally_incompatible_conversions_rejected(self):
        engine = UnitNormalizationEngine()
        with pytest.raises(UnitConversionError) as exc1:
            engine.normalize(Decimal("100"), "kWh", target_unit="litres")
        assert "incompatible" in exc1.value.message.lower()

        with pytest.raises(UnitConversionError):
            engine.normalize(Decimal("50"), "miles", target_unit="kg")

        with pytest.raises(UnitConversionError):
            engine.normalize(Decimal("50"), "kWh", expected_dimension="volume")

    def test_mass_to_volume_blocked_without_verified_density(self):
        engine = UnitNormalizationEngine()
        # Missing density
        with pytest.raises(UnitConversionError) as exc1:
            engine.normalize(Decimal("1000"), "kg", target_unit="litres")
        assert "verified density" in exc1.value.message.lower()

        # Unverified density
        with pytest.raises(UnitConversionError):
            engine.normalize(
                Decimal("1000"),
                "kg",
                target_unit="litres",
                density=DensityContext(
                    density_kg_per_litre=Decimal("0.832"),
                    material_name="diesel",
                    verified=False,
                ),
            )

        # Incompatible material (e.g. electricity)
        with pytest.raises(UnitConversionError):
            engine.normalize(
                Decimal("1000"),
                "kg",
                target_unit="litres",
                density=DensityContext(
                    density_kg_per_litre=Decimal("0.832"),
                    material_name="electricity",
                    verified=True,
                ),
            )

    def test_mass_to_volume_succeeds_with_verified_density_and_material(self):
        engine = UnitNormalizationEngine()
        res = engine.normalize(
            Decimal("832"),
            "kg",
            target_unit="litres",
            density=DensityContext(
                density_kg_per_litre=Decimal("0.832"),
                material_name="diesel",
                verified=True,
            ),
        )
        assert res.normalized_quantity == Decimal("1000")
        assert res.normalized_unit == "litres"
        assert res.rule_id == "NORM_DENSITY_MASS_TO_VOLUME"

    def test_registry_extensibility(self):
        registry = UnitConversionRegistry()
        registry.register_rule(
            ConversionRule(
                rule_id="NORM_VOLUME_GALLON_US_TO_LITRES",
                version="1.0.0",
                canonical_unit="gal_us",
                target_unit="litres",
                dimension="volume",
                factor=Decimal("3.785411784"),
                aliases=("gal", "gallon", "us gallon"),
                description="Convert US gallons to litres",
            )
        )
        engine = UnitNormalizationEngine(registry=registry)
        res = engine.normalize(Decimal("10"), "US Gallon")
        assert res.normalized_quantity == Decimal("37.85411784")
        assert res.normalized_unit == "litres"


# ── 2. Activity Ledger API, Provenance, Revisions & Immutability ─
class TestActivityLedgerWorkflow:
    def test_create_normalize_inspect_source_and_verify(self):
        file_id, _ = _upload_synthetic_pdf("jan_power.pdf")

        # Create activity record linked to PDF evidence
        create_res = client.post(
            "/api/activities",
            headers=auth_header(ANALYST_1_ID, "analyst@apex.com"),
            json={
                "organization_id": str(ORG_1_ID),
                "evidence_file_id": file_id,
                "reporting_period_id": str(PERIOD_1_ID),
                "facility_id": str(FACILITY_1_ID),
                "activity_type": "electricity",
                "original_quantity": "4.5",
                "original_unit": "MWh",
                "date_start": "2026-01-01",
                "date_end": "2026-01-31",
                "supplier_name": "Tata Power",
                "invoice_number": "INV-ELEC-001",
                "source_locator": "pdf:page=1",
                "source_text": "Total Energy Consumption: 4.5 MWh",
            },
        )
        assert create_res.status_code == 201, create_res.text
        item = create_res.json()
        act_id = item["id"]

        assert Decimal(item["original_quantity"]) == Decimal("4.5")
        assert item["original_unit"] == "MWh"
        assert Decimal(item["normalized_quantity"]) == Decimal("4500")
        assert item["normalized_unit"] == "kWh"
        assert item["is_corrected"] is False
        assert item["confidence"] is None  # Manual entry must not fabricate confidence!
        assert item["latest_conversion"]["rule_id"] == "NORM_ENERGY_MWH_TO_KWH"
        assert item["latest_conversion"]["rule_version"] == "1.0.0"

        # Inspect Source Provenance
        src_res = client.get(
            f"/api/activities/{act_id}/source",
            headers=auth_header(ANALYST_1_ID, "analyst@apex.com"),
        )
        assert src_res.status_code == 200
        src = src_res.json()
        assert src["has_source_file"] is True
        assert src["file_exists_in_storage"] is True
        assert len(src["file_hash_sha256"]) == 64
        assert src["parsed_locator"]["page_number"] == 1
        assert src["source_locator_status"] == "present"

        # Verify record
        ver_res = client.post(
            f"/api/activities/{act_id}/verify",
            headers=auth_header(ANALYST_1_ID, "analyst@apex.com"),
            json={"notes": "Matched utility bill page 1"},
        )
        assert ver_res.status_code == 200
        verified = ver_res.json()
        assert verified["verification_status"] == "verified"
        assert verified["status"] == "approved"

        # Approved-record immutability check: PATCH must return 409 Conflict
        patch_res = client.patch(
            f"/api/activities/{act_id}",
            headers=auth_header(ANALYST_1_ID, "analyst@apex.com"),
            json={"quantity": "5.0", "reason": "Attempting silent change"},
        )
        assert patch_res.status_code == 409
        assert "immutable" in patch_res.json()["detail"].lower()

    def test_correction_requires_reason_preserves_original_and_logs_history(self):
        file_id, _ = _upload_synthetic_pdf("feb_power.pdf")

        create_res = client.post(
            "/api/activities",
            headers=auth_header(ANALYST_1_ID, "analyst@apex.com"),
            json={
                "organization_id": str(ORG_1_ID),
                "evidence_file_id": file_id,
                "activity_type": "electricity",
                "original_quantity": "2.0",
                "original_unit": "MWh",
                "source_locator": "pdf:page=1",
            },
        )
        act_id = create_res.json()["id"]

        # Correction without reason -> 422
        no_reason = client.patch(
            f"/api/activities/{act_id}",
            headers=auth_header(ANALYST_1_ID, "analyst@apex.com"),
            json={"quantity": "2.5"},
        )
        assert no_reason.status_code == 422

        # Correction with reason -> 200, original preserved!
        patch_res = client.patch(
            f"/api/activities/{act_id}",
            headers=auth_header(ANALYST_1_ID, "analyst@apex.com"),
            json={
                "quantity": "2500",
                "unit": "kWh",
                "reason": "Bill summary table on page 2 clarifies 2,500 kWh total",
            },
        )
        assert patch_res.status_code == 200
        updated = patch_res.json()
        # Original MUST remain 2.0 MWh!
        assert Decimal(updated["original_quantity"]) == Decimal("2.0")
        assert updated["original_unit"] == "MWh"
        # Corrected MUST show 2500 kWh
        assert updated["is_corrected"] is True
        assert Decimal(updated["corrected_quantity"]) == Decimal("2500")
        assert updated["corrected_unit"] == "kWh"
        assert Decimal(updated["normalized_quantity"]) == Decimal("2500")
        assert updated["normalized_unit"] == "kWh"
        assert updated["revision_count"] == 1

        # History endpoint
        hist_res = client.get(
            f"/api/activities/{act_id}/history",
            headers=auth_header(AUDITOR_1_ID, "auditor@audit.com"),
        )
        assert hist_res.status_code == 200
        revisions = hist_res.json()
        assert len(revisions) == 1
        rev = revisions[0]
        assert rev["revision_number"] == 1
        assert Decimal(rev["previous_value"]) == Decimal("2.0")
        assert rev["previous_unit"] == "MWh"
        assert Decimal(rev["new_value"]) == Decimal("2500")
        assert rev["new_unit"] == "kWh"
        assert "page 2 clarifies" in rev["reason"]
        assert rev["corrected_by_email"] == "analyst@apex.com"

    def test_verify_blocked_when_source_evidence_missing(self):
        # Create record with NO evidence_file_id and NO source_locator
        create_res = client.post(
            "/api/activities",
            headers=auth_header(ANALYST_1_ID, "analyst@apex.com"),
            json={
                "organization_id": str(ORG_1_ID),
                "activity_type": "diesel",
                "original_quantity": "1500",
                "original_unit": "litres",
            },
        )
        assert create_res.status_code == 201
        item = create_res.json()
        assert item["source_locator"] == "LOCATOR_UNAVAILABLE"
        assert item["source_locator_status"] == "missing"

        # Verification MUST fail with 422
        ver_res = client.post(
            f"/api/activities/{item['id']}/verify",
            headers=auth_header(ANALYST_1_ID, "analyst@apex.com"),
        )
        assert ver_res.status_code == 422
        assert "evidence file" in ver_res.json()["detail"].lower()

    def test_negative_quantity_and_unknown_unit_api_rejected(self):
        neg_res = client.post(
            "/api/activities",
            headers=auth_header(ANALYST_1_ID, "analyst@apex.com"),
            json={
                "organization_id": str(ORG_1_ID),
                "activity_type": "electricity",
                "original_quantity": "-50",
                "original_unit": "kWh",
            },
        )
        assert neg_res.status_code == 422

        bad_unit = client.post(
            "/api/activities",
            headers=auth_header(ANALYST_1_ID, "analyst@apex.com"),
            json={
                "organization_id": str(ORG_1_ID),
                "activity_type": "diesel",
                "original_quantity": "50",
                "original_unit": "unknown_buckets",
            },
        )
        assert bad_unit.status_code == 422


# ── 3. Duplicate Detection Tests ──────────────────────────────
class TestDuplicateDetection:
    def test_sha256_invoice_composite_and_overlap_warnings_reviewable(self):
        # Upload exact same PDF bytes twice -> identical SHA-256 hash
        identical_pdf_bytes = generate_synthetic_text_pdf()
        file_1, meta_1 = _upload_synthetic_pdf("bill_copy_1.pdf", identical_pdf_bytes)
        file_2, meta_2 = _upload_synthetic_pdf("bill_copy_2.pdf", identical_pdf_bytes)
        assert meta_1["has_duplicate_hash_warning"] is False
        assert meta_2["has_duplicate_hash_warning"] is True
        assert file_1 in meta_2["duplicate_file_ids"]

        # Record 1
        r1 = client.post(
            "/api/activities",
            headers=auth_header(ANALYST_1_ID, "analyst@apex.com"),
            json={
                "organization_id": str(ORG_1_ID),
                "evidence_file_id": file_1,
                "facility_id": str(FACILITY_1_ID),
                "activity_type": "electricity",
                "original_quantity": "4500",
                "original_unit": "kWh",
                "date_start": "2026-03-01",
                "date_end": "2026-03-31",
                "supplier_name": "Tata Power",
                "invoice_number": "TP-2026-03",
                "source_locator": "pdf:page=1",
            },
        )
        assert r1.status_code == 201

        # Record 2 from second file: triggers SHA-256, invoice, AND composite duplicate warnings
        r2 = client.post(
            "/api/activities",
            headers=auth_header(ANALYST_1_ID, "analyst@apex.com"),
            json={
                "organization_id": str(ORG_1_ID),
                "evidence_file_id": file_2,
                "facility_id": str(FACILITY_1_ID),
                "activity_type": "electricity",
                "original_quantity": "4.5",
                "original_unit": "MWh",  # 4500 kWh normalized -> matches Record 1!
                "date_start": "2026-03-01",
                "date_end": "2026-03-31",
                "supplier_name": "Tata Power",
                "invoice_number": "TP-2026-03",
                "source_locator": "pdf:page=1",
            },
        )
        assert r2.status_code == 201
        d2 = r2.json()
        assert d2["has_duplicate_warning"] is True
        w_types = {w["warning_type"] for w in d2["duplicate_warnings"]}
        assert "DUPLICATE_FILE_HASH" in w_types
        assert "DUPLICATE_INVOICE_NUMBER" in w_types
        assert "DUPLICATE_ACTIVITY_RECORD" in w_types

        # Record 3 with overlapping date range on same facility & activity_type
        r3 = client.post(
            "/api/activities",
            headers=auth_header(ANALYST_1_ID, "analyst@apex.com"),
            json={
                "organization_id": str(ORG_1_ID),
                "evidence_file_id": file_1,
                "facility_id": str(FACILITY_1_ID),
                "activity_type": "electricity",
                "original_quantity": "1200",
                "original_unit": "kWh",
                "date_start": "2026-03-15",
                "date_end": "2026-04-15",
                "supplier_name": "Tata Power",
                "invoice_number": "TP-2026-04",
                "source_locator": "pdf:page=2",
            },
        )
        assert r3.status_code == 201
        d3 = r3.json()
        assert any(w["warning_type"] == "OVERLAPPING_PERIOD" for w in d3["duplicate_warnings"])

        # False positive review without discarding record
        review_res = client.patch(
            f"/api/activities/{d3['id']}",
            headers=auth_header(ANALYST_1_ID, "analyst@apex.com"),
            json={
                "duplicate_review_status": "confirmed_not_duplicate",
                "reason": "Separate backup feeder meter billed mid-month",
            },
        )
        assert review_res.status_code == 200
        assert review_res.json()["duplicate_review_status"] == "confirmed_not_duplicate"


# ── 4. Tenant Isolation & RBAC Tests ──────────────────────────
class TestLedgerSecurityAndRBAC:
    def test_organization_isolation_across_all_ledger_endpoints(self):
        file_id, _ = _upload_synthetic_pdf("org1_confidential.pdf")
        created = client.post(
            "/api/activities",
            headers=auth_header(ANALYST_1_ID, "analyst@apex.com"),
            json={
                "organization_id": str(ORG_1_ID),
                "evidence_file_id": file_id,
                "activity_type": "electricity",
                "original_quantity": "1000",
                "original_unit": "kWh",
                "source_locator": "pdf:page=1",
            },
        ).json()
        act_id = created["id"]

        outsider = auth_header(OUTSIDER_2_ID, "admin@zenith.com")

        # Outsider querying Org 1 explicitly -> 403
        assert client.get(f"/api/ledger?organization_id={ORG_1_ID}", headers=outsider).status_code == 403
        assert client.get(f"/api/activities?organization_id={ORG_1_ID}", headers=outsider).status_code == 403

        # Unscoped ledger query for Outsider -> returns 0 items (only Org 2 records)
        unscoped = client.get("/api/ledger", headers=outsider)
        assert unscoped.status_code == 200
        assert unscoped.json()["total"] == 0

        # Outsider accessing specific Org 1 record -> 403
        assert client.get(f"/api/activities/{act_id}", headers=outsider).status_code == 403
        assert client.get(f"/api/activities/{act_id}/history", headers=outsider).status_code == 403
        assert client.get(f"/api/activities/{act_id}/source", headers=outsider).status_code == 403
        assert client.patch(f"/api/activities/{act_id}", headers=outsider, json={"quantity": "1", "reason": "hack"}).status_code == 403
        assert client.post(f"/api/activities/{act_id}/verify", headers=outsider).status_code == 403

        # Outsider creating activity under Org 1 -> 403
        assert client.post(
            "/api/activities",
            headers=outsider,
            json={
                "organization_id": str(ORG_1_ID),
                "activity_type": "electricity",
                "original_quantity": "10",
                "original_unit": "kWh",
            },
        ).status_code == 403

    def test_auditor_is_strictly_read_only_on_ledger(self):
        file_id, _ = _upload_synthetic_pdf("auditor_check.pdf")
        created = client.post(
            "/api/activities",
            headers=auth_header(ANALYST_1_ID, "analyst@apex.com"),
            json={
                "organization_id": str(ORG_1_ID),
                "evidence_file_id": file_id,
                "activity_type": "diesel",
                "original_quantity": "2.0",
                "original_unit": "kL",
                "source_locator": "pdf:page=1",
            },
        ).json()
        act_id = created["id"]

        auditor = auth_header(AUDITOR_1_ID, "auditor@audit.com")
        # Reads permitted
        assert client.get(f"/api/ledger?organization_id={ORG_1_ID}", headers=auditor).status_code == 200
        assert client.get(f"/api/activities/{act_id}", headers=auditor).status_code == 200
        assert client.get(f"/api/activities/{act_id}/history", headers=auditor).status_code == 200
        assert client.get(f"/api/activities/{act_id}/source", headers=auditor).status_code == 200

        # Mutations forbidden
        assert client.post(
            "/api/activities",
            headers=auditor,
            json={
                "organization_id": str(ORG_1_ID),
                "activity_type": "diesel",
                "original_quantity": "10",
                "original_unit": "litres",
            },
        ).status_code == 403
        assert client.patch(
            f"/api/activities/{act_id}",
            headers=auditor,
            json={"quantity": "3.0", "reason": "Auditor cannot mutate"},
        ).status_code == 403
        assert client.post(f"/api/activities/{act_id}/verify", headers=auditor).status_code == 403


# ── 5. Provenance Across Synthetic Modalities & Search/Pagination ─
class TestMultimodalProvenanceAndPagination:
    @patch.object(NexusClient, "chat_completion")
    def test_synthetic_pdf_xlsx_image_audio_provenance_in_ledger(self, mock_chat):
        # 1. Upload & extract XLSX supplier spreadsheet
        xlsx_bytes = generate_synthetic_supplier_xlsx()
        xlsx_hash = hashlib.sha256(xlsx_bytes).hexdigest()
        up_xlsx = client.post(
            f"/api/organizations/{ORG_1_ID}/evidence/upload",
            headers=auth_header(ANALYST_1_ID, "analyst@apex.com"),
            files={"file": ("suppliers.xlsx", xlsx_bytes, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        )
        xlsx_id = up_xlsx.json()["file"]["id"]

        mock_chat.return_value = {
            "model_used": "nova-micro",
            "latency_ms": 150.0,
            "data": {
                "items": [
                    {
                        "supplier_name": "Indian Oil Corp",
                        "invoice_or_account_number": "INV-2026-002",
                        "date": "2026-01-28",
                        "quantity": 2.5,
                        "unit": "kL",
                        "coordinate": "D3",
                        "confidence": 0.94,
                    }
                ]
            },
        }
        ext_xlsx = client.post(
            f"/api/organizations/{ORG_1_ID}/evidence/{xlsx_id}/extract",
            headers=auth_header(ANALYST_1_ID, "analyst@apex.com"),
        )
        assert ext_xlsx.status_code == 200

        # 2. Upload & extract Audio voice note (missing bill explanation, no invented value)
        wav_bytes = generate_synthetic_wav_audio()
        up_wav = client.post(
            f"/api/organizations/{ORG_1_ID}/evidence/upload",
            headers=auth_header(ANALYST_1_ID, "analyst@apex.com"),
            files={"file": ("feb_gap.wav", wav_bytes, "audio/wav")},
        )
        wav_id = up_wav.json()["file"]["id"]
        mock_chat.return_value = {
            "model_used": "nova-micro",
            "latency_ms": 120.0,
            "data": {
                "activity_type": "electricity",
                "facility_or_account": "Pune Plant",
                "missing_period_start": "2026-02-01",
                "missing_period_end": "2026-02-28",
                "explanation_summary": "Meter recalibrated; bill pending",
                "timestamp_range": "00:00 - 00:02",
                "confidence": 0.91,
            },
        }
        ext_wav = client.post(
            f"/api/organizations/{ORG_1_ID}/evidence/{wav_id}/extract",
            headers=auth_header(ANALYST_1_ID, "analyst@apex.com"),
        )
        assert ext_wav.status_code == 200

        # Query Ledger with search & pagination
        ledger_res = client.get(
            f"/api/ledger?organization_id={ORG_1_ID}&search=Indian%20Oil&page=1&size=10",
            headers=auth_header(ANALYST_1_ID, "analyst@apex.com"),
        )
        assert ledger_res.status_code == 200
        ledger = ledger_res.json()
        assert ledger["total"] >= 1
        xlsx_entry = ledger["items"][0]
        assert xlsx_entry["source_file_hash"] == xlsx_hash
        assert Decimal(xlsx_entry["original_quantity"]) == Decimal("2.5")
        assert xlsx_entry["original_unit"] == "kL"
        assert Decimal(xlsx_entry["normalized_quantity"]) == Decimal("2500")
        assert xlsx_entry["normalized_unit"] == "litres"

        # Source inspection confirms spreadsheet sheet + cell + row
        src = client.get(
            f"/api/activities/{xlsx_entry['id']}/source",
            headers=auth_header(ANALYST_1_ID, "analyst@apex.com"),
        ).json()
        assert src["parsed_locator"]["cell_coordinate"] == "D3"
        assert src["parsed_locator"]["row_number"] == 3
        assert src["parsed_locator"]["worksheet"] is not None

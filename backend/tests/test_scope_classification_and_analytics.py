"""
CarbonLedger AI — Phase 9 Scope Classification & Carbon Analytics Tests
=======================================================================
Covers:
1. Deterministic Scope 1, Scope 2, and Scope 3 classification (multi-signal, never name-only).
2. Unclassified fallback when required ownership/boundary/methodology context is missing or conflicting.
3. Scope 3 Category (1-15) mapping, applicability tracking, and NOT_APPLICABLE justification rule.
4. Correct Decimal aggregation & explicit kg -> tonnes CO2e conversion.
5. Duplicate calculation exclusion & single calculation-version isolation.
6. Reporting-period filtering, monthly trend, category breakdown & top emission sources.
7. Year-on-year comparison: % change formula, zero baseline, missing baseline, changed methodology/boundary/length warnings.
8. Emissions intensity: verified denominator calc, missing/zero/unverified denominator handling.
9. Finalized report classification lock (409), RBAC (Analyst vs Auditor), and strict tenant isolation.
"""

from __future__ import annotations

import os
import sys
import time
import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

TEST_SECRET = "super-secret-test-key-32-chars-long!!"
os.environ["DATABASE_URL"] = "sqlite:///./test_phase9.db"
os.environ["SECRET_KEY"] = TEST_SECRET
os.environ["SUPABASE_JWT_SECRET"] = TEST_SECRET
os.environ["SUPABASE_JWT_AUDIENCE"] = "authenticated"
os.environ["ENVIRONMENT"] = "test"
os.environ["DEBUG"] = "false"
os.environ["LOCAL_STORAGE_PATH"] = "./test_storage_phase9"

from app.core.config import get_settings

get_settings.cache_clear()

import pytest
from fastapi.testclient import TestClient
from jose import jwt
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.database import Base, get_db
from app.models.calculation import CalculationResult, CalculationRun, WorksheetVersion
from app.models.enums import (
    ActivityRecordStatus,
    CalculationResultStatus,
    CalculationRunStatus,
    ConsolidationApproach,
    EvidenceFileType,
    FactorOwnershipScope,
    FactorSetStatus,
    IntensityStatus,
    MembershipStatus,
    ScopeLabel,
    SourceLocatorStatus,
    UserRole,
    VerificationStatus,
    WorksheetWorkflowStatus,
)
from app.models.evidence import ActivityRecord, EvidenceFile
from app.models.factor import EmissionFactor, EmissionFactorSet
from app.models.organization import (
    Facility,
    Organization,
    OrganizationMembership,
    ReportingBoundary,
    UserProfile,
)
from app.models.reporting_period import ReportingPeriod
from main import app

_TEST_DB = "sqlite:///./test_phase9.db"
_engine = create_engine(_TEST_DB, connect_args={"check_same_thread": False})
_TestSession = sessionmaker(autocommit=False, autoflush=False, expire_on_commit=False, bind=_engine)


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


def auth_header(user_id: uuid.UUID, email: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_test_jwt(user_id, email)}"}


ORG_1_ID = uuid.UUID("11111111-1111-1111-1111-111111111111")
ORG_2_ID = uuid.UUID("22222222-2222-2222-2222-222222222222")
BOUNDARY_OP_ID = uuid.UUID("55555555-5555-5555-5555-555555555501")
BOUNDARY_FIN_ID = uuid.UUID("55555555-5555-5555-5555-555555555502")
PERIOD_2025_ID = uuid.UUID("99999999-9999-9999-9999-999999999925")
PERIOD_2026_ID = uuid.UUID("99999999-9999-9999-9999-999999999926")
FACILITY_1_ID = uuid.UUID("88888888-8888-8888-8888-888888888801")

ADMIN_1_ID = uuid.UUID("aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaa1")
ANALYST_1_ID = uuid.UUID("bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbb1")
AUDITOR_1_ID = uuid.UUID("cccccccc-cccc-cccc-cccc-ccccccccccc1")
OUTSIDER_2_ID = uuid.UUID("dddddddd-dddd-dddd-dddd-ddddddddddd2")


@pytest.fixture(autouse=True)
def setup_test_db():
    os.environ["SUPABASE_JWT_SECRET"] = TEST_SECRET
    os.environ["SUPABASE_JWT_AUDIENCE"] = "authenticated"
    get_settings.cache_clear()
    app.dependency_overrides[get_db] = _override_get_db
    Base.metadata.drop_all(bind=_engine)
    Base.metadata.create_all(bind=_engine)

    db: Session = _TestSession()
    try:
        org1 = Organization(id=ORG_1_ID, name="Phase9 Alpha Corp", slug="p9-alpha", country="IN")
        org2 = Organization(id=ORG_2_ID, name="Phase9 Beta Ltd", slug="p9-beta", country="IN")
        db.add_all([org1, org2])
        db.flush()

        rb_op = ReportingBoundary(
            id=BOUNDARY_OP_ID,
            org_id=ORG_1_ID,
            name="Operational Control Boundary",
            consolidation_approach=ConsolidationApproach.OPERATIONAL_CONTROL.value,
        )
        rb_fin = ReportingBoundary(
            id=BOUNDARY_FIN_ID,
            org_id=ORG_1_ID,
            name="Financial Control Boundary",
            consolidation_approach=ConsolidationApproach.FINANCIAL_CONTROL.value,
        )
        db.add_all([rb_op, rb_fin])
        db.flush()

        p2025 = ReportingPeriod(
            id=PERIOD_2025_ID,
            org_id=ORG_1_ID,
            boundary_id=BOUNDARY_OP_ID,
            name="FY 2025",
            start_date=date(2025, 1, 1),
            end_date=date(2025, 12, 31),
            status="draft",
        )
        p2026 = ReportingPeriod(
            id=PERIOD_2026_ID,
            org_id=ORG_1_ID,
            boundary_id=BOUNDARY_OP_ID,
            name="FY 2026",
            start_date=date(2026, 1, 1),
            end_date=date(2026, 12, 31),
            status="draft",
        )
        fac = Facility(id=FACILITY_1_ID, org_id=ORG_1_ID, name="Main Plant", country="IN")
        db.add_all([p2025, p2026, fac])

        db.add_all(
            [
                UserProfile(id=ADMIN_1_ID, email="admin@alpha.com", full_name="Alpha Admin"),
                UserProfile(id=ANALYST_1_ID, email="analyst@alpha.com", full_name="Alpha Analyst"),
                UserProfile(id=AUDITOR_1_ID, email="auditor@alpha.com", full_name="Alpha Auditor"),
                UserProfile(id=OUTSIDER_2_ID, email="outsider@beta.com", full_name="Beta Outsider"),
            ]
        )
        db.flush()
        db.add_all(
            [
                OrganizationMembership(org_id=ORG_1_ID, user_id=ADMIN_1_ID, role=UserRole.ADMIN.value, status=MembershipStatus.ACTIVE.value),
                OrganizationMembership(org_id=ORG_1_ID, user_id=ANALYST_1_ID, role=UserRole.ANALYST.value, status=MembershipStatus.ACTIVE.value),
                OrganizationMembership(org_id=ORG_1_ID, user_id=AUDITOR_1_ID, role=UserRole.AUDITOR.value, status=MembershipStatus.ACTIVE.value),
                OrganizationMembership(org_id=ORG_2_ID, user_id=OUTSIDER_2_ID, role=UserRole.ADMIN.value, status=MembershipStatus.ACTIVE.value),
            ]
        )
        db.commit()
    finally:
        db.close()

    yield
    Base.metadata.drop_all(bind=_engine)


def _seed_factor(db: Session, *, scope: str, activity_type: str, version: str = "2026.1") -> EmissionFactor:
    fs = (
        db.query(EmissionFactorSet)
        .filter(
            EmissionFactorSet.org_id == ORG_1_ID,
            EmissionFactorSet.source_name == "GHG/CEA",
            EmissionFactorSet.version == version,
            EmissionFactorSet.applicable_year == 2026,
            EmissionFactorSet.geography == "IN",
        )
        .first()
    )
    if fs is None:
        fs = EmissionFactorSet(
            id=uuid.uuid4(),
            org_id=ORG_1_ID,
            ownership_scope=FactorOwnershipScope.ORGANIZATION.value,
            set_name=f"{activity_type} set {uuid.uuid4().hex[:4]}",
            file_name="factors.csv",
            file_hash=uuid.uuid4().hex * 2,
            source_name="GHG/CEA",
            version=version,
            applicable_year=2026,
            geography="IN",
            approval_status=FactorSetStatus.APPROVED.value,
            created_by=ADMIN_1_ID,
        )
        db.add(fs)
        db.flush()
    ef = EmissionFactor(
        id=uuid.uuid4(),
        org_id=ORG_1_ID,
        factor_set_id=fs.id,
        factor_id=f"EF-{uuid.uuid4().hex[:6]}",
        factor_name=f"{activity_type} Factor",
        activity=activity_type,
        activity_type=activity_type,
        activity_unit="unit",
        value=Decimal("2.5"),
        factor_unit="kg CO2e / unit",
        geography="IN",
        scope=scope,
        applicable_year=2026,
        source_name="GHG/CEA",
        methodology="GHG Protocol Standard",
        version=version,
        approval_status=FactorSetStatus.APPROVED.value,
        is_active=True,
        created_by=ADMIN_1_ID,
    )
    db.add(ef)
    db.flush()
    return ef


def _seed_activity(
    db: Session,
    *,
    period_id: uuid.UUID,
    activity_type: str,
    evidence_type: str = "invoice",
    scope: str | None = None,
    raw_date: date = date(2026, 2, 15),
    factor: EmissionFactor | None = None,
) -> ActivityRecord:
    ev = EvidenceFile(
        id=uuid.uuid4(),
        org_id=ORG_1_ID,
        period_id=period_id,
        facility_id=FACILITY_1_ID,
        original_name=f"{activity_type}.pdf",
        storage_path=f"p9/{uuid.uuid4().hex}.pdf",
        file_hash=uuid.uuid4().hex * 2,
        file_type=EvidenceFileType.PDF.value,
        mime_type="application/pdf",
        size_bytes=512,
        uploaded_by=ANALYST_1_ID,
    )
    db.add(ev)
    db.flush()
    act = ActivityRecord(
        id=uuid.uuid4(),
        org_id=ORG_1_ID,
        period_id=period_id,
        file_id=ev.id,
        facility_id=FACILITY_1_ID,
        evidence_type=evidence_type,
        activity_type=activity_type,
        scope=scope,
        geography="IN",
        supplier_name="Synthetic Supplier",
        source_locator="Page 1",
        source_locator_status=SourceLocatorStatus.PRESENT.value,
        raw_value=Decimal("1000"),
        raw_unit="kWh",
        normalised_value=Decimal("1000"),
        normalised_unit="kWh",
        raw_date_start=raw_date,
        raw_date_end=raw_date,
        manual_factor_id=factor.id if factor else None,
        status=ActivityRecordStatus.APPROVED.value,
        verification_status=VerificationStatus.VERIFIED.value,
        verified_by=ANALYST_1_ID,
    )
    db.add(act)
    db.flush()
    return act


# ═════════════════════════════════════════════════════════════════════════════
# 1. SCOPE 1 / 2 / 3 / UNCLASSIFIED & SCOPE 3 CATEGORIES
# ═════════════════════════════════════════════════════════════════════════════


def test_deterministic_scope_1_2_3_and_unclassified_never_name_only():
    db: Session = _TestSession()
    try:
        f_s1 = _seed_factor(db, scope="scope_1", activity_type="diesel")
        f_s2 = _seed_factor(db, scope="scope_2", activity_type="grid_electricity")
        f_s3 = _seed_factor(db, scope="scope_3", activity_type="business_travel")

        act_s1 = _seed_activity(db, period_id=PERIOD_2026_ID, activity_type="diesel", factor=f_s1)
        act_s2 = _seed_activity(db, period_id=PERIOD_2026_ID, activity_type="grid_electricity", factor=f_s2)
        act_s3 = _seed_activity(db, period_id=PERIOD_2026_ID, activity_type="business_travel", factor=f_s3)
        act_name_only = _seed_activity(db, period_id=PERIOD_2026_ID, activity_type="diesel", factor=None)
        act_conflict = _seed_activity(db, period_id=PERIOD_2026_ID, activity_type="diesel", factor=f_s3)
        db.commit()
    finally:
        db.close()

    headers = auth_header(ANALYST_1_ID, "analyst@alpha.com")

    # Scope 1 (multi-signal: direct combustion + owned_controlled + boundary + factor/methodology)
    r1 = client.post(
        f"/api/activities/{act_s1.id}/classify-scope",
        json={"ownership_control": "owned_controlled", "methodology": "GHG Protocol Direct"},
        headers=headers,
    )
    assert r1.status_code == 200
    assert r1.json()["scope"] == ScopeLabel.SCOPE_1.value
    assert r1.json()["classification_status"] == "CLASSIFIED"

    # Scope 2
    r2 = client.post(
        f"/api/activities/{act_s2.id}/classify-scope",
        json={"ownership_control": "purchased_energy", "methodology": "Location-based"},
        headers=headers,
    )
    assert r2.status_code == 200
    assert r2.json()["scope"] == ScopeLabel.SCOPE_2.value

    # Scope 3 + GHG Protocol Category 6 (Business travel)
    r3 = client.post(
        f"/api/activities/{act_s3.id}/classify-scope",
        json={"ownership_control": "value_chain_upstream", "methodology": "Distance-based"},
        headers=headers,
    )
    assert r3.status_code == 200
    assert r3.json()["scope"] == ScopeLabel.SCOPE_3.value
    assert r3.json()["scope3_category_number"] == 6
    assert r3.json()["scope3_category_name"] == "Business travel"

    # Name-only without ownership_control/methodology MUST stay UNCLASSIFIED
    r_unc = client.post(
        f"/api/activities/{act_name_only.id}/classify-scope",
        json={},
        headers=headers,
    )
    assert r_unc.status_code == 200
    assert r_unc.json()["scope"] == ScopeLabel.UNCLASSIFIED.value
    assert r_unc.json()["classification_status"] == "NEEDS_REVIEW"

    # Conflicting factor vs ownership MUST stay UNCLASSIFIED
    r_conf = client.post(
        f"/api/activities/{act_conflict.id}/classify-scope",
        json={"ownership_control": "owned_controlled"},
        headers=headers,
    )
    assert r_conf.status_code == 200
    assert r_conf.json()["scope"] == ScopeLabel.UNCLASSIFIED.value


def test_scope3_categories_and_finalized_classification_lock_and_rbac():
    db: Session = _TestSession()
    try:
        f_s1 = _seed_factor(db, scope="scope_1", activity_type="diesel")
        act = _seed_activity(db, period_id=PERIOD_2026_ID, activity_type="diesel", factor=f_s1)
        ws_fin = WorksheetVersion(
            id=uuid.uuid4(),
            org_id=ORG_1_ID,
            period_id=PERIOD_2025_ID,
            version_number=1,
            total_emissions_t_co2e=Decimal("1"),
            scope1_t_co2e=Decimal("1"),
            scope2_t_co2e=Decimal("0"),
            scope3_t_co2e=Decimal("0"),
            workflow_status=WorksheetWorkflowStatus.FINALIZED.value,
        )
        act_locked = _seed_activity(db, period_id=PERIOD_2025_ID, activity_type="diesel", factor=f_s1)
        db.add(ws_fin)
        db.commit()
    finally:
        db.close()

    analyst_h = auth_header(ANALYST_1_ID, "analyst@alpha.com")
    auditor_h = auth_header(AUDITOR_1_ID, "auditor@alpha.com")

    # 15 GHG Scope 3 categories returned
    cats = client.get("/api/scope3/categories", headers=analyst_h)
    assert cats.status_code == 200
    assert len(cats.json()) == 15

    # Marking NOT_APPLICABLE without justification blocked (422)
    bad_s3 = client.put(
        f"/api/scope3/category-status/14?organization_id={ORG_1_ID}",
        json={"reporting_period_id": str(PERIOD_2026_ID), "applicability_status": "NOT_APPLICABLE"},
        headers=analyst_h,
    )
    assert bad_s3.status_code == 422

    # With justification succeeds
    ok_s3 = client.put(
        f"/api/scope3/category-status/14?organization_id={ORG_1_ID}",
        json={
            "reporting_period_id": str(PERIOD_2026_ID),
            "applicability_status": "NOT_APPLICABLE",
            "justification": "Company operates zero franchises.",
            "methodology": "Boundary screening",
        },
        headers=analyst_h,
    )
    assert ok_s3.status_code == 200
    assert ok_s3.json()["applicability_status"] == "NOT_APPLICABLE"

    # RBAC: Auditor cannot run classify-scope (403); Analyst cannot run review-classification (403)
    assert client.post(
        f"/api/activities/{act.id}/classify-scope",
        json={"ownership_control": "owned_controlled"},
        headers=auditor_h,
    ).status_code == 403

    assert client.post(
        f"/api/activities/{act.id}/classify-scope",
        json={"ownership_control": "owned_controlled"},
        headers=analyst_h,
    ).status_code == 200

    assert client.post(
        f"/api/activities/{act.id}/review-classification",
        json={"decision": "APPROVE", "review_comments": "Analyst trying to approve"},
        headers=analyst_h,
    ).status_code == 403

    # Auditor approves classification cleanly
    rev = client.post(
        f"/api/activities/{act.id}/review-classification",
        json={"decision": "APPROVE", "review_comments": "Verified owned generator logs"},
        headers=auditor_h,
    )
    assert rev.status_code == 200
    assert rev.json()["classification_status"] == "REVIEWED_APPROVED"

    # Finalized reporting period blocks classification mutations (409)
    locked_res = client.post(
        f"/api/activities/{act_locked.id}/classify-scope",
        json={"ownership_control": "owned_controlled"},
        headers=analyst_h,
    )
    assert locked_res.status_code == 409


# ═════════════════════════════════════════════════════════════════════════════
# 2. ANALYTICS AGGREGATION, DUPLICATE EXCLUSION, UNIT CONVERSION & PERIODS
# ═════════════════════════════════════════════════════════════════════════════


def test_analytics_aggregation_deduplication_and_unit_conversion():
    db: Session = _TestSession()
    try:
        f_s1 = _seed_factor(db, scope="scope_1", activity_type="diesel")
        f_s2 = _seed_factor(db, scope="scope_2", activity_type="grid_electricity")
        f_s3 = _seed_factor(db, scope="scope_3", activity_type="business_travel")

        a1 = _seed_activity(db, period_id=PERIOD_2026_ID, activity_type="diesel", scope="scope_1", raw_date=date(2026, 1, 10), factor=f_s1)
        a2 = _seed_activity(db, period_id=PERIOD_2026_ID, activity_type="grid_electricity", scope="scope_2", raw_date=date(2026, 2, 10), factor=f_s2)
        a3 = _seed_activity(db, period_id=PERIOD_2026_ID, activity_type="business_travel", scope="scope_3", raw_date=date(2026, 2, 20), factor=f_s3)
        a_unc = _seed_activity(db, period_id=PERIOD_2026_ID, activity_type="diesel", scope=None, raw_date=date(2026, 3, 5), factor=None)

        # Historical older run that MUST NOT be mixed into PERIOD_2026 totals
        old_run = CalculationRun(
            id=uuid.uuid4(),
            org_id=ORG_1_ID,
            period_id=PERIOD_2026_ID,
            factor_set_version="2025.0",
            status=CalculationRunStatus.COMPLETED.value,
            total_emissions_kg_co2e=Decimal("99999"),
            total_emissions_t_co2e=Decimal("99.999"),
            created_at=datetime.now(timezone.utc) - timedelta(hours=2),
            completed_at=datetime.now(timezone.utc) - timedelta(hours=2),
        )
        db.add(old_run)
        db.flush()
        db.add(
            CalculationResult(
                id=uuid.uuid4(),
                org_id=ORG_1_ID,
                period_id=PERIOD_2026_ID,
                run_id=old_run.id,
                activity_record_id=a1.id,
                unrounded_emissions=Decimal("99999"),
                result_unit="kg CO2e",
                scope="scope_1",
                calculation_status=CalculationResultStatus.CALCULATED.value,
                match_outcome="MATCHED",
            )
        )

        # Latest run: a1 = 1500 kg CO2e, duplicate a1 = 1500 kg CO2e (MUST BE EXCLUDED!),
        # a2 = 2000 kg CO2e, a3 = 500 kg CO2e, a_unc = 250 kg CO2e -> total = 4250 kg = 4.250000 t
        latest_run = CalculationRun(
            id=uuid.uuid4(),
            org_id=ORG_1_ID,
            period_id=PERIOD_2026_ID,
            factor_set_version="2026.1",
            status=CalculationRunStatus.COMPLETED.value,
            total_emissions_kg_co2e=Decimal("4250"),
            total_emissions_t_co2e=Decimal("4.25"),
            created_at=datetime.now(timezone.utc),
            completed_at=datetime.now(timezone.utc),
        )
        db.add(latest_run)
        db.flush()
        db.add_all(
            [
                CalculationResult(
                    id=uuid.uuid4(), org_id=ORG_1_ID, period_id=PERIOD_2026_ID, run_id=latest_run.id,
                    activity_record_id=a1.id, emission_factor_id=f_s1.id, factor_name="Diesel EF", factor_version="2026.1",
                    unrounded_emissions=Decimal("1500"), result_unit="kg CO2e", scope="scope_1",
                    calculation_status=CalculationResultStatus.CALCULATED.value, match_outcome="MATCHED",
                ),
                # Duplicate result for a1 -> must be deduplicated
                CalculationResult(
                    id=uuid.uuid4(), org_id=ORG_1_ID, period_id=PERIOD_2026_ID, run_id=latest_run.id,
                    activity_record_id=a1.id, emission_factor_id=f_s1.id, factor_name="Diesel EF", factor_version="2026.1",
                    unrounded_emissions=Decimal("1500"), result_unit="kg CO2e", scope="scope_1",
                    calculation_status=CalculationResultStatus.CALCULATED.value, match_outcome="MATCHED",
                ),
                CalculationResult(
                    id=uuid.uuid4(), org_id=ORG_1_ID, period_id=PERIOD_2026_ID, run_id=latest_run.id,
                    activity_record_id=a2.id, emission_factor_id=f_s2.id, factor_name="Grid EF", factor_version="2026.1",
                    unrounded_emissions=Decimal("2.0"), result_unit="t CO2e", scope="scope_2",
                    calculation_status=CalculationResultStatus.CALCULATED.value, match_outcome="MATCHED",
                ),
                CalculationResult(
                    id=uuid.uuid4(), org_id=ORG_1_ID, period_id=PERIOD_2026_ID, run_id=latest_run.id,
                    activity_record_id=a3.id, emission_factor_id=f_s3.id, factor_name="Travel EF", factor_version="2026.1",
                    unrounded_emissions=Decimal("500"), result_unit="kg CO2e", scope="scope_3",
                    calculation_status=CalculationResultStatus.CALCULATED.value, match_outcome="MATCHED",
                ),
                CalculationResult(
                    id=uuid.uuid4(), org_id=ORG_1_ID, period_id=PERIOD_2026_ID, run_id=latest_run.id,
                    activity_record_id=a_unc.id, unrounded_emissions=Decimal("250"), result_unit="kg CO2e", scope=None,
                    calculation_status=CalculationResultStatus.CALCULATED.value, match_outcome="MATCHED",
                ),
            ]
        )
        db.commit()
    finally:
        db.close()

    headers = auth_header(ANALYST_1_ID, "analyst@alpha.com")

    # Classify a3 properly into Scope 3 Cat 6
    client.post(
        f"/api/activities/{a3.id}/classify-scope",
        json={"ownership_control": "value_chain_upstream", "methodology": "Distance-based"},
        headers=headers,
    )

    ov = client.get(f"/api/analytics/overview?reporting_period_id={PERIOD_2026_ID}", headers=headers)
    assert ov.status_code == 200
    body = ov.json()
    assert Decimal(body["total_emissions_kg_co2e"]) == Decimal("4250.0000")
    assert Decimal(body["total_emissions_t_co2e"]) == Decimal("4.250000")
    assert Decimal(body["scope1_t_co2e"]) == Decimal("1.500000")
    assert Decimal(body["scope2_t_co2e"]) == Decimal("2.000000")
    assert Decimal(body["scope3_t_co2e"]) == Decimal("0.500000")
    assert Decimal(body["unclassified_t_co2e"]) == Decimal("0.250000")
    assert body["unclassified_count"] == 1
    assert body["excluded_duplicate_count"] == 1

    sb = client.get(f"/api/analytics/scope-breakdown?reporting_period_id={PERIOD_2026_ID}", headers=headers).json()
    cat6 = next(c for c in sb["scope3_categories"] if c["category_number"] == 6)
    assert Decimal(cat6["t_co2e"]) == Decimal("0.500000")

    trend = client.get(f"/api/analytics/monthly-trend?reporting_period_id={PERIOD_2026_ID}", headers=headers).json()
    months = [p["month"] for p in trend["points"]]
    assert months == ["2026-01", "2026-02", "2026-03"]

    top = client.get(f"/api/analytics/top-emission-sources?reporting_period_id={PERIOD_2026_ID}", headers=headers).json()
    assert Decimal(top["items"][0]["t_co2e"]) == Decimal("2.000000")


# ═════════════════════════════════════════════════════════════════════════════
# 3. YEAR-ON-YEAR COMPARISON, WARNINGS & INTENSITY METRICS
# ═════════════════════════════════════════════════════════════════════════════


def test_year_on_year_percentage_zero_missing_and_warnings():
    db: Session = _TestSession()
    try:
        # Remove 2025 temporarily to test missing baseline cleanly
        p2025 = db.get(ReportingPeriod, PERIOD_2025_ID)
        db.delete(p2025)
        db.commit()
    finally:
        db.close()

    headers = auth_header(ANALYST_1_ID, "analyst@alpha.com")
    no_base = client.get(
        f"/api/analytics/year-on-year?organization_id={ORG_1_ID}&current_period_id={PERIOD_2026_ID}",
        headers=headers,
    ).json()
    assert no_base["baseline_available"] is False
    assert no_base["percentage_change"] is None

    # Recreate 2025 with 0 emissions -> division by zero handled cleanly
    db = _TestSession()
    try:
        p2025_new = ReportingPeriod(
            id=PERIOD_2025_ID,
            org_id=ORG_1_ID,
            boundary_id=BOUNDARY_FIN_ID,  # Changed boundary!
            name="FY 2025",
            start_date=date(2025, 1, 1),
            end_date=date(2025, 6, 30),  # Different length!
            status="draft",
        )
        db.add(p2025_new)
        db.flush()

        f25 = _seed_factor(db, scope="scope_2", activity_type="grid_electricity", version="2025.0")
        f26 = _seed_factor(db, scope="scope_2", activity_type="grid_electricity", version="2026.1")
        a25 = _seed_activity(db, period_id=PERIOD_2025_ID, activity_type="grid_electricity", scope="scope_2", raw_date=date(2025, 3, 1), factor=f25)
        a26 = _seed_activity(db, period_id=PERIOD_2026_ID, activity_type="grid_electricity", scope="scope_2", raw_date=date(2026, 3, 1), factor=f26)

        run25 = CalculationRun(
            id=uuid.uuid4(), org_id=ORG_1_ID, period_id=PERIOD_2025_ID,
            factor_set_id=f25.factor_set_id, factor_set_version="2025.0",
            status=CalculationRunStatus.COMPLETED.value,
        )
        run26 = CalculationRun(
            id=uuid.uuid4(), org_id=ORG_1_ID, period_id=PERIOD_2026_ID,
            factor_set_id=f26.factor_set_id, factor_set_version="2026.1",
            status=CalculationRunStatus.COMPLETED.value,
        )
        db.add_all([run25, run26])
        db.flush()
        cr25 = CalculationResult(
            id=uuid.uuid4(), org_id=ORG_1_ID, period_id=PERIOD_2025_ID, run_id=run25.id,
            activity_record_id=a25.id, unrounded_emissions=Decimal("0"), result_unit="kg CO2e", scope="scope_2",
            calculation_status=CalculationResultStatus.CALCULATED.value, match_outcome="MATCHED",
        )
        cr26 = CalculationResult(
            id=uuid.uuid4(), org_id=ORG_1_ID, period_id=PERIOD_2026_ID, run_id=run26.id,
            activity_record_id=a26.id, unrounded_emissions=Decimal("12500"), result_unit="kg CO2e", scope="scope_2",
            calculation_status=CalculationResultStatus.CALCULATED.value, match_outcome="MATCHED",
        )
        db.add_all([cr25, cr26])
        db.commit()
    finally:
        db.close()

    zero_yoy = client.get(
        f"/api/analytics/year-on-year?organization_id={ORG_1_ID}&current_period_id={PERIOD_2026_ID}&previous_period_id={PERIOD_2025_ID}",
        headers=headers,
    ).json()
    assert zero_yoy["baseline_available"] is True
    assert zero_yoy["percentage_change"] is None
    assert zero_yoy["is_reliable"] is False
    joined_warnings = " ".join(zero_yoy["comparison_warnings"])
    assert "0 tCO2e" in joined_warnings
    assert "lengths differ" in joined_warnings
    assert "boundary" in joined_warnings
    assert "factor" in joined_warnings

    # Now update 2025 emissions to 10,000 kg (10 tCO2e) vs 2026 12,500 kg (12.5 tCO2e) -> +25.00%
    db = _TestSession()
    try:
        res25 = db.query(CalculationResult).filter(CalculationResult.period_id == PERIOD_2025_ID).first()
        res25.unrounded_emissions = Decimal("10000")
        db.commit()
    finally:
        db.close()

    valid_yoy = client.get(
        f"/api/analytics/year-on-year?organization_id={ORG_1_ID}&current_period_id={PERIOD_2026_ID}&previous_period_id={PERIOD_2025_ID}",
        headers=headers,
    ).json()
    assert Decimal(valid_yoy["percentage_change"]) == Decimal("25.00")


def test_intensity_metrics_verified_missing_and_zero_denominators():
    db: Session = _TestSession()
    try:
        f_s2 = _seed_factor(db, scope="scope_2", activity_type="grid_electricity")
        a2 = _seed_activity(db, period_id=PERIOD_2026_ID, activity_type="grid_electricity", scope="scope_2", factor=f_s2)
        run = CalculationRun(id=uuid.uuid4(), org_id=ORG_1_ID, period_id=PERIOD_2026_ID, status=CalculationRunStatus.COMPLETED.value)
        db.add(run)
        db.flush()
        db.add(
            CalculationResult(
                id=uuid.uuid4(), org_id=ORG_1_ID, period_id=PERIOD_2026_ID, run_id=run.id,
                activity_record_id=a2.id, unrounded_emissions=Decimal("5000"), result_unit="kg CO2e", scope="scope_2",
                calculation_status=CalculationResultStatus.CALCULATED.value, match_outcome="MATCHED",
            )
        )
        db.commit()
    finally:
        db.close()

    analyst_h = auth_header(ANALYST_1_ID, "analyst@alpha.com")
    auditor_h = auth_header(AUDITOR_1_ID, "auditor@alpha.com")

    # 1. Missing denominator
    m_miss = client.post(
        "/api/analytics/intensity",
        json={
            "organization_id": str(ORG_1_ID),
            "reporting_period_id": str(PERIOD_2026_ID),
            "metric_name": "Missing Denom",
            "numerator_scope": "all",
            "denominator_value": None,
            "denominator_unit": "tonne_output",
        },
        headers=analyst_h,
    )
    assert m_miss.status_code == 201
    assert m_miss.json()["status"] == IntensityStatus.UNAVAILABLE_MISSING_DENOMINATOR.value

    # 2. Zero denominator
    m_zero = client.post(
        "/api/analytics/intensity",
        json={
            "organization_id": str(ORG_1_ID),
            "reporting_period_id": str(PERIOD_2026_ID),
            "metric_name": "Zero Denom",
            "numerator_scope": "all",
            "denominator_value": "0",
            "denominator_unit": "tonne_output",
        },
        headers=analyst_h,
    )
    assert m_zero.status_code == 201
    assert m_zero.json()["status"] == IntensityStatus.UNAVAILABLE_ZERO_DENOMINATOR.value

    # 3. Positive denominator starts UNVERIFIED -> Auditor verifies -> computes 5000 / 250 = 20.000000 kg CO2e / tonne_output
    m_pos = client.post(
        "/api/analytics/intensity",
        json={
            "organization_id": str(ORG_1_ID),
            "reporting_period_id": str(PERIOD_2026_ID),
            "metric_name": "Steel Intensity",
            "numerator_scope": "all",
            "denominator_value": "250",
            "denominator_unit": "tonne_output",
            "source_reference": "Audited Production Register",
        },
        headers=analyst_h,
    )
    assert m_pos.status_code == 201
    assert m_pos.json()["status"] == IntensityStatus.UNAVAILABLE_UNVERIFIED_DENOMINATOR.value
    mid = m_pos.json()["id"]

    # Analyst cannot verify denominator (403)
    assert client.post(f"/api/analytics/intensity/{mid}/verify", headers=analyst_h).status_code == 403

    ver = client.post(f"/api/analytics/intensity/{mid}/verify", headers=auditor_h)
    assert ver.status_code == 200
    assert ver.json()["status"] == IntensityStatus.AVAILABLE.value
    assert Decimal(ver.json()["result_kg_co2e_per_unit"]) == Decimal("20.000000")


# ═════════════════════════════════════════════════════════════════════════════
# 4. MULTI-TENANT ISOLATION
# ═════════════════════════════════════════════════════════════════════════════


def test_cross_organization_isolation_on_phase9_endpoints():
    outsider_h = auth_header(OUTSIDER_2_ID, "outsider@beta.com")
    assert client.get(f"/api/analytics/overview?organization_id={ORG_1_ID}", headers=outsider_h).status_code == 403
    assert client.get(f"/api/analytics/scope-breakdown?organization_id={ORG_1_ID}", headers=outsider_h).status_code == 403
    assert client.get(f"/api/analytics/monthly-trend?organization_id={ORG_1_ID}", headers=outsider_h).status_code == 403
    assert client.get(f"/api/analytics/category-breakdown?organization_id={ORG_1_ID}", headers=outsider_h).status_code == 403
    assert client.get(f"/api/analytics/top-emission-sources?organization_id={ORG_1_ID}", headers=outsider_h).status_code == 403
    assert client.get(f"/api/analytics/year-on-year?organization_id={ORG_1_ID}", headers=outsider_h).status_code == 403
    assert client.get(f"/api/analytics/intensity?organization_id={ORG_1_ID}", headers=outsider_h).status_code == 403
    assert client.get(f"/api/scope3/category-status?organization_id={ORG_1_ID}", headers=outsider_h).status_code == 403

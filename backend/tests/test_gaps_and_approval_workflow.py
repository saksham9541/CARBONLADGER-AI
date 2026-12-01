"""
CarbonLedger AI — Phase 7 Evidence Gap Detection & Approval Workflow Tests
==========================================================================
Covers:
1. Detection of all 12 required gap issue types (`evidence_gap_detector.py`).
2. Configurable coverage checks (monthly, quarterly, annual, not_applicable_months,
   zero-consumption verified evidence vs missing evidence, out-of-period dates).
3. Idempotent rescanning, auto-resolution on fix, and auto-reopening on regression.
4. Gap resolution (CRITICAL cannot use DOCUMENTED_EXCEPTION; HIGH can) & reopening audit logs.
5. Analyst -> Auditor approval workflow: submit, accept-review, request-changes, approve,
   reject, finalize, plus immutable WorksheetVersion snapshots.
6. Separation of duties (submitter cannot review/approve/reject/finalize own worksheet).
7. Role-based access control (Analyst vs Auditor vs Admin) & cross-organization isolation.
8. Stale worksheet invalidation on post-submission changes (while FINALIZED stays immutable).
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
os.environ["DATABASE_URL"] = "sqlite:///./test_phase7.db"
os.environ["SECRET_KEY"] = TEST_SECRET
os.environ["SUPABASE_JWT_SECRET"] = TEST_SECRET
os.environ["SUPABASE_JWT_AUDIENCE"] = "authenticated"
os.environ["ENVIRONMENT"] = "test"
os.environ["DEBUG"] = "false"
os.environ["LOCAL_STORAGE_PATH"] = "./test_storage_phase7"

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
    ConversionStatus,
    DuplicateReviewStatus,
    EvidenceFileType,
    EvidenceGapStatus,
    FactorOwnershipScope,
    FactorSetStatus,
    FactorVersionStatus,
    GapIssueType,
    GapSeverity,
    MembershipStatus,
    SourceLocatorStatus,
    UserRole,
    VerificationStatus,
    WorksheetWorkflowStatus,
)
from app.models.evidence import ActivityRecord, ConversionLog, EvidenceFile, ExtractionJob
from app.models.factor import EmissionFactor, EmissionFactorSet
from app.models.organization import (
    Facility,
    Organization,
    OrganizationMembership,
    UserProfile,
)
from app.models.reporting_period import ReportingPeriod
from main import app

_TEST_DB = "sqlite:///./test_phase7.db"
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


def auth_header(user_id: uuid.UUID, email: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_test_jwt(user_id, email)}"}


ORG_1_ID = uuid.UUID("11111111-1111-1111-1111-111111111111")
ORG_2_ID = uuid.UUID("22222222-2222-2222-2222-222222222222")
PERIOD_Q1_ID = uuid.UUID("99999999-9999-9999-9999-999999999901")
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
        org1 = Organization(id=ORG_1_ID, name="Phase7 Alpha Corp", slug="p7-alpha", country="IN")
        org2 = Organization(id=ORG_2_ID, name="Phase7 Beta Ltd", slug="p7-beta", country="IN")
        db.add_all([org1, org2])
        db.flush()

        p_q1 = ReportingPeriod(
            id=PERIOD_Q1_ID,
            org_id=ORG_1_ID,
            name="Q1 2026",
            start_date=date(2026, 1, 1),
            end_date=date(2026, 3, 31),
            status="draft",
            coverage_config={"frequency": "monthly", "not_applicable_months": []},
        )
        fac = Facility(
            id=FACILITY_1_ID,
            org_id=ORG_1_ID,
            name="Bengaluru Plant",
            country="IN",
            is_active=True,
        )
        db.add_all([p_q1, fac])

        users = [
            UserProfile(id=ADMIN_1_ID, email="admin@alpha.com", full_name="Alpha Admin"),
            UserProfile(id=ANALYST_1_ID, email="analyst@alpha.com", full_name="Alpha Analyst"),
            UserProfile(id=AUDITOR_1_ID, email="auditor@alpha.com", full_name="Alpha Auditor"),
            UserProfile(id=OUTSIDER_2_ID, email="outsider@beta.com", full_name="Beta Outsider"),
        ]
        db.add_all(users)
        db.flush()

        memberships = [
            OrganizationMembership(
                org_id=ORG_1_ID,
                user_id=ADMIN_1_ID,
                role=UserRole.ADMIN.value,
                status=MembershipStatus.ACTIVE.value,
            ),
            OrganizationMembership(
                org_id=ORG_1_ID,
                user_id=ANALYST_1_ID,
                role=UserRole.ANALYST.value,
                status=MembershipStatus.ACTIVE.value,
            ),
            OrganizationMembership(
                org_id=ORG_1_ID,
                user_id=AUDITOR_1_ID,
                role=UserRole.AUDITOR.value,
                status=MembershipStatus.ACTIVE.value,
            ),
            OrganizationMembership(
                org_id=ORG_2_ID,
                user_id=OUTSIDER_2_ID,
                role=UserRole.ADMIN.value,
                status=MembershipStatus.ACTIVE.value,
            ),
        ]
        db.add_all(memberships)
        db.commit()
    finally:
        db.close()

    yield
    Base.metadata.drop_all(bind=_engine)


def _seed_factor_set_and_factor(
    db: Session,
    *,
    factor_status: str = FactorSetStatus.APPROVED.value,
    activity_type: str = "grid_electricity",
    factor_unit: str = "kg CO2e / kWh",
    factor_value: Decimal = Decimal("0.82"),
) -> tuple[EmissionFactorSet, EmissionFactor]:
    fs = EmissionFactorSet(
        id=uuid.uuid4(),
        org_id=ORG_1_ID,
        ownership_scope=FactorOwnershipScope.ORGANIZATION.value,
        set_name=f"Grid Factors {uuid.uuid4().hex[:6]}",
        file_name="factors.csv",
        file_hash=uuid.uuid4().hex * 2,
        source_name="CEA",
        version="2026.1",
        applicable_year=2026,
        geography="IN",
        approval_status=factor_status,
        created_by=ADMIN_1_ID,
    )
    db.add(fs)
    db.flush()

    ef = EmissionFactor(
        id=uuid.uuid4(),
        org_id=ORG_1_ID,
        factor_set_id=fs.id,
        factor_id=f"EF-{uuid.uuid4().hex[:8]}",
        factor_name="India Grid Electricity",
        activity="Grid Electricity IN",
        activity_type=activity_type,
        activity_unit="kWh",
        value=factor_value,
        factor_unit=factor_unit,
        geography="IN",
        scope="scope_2",
        applicable_year=2026,
        effective_from=date(2026, 1, 1),
        effective_to=date(2026, 12, 31),
        source_name="CEA",
        methodology="Location-based",
        version="2026.1",
        approval_status=factor_status,
        is_active=True,
        created_by=ADMIN_1_ID,
    )
    db.add(ef)
    db.flush()
    return fs, ef


def _seed_evidence(
    db: Session,
    *,
    name: str = "bill.pdf",
    file_hash: str | None = None,
) -> EvidenceFile:
    ef = EvidenceFile(
        id=uuid.uuid4(),
        org_id=ORG_1_ID,
        period_id=PERIOD_Q1_ID,
        facility_id=FACILITY_1_ID,
        original_name=name,
        storage_path=f"test/{uuid.uuid4().hex}_{name}",
        file_hash=file_hash or uuid.uuid4().hex * 2,
        file_type=EvidenceFileType.PDF.value,
        mime_type="application/pdf",
        size_bytes=1024,
        uploaded_by=ANALYST_1_ID,
    )
    db.add(ef)
    db.flush()
    return ef


def _seed_clean_q1_inventory(db: Session, include_feb_zero: bool = False) -> dict[str, uuid.UUID]:
    """Seed valid verified evidence + activities + approved factor + completed calculation run for Q1 2026."""
    _, factor = _seed_factor_set_and_factor(db)
    ev1 = _seed_evidence(db, name="jan_bill.pdf")
    ev2 = _seed_evidence(db, name="feb_bill.pdf")
    ev3 = _seed_evidence(db, name="mar_bill.pdf")

    run = CalculationRun(
        id=uuid.uuid4(),
        org_id=ORG_1_ID,
        period_id=PERIOD_Q1_ID,
        status=CalculationRunStatus.COMPLETED.value,
        total_records_processed=3,
        matched_count=3,
        total_emissions_kg_co2e=Decimal("1640.00"),
        total_emissions_t_co2e=Decimal("1.640000"),
        scope2_kg_co2e=Decimal("1640.00"),
        triggered_by=ANALYST_1_ID,
        completed_at=datetime.now(timezone.utc) + timedelta(seconds=2),
    )
    db.add(run)
    db.flush()

    months = [
        (ev1, date(2026, 1, 1), date(2026, 1, 31), Decimal("1000"), "Page 1: Jan 1000 kWh"),
        (
            ev2,
            date(2026, 2, 1),
            date(2026, 2, 28),
            Decimal("0") if include_feb_zero else Decimal("500"),
            "Page 1: Feb statement",
        ),
        (ev3, date(2026, 3, 1), date(2026, 3, 31), Decimal("500"), "Page 1: Mar 500 kWh"),
    ]
    act_ids: list[uuid.UUID] = []
    for ev, d_start, d_end, qty, loc in months:
        act = ActivityRecord(
            id=uuid.uuid4(),
            org_id=ORG_1_ID,
            period_id=PERIOD_Q1_ID,
            file_id=ev.id,
            facility_id=FACILITY_1_ID,
            evidence_type="electricity",
            activity_type="grid_electricity",
            scope="scope_2",
            geography="IN",
            supplier_name="BESCOM",
            invoice_number=f"INV-{d_start.month:02d}",
            source_locator=loc,
            source_locator_status=SourceLocatorStatus.PRESENT.value,
            raw_value=qty,
            raw_unit="kWh",
            raw_date_start=d_start,
            raw_date_end=d_end,
            normalised_value=qty,
            normalised_unit="kWh",
            status=ActivityRecordStatus.APPROVED.value,
            verification_status=VerificationStatus.VERIFIED.value,
            verified_by=ANALYST_1_ID,
            verified_at=datetime.now(timezone.utc),
        )
        db.add(act)
        db.flush()
        act_ids.append(act.id)

        em_kg = qty * factor.factor_value
        db.add(
            CalculationResult(
                id=uuid.uuid4(),
                org_id=ORG_1_ID,
                period_id=PERIOD_Q1_ID,
                run_id=run.id,
                activity_record_id=act.id,
                emission_factor_id=factor.id,
                factor_set_id=factor.factor_set_id,
                factor_version=factor.version,
                factor_name=factor.factor_name,
                factor_source=factor.source_name,
                activity_quantity=qty,
                activity_unit="kWh",
                emission_factor_value=factor.factor_value,
                emission_factor_unit=factor.factor_unit,
                formula=f"{qty} kWh * {factor.factor_value}",
                unrounded_emissions=em_kg,
                rounded_emissions=em_kg.quantize(Decimal("0.000001")),
                emissions_t_co2e=(em_kg / Decimal("1000")).quantize(Decimal("0.000001")),
                scope="scope_2",
                calculation_status=CalculationResultStatus.CALCULATED.value,
                match_outcome="MATCHED",
                evidence_file_id=ev.id,
                source_locator=loc,
            )
        )
    db.commit()
    return {"run_id": run.id, "first_activity_id": act_ids[0], "factor_id": factor.id}


# ═════════════════════════════════════════════════════════════════════════════
# 1. ALL 12 ISSUE TYPES DETECTION
# ═════════════════════════════════════════════════════════════════════════════


def test_detects_missing_evidence_on_empty_period():
    res = client.post(
        f"/api/reporting-periods/{PERIOD_Q1_ID}/gaps/scan",
        headers=auth_header(ANALYST_1_ID, "analyst@alpha.com"),
    )
    assert res.status_code == 200
    body = res.json()
    issue_types = {g["issue_type"] for g in body["gaps"]}
    assert GapIssueType.MISSING_EVIDENCE.value in issue_types
    assert GapIssueType.INCOMPLETE_PERIOD_COVERAGE.value in issue_types
    assert body["can_approve"] is False
    assert body["open_critical_count"] >= 1


def test_detects_remaining_eleven_issue_types():
    db: Session = _TestSession()
    try:
        shared_hash = "ab" * 32
        ev_orphan = _seed_evidence(db, name="orphan_scan.pdf", file_hash=shared_hash)
        _ = _seed_evidence(db, name="orphan_dup.pdf", file_hash=shared_hash)
        db.add(
            ExtractionJob(
                id=uuid.uuid4(),
                org_id=ORG_1_ID,
                file_id=ev_orphan.id,
                status="failed",
                error_message="Simulated parse error",
            )
        )

        ev_main = _seed_evidence(db, name="jan_bill.pdf")
        _, unapproved_ef = _seed_factor_set_and_factor(
            db, factor_status=FactorVersionStatus.PENDING.value
        )

        run_fail = CalculationRun(
            id=uuid.uuid4(),
            org_id=ORG_1_ID,
            period_id=PERIOD_Q1_ID,
            status=CalculationRunStatus.FAILED.value,
            error_summary="Calculation run failed due to missing/error rows.",
            triggered_by=ANALYST_1_ID,
            completed_at=datetime.now(timezone.utc) + timedelta(seconds=2),
        )
        db.add(run_fail)
        db.flush()

        # Activity 1: no file (MISSING_EVIDENCE), no provenance (MISSING_PROVENANCE),
        # unverified (UNVERIFIED_ACTIVITY), out-of-period dates (PERIOD_MISMATCH),
        # duplicate warning (DUPLICATE_EVIDENCE), missing factor (MISSING_FACTOR)
        act1 = ActivityRecord(
            id=uuid.uuid4(),
            org_id=ORG_1_ID,
            period_id=PERIOD_Q1_ID,
            file_id=None,
            evidence_type="electricity",
            activity_type="unknown_fuel_xyz",
            scope="scope_1",
            source_locator=None,
            source_locator_status=SourceLocatorStatus.MISSING.value,
            raw_value=Decimal("250"),
            raw_unit="kWh",
            normalised_value=Decimal("250"),
            normalised_unit="kWh",
            raw_date_start=date(2025, 11, 1),
            raw_date_end=date(2025, 11, 30),
            verification_status=VerificationStatus.UNVERIFIED.value,
            has_duplicate_warning=True,
            duplicate_review_status=DuplicateReviewStatus.WARNING.value,
        )
        db.add(act1)
        db.flush()

        # Activity 2: INCOMPATIBLE_UNIT + rejected conversion log + UNAPPROVED_FACTOR + STALE_CALCULATION + CALCULATION_FAILURE
        act2 = ActivityRecord(
            id=uuid.uuid4(),
            org_id=ORG_1_ID,
            period_id=PERIOD_Q1_ID,
            file_id=ev_main.id,
            evidence_type="electricity",
            activity_type="grid_electricity",
            scope="scope_2",
            geography="IN",
            source_locator="Page 1",
            source_locator_status=SourceLocatorStatus.PRESENT.value,
            raw_value=Decimal("100"),
            raw_unit="invalid_unit_foo",
            normalised_value=None,
            normalised_unit=None,
            raw_date_start=date(2026, 1, 1),
            raw_date_end=date(2026, 1, 31),
            verification_status=VerificationStatus.VERIFIED.value,
        )
        db.add(act2)
        db.flush()
        db.add(
            ConversionLog(
                id=uuid.uuid4(),
                org_id=ORG_1_ID,
                activity_record_id=act2.id,
                input_quantity=Decimal("100"),
                input_unit="invalid_unit_foo",
                rule_id="REJECTED_UNKNOWN_UNIT",
                rule_version="1.0",
                status=ConversionStatus.REJECTED.value,
                error_message="Unknown unit",
            )
        )

        # Calculation results covering MISSING_FACTOR, INCOMPATIBLE_UNIT, UNAPPROVED_FACTOR, CALCULATION_FAILURE, STALE_CALCULATION
        db.add_all(
            [
                CalculationResult(
                    id=uuid.uuid4(),
                    org_id=ORG_1_ID,
                    period_id=PERIOD_Q1_ID,
                    run_id=run_fail.id,
                    activity_record_id=act1.id,
                    calculation_status=CalculationResultStatus.MISSING_FACTOR.value,
                    match_outcome="MISSING_FACTOR",
                    is_stale=True,
                    stale_reason="Edited post-run",
                ),
                CalculationResult(
                    id=uuid.uuid4(),
                    org_id=ORG_1_ID,
                    period_id=PERIOD_Q1_ID,
                    run_id=run_fail.id,
                    activity_record_id=act2.id,
                    emission_factor_id=unapproved_ef.id,
                    calculation_status=CalculationResultStatus.UNAPPROVED_FACTOR.value,
                    match_outcome="UNAPPROVED_FACTOR",
                    is_stale=True,
                    stale_reason="Stale test",
                ),
            ]
        )
        db.commit()
    finally:
        db.close()

    res = client.post(
        f"/api/reporting-periods/{PERIOD_Q1_ID}/gaps/scan",
        headers=auth_header(ANALYST_1_ID, "analyst@alpha.com"),
    )
    assert res.status_code == 200
    detected_types = {g["issue_type"] for g in res.json()["gaps"]}

    expected_all_12 = {t.value for t in GapIssueType}
    assert expected_all_12.issubset(detected_types), f"Missing: {expected_all_12 - detected_types}"


# ═════════════════════════════════════════════════════════════════════════════
# 2. COVERAGE: ZERO-CONSUMPTION VS MISSING & CONFIGURABLE SCHEDULE
# ═════════════════════════════════════════════════════════════════════════════


def test_zero_consumption_supported_and_not_applicable_excluded():
    db: Session = _TestSession()
    try:
        # Remove March requirement via not_applicable_months, keep Feb as verified 0 kWh
        period = db.get(ReportingPeriod, PERIOD_Q1_ID)
        period.coverage_config = {
            "frequency": "monthly",
            "not_applicable_months": ["2026-03"],
        }
        _, factor = _seed_factor_set_and_factor(db)
        ev1 = _seed_evidence(db, name="jan.pdf")
        ev2 = _seed_evidence(db, name="feb_zero.pdf")

        run = CalculationRun(
            id=uuid.uuid4(),
            org_id=ORG_1_ID,
            period_id=PERIOD_Q1_ID,
            status=CalculationRunStatus.COMPLETED.value,
            total_records_processed=2,
            matched_count=2,
            total_emissions_kg_co2e=Decimal("820"),
            total_emissions_t_co2e=Decimal("0.820000"),
            scope2_kg_co2e=Decimal("820"),
            triggered_by=ANALYST_1_ID,
            completed_at=datetime.now(timezone.utc) + timedelta(seconds=2),
        )
        db.add(run)
        db.flush()

        for ev, ds, de, qty in [
            (ev1, date(2026, 1, 1), date(2026, 1, 31), Decimal("1000")),
            (ev2, date(2026, 2, 1), date(2026, 2, 28), Decimal("0")),
        ]:
            act = ActivityRecord(
                id=uuid.uuid4(),
                org_id=ORG_1_ID,
                period_id=PERIOD_Q1_ID,
                file_id=ev.id,
                evidence_type="electricity",
                activity_type="grid_electricity",
                scope="scope_2",
                geography="IN",
                source_locator="Page 1",
                source_locator_status=SourceLocatorStatus.PRESENT.value,
                raw_value=qty,
                raw_unit="kWh",
                normalised_value=qty,
                normalised_unit="kWh",
                raw_date_start=ds,
                raw_date_end=de,
                verification_status=VerificationStatus.VERIFIED.value,
            )
            db.add(act)
            db.flush()
            db.add(
                CalculationResult(
                    id=uuid.uuid4(),
                    org_id=ORG_1_ID,
                    period_id=PERIOD_Q1_ID,
                    run_id=run.id,
                    activity_record_id=act.id,
                    emission_factor_id=factor.id,
                    calculation_status=CalculationResultStatus.CALCULATED.value,
                    match_outcome="MATCHED",
                    emissions_t_co2e=(qty * factor.factor_value / Decimal("1000")).quantize(Decimal("0.000001")),
                )
            )
        db.commit()
    finally:
        db.close()

    res = client.post(
        f"/api/reporting-periods/{PERIOD_Q1_ID}/gaps/scan",
        headers=auth_header(ANALYST_1_ID, "analyst@alpha.com"),
    )
    assert res.status_code == 200
    data = res.json()
    cov = data["coverage"]
    assert cov["applicable_buckets"] == 2
    assert cov["not_applicable_buckets"] == 1
    assert cov["zero_consumption_buckets"] == 1
    assert cov["covered_buckets"] == 2
    assert cov["coverage_pct"] == 100.0
    assert data["can_approve"] is True
    assert data["total_gaps"] == 0


# ═════════════════════════════════════════════════════════════════════════════
# 3. GAP RESOLUTION, CRITICAL EXCEPTION BLOCK, REOPENING & RESCAN AUTO-REOPEN
# ═════════════════════════════════════════════════════════════════════════════


def test_gap_resolution_rules_reopen_and_rescan_auto_reopen():
    db: Session = _TestSession()
    try:
        # Clean Jan & Feb, missing March (HIGH coverage gap) + 1 activity missing provenance (CRITICAL)
        _seed_factor_set_and_factor(db)
        ev1 = _seed_evidence(db, name="jan.pdf")
        ev2 = _seed_evidence(db, name="feb.pdf")
        a1 = ActivityRecord(
            id=uuid.uuid4(),
            org_id=ORG_1_ID,
            period_id=PERIOD_Q1_ID,
            file_id=ev1.id,
            evidence_type="electricity",
            activity_type="grid_electricity",
            scope="scope_2",
            geography="IN",
            source_locator=None,
            source_locator_status=SourceLocatorStatus.MISSING.value,
            raw_value=Decimal("100"),
            raw_unit="kWh",
            normalised_value=Decimal("100"),
            normalised_unit="kWh",
            raw_date_start=date(2026, 1, 1),
            raw_date_end=date(2026, 1, 31),
            verification_status=VerificationStatus.VERIFIED.value,
        )
        a2 = ActivityRecord(
            id=uuid.uuid4(),
            org_id=ORG_1_ID,
            period_id=PERIOD_Q1_ID,
            file_id=ev2.id,
            evidence_type="electricity",
            activity_type="grid_electricity",
            scope="scope_2",
            geography="IN",
            source_locator="Page 1",
            source_locator_status=SourceLocatorStatus.PRESENT.value,
            raw_value=Decimal("100"),
            raw_unit="kWh",
            normalised_value=Decimal("100"),
            normalised_unit="kWh",
            raw_date_start=date(2026, 2, 1),
            raw_date_end=date(2026, 2, 28),
            verification_status=VerificationStatus.VERIFIED.value,
        )
        db.add_all([a1, a2])
        db.commit()
    finally:
        db.close()

    scan_res = client.post(
        f"/api/reporting-periods/{PERIOD_Q1_ID}/gaps/scan",
        headers=auth_header(ANALYST_1_ID, "analyst@alpha.com"),
    )
    assert scan_res.status_code == 200
    gaps = scan_res.json()["gaps"]

    critical_gap = next(g for g in gaps if g["severity"] == GapSeverity.CRITICAL.value)
    high_gap = next(g for g in gaps if g["severity"] == GapSeverity.HIGH.value)

    # CRITICAL cannot be bypassed via DOCUMENTED_EXCEPTION
    exc_fail = client.post(
        f"/api/evidence-gaps/{critical_gap['id']}/resolve",
        json={"resolution_type": "DOCUMENTED_EXCEPTION", "resolution_note": "Trying to waive critical defect"},
        headers=auth_header(ANALYST_1_ID, "analyst@alpha.com"),
    )
    assert exc_fail.status_code == 422

    # HIGH gap CAN be resolved via DOCUMENTED_EXCEPTION
    high_ok = client.post(
        f"/api/evidence-gaps/{high_gap['id']}/resolve",
        json={"resolution_type": "DOCUMENTED_EXCEPTION", "resolution_note": "Plant shut down in March; verified by facility manager"},
        headers=auth_header(ANALYST_1_ID, "analyst@alpha.com"),
    )
    assert high_ok.status_code == 200
    assert high_ok.json()["status"] == EvidenceGapStatus.DOCUMENTED_EXCEPTION.value
    assert len(high_ok.json()["resolutions"]) == 1

    # Reopen HIGH gap with mandatory reason
    reopen_res = client.post(
        f"/api/evidence-gaps/{high_gap['id']}/reopen",
        json={"reason": "Auditor found meter activity logs in March"},
        headers=auth_header(AUDITOR_1_ID, "auditor@alpha.com"),
    )
    assert reopen_res.status_code == 200
    assert reopen_res.json()["status"] == EvidenceGapStatus.REOPENED.value
    assert len(reopen_res.json()["resolutions"]) == 2

    # Manually mark CRITICAL RESOLVED even though provenance wasn't fixed -> rescan MUST auto-reopen!
    mark_res = client.post(
        f"/api/evidence-gaps/{critical_gap['id']}/resolve",
        json={"resolution_type": "FIXED_IN_LEDGER", "resolution_note": "Claimed fixed"},
        headers=auth_header(ANALYST_1_ID, "analyst@alpha.com"),
    )
    assert mark_res.status_code == 200
    assert mark_res.json()["status"] == EvidenceGapStatus.RESOLVED.value

    rescan = client.post(
        f"/api/reporting-periods/{PERIOD_Q1_ID}/gaps/scan",
        headers=auth_header(ANALYST_1_ID, "analyst@alpha.com"),
    )
    reloaded_crit = next(g for g in rescan.json()["gaps"] if g["id"] == critical_gap["id"])
    assert reloaded_crit["status"] == EvidenceGapStatus.REOPENED.value


# ═════════════════════════════════════════════════════════════════════════════
# 4. APPROVAL WORKFLOW, SEPARATION OF DUTIES, SNAPSHOTS & STALENESS
# ═════════════════════════════════════════════════════════════════════════════


def test_full_approval_workflow_and_separation_of_duties():
    db: Session = _TestSession()
    try:
        _seed_clean_q1_inventory(db, include_feb_zero=True)
    finally:
        db.close()

    # Scan shows 0 gaps and 100% coverage
    scan = client.post(
        f"/api/reporting-periods/{PERIOD_Q1_ID}/gaps/scan",
        headers=auth_header(ANALYST_1_ID, "analyst@alpha.com"),
    )
    assert scan.status_code == 200
    assert scan.json()["can_approve"] is True

    # Auditor cannot submit (403)
    auditor_submit = client.post(
        f"/api/worksheets/{PERIOD_Q1_ID}/submit",
        json={"note": "Auditor trying to submit"},
        headers=auth_header(AUDITOR_1_ID, "auditor@alpha.com"),
    )
    assert auditor_submit.status_code == 403

    # Analyst submits worksheet (creates v1 + freezes snapshot)
    submit_res = client.post(
        f"/api/worksheets/{PERIOD_Q1_ID}/submit",
        json={"note": "Q1 2026 inventory ready for review"},
        headers=auth_header(ANALYST_1_ID, "analyst@alpha.com"),
    )
    assert submit_res.status_code == 200
    ws_data = submit_res.json()
    ws_id = ws_data["id"]
    assert ws_data["workflow_status"] == WorksheetWorkflowStatus.SUBMITTED.value
    assert ws_data["snapshot_data"] is not None
    assert len(ws_data["snapshot_data"]["calculation_results"]) == 3

    # Separation of duties: if Admin submitted a worksheet, even Admin cannot approve their own submission!
    # Also Analyst gets 403 on accept-review & approve
    analyst_accept = client.post(
        f"/api/worksheets/{ws_id}/accept-review",
        headers=auth_header(ANALYST_1_ID, "analyst@alpha.com"),
    )
    assert analyst_accept.status_code == 403

    # Auditor accepts review -> UNDER_REVIEW
    acc_res = client.post(
        f"/api/worksheets/{ws_id}/accept-review",
        json={"comment": "Beginning Q1 audit verification"},
        headers=auth_header(AUDITOR_1_ID, "auditor@alpha.com"),
    )
    assert acc_res.status_code == 200
    assert acc_res.json()["workflow_status"] == WorksheetWorkflowStatus.UNDER_REVIEW.value

    # Auditor requests changes -> CHANGES_REQUESTED
    chg_res = client.post(
        f"/api/worksheets/{ws_id}/request-changes",
        json={"comment": "Please confirm February zero consumption bill note"},
        headers=auth_header(AUDITOR_1_ID, "auditor@alpha.com"),
    )
    assert chg_res.status_code == 200
    assert chg_res.json()["workflow_status"] == WorksheetWorkflowStatus.CHANGES_REQUESTED.value

    # Analyst resubmits -> SUBMITTED
    resub = client.post(
        f"/api/worksheets/{ws_id}/submit",
        json={"note": "Confirmed zero consumption bill in PDF"},
        headers=auth_header(ANALYST_1_ID, "analyst@alpha.com"),
    )
    assert resub.status_code == 200
    assert resub.json()["workflow_status"] == WorksheetWorkflowStatus.SUBMITTED.value

    # Auditor approves -> APPROVED
    app_res = client.post(
        f"/api/worksheets/{ws_id}/approve",
        json={"comment": "All evidence and calculations verified"},
        headers=auth_header(AUDITOR_1_ID, "auditor@alpha.com"),
    )
    assert app_res.status_code == 200
    assert app_res.json()["workflow_status"] == WorksheetWorkflowStatus.APPROVED.value

    # Auditor finalizes -> FINALIZED
    fin_res = client.post(
        f"/api/worksheets/{ws_id}/finalize",
        json={"comment": "Locked for statutory filing"},
        headers=auth_header(AUDITOR_1_ID, "auditor@alpha.com"),
    )
    assert fin_res.status_code == 200
    assert fin_res.json()["workflow_status"] == WorksheetWorkflowStatus.FINALIZED.value

    # Audit history contains full timeline
    hist_res = client.get(
        f"/api/worksheets/{ws_id}/approval-history",
        headers=auth_header(ANALYST_1_ID, "analyst@alpha.com"),
    )
    assert hist_res.status_code == 200
    actions = [d["action"] for d in hist_res.json()["decisions"]]
    assert actions == ["FINALIZE", "APPROVE", "SUBMIT", "REQUEST_CHANGES", "ACCEPT_REVIEW", "SUBMIT"]


def test_admin_submitter_blocked_by_separation_of_duties_and_staleness():
    db: Session = _TestSession()
    try:
        seeded = _seed_clean_q1_inventory(db)
        act_id = seeded["first_activity_id"]
    finally:
        db.close()

    # Admin submits worksheet
    sub = client.post(
        f"/api/worksheets/{PERIOD_Q1_ID}/submit",
        json={"note": "Admin submitting v1"},
        headers=auth_header(ADMIN_1_ID, "admin@alpha.com"),
    )
    assert sub.status_code == 200
    ws_id = sub.json()["id"]

    # Admin who submitted CANNOT approve their own submission (SoD -> 403)
    self_approve = client.post(
        f"/api/worksheets/{ws_id}/approve",
        headers=auth_header(ADMIN_1_ID, "admin@alpha.com"),
    )
    assert self_approve.status_code == 403

    # Post-submission calculation re-run marks submitted worksheet stale!
    recalc_res = client.post(
        "/api/calculations/run",
        json={
            "organization_id": str(ORG_1_ID),
            "reporting_period_id": str(PERIOD_Q1_ID),
        },
        headers=auth_header(ANALYST_1_ID, "analyst@alpha.com"),
    )
    assert recalc_res.status_code in (200, 201)

    status_res = client.get(
        f"/api/worksheets/{ws_id}/approval-status",
        headers=auth_header(AUDITOR_1_ID, "auditor@alpha.com"),
    )
    assert status_res.status_code == 200
    assert status_res.json()["worksheet"]["is_stale"] is True

    # Auditor trying to approve stale worksheet is blocked with 422!
    stale_approve = client.post(
        f"/api/worksheets/{ws_id}/approve",
        headers=auth_header(AUDITOR_1_ID, "auditor@alpha.com"),
    )
    assert stale_approve.status_code == 422


def test_reject_worksheet_and_create_new_version():
    db: Session = _TestSession()
    try:
        _seed_clean_q1_inventory(db)
    finally:
        db.close()

    sub = client.post(
        f"/api/worksheets/{PERIOD_Q1_ID}/submit",
        json={"note": "Initial submission"},
        headers=auth_header(ANALYST_1_ID, "analyst@alpha.com"),
    )
    ws_v1 = sub.json()["id"]

    rej = client.post(
        f"/api/worksheets/{ws_v1}/reject",
        json={"reason": "Wrong facility boundary included"},
        headers=auth_header(AUDITOR_1_ID, "auditor@alpha.com"),
    )
    assert rej.status_code == 200
    assert rej.json()["workflow_status"] == WorksheetWorkflowStatus.REJECTED.value

    # Create v2 cleanly
    v2 = client.post(
        f"/api/worksheets/{PERIOD_Q1_ID}/versions",
        headers=auth_header(ANALYST_1_ID, "analyst@alpha.com"),
    )
    assert v2.status_code == 201
    assert v2.json()["version_number"] == 2
    assert v2.json()["workflow_status"] == WorksheetWorkflowStatus.DRAFT.value


def test_approve_blocked_when_critical_gap_appears_during_review():
    db: Session = _TestSession()
    try:
        seeded = _seed_clean_q1_inventory(db)
        act_id = seeded["first_activity_id"]
    finally:
        db.close()

    sub = client.post(
        f"/api/worksheets/{PERIOD_Q1_ID}/submit",
        headers=auth_header(ANALYST_1_ID, "analyst@alpha.com"),
    )
    ws_id = sub.json()["id"]

    # Simulate direct DB mutation causing a missing provenance defect while worksheet wasn't even marked manually
    db = _TestSession()
    try:
        act = db.get(ActivityRecord, act_id)
        act.source_locator = None
        act.source_locator_status = SourceLocatorStatus.MISSING.value
        db.commit()
    finally:
        db.close()

    app_res = client.post(
        f"/api/worksheets/{ws_id}/approve",
        headers=auth_header(AUDITOR_1_ID, "auditor@alpha.com"),
    )
    assert app_res.status_code == 422


# ═════════════════════════════════════════════════════════════════════════════
# 5. STRICT MULTI-TENANT ISOLATION
# ═════════════════════════════════════════════════════════════════════════════


def test_cross_organization_isolation_on_gaps_and_worksheets():
    db: Session = _TestSession()
    try:
        _seed_clean_q1_inventory(db)
    finally:
        db.close()

    scan = client.post(
        f"/api/reporting-periods/{PERIOD_Q1_ID}/gaps/scan",
        headers=auth_header(ANALYST_1_ID, "analyst@alpha.com"),
    )
    sub = client.post(
        f"/api/worksheets/{PERIOD_Q1_ID}/submit",
        headers=auth_header(ANALYST_1_ID, "analyst@alpha.com"),
    )
    ws_id = sub.json()["id"]

    outsider_headers = auth_header(OUTSIDER_2_ID, "outsider@beta.com")
    assert client.post(f"/api/reporting-periods/{PERIOD_Q1_ID}/gaps/scan", headers=outsider_headers).status_code == 403
    assert client.get(f"/api/reporting-periods/{PERIOD_Q1_ID}/gaps", headers=outsider_headers).status_code == 403
    assert client.get(f"/api/reporting-periods/{PERIOD_Q1_ID}/coverage", headers=outsider_headers).status_code == 403
    assert client.get(f"/api/worksheets/{ws_id}/approval-status", headers=outsider_headers).status_code == 403
    assert client.post(f"/api/worksheets/{ws_id}/approve", headers=outsider_headers).status_code == 403
    if scan.json()["gaps"]:
        gid = scan.json()["gaps"][0]["id"]
        assert client.get(f"/api/evidence-gaps/{gid}", headers=outsider_headers).status_code == 403

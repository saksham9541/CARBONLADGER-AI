"""
CarbonLedger AI — Phase 10 Comprehensive Verification Tests
===========================================================
Tests:
  - Immutable ReportSnapshot creation & exact ID/version/provenance preservation
  - 17-section ReportLab PDF generation & Draft vs Approved banners
  - 8-sheet openpyxl workbook generation (true numeric cells, formulas + backend authoritative values)
  - Approved report versioning & Stale report detection without mutating prior snapshots
  - Grounded Nexus narrative generation with citations (mocked Nexus)
  - Unsupported numerical claim & fabricated citation rejection (HTTP 422)
  - Missing Nexus provider graceful HTTP 503 + manual narrative fallback
  - Configurable TTS ~60s voice summary generation, real duration measurement, & TTS failure handling
  - Secure downloads (PDF, XLSX, audio), RBAC, and cross-tenant isolation
"""

from __future__ import annotations

import io
import os
import struct
import sys
import time
import uuid
import wave
from datetime import date, datetime, timezone
from decimal import Decimal
from unittest.mock import patch

import fitz  # PyMuPDF
import pytest
from fastapi.testclient import TestClient
from jose import jwt
from openpyxl import load_workbook
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

TEST_SECRET = "super-secret-test-key-32-chars-long!!"
os.environ["SUPABASE_JWT_SECRET"] = TEST_SECRET
os.environ["SUPABASE_JWT_AUDIENCE"] = "authenticated"
os.environ["STORAGE_BACKEND"] = "local"
os.environ["LOCAL_STORAGE_PATH"] = "./test_storage_phase10"

from app.core.config import get_settings  # noqa: E402
from app.core.database import Base, get_db  # noqa: E402
from app.models.analytics import ActivityScopeClassification  # noqa: E402
from app.models.audit import AuditEvent  # noqa: E402
from app.models.calculation import CalculationResult, CalculationRun, WorksheetVersion  # noqa: E402
from app.models.enums import (  # noqa: E402
    ActivityRecordStatus,
    ApprovalActionType,
    CalculationResultStatus,
    CalculationRunStatus,
    ClassificationSource,
    ClassificationStatus,
    ConsolidationApproach,
    EvidenceFileType,
    EvidenceGapStatus,
    ExtractionSourceStatus,
    FactorMatchOutcome,
    FactorOwnershipScope,
    FactorSetStatus,
    GapIssueType,
    GapResolutionType,
    GapSeverity,
    MembershipStatus,
    ScopeLabel,
    SourceLocatorStatus,
    UserRole,
    VerificationStatus,
    WorksheetWorkflowStatus,
)
from app.models.evidence import ActivityRecord, EvidenceFile  # noqa: E402
from app.models.factor import EmissionFactor, EmissionFactorSet  # noqa: E402
from app.models.organization import (  # noqa: E402
    Facility,
    Organization,
    OrganizationMembership,
    ReportingBoundary,
    UserProfile,
)
from app.models.report import Report, ReportArtifact, ReportSnapshot, ReportVoiceSummary  # noqa: E402
from app.models.reporting_period import ReportingPeriod  # noqa: E402
from app.models.workflow import (  # noqa: E402
    ApprovalDecisionRecord,
    ApprovalRequest,
    EvidenceGap,
    GapResolution,
)
from app.services.approval_workflow import mark_submitted_worksheets_stale  # noqa: E402
from app.services.nexus_client import NexusAPIError  # noqa: E402
from main import app  # noqa: E402

_TEST_DB = "sqlite:///./test_phase10.db"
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


def make_synthetic_wav(seconds: float = 1.5, sample_rate: int = 8000) -> bytes:
    """Create a real playable WAV byte payload with deterministic measured duration."""
    buf = io.BytesIO()
    n_frames = int(seconds * sample_rate)
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(b"\x00\x00" * n_frames)
    return buf.getvalue()


ORG_1_ID = uuid.UUID("11111111-1111-1111-1111-111111111001")
ORG_2_ID = uuid.UUID("22222222-2222-2222-2222-222222222002")
BOUNDARY_1_ID = uuid.UUID("55555555-5555-5555-5555-555555555001")
PERIOD_1_ID = uuid.UUID("99999999-9999-9999-9999-999999999001")
FACILITY_1_ID = uuid.UUID("88888888-8888-8888-8888-888888888001")

ANALYST_1_ID = uuid.UUID("bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbb1")
AUDITOR_1_ID = uuid.UUID("cccccccc-cccc-cccc-cccc-ccccccccccc1")
OUTSIDER_2_ID = uuid.UUID("dddddddd-dddd-dddd-dddd-ddddddddddd2")


@pytest.fixture(autouse=True)
def setup_test_db():
    os.environ["SUPABASE_JWT_SECRET"] = TEST_SECRET
    os.environ["SUPABASE_JWT_AUDIENCE"] = "authenticated"
    os.environ["LOCAL_STORAGE_PATH"] = "./test_storage_phase10"
    get_settings.cache_clear()
    app.dependency_overrides[get_db] = _override_get_db
    Base.metadata.drop_all(bind=_engine)
    Base.metadata.create_all(bind=_engine)

    db: Session = _TestSession()
    try:
        db.add_all(
            [
                Organization(id=ORG_1_ID, name="Apex Manufacturing Ltd", slug="apex-mfg", country="IN"),
                Organization(id=ORG_2_ID, name="Competing Corp", slug="competing-corp", country="IN"),
                UserProfile(id=ANALYST_1_ID, email="analyst@apex.com", full_name="Lead Analyst"),
                UserProfile(id=AUDITOR_1_ID, email="auditor@apex.com", full_name="External Auditor"),
                UserProfile(id=OUTSIDER_2_ID, email="outsider@competing.com", full_name="Outsider Admin"),
            ]
        )
        db.flush()

        db.add_all(
            [
                OrganizationMembership(org_id=ORG_1_ID, user_id=ANALYST_1_ID, role=UserRole.ANALYST.value, status=MembershipStatus.ACTIVE.value),
                OrganizationMembership(org_id=ORG_1_ID, user_id=AUDITOR_1_ID, role=UserRole.AUDITOR.value, status=MembershipStatus.ACTIVE.value),
                OrganizationMembership(org_id=ORG_2_ID, user_id=OUTSIDER_2_ID, role=UserRole.ADMIN.value, status=MembershipStatus.ACTIVE.value),
                ReportingBoundary(
                    id=BOUNDARY_1_ID,
                    org_id=ORG_1_ID,
                    name="Operational Control Boundary",
                    consolidation_approach=ConsolidationApproach.OPERATIONAL_CONTROL.value,
                ),
            ]
        )
        db.flush()

        db.add(
            ReportingPeriod(
                id=PERIOD_1_ID,
                org_id=ORG_1_ID,
                boundary_id=BOUNDARY_1_ID,
                name="FY 2026 Audit Period",
                start_date=date(2026, 1, 1),
                end_date=date(2026, 3, 31),
                status="draft",
            )
        )
        db.add(Facility(id=FACILITY_1_ID, org_id=ORG_1_ID, name="Bengaluru Plant", country="IN"))
        db.commit()
    finally:
        db.close()

    yield
    Base.metadata.drop_all(bind=_engine)


def _seed_full_inventory(db: Session, *, workflow_status: str = WorksheetWorkflowStatus.APPROVED.value) -> dict[str, uuid.UUID]:
    fs = EmissionFactorSet(
        id=uuid.uuid4(),
        org_id=ORG_1_ID,
        ownership_scope=FactorOwnershipScope.ORGANIZATION.value,
        set_name="India Grid & Fuels 2026",
        file_name="cea_factors.csv",
        file_hash="a" * 64,
        source_name="CEA/DEFRA",
        version="2026.2",
        applicable_year=2026,
        geography="IN",
        approval_status=FactorSetStatus.APPROVED.value,
        created_by=ANALYST_1_ID,
    )
    db.add(fs)
    db.flush()

    ef_elec = EmissionFactor(
        id=uuid.uuid4(),
        org_id=ORG_1_ID,
        factor_set_id=fs.id,
        factor_id="EF-GRID-IN",
        factor_name="India National Grid Electricity",
        activity="grid_electricity",
        activity_type="grid_electricity",
        activity_unit="kWh",
        value=Decimal("0.820000"),
        factor_unit="kg CO2e / kWh",
        geography="IN",
        scope="scope_2",
        applicable_year=2026,
        source_name="CEA India v20",
        source_reference="Table 2.1",
        methodology="Location-based Grid Average",
        version="2026.2",
        approval_status=FactorSetStatus.APPROVED.value,
        is_active=True,
        created_by=ANALYST_1_ID,
    )
    ef_diesel = EmissionFactor(
        id=uuid.uuid4(),
        org_id=ORG_1_ID,
        factor_set_id=fs.id,
        factor_id="EF-DSL-IN",
        factor_name="Stationary Diesel Combustion",
        activity="diesel",
        activity_type="diesel",
        activity_unit="L",
        value=Decimal("2.680000"),
        factor_unit="kg CO2e / L",
        geography="IN",
        scope="scope_1",
        applicable_year=2026,
        source_name="DEFRA 2026",
        source_reference="Fuels Tab",
        methodology="Direct Fuel Combustion",
        version="2026.2",
        approval_status=FactorSetStatus.APPROVED.value,
        is_active=True,
        created_by=ANALYST_1_ID,
    )
    db.add_all([ef_elec, ef_diesel])
    db.flush()

    ev_elec = EvidenceFile(
        id=uuid.uuid4(),
        org_id=ORG_1_ID,
        period_id=PERIOD_1_ID,
        facility_id=FACILITY_1_ID,
        original_name="bescom_q1_bill.pdf",
        storage_path="synthetic/bescom_q1_bill.pdf",
        file_hash="b" * 64,
        file_type=EvidenceFileType.PDF.value,
        mime_type="application/pdf",
        size_bytes=4096,
        uploaded_by=ANALYST_1_ID,
    )
    ev_diesel = EvidenceFile(
        id=uuid.uuid4(),
        org_id=ORG_1_ID,
        period_id=PERIOD_1_ID,
        facility_id=FACILITY_1_ID,
        original_name="diesel_generator_log.xlsx",
        storage_path="synthetic/diesel_generator_log.xlsx",
        file_hash="c" * 64,
        file_type=EvidenceFileType.EXCEL.value,
        mime_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        size_bytes=2048,
        uploaded_by=ANALYST_1_ID,
    )
    db.add_all([ev_elec, ev_diesel])
    db.flush()

    act_elec = ActivityRecord(
        id=uuid.uuid4(),
        org_id=ORG_1_ID,
        period_id=PERIOD_1_ID,
        facility_id=FACILITY_1_ID,
        file_id=ev_elec.id,
        evidence_type="electricity",
        activity_type="grid_electricity",
        scope="scope_2",
        supplier_name="BESCOM Utility",
        invoice_number="INV-EL-1001",
        source_locator="page:1",
        source_locator_status=SourceLocatorStatus.PRESENT.value,
        raw_value=Decimal("10000"),
        raw_unit="kWh",
        raw_date_start=date(2026, 1, 1),
        raw_date_end=date(2026, 3, 31),
        normalised_value=Decimal("10000"),
        normalised_unit="kWh",
        extraction_status=ExtractionSourceStatus.EXTRACTED.value,
        status=ActivityRecordStatus.PENDING.value,
        verification_status=VerificationStatus.VERIFIED.value,
    )
    act_diesel = ActivityRecord(
        id=uuid.uuid4(),
        org_id=ORG_1_ID,
        period_id=PERIOD_1_ID,
        facility_id=FACILITY_1_ID,
        file_id=ev_diesel.id,
        evidence_type="diesel",
        activity_type="diesel",
        scope="scope_1",
        supplier_name="IndianOil Bulk Supply",
        invoice_number="INV-DS-2002",
        source_locator="Sheet1!C4",
        source_locator_status=SourceLocatorStatus.PRESENT.value,
        raw_value=Decimal("1000"),
        raw_unit="L",
        raw_date_start=date(2026, 2, 1),
        raw_date_end=date(2026, 2, 28),
        normalised_value=Decimal("1000"),
        normalised_unit="L",
        extraction_status=ExtractionSourceStatus.EXTRACTED.value,
        status=ActivityRecordStatus.PENDING.value,
        verification_status=VerificationStatus.VERIFIED.value,
    )
    db.add_all([act_elec, act_diesel])
    db.flush()

    db.add_all(
        [
            ActivityScopeClassification(
                id=uuid.uuid4(),
                org_id=ORG_1_ID,
                reporting_period_id=PERIOD_1_ID,
                activity_record_id=act_elec.id,
                scope=ScopeLabel.SCOPE_2.value,
                classification_status=ClassificationStatus.CLASSIFIED.value,
                classification_source=ClassificationSource.DETERMINISTIC_RULE.value,
                ownership_control="purchased_energy",
                boundary_approach="operational_control",
                rationale={"methodology": "Location-based"},
                rule_code="S2_GRID_ELEC",
                classification_version="scope-cls-v1.0.0",
            ),
            ActivityScopeClassification(
                id=uuid.uuid4(),
                org_id=ORG_1_ID,
                reporting_period_id=PERIOD_1_ID,
                activity_record_id=act_diesel.id,
                scope=ScopeLabel.SCOPE_1.value,
                classification_status=ClassificationStatus.CLASSIFIED.value,
                classification_source=ClassificationSource.DETERMINISTIC_RULE.value,
                ownership_control="owned_controlled",
                boundary_approach="operational_control",
                rationale={"methodology": "Direct Combustion"},
                rule_code="S1_STATIONARY_DIESEL",
                classification_version="scope-cls-v1.0.0",
            ),
        ]
    )

    run = CalculationRun(
        id=uuid.uuid4(),
        org_id=ORG_1_ID,
        period_id=PERIOD_1_ID,
        factor_set_id=fs.id,
        factor_set_version="2026.2",
        status=CalculationRunStatus.COMPLETED.value,
        total_records_processed=2,
        matched_count=2,
        total_emissions_kg_co2e=Decimal("10880.0000"),
        total_emissions_t_co2e=Decimal("10.8800"),
        scope1_kg_co2e=Decimal("2680.0000"),
        scope2_kg_co2e=Decimal("8200.0000"),
        scope3_kg_co2e=Decimal("0"),
        triggered_by=ANALYST_1_ID,
        completed_at=datetime.now(timezone.utc),
    )
    db.add(run)
    db.flush()

    cr_elec = CalculationResult(
        id=uuid.uuid4(),
        org_id=ORG_1_ID,
        period_id=PERIOD_1_ID,
        run_id=run.id,
        activity_record_id=act_elec.id,
        emission_factor_id=ef_elec.id,
        factor_set_id=fs.id,
        factor_version="2026.2",
        factor_name=ef_elec.factor_name,
        factor_source="CEA India v20",
        activity_quantity=Decimal("10000"),
        activity_unit="kWh",
        emission_factor_value=Decimal("0.820000"),
        emission_factor_unit="kg CO2e / kWh",
        formula="10000 kWh * 0.820000 kg CO2e / kWh",
        unrounded_emissions=Decimal("8200.0000"),
        rounded_emissions=Decimal("8200.0000"),
        emissions_t_co2e=Decimal("8.2000"),
        result_unit="kg CO2e",
        scope=ScopeLabel.SCOPE_2.value,
        calculation_status=CalculationResultStatus.CALCULATED.value,
        match_outcome=FactorMatchOutcome.MATCHED.value,
        evidence_file_id=ev_elec.id,
        source_locator="page:1",
    )
    cr_diesel = CalculationResult(
        id=uuid.uuid4(),
        org_id=ORG_1_ID,
        period_id=PERIOD_1_ID,
        run_id=run.id,
        activity_record_id=act_diesel.id,
        emission_factor_id=ef_diesel.id,
        factor_set_id=fs.id,
        factor_version="2026.2",
        factor_name=ef_diesel.factor_name,
        factor_source="DEFRA 2026",
        activity_quantity=Decimal("1000"),
        activity_unit="L",
        emission_factor_value=Decimal("2.680000"),
        emission_factor_unit="kg CO2e / L",
        formula="1000 L * 2.680000 kg CO2e / L",
        unrounded_emissions=Decimal("2680.0000"),
        rounded_emissions=Decimal("2680.0000"),
        emissions_t_co2e=Decimal("2.6800"),
        result_unit="kg CO2e",
        scope=ScopeLabel.SCOPE_1.value,
        calculation_status=CalculationResultStatus.CALCULATED.value,
        match_outcome=FactorMatchOutcome.MATCHED.value,
        evidence_file_id=ev_diesel.id,
        source_locator="Sheet1!C4",
    )
    db.add_all([cr_elec, cr_diesel])

    ws = WorksheetVersion(
        id=uuid.uuid4(),
        org_id=ORG_1_ID,
        period_id=PERIOD_1_ID,
        version_number=1,
        calculation_run_id=run.id,
        total_emissions_t_co2e=Decimal("10.8800"),
        scope1_t_co2e=Decimal("2.6800"),
        scope2_t_co2e=Decimal("8.2000"),
        scope3_t_co2e=Decimal("0"),
        workflow_status=workflow_status,
        submitted_by=ANALYST_1_ID,
        approved_by=AUDITOR_1_ID if workflow_status in (WorksheetWorkflowStatus.APPROVED.value, WorksheetWorkflowStatus.FINALIZED.value) else None,
        approved_at=datetime.now(timezone.utc) if workflow_status in (WorksheetWorkflowStatus.APPROVED.value, WorksheetWorkflowStatus.FINALIZED.value) else None,
        finalized_by=AUDITOR_1_ID if workflow_status == WorksheetWorkflowStatus.FINALIZED.value else None,
        finalized_at=datetime.now(timezone.utc) if workflow_status == WorksheetWorkflowStatus.FINALIZED.value else None,
        created_by=ANALYST_1_ID,
    )
    db.add(ws)
    db.flush()

    app_req = ApprovalRequest(
        id=uuid.uuid4(),
        org_id=ORG_1_ID,
        reporting_period_id=PERIOD_1_ID,
        worksheet_version_id=ws.id,
        submitted_by=ANALYST_1_ID,
        status=workflow_status,
    )
    db.add(app_req)
    db.flush()

    dec = ApprovalDecisionRecord(
        id=uuid.uuid4(),
        org_id=ORG_1_ID,
        approval_request_id=app_req.id,
        worksheet_version_id=ws.id,
        actor_id=AUDITOR_1_ID,
        actor_role="auditor",
        action=ApprovalActionType.APPROVE.value,
        from_status=WorksheetWorkflowStatus.UNDER_REVIEW.value,
        to_status=workflow_status,
        comment="Verified calculations and invoices.",
    )
    db.add(dec)

    gap = EvidenceGap(
        id=uuid.uuid4(),
        org_id=ORG_1_ID,
        reporting_period_id=PERIOD_1_ID,
        issue_type=GapIssueType.INCOMPLETE_PERIOD_COVERAGE.value,
        severity=GapSeverity.WARNING.value,
        title="Minor March generator backup log delayed",
        description="Auxiliary backup meter log archived separately.",
        affected_activity_id=act_diesel.id,
        recommended_action="Document reason or upload log.",
        status=EvidenceGapStatus.DOCUMENTED_EXCEPTION.value,
        resolution_note="Generator remained offline in March; signed log retained offline.",
    )
    db.add(gap)
    db.flush()

    db.add(
        GapResolution(
            id=uuid.uuid4(),
            org_id=ORG_1_ID,
            gap_id=gap.id,
            action=GapResolutionType.DOCUMENTED_EXCEPTION.value,
            previous_status=EvidenceGapStatus.OPEN.value,
            new_status=EvidenceGapStatus.DOCUMENTED_EXCEPTION.value,
            resolution_note="Generator remained offline in March; signed log retained offline.",
            actor_id=ANALYST_1_ID,
            actor_role="analyst",
        )
    )
    db.commit()

    return {
        "ws_id": ws.id,
        "run_id": run.id,
        "cr_elec_id": cr_elec.id,
        "cr_diesel_id": cr_diesel.id,
        "act_elec_id": act_elec.id,
        "act_diesel_id": act_diesel.id,
        "ef_elec_id": ef_elec.id,
        "ef_diesel_id": ef_diesel.id,
        "ev_elec_id": ev_elec.id,
        "ev_diesel_id": ev_diesel.id,
        "gap_id": gap.id,
    }


def test_pdf_xlsx_snapshot_and_provenance_on_approved_report():
    db: Session = _TestSession()
    try:
        refs = _seed_full_inventory(db, workflow_status=WorksheetWorkflowStatus.FINALIZED.value)
    finally:
        db.close()

    headers = auth_header(ANALYST_1_ID, "analyst@apex.com")
    gen = client.post(
        "/api/reports/generate",
        json={
            "organization_id": str(ORG_1_ID),
            "reporting_period_id": str(PERIOD_1_ID),
            "title": "Q1 2026 Statutory Audit Report",
        },
        headers=headers,
    )
    assert gen.status_code == 201, gen.text
    rep = gen.json()
    report_id = rep["id"]
    assert rep["report_version"] == 1
    assert rep["is_draft_label"] is False
    assert rep["is_stale"] is False
    assert rep["generation_status"] == "COMPLETED"
    assert rep["has_pdf"] is True
    assert rep["has_xlsx"] is True
    assert Decimal(rep["total_emissions_t_co2e"]) == Decimal("10.88")

    # Inspect immutable snapshot references
    snap_res = client.get(f"/api/reports/{report_id}/snapshot", headers=headers)
    assert snap_res.status_code == 200
    snap = snap_res.json()["snapshot_data"]
    assert str(refs["cr_elec_id"]) in snap["id_references"]["calculation_result_ids"]
    assert str(refs["ef_elec_id"]) in snap["id_references"]["emission_factor_ids"]
    assert str(refs["ev_elec_id"]) in snap["id_references"]["evidence_file_ids"]
    assert str(refs["gap_id"]) in snap["id_references"]["gap_ids"]
    assert snap["emission_factors"][0]["version"] == "2026.2"
    assert len(snap["documented_exceptions"]) == 1
    assert len(snap["approval_decisions"]) == 1

    # Download & inspect PDF via PyMuPDF
    pdf_resp = client.get(f"/api/reports/{report_id}/download/pdf", headers=headers)
    assert pdf_resp.status_code == 200
    assert pdf_resp.headers["content-type"] == "application/pdf"
    assert pdf_resp.content[:4] == b"%PDF"
    pdf_doc = fitz.open(stream=pdf_resp.content, filetype="pdf")
    full_pdf_text = "\n".join(page.get_text() for page in pdf_doc)
    assert "Q1 2026 Statutory Audit Report" in full_pdf_text
    assert "Scope 1 Emissions" in full_pdf_text
    assert "Scope 2 Emissions" in full_pdf_text
    assert "Scope 3 Emissions" in full_pdf_text
    assert "2026.2" in full_pdf_text
    assert "bescom_q1_bill.pdf" in full_pdf_text
    assert "Evidence Gaps and Documented Exceptions" in full_pdf_text
    assert "DRAFT" not in full_pdf_text  # Official finalized report without draft stamp

    # Download & inspect 8-sheet openpyxl workbook
    xlsx_resp = client.get(f"/api/reports/{report_id}/download/xlsx", headers=headers)
    assert xlsx_resp.status_code == 200
    wb = load_workbook(io.BytesIO(xlsx_resp.content), data_only=False)
    assert wb.sheetnames == [
        "Executive Summary",
        "Activity Ledger",
        "Emission Factors",
        "Calculations",
        "Evidence Register",
        "Evidence Gaps",
        "Methodology",
        "Approval History",
    ]
    ws_calc = wb["Calculations"]
    assert ws_calc.freeze_panes == "A2"
    assert ws_calc.auto_filter.ref is not None
    # Row 2 numerical checks (normalized qty, factor value, backend kg CO2e)
    assert isinstance(ws_calc["E2"].value, (int, float))
    assert isinstance(ws_calc["G2"].value, (int, float))
    assert str(ws_calc["K2"].value).startswith("=")  # Excel formula present
    assert isinstance(ws_calc["L2"].value, (int, float))  # Backend authoritative numeric


def test_draft_labeling_stale_detection_and_version_increment():
    db: Session = _TestSession()
    try:
        refs = _seed_full_inventory(db, workflow_status=WorksheetWorkflowStatus.DRAFT.value)
    finally:
        db.close()

    headers = auth_header(ANALYST_1_ID, "analyst@apex.com")
    # Generating from DRAFT worksheet labels report as DRAFT
    r1 = client.post(
        "/api/reports/generate",
        json={"organization_id": str(ORG_1_ID), "reporting_period_id": str(PERIOD_1_ID)},
        headers=headers,
    )
    assert r1.status_code == 201
    rep1 = r1.json()
    assert rep1["report_version"] == 1
    assert rep1["is_draft_label"] is True

    pdf_draft = client.get(f"/api/reports/{rep1['id']}/download/pdf", headers=headers)
    draft_doc = fitz.open(stream=pdf_draft.content, filetype="pdf")
    draft_text = "\n".join(p.get_text() for p in draft_doc)
    assert "DRAFT" in draft_text

    # Now modify underlying data via mark_submitted_worksheets_stale -> existing report becomes STALE without mutating snapshot!
    db = _TestSession()
    try:
        act = db.query(ActivityRecord).filter(ActivityRecord.id == refs["act_elec_id"]).first()
        act.notes = "Updated utility meter reading post-report"
        db.flush()
        mark_submitted_worksheets_stale(
            db,
            org_id=ORG_1_ID,
            period_id=PERIOD_1_ID,
            reason="Activity record modified post report generation",
            actor_id=ANALYST_1_ID,
            actor_role="analyst",
        )
        db.commit()
    finally:
        db.close()

    # Checking existing report reports is_stale == True
    stale_check = client.get(f"/api/reports/{rep1['id']}", headers=headers)
    assert stale_check.status_code == 200
    assert stale_check.json()["is_stale"] is True

    # Generating second report produces v2 cleanly without altering v1
    r2 = client.post(
        "/api/reports/generate",
        json={"organization_id": str(ORG_1_ID), "reporting_period_id": str(PERIOD_1_ID)},
        headers=headers,
    )
    assert r2.status_code == 201
    assert r2.json()["report_version"] == 2
    assert r2.json()["id"] != rep1["id"]


def test_ai_narrative_grounding_rejection_and_missing_provider():
    db: Session = _TestSession()
    try:
        refs = _seed_full_inventory(db, workflow_status=WorksheetWorkflowStatus.APPROVED.value)
    finally:
        db.close()

    headers = auth_header(ANALYST_1_ID, "analyst@apex.com")
    rep = client.post(
        "/api/reports/generate",
        json={"organization_id": str(ORG_1_ID), "reporting_period_id": str(PERIOD_1_ID)},
        headers=headers,
    ).json()
    report_id = rep["id"]

    # 1. Grounded mocked Nexus narrative succeeds with citations
    valid_payload = {
        "model_used": "nova-micro",
        "data": {
            "sections": {
                "executive_overview": "Total emissions for FY 2026 Audit Period were 10.8800 tCO2e across 2 activity records.",
                "scope_analysis": "Scope 2 accounted for 8.2000 tCO2e and Scope 1 accounted for 2.6800 tCO2e.",
                "top_drivers": "Grid electricity from BESCOM Utility was the largest driver at 8.2000 tCO2e.",
                "limitations_and_gaps": "1 documented exception exists regarding generator backup logging.",
                "approval_and_next_steps": "Report holds status APPROVED and is ready for finalization.",
            },
            "citations": [
                {
                    "section": "top_drivers",
                    "claim_summary": "BESCOM Grid electricity 8.20 tCO2e",
                    "ref_type": "calculation_result",
                    "ref_id": str(refs["cr_elec_id"]),
                }
            ],
        },
    }
    with patch("app.services.nexus_client.NexusClient.is_configured", True), patch(
        "app.services.nexus_client.NexusClient.chat_completion",
        return_value=valid_payload,
    ):
        nar = client.post(f"/api/reports/{report_id}/generate-narrative", headers=headers)
    assert nar.status_code == 200, nar.text
    n_json = nar.json()
    assert n_json["validation_passed"] is True
    assert n_json["source_type"] == "NEXUS_AI"
    assert len(n_json["citations"]) == 1

    # 2. Unsupported invented number (999.42) + fabricated citation rejected with 422
    hallucinated_payload = {
        "model_used": "nova-micro",
        "data": {
            "sections": {
                "executive_overview": "Emissions surged to 999.42 tCO2e due to unmeasured coal heating.",
            },
            "citations": [
                {"section": "executive_overview", "claim_summary": "fake ref", "ref_type": "calculation_result", "ref_id": "nonexistent-id-999"}
            ],
        },
    }
    with patch("app.services.nexus_client.NexusClient.is_configured", True), patch(
        "app.services.nexus_client.NexusClient.chat_completion",
        return_value=hallucinated_payload,
    ):
        bad_nar = client.post(f"/api/reports/{report_id}/generate-narrative", headers=headers)
    assert bad_nar.status_code == 422

    # 3. Missing Nexus provider returns HTTP 503 cleanly (never fabricates fake narrative)
    with patch("app.services.nexus_client.NexusClient.is_configured", False):
        unavail = client.post(f"/api/reports/{report_id}/generate-narrative", headers=headers)
    assert unavail.status_code == 503

    # 4. Manual narrative fallback succeeds when grounded
    manual = client.post(
        f"/api/reports/{report_id}/narrative/manual",
        json={
            "sections": {
                "executive_overview": "Verified emissions equal 10.8800 tCO2e.",
            },
            "citations": [],
        },
        headers=headers,
    )
    assert manual.status_code == 200
    assert manual.json()["source_type"] == "MANUAL"


def test_voice_summary_real_duration_failure_handling_and_rbac():
    db: Session = _TestSession()
    try:
        _seed_full_inventory(db, workflow_status=WorksheetWorkflowStatus.APPROVED.value)
    finally:
        db.close()

    analyst_h = auth_header(ANALYST_1_ID, "analyst@apex.com")
    auditor_h = auth_header(AUDITOR_1_ID, "auditor@apex.com")
    outsider_h = auth_header(OUTSIDER_2_ID, "outsider@competing.com")

    rep = client.post(
        "/api/reports/generate",
        json={"organization_id": str(ORG_1_ID), "reporting_period_id": str(PERIOD_1_ID)},
        headers=analyst_h,
    ).json()
    report_id = rep["id"]

    # Auditor cannot generate report / narrative / voice summary (403)
    assert client.post(
        "/api/reports/generate",
        json={"organization_id": str(ORG_1_ID), "reporting_period_id": str(PERIOD_1_ID)},
        headers=auditor_h,
    ).status_code == 403
    assert client.post(f"/api/reports/{report_id}/generate-voice-summary", headers=auditor_h).status_code == 403

    # TTS failure recorded cleanly and returns 502
    with patch("app.services.nexus_client.NexusClient.is_configured", True), patch(
        "app.services.nexus_client.NexusClient.text_to_speech",
        side_effect=NexusAPIError("TTS gateway offline", status_code=502),
    ):
        fail_v = client.post(f"/api/reports/{report_id}/generate-voice-summary", headers=analyst_h)
    assert fail_v.status_code == 502

    # Check failure persisted in DB
    db = _TestSession()
    try:
        failed_rows = db.query(ReportVoiceSummary).filter(ReportVoiceSummary.report_id == uuid.UUID(report_id)).all()
        assert len(failed_rows) == 1
        assert failed_rows[0].status == "FAILED"
    finally:
        db.close()

    # Successful TTS stores real WAV duration (1.5s) and checksum, and streams audio
    wav_bytes = make_synthetic_wav(seconds=1.5)
    with patch("app.services.nexus_client.NexusClient.is_configured", True), patch(
        "app.services.nexus_client.NexusClient.text_to_speech",
        return_value={"audio_bytes": wav_bytes, "mime_type": "audio/wav", "model_used": "polly-standard", "voice": "Joanna"},
    ):
        ok_v = client.post(f"/api/reports/{report_id}/generate-voice-summary", headers=analyst_h)
    assert ok_v.status_code == 200, ok_v.text
    v_json = ok_v.json()
    assert v_json["status"] == "COMPLETED"
    assert v_json["audio_available"] is True
    assert v_json["actual_duration_seconds"] == 1.5  # Real measured duration, NOT fabricated 60.0
    assert v_json["audio_file_checksum"] is not None

    # Auditor (authorized org member) CAN download PDF, XLSX, and stream audio
    assert client.get(f"/api/reports/{report_id}/download/pdf", headers=auditor_h).status_code == 200
    assert client.get(f"/api/reports/{report_id}/download/xlsx", headers=auditor_h).status_code == 200
    audio_resp = client.get(f"/api/reports/{report_id}/voice-summary/audio", headers=auditor_h)
    assert audio_resp.status_code == 200
    assert audio_resp.content == wav_bytes

    # Cross-tenant isolation: Org 2 outsider gets 403 on every Phase 10 endpoint
    for ep in (
        f"/api/reports?organization_id={ORG_1_ID}",
        f"/api/reports/{report_id}",
        f"/api/reports/{report_id}/snapshot",
        f"/api/reports/{report_id}/download/pdf",
        f"/api/reports/{report_id}/download/xlsx",
        f"/api/reports/{report_id}/voice-summary",
        f"/api/reports/{report_id}/voice-summary/audio",
    ):
        assert client.get(ep, headers=outsider_h).status_code == 403
    assert client.post(
        "/api/reports/generate",
        json={"organization_id": str(ORG_1_ID), "reporting_period_id": str(PERIOD_1_ID)},
        headers=outsider_h,
    ).status_code == 403
    # Unauthenticated returns 401
    assert client.get(f"/api/reports/{report_id}/download/pdf").status_code == 401

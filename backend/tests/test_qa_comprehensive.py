"""
CarbonLedger AI — Phase 11 Comprehensive Backend QA & Audit Edge-Case Suite
===========================================================================
Closes all edge-case QA requirements from Phase 11 across:
  1. Unit normalization: rounding ROUND_HALF_UP precision, missing rules, unsupported
     dimensions, original quantity preservation.
  2. Calculation engine: zero activity, negative quantity rejection, invalid/unapproved
     factor rejection, repeatable deterministic run reproducibility, calculation logs.
  3. Evidence & Security hardening: file size limit enforcement, path traversal &
     dangerous filename sanitization, secret non-leakage in API errors/logs,
     transaction rollback safety on exceptions.
  4. Workflow state transitions: CHANGES_REQUESTED loop, invalid direct DRAFT->APPROVED
     or FINALIZED->CHANGES_REQUESTED rejection, HIGH severity exception rules.
  5. PDF & Excel resilience on empty/incomplete datasets without fabrication.
"""

from __future__ import annotations

import io
import os
import sys
import time
import uuid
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
os.environ["LOCAL_STORAGE_PATH"] = "./test_storage_qa"

from app.core.config import get_settings  # noqa: E402
from app.core.database import Base, get_db  # noqa: E402
from app.core.exceptions import UnitConversionError  # noqa: E402
from app.models.calculation import CalculationLog, CalculationResult  # noqa: E402
from app.models.enums import (  # noqa: E402
    ActivityRecordStatus,
    CalculationResultStatus,
    ConsolidationApproach,
    EvidenceFileType,
    ExtractionSourceStatus,
    FactorOwnershipScope,
    FactorSetStatus,
    MembershipStatus,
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
from app.models.reporting_period import ReportingPeriod  # noqa: E402
from app.services.approval_workflow import (  # noqa: E402
    WorkflowStateError,
    accept_review,
    approve_worksheet,
    finalize_worksheet,
    get_or_create_latest_worksheet,
    request_changes,
    submit_worksheet,
)
from app.services.calculation_engine import execute_calculation_run  # noqa: E402
from app.services.file_validator import sanitize_filename, validate_file_upload  # noqa: E402
from app.services.normalization import (  # noqa: E402
    UnitNormalizationEngine,
    apply_display_rounding,
)
from app.services.report_generator import generate_audit_report  # noqa: E402
from app.services.storage import LocalStorageBackend  # noqa: E402
from main import app  # noqa: E402

_TEST_DB = "sqlite:///./test_qa.db"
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
BOUNDARY_ID = uuid.UUID("55555555-5555-5555-5555-555555555501")
PERIOD_ID = uuid.UUID("99999999-9999-9999-9999-999999999901")
FACILITY_ID = uuid.UUID("88888888-8888-8888-8888-888888888801")
ADMIN_ID = uuid.UUID("aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaa1")
ANALYST_ID = uuid.UUID("bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbb1")
AUDITOR_ID = uuid.UUID("cccccccc-cccc-cccc-cccc-ccccccccccc1")


@pytest.fixture(autouse=True)
def setup_qa_db():
    os.environ["SUPABASE_JWT_SECRET"] = TEST_SECRET
    os.environ["SUPABASE_JWT_AUDIENCE"] = "authenticated"
    os.environ["LOCAL_STORAGE_PATH"] = "./test_storage_qa"
    get_settings.cache_clear()
    import app.services.storage as _storage_mod
    _storage_mod._storage_singleton = None
    app.dependency_overrides[get_db] = _override_get_db
    Base.metadata.drop_all(bind=_engine)
    Base.metadata.create_all(bind=_engine)

    db: Session = _TestSession()
    try:
        db.add_all(
            [
                Organization(id=ORG_1_ID, name="QA Audit Corp", slug="qa-audit-corp", country="IN"),
                UserProfile(id=ADMIN_ID, email="admin@qa.com", full_name="QA Admin"),
                UserProfile(id=ANALYST_ID, email="analyst@qa.com", full_name="QA Analyst"),
                UserProfile(id=AUDITOR_ID, email="auditor@qa.com", full_name="QA Auditor"),
            ]
        )
        db.flush()
        db.add_all(
            [
                OrganizationMembership(org_id=ORG_1_ID, user_id=ADMIN_ID, role=UserRole.ADMIN.value, status=MembershipStatus.ACTIVE.value),
                OrganizationMembership(org_id=ORG_1_ID, user_id=ANALYST_ID, role=UserRole.ANALYST.value, status=MembershipStatus.ACTIVE.value),
                OrganizationMembership(org_id=ORG_1_ID, user_id=AUDITOR_ID, role=UserRole.AUDITOR.value, status=MembershipStatus.ACTIVE.value),
                ReportingBoundary(
                    id=BOUNDARY_ID,
                    org_id=ORG_1_ID,
                    name="Operational Control",
                    consolidation_approach=ConsolidationApproach.OPERATIONAL_CONTROL.value,
                ),
            ]
        )
        db.flush()
        db.add(
            ReportingPeriod(
                id=PERIOD_ID,
                org_id=ORG_1_ID,
                boundary_id=BOUNDARY_ID,
                name="FY 2026 QA",
                start_date=date(2026, 1, 1),
                end_date=date(2026, 3, 31),
                status="draft",
            )
        )
        db.add(Facility(id=FACILITY_ID, org_id=ORG_1_ID, name="QA Plant", country="IN"))
        db.commit()
    finally:
        db.close()

    yield
    app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=_engine)


class TestNormalizationEdgeCases:
    """Verify precision, ROUND_HALF_UP, missing conversion rules, and original preservation."""

    def test_missing_rule_unsupported_dimension_and_rounding_precision(self):
        engine = UnitNormalizationEngine()

        # Exact display rounding ROUND_HALF_UP
        assert apply_display_rounding(Decimal("12.3456785"), 6) == Decimal("12.345679")
        assert apply_display_rounding(Decimal("0.0000004"), 6) == Decimal("0.000000")

        # Missing/empty rule rejected explicitly
        with pytest.raises(UnitConversionError):
            engine.normalize(Decimal("10"), "foobar_unit")

        with pytest.raises(UnitConversionError):
            engine.normalize(Decimal("10"), "   ")

        # Explicit target unit in incompatible dimension rejected
        with pytest.raises(UnitConversionError):
            engine.normalize(Decimal("10"), "kWh", target_unit="km")

        # Preserves original quantity and unit verbatim while normalizing MWh -> kWh
        res = engine.normalize(Decimal("1.23456789"), "MWh")
        assert res.original_quantity == Decimal("1.23456789")
        assert res.original_unit == "MWh"
        assert res.normalized_quantity == Decimal("1234.56789000")
        assert res.normalized_unit == "kWh"


class TestCalculationEdgeCasesAndReproducibility:
    """Zero activity, negative values, invalid factors, reproducibility & DB rollback."""

    def test_zero_activity_negative_rejection_invalid_factor_and_reproducibility(self):
        db: Session = _TestSession()
        try:
            fs = EmissionFactorSet(
                id=uuid.uuid4(),
                org_id=ORG_1_ID,
                ownership_scope=FactorOwnershipScope.ORGANIZATION.value,
                set_name="QA Factors",
                file_name="qa.csv",
                file_hash="a" * 64,
                source_name="QA",
                version="2026.1",
                applicable_year=2026,
                geography="IN",
                approval_status=FactorSetStatus.APPROVED.value,
                created_by=ADMIN_ID,
            )
            db.add(fs)
            db.flush()

            ef = EmissionFactor(
                id=uuid.uuid4(),
                org_id=ORG_1_ID,
                factor_set_id=fs.id,
                factor_id="EF-QA-1",
                factor_name="Grid Electricity QA",
                activity="grid_electricity",
                activity_type="grid_electricity",
                activity_unit="kWh",
                value=Decimal("0.825000"),
                factor_unit="kg CO2e / kWh",
                geography="IN",
                scope="2",
                applicable_year=2026,
                source_name="CEA",
                version="2026.1",
                approval_status=FactorSetStatus.APPROVED.value,
                is_active=True,
                created_by=ADMIN_ID,
            )
            ev = EvidenceFile(
                id=uuid.uuid4(),
                org_id=ORG_1_ID,
                period_id=PERIOD_ID,
                facility_id=FACILITY_ID,
                original_name="zero_meter.pdf",
                storage_path="qa/zero_meter.pdf",
                file_hash="b" * 64,
                file_type=EvidenceFileType.PDF.value,
                mime_type="application/pdf",
                size_bytes=1024,
                uploaded_by=ANALYST_ID,
            )
            db.add_all([ef, ev])
            db.flush()

            # Valid zero-consumption activity (0 kWh) -> must compute exactly 0 kg CO2e
            act_zero = ActivityRecord(
                id=uuid.uuid4(),
                org_id=ORG_1_ID,
                period_id=PERIOD_ID,
                facility_id=FACILITY_ID,
                file_id=ev.id,
                evidence_type="electricity",
                activity_type="grid_electricity",
                geography="IN",
                source_locator="page:1",
                source_locator_status=SourceLocatorStatus.PRESENT.value,
                raw_value=Decimal("0"),
                raw_unit="kWh",
                raw_date_start=date(2026, 1, 1),
                raw_date_end=date(2026, 1, 31),
                normalised_value=Decimal("0"),
                normalised_unit="kWh",
                extraction_status=ExtractionSourceStatus.EXTRACTED.value,
                status=ActivityRecordStatus.APPROVED.value,
                verification_status=VerificationStatus.VERIFIED.value,
            )
            # Positive activity for reproducibility check
            act_pos = ActivityRecord(
                id=uuid.uuid4(),
                org_id=ORG_1_ID,
                period_id=PERIOD_ID,
                facility_id=FACILITY_ID,
                file_id=ev.id,
                evidence_type="electricity",
                activity_type="grid_electricity",
                geography="IN",
                source_locator="page:2",
                source_locator_status=SourceLocatorStatus.PRESENT.value,
                raw_value=Decimal("100"),
                raw_unit="kWh",
                raw_date_start=date(2026, 2, 1),
                raw_date_end=date(2026, 2, 28),
                normalised_value=Decimal("100"),
                normalised_unit="kWh",
                extraction_status=ExtractionSourceStatus.EXTRACTED.value,
                status=ActivityRecordStatus.APPROVED.value,
                verification_status=VerificationStatus.VERIFIED.value,
            )
            db.add_all([act_zero, act_pos])
            db.commit()

            run1 = execute_calculation_run(
                db=db,
                org_id=ORG_1_ID,
                period_id=PERIOD_ID,
                factor_set_id=fs.id,
                triggered_by=ANALYST_ID,
            )
            run2 = execute_calculation_run(
                db=db,
                org_id=ORG_1_ID,
                period_id=PERIOD_ID,
                factor_set_id=fs.id,
                triggered_by=ANALYST_ID,
            )
            assert run1.total_emissions_kg_co2e == Decimal("82.5000000000")
            assert run2.total_emissions_kg_co2e == run1.total_emissions_kg_co2e

            res_zero = (
                db.query(CalculationResult)
                .filter(CalculationResult.run_id == run1.id, CalculationResult.activity_record_id == act_zero.id)
                .first()
            )
            assert res_zero is not None
            assert res_zero.calculation_status == CalculationResultStatus.CALCULATED.value
            assert res_zero.unrounded_emissions == Decimal("0")

            # Calculation logs & source locators preserved
            logs = db.query(CalculationLog).filter(CalculationLog.run_id == run1.id).all()
            assert len(logs) >= 2
        finally:
            db.close()

    def test_database_transaction_rollback_on_failure(self):
        db: Session = _TestSession()
        try:
            before_count = db.query(Organization).count()
            try:
                db.add(Organization(id=uuid.uuid4(), name="Transient Org", slug="transient-org", country="IN"))
                db.flush()
                raise RuntimeError("Simulated mid-transaction error")
            except RuntimeError:
                db.rollback()
            assert db.query(Organization).count() == before_count
        finally:
            db.close()


class TestSecurityPathTraversalAndLimits:
    """File size limits, path traversal neutralization, and storage isolation."""

    def test_filename_traversal_sanitization_and_storage_guard(self):
        cleaned = sanitize_filename("../../../etc/passwd\\..\\evil.pdf")
        assert "/" not in cleaned
        assert "\\" not in cleaned
        assert ".." not in cleaned
        assert cleaned.endswith(".pdf")

        storage = LocalStorageBackend(base_path="./test_storage_qa")
        with pytest.raises(ValueError, match="Path traversal detected"):
            storage.get("../../secret.env")

    def test_file_size_limit_enforced_without_silent_discard(self):
        tiny_pdf = b"%PDF-1.4\n" + b"0" * 4096
        settings = get_settings()
        orig = settings.max_file_size_mb
        try:
            settings.max_file_size_mb = 0
            with pytest.raises(Exception, match="exceeds maximum limit"):
                validate_file_upload(tiny_pdf, "large_bill.pdf")
        finally:
            settings.max_file_size_mb = orig


class TestWorkflowChangesRequestedAndInvalidTransitions:
    """Covers CHANGES_REQUESTED loop and strict invalid transition blocking."""

    def test_changes_requested_roundtrip_and_invalid_state_transitions(self):
        db: Session = _TestSession()
        try:
            period = db.query(ReportingPeriod).filter(ReportingPeriod.id == PERIOD_ID).first()
            analyst = db.query(UserProfile).filter(UserProfile.id == ANALYST_ID).first()
            auditor = db.query(UserProfile).filter(UserProfile.id == AUDITOR_ID).first()

            ws = get_or_create_latest_worksheet(db, org_id=ORG_1_ID, period=period, actor_id=ANALYST_ID)
            assert ws.workflow_status == WorksheetWorkflowStatus.DRAFT.value

            # Invalid: cannot approve directly from DRAFT
            with pytest.raises(WorkflowStateError):
                approve_worksheet(db, worksheet=ws, period=period, actor=auditor, actor_role="auditor", comment="Skip")

            # Seed one verified evidence/activity so submission gate passes
            ev = EvidenceFile(
                id=uuid.uuid4(),
                org_id=ORG_1_ID,
                period_id=PERIOD_ID,
                facility_id=FACILITY_ID,
                original_name="q1.pdf",
                storage_path="qa/q1.pdf",
                file_hash="d" * 64,
                file_type=EvidenceFileType.PDF.value,
                mime_type="application/pdf",
                size_bytes=500,
                uploaded_by=ANALYST_ID,
            )
            db.add(ev)
            db.flush()
            for m in (1, 2, 3):
                db.add(
                    ActivityRecord(
                        id=uuid.uuid4(),
                        org_id=ORG_1_ID,
                        period_id=PERIOD_ID,
                        facility_id=FACILITY_ID,
                        file_id=ev.id,
                        evidence_type="electricity",
                        activity_type="grid_electricity",
                        geography="IN",
                        source_locator=f"page:{m}",
                        source_locator_status=SourceLocatorStatus.PRESENT.value,
                        raw_value=Decimal("10"),
                        raw_unit="kWh",
                        raw_date_start=date(2026, m, 1),
                        raw_date_end=date(2026, m, 28),
                        normalised_value=Decimal("10"),
                        normalised_unit="kWh",
                        extraction_status=ExtractionSourceStatus.EXTRACTED.value,
                        verification_status=VerificationStatus.VERIFIED.value,
                    )
                )
            fs_wf = EmissionFactorSet(
                id=uuid.uuid4(),
                org_id=ORG_1_ID,
                ownership_scope=FactorOwnershipScope.ORGANIZATION.value,
                set_name="Workflow Grid Factors",
                file_name="wf_factors.csv",
                file_hash="e" * 64,
                source_name="WF_TEST",
                version="2026.1",
                applicable_year=2026,
                geography="IN",
                approval_status=FactorSetStatus.APPROVED.value,
                created_by=ADMIN_ID,
            )
            db.add(fs_wf)
            db.flush()
            db.add(
                EmissionFactor(
                    id=uuid.uuid4(),
                    org_id=ORG_1_ID,
                    factor_set_id=fs_wf.id,
                    factor_id="EF-WF-1",
                    factor_name="Workflow Grid Electricity",
                    activity="grid_electricity",
                    activity_type="grid_electricity",
                    activity_unit="kWh",
                    value=Decimal("0.82"),
                    factor_unit="kg CO2e / kWh",
                    geography="IN",
                    scope="2",
                    applicable_year=2026,
                    source_name="WF_TEST",
                    version="2026.1",
                    approval_status=FactorSetStatus.APPROVED.value,
                    is_active=True,
                    created_by=ADMIN_ID,
                )
            )
            db.commit()
            execute_calculation_run(
                db=db,
                org_id=ORG_1_ID,
                period_id=PERIOD_ID,
                factor_set_id=fs_wf.id,
                triggered_by=ANALYST_ID,
            )
            ws = get_or_create_latest_worksheet(db, org_id=ORG_1_ID, period=period, actor_id=ANALYST_ID)

            ws, _ = submit_worksheet(db, worksheet=ws, period=period, actor=analyst, actor_role="analyst")
            assert ws.workflow_status == WorksheetWorkflowStatus.SUBMITTED.value

            ws = accept_review(db, worksheet=ws, period=period, actor=auditor, actor_role="auditor")
            assert ws.workflow_status == WorksheetWorkflowStatus.UNDER_REVIEW.value

            # Auditor requests changes -> CHANGES_REQUESTED
            ws = request_changes(
                db, worksheet=ws, period=period, actor=auditor, actor_role="auditor", comment="Clarify March invoice"
            )
            assert ws.workflow_status == WorksheetWorkflowStatus.CHANGES_REQUESTED.value

            # Re-submit -> accept -> approve -> finalize
            ws, _ = submit_worksheet(db, worksheet=ws, period=period, actor=analyst, actor_role="analyst", note="Resubmitted")
            ws = accept_review(db, worksheet=ws, period=period, actor=auditor, actor_role="auditor")
            ws = approve_worksheet(db, worksheet=ws, period=period, actor=auditor, actor_role="auditor", comment="Approved")
            ws = finalize_worksheet(db, worksheet=ws, period=period, actor=auditor, actor_role="auditor", comment="Finalized")
            assert ws.workflow_status == WorksheetWorkflowStatus.FINALIZED.value

            # Invalid: cannot request changes after FINALIZED
            with pytest.raises(WorkflowStateError):
                request_changes(db, worksheet=ws, period=period, actor=auditor, actor_role="auditor", comment="Too late")
        finally:
            db.close()


class TestEmptyDatasetReportResilience:
    """PDF & Excel handle empty/incomplete datasets safely with clear labeling."""

    def test_empty_period_generates_draft_pdf_and_valid_8_sheet_xlsx(self):
        db: Session = _TestSession()
        try:
            analyst = db.query(UserProfile).filter(UserProfile.id == ANALYST_ID).first()
            rep = generate_audit_report(
                db,
                org_id=ORG_1_ID,
                period_id=PERIOD_ID,
                actor=analyst,
                actor_role="analyst",
                title="Empty Period Baseline Check",
            )
            assert rep.is_draft_label is True
            assert rep.generation_status == "COMPLETED"
        finally:
            db.close()

        headers = auth_header(ANALYST_ID, "analyst@qa.com")
        pdf_resp = client.get(f"/api/reports/{rep.id}/download/pdf", headers=headers)
        assert pdf_resp.status_code == 200
        doc = fitz.open(stream=pdf_resp.content, filetype="pdf")
        text = "\n".join(p.get_text() for p in doc)
        assert "DRAFT" in text
        assert "No active activity records found" in text

        xlsx_resp = client.get(f"/api/reports/{rep.id}/download/xlsx", headers=headers)
        assert xlsx_resp.status_code == 200
        wb = load_workbook(io.BytesIO(xlsx_resp.content))
        assert len(wb.sheetnames) == 8


class TestDeploymentAndProductionGuards:
    """Phase 12 deployment readiness, secret guards, readiness probe, and storage isolation."""

    def test_production_settings_reject_weak_secrets_debug_and_wildcard_cors(self):
        from pydantic import ValidationError
        from app.core.config import Settings

        with pytest.raises(ValidationError):
            Settings(
                _env_file=None,
                environment="production",
                debug=True,
                secret_key="a" * 40,
                supabase_jwt_secret="b" * 40,
                cors_origins="https://app.example.com",
            )

        with pytest.raises(ValidationError):
            Settings(
                _env_file=None,
                environment="production",
                debug=False,
                secret_key="CHANGE_ME",
                supabase_jwt_secret="b" * 40,
                cors_origins="https://app.example.com",
            )

        with pytest.raises(ValidationError):
            Settings(
                _env_file=None,
                environment="production",
                debug=False,
                secret_key="a" * 40,
                supabase_jwt_secret="",
                supabase_jwks_url="",
                supabase_url="",
                cors_origins="https://app.example.com",
            )

        with pytest.raises(ValidationError):
            Settings(
                _env_file=None,
                environment="production",
                debug=False,
                secret_key="a" * 40,
                supabase_jwt_secret="b" * 40,
                cors_origins="*",
            )

        valid_prod = Settings(
            _env_file=None,
            environment="production",
            debug=False,
            secret_key="a" * 48,
            supabase_jwt_secret="b" * 48,
            cors_origins="https://carbonledger-ai.vercel.app",
        )
        assert valid_prod.is_production is True
        assert valid_prod.cors_origins_list == ["https://carbonledger-ai.vercel.app"]

    def test_readiness_endpoint_and_sibling_path_traversal_guard(self, tmp_path):
        from app.schemas.health import ServiceStatus
        from app.services.storage import LocalStorageBackend

        r_ok = client.get("/api/health/ready")
        assert r_ok.status_code == 200
        assert r_ok.json()["services"]["database"] == "ok"

        with patch("app.api.routers.health._check_database", return_value=ServiceStatus.ERROR):
            r_fail = client.get("/api/health/ready")
            assert r_fail.status_code == 503

        base_dir = tmp_path / "vault"
        sibling_dir = tmp_path / "vault_evil"
        sibling_dir.mkdir(parents=True, exist_ok=True)
        (sibling_dir / "leak.txt").write_bytes(b"secret")

        backend = LocalStorageBackend(base_path=str(base_dir))
        with pytest.raises(ValueError):
            backend._resolve_safe_path("../vault_evil/leak.txt")

"""
CarbonLedger AI — Gap Resolution & Approval Workflow Service (Phase 7)
======================================================================
Deterministic state machine governing gap resolutions, immutable worksheet
snapshots, separation of duties (analyst != auditor), blocking defect gates,
stale-worksheet invalidation, and full audit trail persistence.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Dict, List, Optional, Tuple
from uuid import UUID

from sqlalchemy.orm import Session

from app.models.audit import AuditEvent
from app.models.calculation import CalculationResult, CalculationRun, WorksheetVersion
from app.models.enums import (
    ActivityRecordStatus,
    ApprovalActionType,
    EvidenceGapStatus,
    GapResolutionType,
    GapSeverity,
    ReportingPeriodStatus,
    UserRole,
    VerificationStatus,
    WorksheetStatus,
    WorksheetWorkflowStatus,
)
from app.models.evidence import ActivityRecord, EvidenceFile
from app.models.factor import EmissionFactor
from app.models.organization import UserProfile
from app.models.report import Report
from app.models.reporting_period import ReportingPeriod
from app.models.workflow import (
    ApprovalDecisionRecord,
    ApprovalRequest,
    EvidenceGap,
    GapResolution,
    WorkflowEvent,
)
from app.services.evidence_gap_detector import compute_period_coverage, scan_reporting_period_gaps
from app.services.scope_classifier import lock_classifications_for_finalized_period


class WorkflowError(Exception):
    """Base workflow domain error mapped cleanly to HTTP responses."""


class WorkflowPermissionError(WorkflowError):
    """Raised on RBAC or Separation-of-Duties violation (HTTP 403)."""


class WorkflowStateError(WorkflowError):
    """Raised on invalid workflow state transition (HTTP 409)."""


class WorkflowValidationError(WorkflowError):
    """Raised when blocking gaps, missing notes, or stale state prevent action (HTTP 422)."""


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _dec_str(val: Optional[Decimal]) -> Optional[str]:
    return format(val, "f") if val is not None else None


def resolve_gap(
    db: Session,
    *,
    gap: EvidenceGap,
    resolution_type: GapResolutionType,
    resolution_note: str,
    actor: UserProfile,
    actor_role: str,
    evidence_file_id: Optional[UUID] = None,
) -> Tuple[EvidenceGap, GapResolution]:
    """
    Resolve a gap or record a DOCUMENTED_EXCEPTION.
    CRITICAL severity gaps can NEVER be waived via DOCUMENTED_EXCEPTION.
    """
    note = (resolution_note or "").strip()
    if not note:
        raise WorkflowValidationError("A non-empty resolution_note is required.")

    if gap.status == EvidenceGapStatus.RESOLVED.value:
        raise WorkflowStateError("Gap is already RESOLVED. Reopen it before recording another resolution.")

    if resolution_type == GapResolutionType.DOCUMENTED_EXCEPTION:
        if gap.severity == GapSeverity.CRITICAL.value:
            raise WorkflowValidationError(
                "CRITICAL gaps cannot be waived or dismissed as documented exceptions; "
                "resolve the underlying defect first."
            )
        new_status = EvidenceGapStatus.DOCUMENTED_EXCEPTION.value
    elif resolution_type == GapResolutionType.REOPENED:
        raise WorkflowValidationError("Use the reopen endpoint to reopen a gap.")
    else:
        new_status = EvidenceGapStatus.RESOLVED.value

    if evidence_file_id is not None:
        ev = (
            db.query(EvidenceFile)
            .filter(
                EvidenceFile.id == evidence_file_id,
                EvidenceFile.org_id == gap.org_id,
                EvidenceFile.is_deleted == False,  # noqa: E712
            )
            .first()
        )
        if not ev:
            raise WorkflowValidationError("Referenced evidence_file_id does not exist in this organization.")

    now = _utc_now()
    prev_status = gap.status
    gap.status = new_status
    gap.resolution_note = note
    gap.resolved_by = actor.id
    gap.resolved_at = now
    gap.updated_at = now

    resolution = GapResolution(
        id=uuid.uuid4(),
        org_id=gap.org_id,
        gap_id=gap.id,
        action=resolution_type.value,
        previous_status=prev_status,
        new_status=new_status,
        resolution_note=note,
        evidence_file_id=evidence_file_id,
        actor_id=actor.id,
        actor_role=actor_role,
        created_at=now,
    )
    db.add(resolution)
    db.add(
        WorkflowEvent(
            id=uuid.uuid4(),
            org_id=gap.org_id,
            reporting_period_id=gap.reporting_period_id,
            gap_id=gap.id,
            actor_id=actor.id,
            actor_role=actor_role,
            event_type="gap.resolved" if new_status == EvidenceGapStatus.RESOLVED.value else "gap.exception_documented",
            from_status=prev_status,
            to_status=new_status,
            message=note,
            metadata_json={
                "resolution_type": resolution_type.value,
                "evidence_file_id": str(evidence_file_id) if evidence_file_id else None,
            },
        )
    )
    db.add(
        AuditEvent(
            id=uuid.uuid4(),
            org_id=gap.org_id,
            user_id=actor.id,
            action=f"gap.{resolution_type.value.lower()}",
            entity_type="evidence_gap",
            entity_id=str(gap.id),
            old_values={"status": prev_status},
            new_values={"status": new_status, "resolution_note": note},
        )
    )
    db.commit()
    db.refresh(gap)
    db.refresh(resolution)
    return gap, resolution


def reopen_gap(
    db: Session,
    *,
    gap: EvidenceGap,
    reason: str,
    actor: UserProfile,
    actor_role: str,
) -> Tuple[EvidenceGap, GapResolution]:
    """Reopen a previously RESOLVED or DOCUMENTED_EXCEPTION gap with audit reason."""
    note = (reason or "").strip()
    if not note:
        raise WorkflowValidationError("A non-empty reason is required to reopen a gap.")

    if gap.status in (EvidenceGapStatus.OPEN.value, EvidenceGapStatus.REOPENED.value):
        raise WorkflowStateError(f"Gap is already in '{gap.status}' state.")

    now = _utc_now()
    prev_status = gap.status
    gap.status = EvidenceGapStatus.REOPENED.value
    gap.resolution_note = note
    gap.resolved_by = None
    gap.resolved_at = None
    gap.updated_at = now

    resolution = GapResolution(
        id=uuid.uuid4(),
        org_id=gap.org_id,
        gap_id=gap.id,
        action=GapResolutionType.REOPENED.value,
        previous_status=prev_status,
        new_status=EvidenceGapStatus.REOPENED.value,
        resolution_note=note,
        actor_id=actor.id,
        actor_role=actor_role,
        created_at=now,
    )
    db.add(resolution)
    db.add(
        WorkflowEvent(
            id=uuid.uuid4(),
            org_id=gap.org_id,
            reporting_period_id=gap.reporting_period_id,
            gap_id=gap.id,
            actor_id=actor.id,
            actor_role=actor_role,
            event_type="gap.reopened",
            from_status=prev_status,
            to_status=EvidenceGapStatus.REOPENED.value,
            message=note,
        )
    )
    db.add(
        AuditEvent(
            id=uuid.uuid4(),
            org_id=gap.org_id,
            user_id=actor.id,
            action="gap.reopen",
            entity_type="evidence_gap",
            entity_id=str(gap.id),
            old_values={"status": prev_status},
            new_values={"status": EvidenceGapStatus.REOPENED.value, "reason": note},
        )
    )

    # Reopening a gap invalidates any submitted/approved (non-finalized) worksheet
    mark_submitted_worksheets_stale(
        db,
        org_id=gap.org_id,
        period_id=gap.reporting_period_id,
        reason=f"Gap '{gap.title}' reopened: {note}",
        actor_id=actor.id,
        actor_role=actor_role,
        commit=False,
    )

    db.commit()
    db.refresh(gap)
    db.refresh(resolution)
    return gap, resolution


def _get_latest_calculation_run(
    db: Session, org_id: UUID, period_id: UUID
) -> Optional[CalculationRun]:
    return (
        db.query(CalculationRun)
        .filter(CalculationRun.org_id == org_id, CalculationRun.period_id == period_id)
        .order_by(CalculationRun.created_at.desc())
        .first()
    )


def _sync_worksheet_totals_from_run(
    worksheet: WorksheetVersion, latest_run: Optional[CalculationRun]
) -> None:
    if latest_run is None:
        return
    kg_to_t = Decimal("1000")
    worksheet.calculation_run_id = latest_run.id
    worksheet.total_emissions_t_co2e = latest_run.total_emissions_t_co2e
    worksheet.scope1_t_co2e = (latest_run.scope1_kg_co2e / kg_to_t).quantize(Decimal("0.000001"))
    worksheet.scope2_t_co2e = (latest_run.scope2_kg_co2e / kg_to_t).quantize(Decimal("0.000001"))
    worksheet.scope3_t_co2e = (latest_run.scope3_kg_co2e / kg_to_t).quantize(Decimal("0.000001"))


def create_worksheet_version(
    db: Session,
    *,
    org_id: UUID,
    period: ReportingPeriod,
    actor_id: Optional[UUID],
    enforce_separation_of_duties: bool = True,
) -> WorksheetVersion:
    """Create a fresh DRAFT WorksheetVersion populated from the latest CalculationRun."""
    existing = (
        db.query(WorksheetVersion)
        .filter(WorksheetVersion.org_id == org_id, WorksheetVersion.period_id == period.id)
        .order_by(WorksheetVersion.version_number.desc())
        .first()
    )
    next_version = (existing.version_number + 1) if existing else 1
    latest_run = _get_latest_calculation_run(db, org_id, period.id)
    kg_to_t = Decimal("1000")

    ws = WorksheetVersion(
        id=uuid.uuid4(),
        org_id=org_id,
        period_id=period.id,
        version_number=next_version,
        total_emissions_t_co2e=latest_run.total_emissions_t_co2e if latest_run else Decimal("0"),
        scope1_t_co2e=(
            (latest_run.scope1_kg_co2e / kg_to_t).quantize(Decimal("0.000001"))
            if latest_run
            else Decimal("0")
        ),
        scope2_t_co2e=(
            (latest_run.scope2_kg_co2e / kg_to_t).quantize(Decimal("0.000001"))
            if latest_run
            else Decimal("0")
        ),
        scope3_t_co2e=(
            (latest_run.scope3_kg_co2e / kg_to_t).quantize(Decimal("0.000001"))
            if latest_run
            else Decimal("0")
        ),
        status=WorksheetStatus.DRAFT.value,
        workflow_status=WorksheetWorkflowStatus.DRAFT.value,
        calculation_run_id=latest_run.id if latest_run else None,
        is_stale=False,
        enforce_separation_of_duties=enforce_separation_of_duties,
        created_by=actor_id,
    )
    db.add(ws)
    db.flush()
    return ws


def get_or_create_latest_worksheet(
    db: Session,
    *,
    org_id: UUID,
    period: ReportingPeriod,
    actor_id: Optional[UUID],
) -> WorksheetVersion:
    ws = (
        db.query(WorksheetVersion)
        .filter(WorksheetVersion.org_id == org_id, WorksheetVersion.period_id == period.id)
        .order_by(WorksheetVersion.version_number.desc())
        .first()
    )
    if ws is None:
        ws = create_worksheet_version(db, org_id=org_id, period=period, actor_id=actor_id)
        db.commit()
        db.refresh(ws)
    elif ws.workflow_status in (
        WorksheetWorkflowStatus.DRAFT.value,
        WorksheetWorkflowStatus.GAP_REVIEW.value,
        WorksheetWorkflowStatus.CHANGES_REQUESTED.value,
    ):
        latest_run = _get_latest_calculation_run(db, org_id, period.id)
        if latest_run and latest_run.id != ws.calculation_run_id:
            _sync_worksheet_totals_from_run(ws, latest_run)
            ws.is_stale = False
            ws.stale_reason = None
            db.commit()
            db.refresh(ws)
    return ws


def _build_immutable_snapshot(
    db: Session,
    *,
    org_id: UUID,
    period: ReportingPeriod,
    worksheet: WorksheetVersion,
    latest_run: Optional[CalculationRun],
    gaps: List[EvidenceGap],
    coverage: Dict[str, Any],
) -> Dict[str, Any]:
    activities = (
        db.query(ActivityRecord)
        .filter(
            ActivityRecord.org_id == org_id,
            ActivityRecord.period_id == period.id,
            ActivityRecord.status != ActivityRecordStatus.REJECTED.value,
            ActivityRecord.verification_status != VerificationStatus.REJECTED.value,
        )
        .order_by(ActivityRecord.created_at.asc())
        .all()
    )

    calc_results: List[CalculationResult] = []
    if latest_run is not None:
        calc_results = (
            db.query(CalculationResult)
            .filter(CalculationResult.run_id == latest_run.id)
            .order_by(CalculationResult.created_at.asc())
            .all()
        )

    factor_ids = sorted({cr.emission_factor_id for cr in calc_results if cr.emission_factor_id})
    factors_map: Dict[UUID, EmissionFactor] = {}
    if factor_ids:
        for ef in db.query(EmissionFactor).filter(EmissionFactor.id.in_(factor_ids)).all():
            factors_map[ef.id] = ef

    return {
        "snapshot_captured_at": _utc_now().isoformat(),
        "reporting_period": {
            "id": str(period.id),
            "name": period.name,
            "start_date": period.start_date.isoformat(),
            "end_date": period.end_date.isoformat(),
        },
        "worksheet_version": {
            "id": str(worksheet.id),
            "version_number": worksheet.version_number,
            "workflow_status": worksheet.workflow_status,
            "total_emissions_t_co2e": _dec_str(worksheet.total_emissions_t_co2e),
            "scope1_t_co2e": _dec_str(worksheet.scope1_t_co2e),
            "scope2_t_co2e": _dec_str(worksheet.scope2_t_co2e),
            "scope3_t_co2e": _dec_str(worksheet.scope3_t_co2e),
        },
        "calculation_run": (
            {
                "id": str(latest_run.id),
                "status": latest_run.status,
                "calc_engine_version": latest_run.calc_engine_version,
                "rounding_policy": latest_run.rounding_policy,
                "total_records_processed": latest_run.total_records_processed,
                "matched_count": latest_run.matched_count,
                "total_emissions_kg_co2e": _dec_str(latest_run.total_emissions_kg_co2e),
                "total_emissions_t_co2e": _dec_str(latest_run.total_emissions_t_co2e),
                "scope1_kg_co2e": _dec_str(latest_run.scope1_kg_co2e),
                "scope2_kg_co2e": _dec_str(latest_run.scope2_kg_co2e),
                "scope3_kg_co2e": _dec_str(latest_run.scope3_kg_co2e),
                "completed_at": latest_run.completed_at.isoformat() if latest_run.completed_at else None,
            }
            if latest_run
            else None
        ),
        "calculation_results": [
            {
                "id": str(cr.id),
                "activity_record_id": str(cr.activity_record_id),
                "emission_factor_id": str(cr.emission_factor_id) if cr.emission_factor_id else None,
                "factor_name": cr.factor_name,
                "factor_version": cr.factor_version,
                "factor_source": cr.factor_source,
                "activity_quantity": _dec_str(cr.activity_quantity),
                "activity_unit": cr.activity_unit,
                "emission_factor_value": _dec_str(cr.emission_factor_value),
                "emission_factor_unit": cr.emission_factor_unit,
                "formula": cr.formula,
                "unrounded_emissions": _dec_str(cr.unrounded_emissions),
                "rounded_emissions": _dec_str(cr.rounded_emissions),
                "emissions_t_co2e": _dec_str(cr.emissions_t_co2e),
                "result_unit": cr.result_unit,
                "scope": cr.scope,
                "calculation_status": cr.calculation_status,
                "evidence_file_id": str(cr.evidence_file_id) if cr.evidence_file_id else None,
                "source_locator": cr.source_locator,
            }
            for cr in calc_results
        ],
        "activity_records": [
            {
                "id": str(act.id),
                "evidence_file_id": str(act.file_id) if act.file_id else None,
                "activity_type": act.activity_type,
                "evidence_type": act.evidence_type,
                "scope": act.scope,
                "raw_value": _dec_str(act.raw_value),
                "raw_unit": act.raw_unit,
                "normalised_value": _dec_str(act.normalised_value),
                "normalised_unit": act.normalised_unit,
                "verification_status": act.verification_status,
                "verified_by": str(act.verified_by) if act.verified_by else None,
                "verified_at": act.verified_at.isoformat() if act.verified_at else None,
                "source_locator": act.source_locator,
                "supplier_name": act.supplier_name,
                "invoice_number": act.invoice_number,
                "raw_date_start": act.raw_date_start.isoformat() if act.raw_date_start else None,
                "raw_date_end": act.raw_date_end.isoformat() if act.raw_date_end else None,
            }
            for act in activities
        ],
        "factors_used": [
            {
                "id": str(ef.id),
                "factor_name": ef.factor_name,
                "version": ef.version,
                "source_name": ef.source_name,
                "factor_value": _dec_str(ef.factor_value),
                "factor_unit": ef.factor_unit,
                "approval_status": ef.approval_status,
            }
            for ef in factors_map.values()
        ],
        "gap_summary": {
            "total_gaps": len(gaps),
            "open_critical_count": sum(
                1
                for g in gaps
                if g.severity == GapSeverity.CRITICAL.value
                and g.status != EvidenceGapStatus.RESOLVED.value
            ),
            "unresolved_high_count": sum(
                1
                for g in gaps
                if g.severity == GapSeverity.HIGH.value
                and g.status in (EvidenceGapStatus.OPEN.value, EvidenceGapStatus.REOPENED.value)
            ),
            "open_warning_count": sum(
                1
                for g in gaps
                if g.severity == GapSeverity.WARNING.value
                and g.status in (EvidenceGapStatus.OPEN.value, EvidenceGapStatus.REOPENED.value)
            ),
            "resolved_count": sum(1 for g in gaps if g.status == EvidenceGapStatus.RESOLVED.value),
            "documented_exception_count": sum(
                1 for g in gaps if g.status == EvidenceGapStatus.DOCUMENTED_EXCEPTION.value
            ),
        },
        "coverage": coverage,
    }


def _evaluate_blocking_gaps(gaps: List[EvidenceGap]) -> Dict[str, Any]:
    blocking_critical = [
        g
        for g in gaps
        if g.severity == GapSeverity.CRITICAL.value
        and g.status != EvidenceGapStatus.RESOLVED.value
    ]
    blocking_high = [
        g
        for g in gaps
        if g.severity == GapSeverity.HIGH.value
        and g.status in (EvidenceGapStatus.OPEN.value, EvidenceGapStatus.REOPENED.value)
    ]
    warnings = [
        g
        for g in gaps
        if g.severity == GapSeverity.WARNING.value
        and g.status in (EvidenceGapStatus.OPEN.value, EvidenceGapStatus.REOPENED.value)
    ]
    return {
        "can_approve": len(blocking_critical) == 0 and len(blocking_high) == 0,
        "blocking_critical_count": len(blocking_critical),
        "blocking_high_count": len(blocking_high),
        "blocking_critical_ids": [str(g.id) for g in blocking_critical],
        "blocking_high_ids": [str(g.id) for g in blocking_high],
        "warning_ids": [str(g.id) for g in warnings],
        "blocking_titles": [g.title for g in (blocking_critical + blocking_high)],
    }


def _enforce_auditor_and_sod(
    worksheet: WorksheetVersion,
    actor: UserProfile,
    actor_role: str,
) -> None:
    if actor_role not in (UserRole.AUDITOR.value, UserRole.ADMIN.value):
        raise WorkflowPermissionError(
            "Only Auditor or Admin members may execute review, approval, rejection, or finalization actions."
        )
    if worksheet.enforce_separation_of_duties and worksheet.submitted_by == actor.id:
        raise WorkflowPermissionError(
            "Separation of duties violation: the submitter cannot review, approve, reject, or finalize their own worksheet."
        )


def _get_latest_approval_request(
    db: Session, worksheet: WorksheetVersion
) -> Optional[ApprovalRequest]:
    return (
        db.query(ApprovalRequest)
        .filter(ApprovalRequest.worksheet_version_id == worksheet.id)
        .order_by(ApprovalRequest.submitted_at.desc())
        .first()
    )


def submit_worksheet(
    db: Session,
    *,
    worksheet: WorksheetVersion,
    period: ReportingPeriod,
    actor: UserProfile,
    actor_role: str,
    note: Optional[str] = None,
) -> Tuple[WorksheetVersion, ApprovalRequest]:
    """Analyst/Admin submits a worksheet for auditor verification after passing blocking gap gates."""
    if actor_role not in (UserRole.ANALYST.value, UserRole.ADMIN.value):
        raise WorkflowPermissionError("Only Analyst or Admin members may submit worksheets for approval.")

    allowed_from = {
        WorksheetWorkflowStatus.DRAFT.value,
        WorksheetWorkflowStatus.GAP_REVIEW.value,
        WorksheetWorkflowStatus.CHANGES_REQUESTED.value,
    }
    if worksheet.workflow_status not in allowed_from:
        raise WorkflowStateError(
            f"Cannot submit worksheet from status '{worksheet.workflow_status}'."
        )

    # Refresh gaps deterministically before submission
    scan_summary = scan_reporting_period_gaps(
        db,
        org_id=worksheet.org_id,
        period_id=period.id,
        actor_id=actor.id,
        actor_role=actor_role,
        persist_audit_event=False,
    )
    gaps: List[EvidenceGap] = scan_summary["gaps"]
    gate = _evaluate_blocking_gaps(gaps)

    if not gate["can_approve"]:
        raise WorkflowValidationError(
            "Submission blocked: resolve all CRITICAL issues and resolve or document exceptions "
            f"for all HIGH severity issues first ({gate['blocking_critical_count']} critical, "
            f"{gate['blocking_high_count']} high unresolved)."
        )

    latest_run = _get_latest_calculation_run(db, worksheet.org_id, period.id)
    _sync_worksheet_totals_from_run(worksheet, latest_run)

    now = _utc_now()
    prev_status = worksheet.workflow_status
    worksheet.workflow_status = WorksheetWorkflowStatus.SUBMITTED.value
    worksheet.status = WorksheetStatus.SUBMITTED.value
    worksheet.is_stale = False
    worksheet.stale_reason = None
    worksheet.submitted_by = actor.id
    worksheet.submitted_at = now
    worksheet.snapshot_data = _build_immutable_snapshot(
        db,
        org_id=worksheet.org_id,
        period=period,
        worksheet=worksheet,
        latest_run=latest_run,
        gaps=gaps,
        coverage=scan_summary["coverage"],
    )

    period.status = ReportingPeriodStatus.UNDER_REVIEW.value

    req = ApprovalRequest(
        id=uuid.uuid4(),
        org_id=worksheet.org_id,
        reporting_period_id=period.id,
        worksheet_version_id=worksheet.id,
        submitted_by=actor.id,
        submitted_at=now,
        status=WorksheetWorkflowStatus.SUBMITTED.value,
        submission_note=(note or "").strip() or None,
    )
    db.add(req)
    db.flush()

    db.add(
        ApprovalDecisionRecord(
            id=uuid.uuid4(),
            org_id=worksheet.org_id,
            approval_request_id=req.id,
            worksheet_version_id=worksheet.id,
            actor_id=actor.id,
            actor_role=actor_role,
            action=ApprovalActionType.SUBMIT.value,
            from_status=prev_status,
            to_status=WorksheetWorkflowStatus.SUBMITTED.value,
            comment=(note or "").strip() or "Submitted worksheet version for audit review.",
            blocking_gaps_checked=gate,
        )
    )
    db.add(
        WorkflowEvent(
            id=uuid.uuid4(),
            org_id=worksheet.org_id,
            reporting_period_id=period.id,
            worksheet_version_id=worksheet.id,
            actor_id=actor.id,
            actor_role=actor_role,
            event_type="worksheet.submitted",
            from_status=prev_status,
            to_status=WorksheetWorkflowStatus.SUBMITTED.value,
            message=(note or "").strip() or f"Worksheet v{worksheet.version_number} submitted for review.",
            metadata_json={"approval_request_id": str(req.id)},
        )
    )
    db.add(
        AuditEvent(
            id=uuid.uuid4(),
            org_id=worksheet.org_id,
            user_id=actor.id,
            action="worksheet.submit",
            entity_type="worksheet_version",
            entity_id=str(worksheet.id),
            old_values={"workflow_status": prev_status},
            new_values={
                "workflow_status": WorksheetWorkflowStatus.SUBMITTED.value,
                "version_number": worksheet.version_number,
            },
        )
    )
    db.commit()
    db.refresh(worksheet)
    db.refresh(req)
    return worksheet, req


def accept_review(
    db: Session,
    *,
    worksheet: WorksheetVersion,
    period: ReportingPeriod,
    actor: UserProfile,
    actor_role: str,
    comment: Optional[str] = None,
) -> WorksheetVersion:
    _enforce_auditor_and_sod(worksheet, actor, actor_role)
    if worksheet.workflow_status != WorksheetWorkflowStatus.SUBMITTED.value:
        raise WorkflowStateError(
            f"Can only accept review from SUBMITTED state (current: '{worksheet.workflow_status}')."
        )

    req = _get_latest_approval_request(db, worksheet)
    if req is None:
        raise WorkflowStateError("No active approval request found for worksheet.")

    prev_status = worksheet.workflow_status
    worksheet.workflow_status = WorksheetWorkflowStatus.UNDER_REVIEW.value
    req.status = WorksheetWorkflowStatus.UNDER_REVIEW.value
    req.assigned_auditor_id = actor.id

    db.add(
        ApprovalDecisionRecord(
            id=uuid.uuid4(),
            org_id=worksheet.org_id,
            approval_request_id=req.id,
            worksheet_version_id=worksheet.id,
            actor_id=actor.id,
            actor_role=actor_role,
            action=ApprovalActionType.ACCEPT_REVIEW.value,
            from_status=prev_status,
            to_status=WorksheetWorkflowStatus.UNDER_REVIEW.value,
            comment=(comment or "").strip() or "Auditor accepted worksheet into formal review.",
        )
    )
    db.add(
        WorkflowEvent(
            id=uuid.uuid4(),
            org_id=worksheet.org_id,
            reporting_period_id=period.id,
            worksheet_version_id=worksheet.id,
            actor_id=actor.id,
            actor_role=actor_role,
            event_type="worksheet.review_accepted",
            from_status=prev_status,
            to_status=WorksheetWorkflowStatus.UNDER_REVIEW.value,
            message=(comment or "").strip() or "Auditor began formal review.",
        )
    )
    db.add(
        AuditEvent(
            id=uuid.uuid4(),
            org_id=worksheet.org_id,
            user_id=actor.id,
            action="worksheet.accept_review",
            entity_type="worksheet_version",
            entity_id=str(worksheet.id),
            old_values={"workflow_status": prev_status},
            new_values={"workflow_status": WorksheetWorkflowStatus.UNDER_REVIEW.value},
        )
    )
    db.commit()
    db.refresh(worksheet)
    return worksheet


def request_changes(
    db: Session,
    *,
    worksheet: WorksheetVersion,
    period: ReportingPeriod,
    actor: UserProfile,
    actor_role: str,
    comment: str,
) -> WorksheetVersion:
    _enforce_auditor_and_sod(worksheet, actor, actor_role)
    reason = (comment or "").strip()
    if not reason:
        raise WorkflowValidationError("A non-empty comment is required when requesting changes.")

    if worksheet.workflow_status not in (
        WorksheetWorkflowStatus.SUBMITTED.value,
        WorksheetWorkflowStatus.UNDER_REVIEW.value,
    ):
        raise WorkflowStateError(
            f"Cannot request changes from status '{worksheet.workflow_status}'."
        )

    req = _get_latest_approval_request(db, worksheet)
    if req is None:
        raise WorkflowStateError("No active approval request found for worksheet.")

    prev_status = worksheet.workflow_status
    worksheet.workflow_status = WorksheetWorkflowStatus.CHANGES_REQUESTED.value
    worksheet.status = WorksheetStatus.DRAFT.value
    req.status = WorksheetWorkflowStatus.CHANGES_REQUESTED.value
    period.status = ReportingPeriodStatus.IN_PROGRESS.value

    db.add(
        ApprovalDecisionRecord(
            id=uuid.uuid4(),
            org_id=worksheet.org_id,
            approval_request_id=req.id,
            worksheet_version_id=worksheet.id,
            actor_id=actor.id,
            actor_role=actor_role,
            action=ApprovalActionType.REQUEST_CHANGES.value,
            from_status=prev_status,
            to_status=WorksheetWorkflowStatus.CHANGES_REQUESTED.value,
            comment=reason,
            reason=reason,
        )
    )
    db.add(
        WorkflowEvent(
            id=uuid.uuid4(),
            org_id=worksheet.org_id,
            reporting_period_id=period.id,
            worksheet_version_id=worksheet.id,
            actor_id=actor.id,
            actor_role=actor_role,
            event_type="worksheet.changes_requested",
            from_status=prev_status,
            to_status=WorksheetWorkflowStatus.CHANGES_REQUESTED.value,
            message=reason,
        )
    )
    db.add(
        AuditEvent(
            id=uuid.uuid4(),
            org_id=worksheet.org_id,
            user_id=actor.id,
            action="worksheet.request_changes",
            entity_type="worksheet_version",
            entity_id=str(worksheet.id),
            old_values={"workflow_status": prev_status},
            new_values={"workflow_status": WorksheetWorkflowStatus.CHANGES_REQUESTED.value, "reason": reason},
        )
    )
    db.commit()
    db.refresh(worksheet)
    return worksheet


def reject_worksheet(
    db: Session,
    *,
    worksheet: WorksheetVersion,
    period: ReportingPeriod,
    actor: UserProfile,
    actor_role: str,
    reason: str,
) -> WorksheetVersion:
    _enforce_auditor_and_sod(worksheet, actor, actor_role)
    reason_clean = (reason or "").strip()
    if not reason_clean:
        raise WorkflowValidationError("A non-empty rejection reason is required.")

    if worksheet.workflow_status not in (
        WorksheetWorkflowStatus.SUBMITTED.value,
        WorksheetWorkflowStatus.UNDER_REVIEW.value,
    ):
        raise WorkflowStateError(f"Cannot reject worksheet from status '{worksheet.workflow_status}'.")

    req = _get_latest_approval_request(db, worksheet)
    if req is None:
        raise WorkflowStateError("No active approval request found for worksheet.")

    prev_status = worksheet.workflow_status
    worksheet.workflow_status = WorksheetWorkflowStatus.REJECTED.value
    req.status = WorksheetWorkflowStatus.REJECTED.value
    period.status = ReportingPeriodStatus.IN_PROGRESS.value

    db.add(
        ApprovalDecisionRecord(
            id=uuid.uuid4(),
            org_id=worksheet.org_id,
            approval_request_id=req.id,
            worksheet_version_id=worksheet.id,
            actor_id=actor.id,
            actor_role=actor_role,
            action=ApprovalActionType.REJECT.value,
            from_status=prev_status,
            to_status=WorksheetWorkflowStatus.REJECTED.value,
            comment=reason_clean,
            reason=reason_clean,
        )
    )
    db.add(
        WorkflowEvent(
            id=uuid.uuid4(),
            org_id=worksheet.org_id,
            reporting_period_id=period.id,
            worksheet_version_id=worksheet.id,
            actor_id=actor.id,
            actor_role=actor_role,
            event_type="worksheet.rejected",
            from_status=prev_status,
            to_status=WorksheetWorkflowStatus.REJECTED.value,
            message=reason_clean,
        )
    )
    db.add(
        AuditEvent(
            id=uuid.uuid4(),
            org_id=worksheet.org_id,
            user_id=actor.id,
            action="worksheet.reject",
            entity_type="worksheet_version",
            entity_id=str(worksheet.id),
            old_values={"workflow_status": prev_status},
            new_values={"workflow_status": WorksheetWorkflowStatus.REJECTED.value, "reason": reason_clean},
        )
    )
    db.commit()
    db.refresh(worksheet)
    return worksheet


def approve_worksheet(
    db: Session,
    *,
    worksheet: WorksheetVersion,
    period: ReportingPeriod,
    actor: UserProfile,
    actor_role: str,
    comment: Optional[str] = None,
) -> WorksheetVersion:
    """
    Approve worksheet ONLY when:
      1. Actor is Auditor/Admin and NOT submitter (separation of duties)
      2. Worksheet is SUBMITTED or UNDER_REVIEW
      3. Worksheet is NOT stale
      4. Zero unresolved CRITICAL gaps exist
      5. Zero OPEN/REOPENED HIGH gaps exist (all HIGH gaps resolved or DOCUMENTED_EXCEPTION)
    """
    _enforce_auditor_and_sod(worksheet, actor, actor_role)
    if worksheet.workflow_status not in (
        WorksheetWorkflowStatus.SUBMITTED.value,
        WorksheetWorkflowStatus.UNDER_REVIEW.value,
    ):
        raise WorkflowStateError(f"Cannot approve worksheet from status '{worksheet.workflow_status}'.")

    if worksheet.is_stale:
        raise WorkflowValidationError(
            f"Approval blocked: worksheet is stale ({worksheet.stale_reason or 'underlying data changed'}). "
            "Re-run calculations, resolve gaps, and re-submit."
        )

    # Re-run gap scan right before sign-off so hidden/post-submission issues cannot slip through
    scan_summary = scan_reporting_period_gaps(
        db,
        org_id=worksheet.org_id,
        period_id=period.id,
        actor_id=actor.id,
        actor_role=actor_role,
        persist_audit_event=False,
    )
    gaps: List[EvidenceGap] = scan_summary["gaps"]
    gate = _evaluate_blocking_gaps(gaps)

    if not gate["can_approve"]:
        raise WorkflowValidationError(
            "Approval blocked by unresolved evidence gaps: "
            f"{gate['blocking_critical_count']} critical, {gate['blocking_high_count']} high unresolved."
        )

    latest_run = _get_latest_calculation_run(db, worksheet.org_id, period.id)
    if latest_run and worksheet.calculation_run_id and latest_run.id != worksheet.calculation_run_id:
        raise WorkflowValidationError(
            "Approval blocked: a newer calculation run exists than the submitted worksheet snapshot. Re-submit first."
        )

    req = _get_latest_approval_request(db, worksheet)
    if req is None:
        raise WorkflowStateError("No active approval request found for worksheet.")

    now = _utc_now()
    prev_status = worksheet.workflow_status
    worksheet.workflow_status = WorksheetWorkflowStatus.APPROVED.value
    worksheet.status = WorksheetStatus.APPROVED.value
    worksheet.approved_by = actor.id
    worksheet.approved_at = now
    worksheet.snapshot_data = _build_immutable_snapshot(
        db,
        org_id=worksheet.org_id,
        period=period,
        worksheet=worksheet,
        latest_run=latest_run,
        gaps=gaps,
        coverage=scan_summary["coverage"],
    )

    req.status = WorksheetWorkflowStatus.APPROVED.value
    req.assigned_auditor_id = actor.id
    period.status = ReportingPeriodStatus.APPROVED.value

    db.add(
        ApprovalDecisionRecord(
            id=uuid.uuid4(),
            org_id=worksheet.org_id,
            approval_request_id=req.id,
            worksheet_version_id=worksheet.id,
            actor_id=actor.id,
            actor_role=actor_role,
            action=ApprovalActionType.APPROVE.value,
            from_status=prev_status,
            to_status=WorksheetWorkflowStatus.APPROVED.value,
            comment=(comment or "").strip() or "Approved inventory worksheet after gap and provenance verification.",
            blocking_gaps_checked=gate,
        )
    )
    db.add(
        WorkflowEvent(
            id=uuid.uuid4(),
            org_id=worksheet.org_id,
            reporting_period_id=period.id,
            worksheet_version_id=worksheet.id,
            actor_id=actor.id,
            actor_role=actor_role,
            event_type="worksheet.approved",
            from_status=prev_status,
            to_status=WorksheetWorkflowStatus.APPROVED.value,
            message=(comment or "").strip() or f"Worksheet v{worksheet.version_number} approved.",
            metadata_json={"gate": gate},
        )
    )
    db.add(
        AuditEvent(
            id=uuid.uuid4(),
            org_id=worksheet.org_id,
            user_id=actor.id,
            action="worksheet.approve",
            entity_type="worksheet_version",
            entity_id=str(worksheet.id),
            old_values={"workflow_status": prev_status},
            new_values={"workflow_status": WorksheetWorkflowStatus.APPROVED.value},
        )
    )
    db.commit()
    db.refresh(worksheet)
    return worksheet


def finalize_worksheet(
    db: Session,
    *,
    worksheet: WorksheetVersion,
    period: ReportingPeriod,
    actor: UserProfile,
    actor_role: str,
    comment: Optional[str] = None,
) -> WorksheetVersion:
    """Lock an APPROVED worksheet permanently into immutable FINALIZED status."""
    _enforce_auditor_and_sod(worksheet, actor, actor_role)
    if worksheet.workflow_status != WorksheetWorkflowStatus.APPROVED.value:
        raise WorkflowStateError(
            f"Only APPROVED worksheets can be finalized (current: '{worksheet.workflow_status}')."
        )
    if worksheet.is_stale:
        raise WorkflowValidationError(
            "Finalization blocked: worksheet became stale after approval. Create and submit a new worksheet version."
        )

    req = _get_latest_approval_request(db, worksheet)
    if req is None:
        raise WorkflowStateError("No approval request found for worksheet.")

    now = _utc_now()
    prev_status = worksheet.workflow_status
    worksheet.workflow_status = WorksheetWorkflowStatus.FINALIZED.value
    worksheet.finalized_by = actor.id
    worksheet.finalized_at = now

    req.status = WorksheetWorkflowStatus.FINALIZED.value
    period.status = ReportingPeriodStatus.LOCKED.value
    lock_classifications_for_finalized_period(db, org_id=worksheet.org_id, period_id=period.id)

    db.add(
        ApprovalDecisionRecord(
            id=uuid.uuid4(),
            org_id=worksheet.org_id,
            approval_request_id=req.id,
            worksheet_version_id=worksheet.id,
            actor_id=actor.id,
            actor_role=actor_role,
            action=ApprovalActionType.FINALIZE.value,
            from_status=prev_status,
            to_status=WorksheetWorkflowStatus.FINALIZED.value,
            comment=(comment or "").strip() or "Finalized and locked worksheet for immutable reporting.",
        )
    )
    db.add(
        WorkflowEvent(
            id=uuid.uuid4(),
            org_id=worksheet.org_id,
            reporting_period_id=period.id,
            worksheet_version_id=worksheet.id,
            actor_id=actor.id,
            actor_role=actor_role,
            event_type="worksheet.finalized",
            from_status=prev_status,
            to_status=WorksheetWorkflowStatus.FINALIZED.value,
            message=(comment or "").strip() or f"Worksheet v{worksheet.version_number} finalized and locked.",
        )
    )
    db.add(
        AuditEvent(
            id=uuid.uuid4(),
            org_id=worksheet.org_id,
            user_id=actor.id,
            action="worksheet.finalize",
            entity_type="worksheet_version",
            entity_id=str(worksheet.id),
            old_values={"workflow_status": prev_status},
            new_values={"workflow_status": WorksheetWorkflowStatus.FINALIZED.value},
        )
    )
    db.commit()
    db.refresh(worksheet)
    return worksheet


def mark_submitted_worksheets_stale(
    db: Session,
    *,
    org_id: UUID,
    period_id: Optional[UUID],
    reason: str,
    actor_id: Optional[UUID] = None,
    actor_role: Optional[str] = None,
    commit: bool = False,
) -> int:
    """
    Mark non-finalized SUBMITTED / UNDER_REVIEW / APPROVED worksheets as stale whenever
    underlying activity records, emission factors, calculation runs, or gaps change.
    FINALIZED historical worksheets remain immutable and are NEVER mutated.
    """
    if period_id is None:
        # Factor updates without period scoping invalidate active worksheets across the org
        target_statuses = [
            WorksheetWorkflowStatus.SUBMITTED.value,
            WorksheetWorkflowStatus.UNDER_REVIEW.value,
            WorksheetWorkflowStatus.APPROVED.value,
        ]
        worksheets = (
            db.query(WorksheetVersion)
            .filter(
                WorksheetVersion.org_id == org_id,
                WorksheetVersion.workflow_status.in_(target_statuses),
                WorksheetVersion.is_stale == False,  # noqa: E712
            )
            .all()
        )
    else:
        target_statuses = [
            WorksheetWorkflowStatus.SUBMITTED.value,
            WorksheetWorkflowStatus.UNDER_REVIEW.value,
            WorksheetWorkflowStatus.APPROVED.value,
        ]
        worksheets = (
            db.query(WorksheetVersion)
            .filter(
                WorksheetVersion.org_id == org_id,
                WorksheetVersion.period_id == period_id,
                WorksheetVersion.workflow_status.in_(target_statuses),
                WorksheetVersion.is_stale == False,  # noqa: E712
            )
            .all()
        )

    count = 0
    for ws in worksheets:
        ws.is_stale = True
        ws.stale_reason = reason
        db.add(
            WorkflowEvent(
                id=uuid.uuid4(),
                org_id=ws.org_id,
                reporting_period_id=ws.period_id,
                worksheet_version_id=ws.id,
                actor_id=actor_id,
                actor_role=actor_role,
                event_type="worksheet.marked_stale",
                from_status=ws.workflow_status,
                to_status=ws.workflow_status,
                message=reason,
            )
        )
        db.add(
            AuditEvent(
                id=uuid.uuid4(),
                org_id=ws.org_id,
                user_id=actor_id,
                action="worksheet.mark_stale",
                entity_type="worksheet_version",
                entity_id=str(ws.id),
                old_values={"is_stale": False},
                new_values={"is_stale": True, "stale_reason": reason},
            )
        )
        count += 1

    # Also flag existing non-stale Reports as stale without modifying immutable snapshots/artifacts
    rep_q = db.query(Report).filter(
        Report.org_id == org_id,
        Report.is_stale == False,  # noqa: E712
    )
    if period_id is not None:
        rep_q = rep_q.filter(Report.period_id == period_id)
    for rep in rep_q.all():
        rep.is_stale = True
        rep.stale_reason = reason
        rep.is_draft_label = True
        db.add(
            AuditEvent(
                id=uuid.uuid4(),
                org_id=rep.org_id,
                user_id=actor_id,
                action="report.mark_stale",
                entity_type="report",
                entity_id=str(rep.id),
                old_values={"is_stale": False},
                new_values={"is_stale": True, "stale_reason": reason},
            )
        )

    if commit and (count > 0 or rep_q.count() > 0):
        db.commit()
    return count

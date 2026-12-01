"""
CarbonLedger AI — Worksheet Approval Workflow Router (Phase 7)
==============================================================
Analyst-to-Auditor verification workflow, separation of duties enforcement,
immutable worksheet snapshots, and historical decision timelines.
Supports resolving either WorksheetVersion ID or ReportingPeriod ID on
`/worksheets/{id}/*` routes.
"""

from __future__ import annotations

from typing import List, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.routers.activities import _require_org_membership
from app.core.auth import get_current_user
from app.core.database import get_db
from app.models.calculation import WorksheetVersion
from app.models.enums import UserRole
from app.models.evidence import ActivityRecord, EvidenceFile
from app.models.organization import OrganizationMembership, UserProfile
from app.models.reporting_period import ReportingPeriod
from app.models.workflow import ApprovalDecisionRecord, EvidenceGap, WorkflowEvent
from app.schemas.workflow import (
    ApprovalDecisionResponse,
    ApprovalRequestResponse,
    BlockingGateSummary,
    PeriodCoverageResponse,
    WorkflowEventResponse,
    WorksheetApprovalHistoryResponse,
    WorksheetApprovalStatusResponse,
    WorksheetCommentRequest,
    WorksheetRejectRequest,
    WorksheetRequestChangesRequest,
    WorksheetSubmitRequest,
    WorksheetVersionSummary,
)
from app.services.approval_workflow import (
    WorkflowPermissionError,
    WorkflowStateError,
    WorkflowValidationError,
    _evaluate_blocking_gaps,
    _get_latest_approval_request,
    accept_review as svc_accept_review,
    approve_worksheet as svc_approve_worksheet,
    create_worksheet_version,
    finalize_worksheet as svc_finalize_worksheet,
    get_or_create_latest_worksheet,
    reject_worksheet as svc_reject_worksheet,
    request_changes as svc_request_changes,
    submit_worksheet as svc_submit_worksheet,
)
from app.services.evidence_gap_detector import _is_active_activity, compute_period_coverage

router = APIRouter(tags=["Worksheet Approval Workflow"])

ALL_ROLES = [UserRole.ADMIN.value, UserRole.ANALYST.value, UserRole.AUDITOR.value]
ANALYST_OR_ADMIN = [UserRole.ADMIN.value, UserRole.ANALYST.value]
AUDITOR_OR_ADMIN = [UserRole.ADMIN.value, UserRole.AUDITOR.value]


def _resolve_worksheet_and_period(
    db: Session,
    target_id: UUID,
    user: UserProfile,
    allowed_roles: List[str],
    *,
    auto_create_for_period: bool = True,
) -> tuple[WorksheetVersion, ReportingPeriod, OrganizationMembership]:
    ws = db.query(WorksheetVersion).filter(WorksheetVersion.id == target_id).first()
    if ws is not None:
        membership = _require_org_membership(db, user, ws.org_id, allowed_roles)
        period = db.query(ReportingPeriod).filter(ReportingPeriod.id == ws.period_id).first()
        if not period:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Reporting period associated with worksheet not found",
            )
        return ws, period, membership

    period = db.query(ReportingPeriod).filter(ReportingPeriod.id == target_id).first()
    if period is not None:
        membership = _require_org_membership(db, user, period.org_id, allowed_roles)
        if not auto_create_for_period:
            ws = (
                db.query(WorksheetVersion)
                .filter(WorksheetVersion.org_id == period.org_id, WorksheetVersion.period_id == period.id)
                .order_by(WorksheetVersion.version_number.desc())
                .first()
            )
            if ws is None:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"No worksheet version exists for reporting period '{target_id}'",
                )
        else:
            ws = get_or_create_latest_worksheet(
                db, org_id=period.org_id, period=period, actor_id=user.id
            )
        return ws, period, membership

    raise HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail=f"Worksheet or reporting period '{target_id}' not found",
    )


def _map_workflow_error(exc: Exception) -> HTTPException:
    if isinstance(exc, WorkflowPermissionError):
        return HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc))
    if isinstance(exc, WorkflowStateError):
        return HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc))
    if isinstance(exc, WorkflowValidationError):
        return HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc))
    return HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))


@router.get(
    "/reporting-periods/{period_id}/worksheets",
    response_model=List[WorksheetVersionSummary],
    summary="List all worksheet versions for a reporting period",
)
def list_period_worksheets(
    period_id: UUID,
    current_user: UserProfile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> List[WorksheetVersionSummary]:
    period = db.query(ReportingPeriod).filter(ReportingPeriod.id == period_id).first()
    if not period:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Reporting period not found")
    _require_org_membership(db, current_user, period.org_id, ALL_ROLES)

    versions = (
        db.query(WorksheetVersion)
        .filter(WorksheetVersion.org_id == period.org_id, WorksheetVersion.period_id == period.id)
        .order_by(WorksheetVersion.version_number.desc())
        .all()
    )
    return [WorksheetVersionSummary.model_validate(v) for v in versions]


@router.post(
    "/worksheets/{target_id}/versions",
    response_model=WorksheetVersionSummary,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new DRAFT worksheet version for a reporting period",
)
def create_new_worksheet_version(
    target_id: UUID,
    current_user: UserProfile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> WorksheetVersionSummary:
    _, period, _ = _resolve_worksheet_and_period(db, target_id, current_user, ANALYST_OR_ADMIN)
    ws = create_worksheet_version(
        db,
        org_id=period.org_id,
        period=period,
        actor_id=current_user.id,
    )
    db.commit()
    db.refresh(ws)
    return WorksheetVersionSummary.model_validate(ws)


@router.post(
    "/worksheets/{target_id}/submit",
    response_model=WorksheetVersionSummary,
    summary="Submit worksheet for auditor review",
)
def submit_worksheet_endpoint(
    target_id: UUID,
    payload: Optional[WorksheetSubmitRequest] = None,
    current_user: UserProfile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> WorksheetVersionSummary:
    ws, period, membership = _resolve_worksheet_and_period(
        db, target_id, current_user, ANALYST_OR_ADMIN
    )
    try:
        updated, _ = svc_submit_worksheet(
            db,
            worksheet=ws,
            period=period,
            actor=current_user,
            actor_role=membership.role,
            note=payload.note if payload else None,
        )
    except (WorkflowPermissionError, WorkflowStateError, WorkflowValidationError) as exc:
        raise _map_workflow_error(exc) from exc
    return WorksheetVersionSummary.model_validate(updated)


@router.post(
    "/worksheets/{target_id}/accept-review",
    response_model=WorksheetVersionSummary,
    summary="Auditor accepts submitted worksheet into formal review",
)
def accept_review_endpoint(
    target_id: UUID,
    payload: Optional[WorksheetCommentRequest] = None,
    current_user: UserProfile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> WorksheetVersionSummary:
    ws, period, membership = _resolve_worksheet_and_period(
        db, target_id, current_user, AUDITOR_OR_ADMIN, auto_create_for_period=False
    )
    try:
        updated = svc_accept_review(
            db,
            worksheet=ws,
            period=period,
            actor=current_user,
            actor_role=membership.role,
            comment=payload.comment if payload else None,
        )
    except (WorkflowPermissionError, WorkflowStateError, WorkflowValidationError) as exc:
        raise _map_workflow_error(exc) from exc
    return WorksheetVersionSummary.model_validate(updated)


@router.post(
    "/worksheets/{target_id}/request-changes",
    response_model=WorksheetVersionSummary,
    summary="Auditor requests changes and returns worksheet to analyst",
)
def request_changes_endpoint(
    target_id: UUID,
    payload: WorksheetRequestChangesRequest,
    current_user: UserProfile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> WorksheetVersionSummary:
    ws, period, membership = _resolve_worksheet_and_period(
        db, target_id, current_user, AUDITOR_OR_ADMIN, auto_create_for_period=False
    )
    try:
        updated = svc_request_changes(
            db,
            worksheet=ws,
            period=period,
            actor=current_user,
            actor_role=membership.role,
            comment=payload.comment,
        )
    except (WorkflowPermissionError, WorkflowStateError, WorkflowValidationError) as exc:
        raise _map_workflow_error(exc) from exc
    return WorksheetVersionSummary.model_validate(updated)


@router.post(
    "/worksheets/{target_id}/approve",
    response_model=WorksheetVersionSummary,
    summary="Auditor approves worksheet (blocked if critical/unresolved high gaps or stale)",
)
def approve_worksheet_endpoint(
    target_id: UUID,
    payload: Optional[WorksheetCommentRequest] = None,
    current_user: UserProfile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> WorksheetVersionSummary:
    ws, period, membership = _resolve_worksheet_and_period(
        db, target_id, current_user, AUDITOR_OR_ADMIN, auto_create_for_period=False
    )
    try:
        updated = svc_approve_worksheet(
            db,
            worksheet=ws,
            period=period,
            actor=current_user,
            actor_role=membership.role,
            comment=payload.comment if payload else None,
        )
    except (WorkflowPermissionError, WorkflowStateError, WorkflowValidationError) as exc:
        raise _map_workflow_error(exc) from exc
    return WorksheetVersionSummary.model_validate(updated)


@router.post(
    "/worksheets/{target_id}/reject",
    response_model=WorksheetVersionSummary,
    summary="Auditor rejects worksheet submission with mandatory reason",
)
def reject_worksheet_endpoint(
    target_id: UUID,
    payload: WorksheetRejectRequest,
    current_user: UserProfile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> WorksheetVersionSummary:
    ws, period, membership = _resolve_worksheet_and_period(
        db, target_id, current_user, AUDITOR_OR_ADMIN, auto_create_for_period=False
    )
    try:
        updated = svc_reject_worksheet(
            db,
            worksheet=ws,
            period=period,
            actor=current_user,
            actor_role=membership.role,
            reason=payload.reason,
        )
    except (WorkflowPermissionError, WorkflowStateError, WorkflowValidationError) as exc:
        raise _map_workflow_error(exc) from exc
    return WorksheetVersionSummary.model_validate(updated)


@router.post(
    "/worksheets/{target_id}/finalize",
    response_model=WorksheetVersionSummary,
    summary="Auditor/Admin locks an APPROVED worksheet into immutable FINALIZED status",
)
def finalize_worksheet_endpoint(
    target_id: UUID,
    payload: Optional[WorksheetCommentRequest] = None,
    current_user: UserProfile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> WorksheetVersionSummary:
    ws, period, membership = _resolve_worksheet_and_period(
        db, target_id, current_user, AUDITOR_OR_ADMIN, auto_create_for_period=False
    )
    try:
        updated = svc_finalize_worksheet(
            db,
            worksheet=ws,
            period=period,
            actor=current_user,
            actor_role=membership.role,
            comment=payload.comment if payload else None,
        )
    except (WorkflowPermissionError, WorkflowStateError, WorkflowValidationError) as exc:
        raise _map_workflow_error(exc) from exc
    return WorksheetVersionSummary.model_validate(updated)


@router.get(
    "/worksheets/{target_id}/approval-status",
    response_model=WorksheetApprovalStatusResponse,
    summary="Get worksheet workflow status, blocking gate state, coverage, and versions",
)
def get_approval_status(
    target_id: UUID,
    current_user: UserProfile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> WorksheetApprovalStatusResponse:
    ws, period, _ = _resolve_worksheet_and_period(db, target_id, current_user, ALL_ROLES)

    gaps = (
        db.query(EvidenceGap)
        .filter(EvidenceGap.org_id == period.org_id, EvidenceGap.reporting_period_id == period.id)
        .all()
    )
    gate = _evaluate_blocking_gaps(gaps)

    evidence_files = (
        db.query(EvidenceFile)
        .filter(
            EvidenceFile.org_id == period.org_id,
            EvidenceFile.period_id == period.id,
            EvidenceFile.is_deleted == False,  # noqa: E712
        )
        .all()
    )
    activities = (
        db.query(ActivityRecord)
        .filter(ActivityRecord.org_id == period.org_id, ActivityRecord.period_id == period.id)
        .all()
    )
    cov = compute_period_coverage(period, evidence_files, [a for a in activities if _is_active_activity(a)])

    latest_req = _get_latest_approval_request(db, ws)
    versions = (
        db.query(WorksheetVersion)
        .filter(WorksheetVersion.org_id == period.org_id, WorksheetVersion.period_id == period.id)
        .order_by(WorksheetVersion.version_number.desc())
        .all()
    )

    return WorksheetApprovalStatusResponse(
        worksheet=WorksheetVersionSummary.model_validate(ws),
        period_name=period.name,
        latest_request=ApprovalRequestResponse.model_validate(latest_req) if latest_req else None,
        gate=BlockingGateSummary(**gate),
        coverage=PeriodCoverageResponse(**cov),
        available_versions=[WorksheetVersionSummary.model_validate(v) for v in versions],
    )


@router.get(
    "/worksheets/{target_id}/approval-history",
    response_model=WorksheetApprovalHistoryResponse,
    summary="Get full audit trail of approval decisions and workflow events",
)
def get_approval_history(
    target_id: UUID,
    current_user: UserProfile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> WorksheetApprovalHistoryResponse:
    ws, period, _ = _resolve_worksheet_and_period(db, target_id, current_user, ALL_ROLES)

    decisions = (
        db.query(ApprovalDecisionRecord)
        .filter(ApprovalDecisionRecord.worksheet_version_id == ws.id)
        .order_by(ApprovalDecisionRecord.created_at.desc())
        .all()
    )
    events = (
        db.query(WorkflowEvent)
        .filter(
            WorkflowEvent.org_id == period.org_id,
            WorkflowEvent.reporting_period_id == period.id,
        )
        .order_by(WorkflowEvent.created_at.desc())
        .all()
    )

    return WorksheetApprovalHistoryResponse(
        worksheet_id=ws.id,
        period_id=period.id,
        decisions=[ApprovalDecisionResponse.model_validate(d) for d in decisions],
        events=[WorkflowEventResponse.model_validate(e) for e in events],
    )

"""
CarbonLedger AI — Evidence Gap Detection & Resolution Router (Phase 7)
======================================================================
Endpoints for scanning reporting periods for completeness/audit gaps,
inspecting configurable period coverage, and resolving/reopening issues
with mandatory audit trails and strict organization isolation.
"""

from __future__ import annotations

from typing import List, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.routers.activities import _require_org_membership
from app.core.auth import get_current_user
from app.core.database import get_db
from app.models.enums import UserRole
from app.models.evidence import ActivityRecord, EvidenceFile
from app.models.organization import OrganizationMembership, UserProfile
from app.models.reporting_period import ReportingPeriod
from app.models.workflow import EvidenceGap
from app.schemas.workflow import (
    EvidenceGapDetailResponse,
    GapSummaryResponse,
    PeriodCoverageResponse,
    ReopenGapRequest,
    ResolveGapRequest,
)
from app.services.approval_workflow import (
    WorkflowPermissionError,
    WorkflowStateError,
    WorkflowValidationError,
    mark_submitted_worksheets_stale,
    reopen_gap as svc_reopen_gap,
    resolve_gap as svc_resolve_gap,
)
from app.services.evidence_gap_detector import (
    _is_active_activity,
    build_gap_summary_payload,
    compute_period_coverage,
    scan_reporting_period_gaps,
)

router = APIRouter(tags=["Evidence Gaps & Coverage"])

ALL_ROLES = [UserRole.ADMIN.value, UserRole.ANALYST.value, UserRole.AUDITOR.value]
RESOLVE_ROLES = [UserRole.ADMIN.value, UserRole.ANALYST.value]


def _get_period_with_rbac(
    db: Session,
    period_id: UUID,
    user: UserProfile,
    allowed_roles: List[str],
) -> tuple[ReportingPeriod, OrganizationMembership]:
    period = db.query(ReportingPeriod).filter(ReportingPeriod.id == period_id).first()
    if not period:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Reporting period '{period_id}' not found",
        )
    membership = _require_org_membership(db, user, period.org_id, allowed_roles)
    return period, membership


def _get_gap_with_rbac(
    db: Session,
    gap_id: UUID,
    user: UserProfile,
    allowed_roles: List[str],
) -> tuple[EvidenceGap, OrganizationMembership]:
    gap = db.query(EvidenceGap).filter(EvidenceGap.id == gap_id).first()
    if not gap:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Evidence gap '{gap_id}' not found",
        )
    membership = _require_org_membership(db, user, gap.org_id, allowed_roles)
    return gap, membership


def _map_workflow_error(exc: Exception) -> HTTPException:
    if isinstance(exc, WorkflowPermissionError):
        return HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc))
    if isinstance(exc, WorkflowStateError):
        return HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc))
    if isinstance(exc, WorkflowValidationError):
        return HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc))
    return HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))


@router.post(
    "/reporting-periods/{period_id}/gaps/scan",
    response_model=GapSummaryResponse,
    summary="Scan reporting period for evidence gaps",
    description="Detects all 12 completeness, provenance, factor, coverage, and calculation gaps.",
)
def scan_gaps(
    period_id: UUID,
    current_user: UserProfile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> GapSummaryResponse:
    period, membership = _get_period_with_rbac(db, period_id, current_user, ALL_ROLES)
    summary = scan_reporting_period_gaps(
        db,
        org_id=period.org_id,
        period_id=period.id,
        actor_id=current_user.id,
        actor_role=membership.role,
    )
    return GapSummaryResponse(**summary)


@router.get(
    "/reporting-periods/{period_id}/gaps",
    response_model=GapSummaryResponse,
    summary="List evidence gaps for a reporting period",
)
def list_gaps(
    period_id: UUID,
    severity: Optional[str] = Query(default=None),
    gap_status: Optional[str] = Query(default=None, alias="status"),
    issue_type: Optional[str] = Query(default=None),
    current_user: UserProfile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> GapSummaryResponse:
    period, _ = _get_period_with_rbac(db, period_id, current_user, ALL_ROLES)

    query = db.query(EvidenceGap).filter(
        EvidenceGap.org_id == period.org_id,
        EvidenceGap.reporting_period_id == period.id,
    )
    if severity:
        query = query.filter(EvidenceGap.severity == severity.upper())
    if gap_status:
        query = query.filter(EvidenceGap.status == gap_status.upper())
    if issue_type:
        query = query.filter(EvidenceGap.issue_type == issue_type.upper())

    gaps = query.order_by(EvidenceGap.detected_at.desc()).all()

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
    coverage = compute_period_coverage(period, evidence_files, [a for a in activities if _is_active_activity(a)])

    all_period_gaps = (
        db.query(EvidenceGap)
        .filter(EvidenceGap.org_id == period.org_id, EvidenceGap.reporting_period_id == period.id)
        .order_by(EvidenceGap.detected_at.desc())
        .all()
    )
    summary = build_gap_summary_payload(period=period, gaps=all_period_gaps, coverage=coverage)
    summary["gaps"] = gaps
    return GapSummaryResponse(**summary)


@router.get(
    "/reporting-periods/{period_id}/coverage",
    response_model=PeriodCoverageResponse,
    summary="Get reporting period completeness coverage breakdown",
)
def get_period_coverage(
    period_id: UUID,
    current_user: UserProfile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> PeriodCoverageResponse:
    period, _ = _get_period_with_rbac(db, period_id, current_user, ALL_ROLES)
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
    return PeriodCoverageResponse(**cov)


@router.get(
    "/evidence-gaps/{gap_id}",
    response_model=EvidenceGapDetailResponse,
    summary="Get evidence gap details and full resolution history",
)
def get_gap_detail(
    gap_id: UUID,
    current_user: UserProfile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> EvidenceGapDetailResponse:
    gap, _ = _get_gap_with_rbac(db, gap_id, current_user, ALL_ROLES)
    return EvidenceGapDetailResponse.model_validate(gap)


@router.post(
    "/evidence-gaps/{gap_id}/resolve",
    response_model=EvidenceGapDetailResponse,
    summary="Resolve an evidence gap or record a documented exception (Analyst/Admin)",
)
def resolve_gap_endpoint(
    gap_id: UUID,
    payload: ResolveGapRequest,
    current_user: UserProfile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> EvidenceGapDetailResponse:
    gap, membership = _get_gap_with_rbac(db, gap_id, current_user, RESOLVE_ROLES)
    try:
        updated_gap, _ = svc_resolve_gap(
            db,
            gap=gap,
            resolution_type=payload.resolution_type,
            resolution_note=payload.resolution_note,
            actor=current_user,
            actor_role=membership.role,
            evidence_file_id=payload.evidence_file_id,
        )
        mark_submitted_worksheets_stale(
            db,
            org_id=gap.org_id,
            period_id=gap.reporting_period_id,
            reason=f"Gap '{gap.title}' resolution updated ({updated_gap.status}).",
            actor_id=current_user.id,
            actor_role=membership.role,
            commit=True,
        )
    except (WorkflowPermissionError, WorkflowStateError, WorkflowValidationError) as exc:
        raise _map_workflow_error(exc) from exc
    return EvidenceGapDetailResponse.model_validate(updated_gap)


@router.post(
    "/evidence-gaps/{gap_id}/reopen",
    response_model=EvidenceGapDetailResponse,
    summary="Reopen a resolved or documented-exception gap",
)
def reopen_gap_endpoint(
    gap_id: UUID,
    payload: ReopenGapRequest,
    current_user: UserProfile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> EvidenceGapDetailResponse:
    gap, membership = _get_gap_with_rbac(db, gap_id, current_user, ALL_ROLES)
    try:
        updated_gap, _ = svc_reopen_gap(
            db,
            gap=gap,
            reason=payload.reason,
            actor=current_user,
            actor_role=membership.role,
        )
    except (WorkflowPermissionError, WorkflowStateError, WorkflowValidationError) as exc:
        raise _map_workflow_error(exc) from exc
    return EvidenceGapDetailResponse.model_validate(updated_gap)

"""
CarbonLedger AI — Deterministic Calculation & Factor Matching Router
====================================================================
Authenticated, tenant-isolated endpoints for:
- Running deterministic carbon calculations (`POST /api/calculations/run`).
- Querying historical calculation runs, results, and execution logs.
- Inspecting candidate factor matches and performing authorized manual selection.
"""

from __future__ import annotations

import math
import uuid
from datetime import datetime, timezone
from typing import List, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import desc, func, or_, select
from sqlalchemy.orm import Session

from app.api.routers.activities import (
    _get_accessible_org_ids,
    _get_record_with_rbac,
    _require_org_membership,
)
from app.core.auth import get_current_user
from app.core.database import get_db
from app.core.logging import get_logger
from app.models.audit import AuditEvent
from app.models.calculation import (
    CalculationLog,
    CalculationResult,
    CalculationRun,
)
from app.models.enums import FactorOwnershipScope, UserRole
from app.models.evidence import ActivityRecord
from app.models.factor import EmissionFactor
from app.models.organization import UserProfile
from app.schemas.calculations import (
    ActivityFactorMatchesResponse,
    CalculationLogResponse,
    CalculationResultResponse,
    CalculationRunRequest,
    CalculationRunResponse,
    PaginatedCalculationResultResponse,
    PaginatedCalculationRunResponse,
    SelectManualFactorRequest,
)
from app.services.approval_workflow import mark_submitted_worksheets_stale
from app.services.calculation_engine import (
    execute_calculation_run,
    mark_calculations_stale_for_activity,
)
from app.services.factor_matcher import match_emission_factor, serialize_factor_candidate

router = APIRouter(tags=["Calculations"])
logger = get_logger(__name__)

ALL_ROLES = [UserRole.ADMIN.value, UserRole.ANALYST.value, UserRole.AUDITOR.value]
WRITE_ROLES = [UserRole.ADMIN.value, UserRole.ANALYST.value]
ADMIN_ONLY = [UserRole.ADMIN.value]


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _to_run_response(run: CalculationRun) -> CalculationRunResponse:
    return CalculationRunResponse(
        id=run.id,
        organization_id=run.org_id,
        reporting_period_id=run.period_id,
        factor_set_id=run.factor_set_id,
        factor_set_version=run.factor_set_version,
        status=run.status,
        calc_engine_version=run.calc_engine_version,
        rounding_policy=run.rounding_policy,
        total_records_processed=run.total_records_processed,
        matched_count=run.matched_count,
        missing_count=run.missing_count,
        ambiguous_count=run.ambiguous_count,
        error_count=run.error_count,
        total_emissions_kg_co2e=run.total_emissions_kg_co2e,
        total_emissions_t_co2e=run.total_emissions_t_co2e,
        scope1_kg_co2e=run.scope1_kg_co2e,
        scope2_kg_co2e=run.scope2_kg_co2e,
        scope3_kg_co2e=run.scope3_kg_co2e,
        triggered_by=run.triggered_by,
        started_at=run.started_at,
        completed_at=run.completed_at,
        error_summary=run.error_summary,
        created_at=run.created_at,
    )


def _to_result_response(
    res: CalculationResult,
    activity: Optional[ActivityRecord] = None,
) -> CalculationResultResponse:
    return CalculationResultResponse(
        id=res.id,
        organization_id=res.org_id,
        reporting_period_id=res.period_id,
        run_id=res.run_id,
        activity_record_id=res.activity_record_id,
        activity_type=(activity.activity_type or activity.evidence_type) if activity else None,
        activity_description=(
            f"{activity.supplier_name or ''} {activity.invoice_number or ''}".strip() or None
            if activity
            else None
        ),
        original_quantity=activity.raw_value if activity else None,
        original_unit=activity.raw_unit if activity else None,
        emission_factor_id=res.emission_factor_id,
        factor_set_id=res.factor_set_id,
        factor_version=res.factor_version,
        factor_name=res.factor_name,
        factor_source=res.factor_source,
        activity_quantity=res.activity_quantity,
        activity_unit=res.activity_unit,
        emission_factor_value=res.emission_factor_value,
        emission_factor_unit=res.emission_factor_unit,
        formula=res.formula,
        unrounded_emissions=res.unrounded_emissions,
        rounded_emissions=res.rounded_emissions,
        emissions_t_co2e=res.emissions_t_co2e,
        result_unit=res.result_unit,
        scope=res.scope,
        calculation_status=res.calculation_status,
        match_outcome=res.match_outcome,
        candidate_factor_ids=res.candidate_factor_ids,
        warnings=res.warnings,
        gas_breakdown=res.gas_breakdown,
        is_manual_factor_override=res.is_manual_factor_override,
        override_reason=res.override_reason,
        is_stale=res.is_stale,
        stale_reason=res.stale_reason,
        evidence_file_id=res.evidence_file_id,
        source_locator=res.source_locator,
        normalization_rule_id=res.normalization_rule_id,
        calc_engine_version=res.calc_engine_version,
        created_at=res.created_at,
    )


def _get_run_with_rbac(
    db: Session,
    run_id: UUID,
    current_user: UserProfile,
    allowed_roles: List[str],
) -> CalculationRun:
    run = db.execute(select(CalculationRun).where(CalculationRun.id == run_id)).scalar_one_or_none()
    if not run:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Calculation run '{run_id}' not found",
        )
    _require_org_membership(db, current_user, run.org_id, allowed_roles)
    return run


@router.post(
    "/calculations/run",
    response_model=CalculationRunResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Execute deterministic carbon calculation run",
    description=(
        "Matches verified activity records to approved emission factors using Python Decimal. "
        "Requires Analyst or Admin role; unverified override requires Admin role."
    ),
)
def run_calculations(
    payload: CalculationRunRequest,
    current_user: UserProfile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CalculationRunResponse:
    req_roles = ADMIN_ONLY if payload.allow_unverified_override else WRITE_ROLES
    _require_org_membership(db, current_user, payload.organization_id, req_roles)

    run = execute_calculation_run(
        db=db,
        org_id=payload.organization_id,
        triggered_by=current_user.id,
        period_id=payload.reporting_period_id,
        factor_set_id=payload.factor_set_id,
        activity_ids=payload.activity_ids,
        manual_factor_selections=payload.manual_factor_selections,
        allow_unverified_override=payload.allow_unverified_override,
        override_reason=payload.override_reason,
    )
    if payload.reporting_period_id is not None:
        mark_submitted_worksheets_stale(
            db,
            org_id=payload.organization_id,
            period_id=payload.reporting_period_id,
            reason=f"New calculation run ({run.id}) executed after submission.",
            actor_id=current_user.id,
            commit=True,
        )
    return _to_run_response(run)


@router.get(
    "/calculations",
    response_model=PaginatedCalculationRunResponse,
    summary="List historical calculation runs",
)
def list_calculation_runs(
    organization_id: Optional[UUID] = Query(None),
    period_id: Optional[UUID] = Query(None),
    status_filter: Optional[str] = Query(None, alias="status"),
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
    current_user: UserProfile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> PaginatedCalculationRunResponse:
    if organization_id is not None:
        _require_org_membership(db, current_user, organization_id, ALL_ROLES)
        scoped_org_ids = [organization_id]
    else:
        scoped_org_ids = _get_accessible_org_ids(db, current_user.id)

    if not scoped_org_ids:
        return PaginatedCalculationRunResponse(items=[], total=0, page=page, size=size, pages=0)

    stmt = select(CalculationRun).where(CalculationRun.org_id.in_(scoped_org_ids))
    if period_id is not None:
        stmt = stmt.where(CalculationRun.period_id == period_id)
    if status_filter:
        stmt = stmt.where(CalculationRun.status == status_filter)

    total = db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    runs = db.execute(
        stmt.order_by(desc(CalculationRun.created_at))
        .offset((page - 1) * size)
        .limit(size)
    ).scalars().all()
    pages = math.ceil(total / size) if total > 0 else 0

    return PaginatedCalculationRunResponse(
        items=[_to_run_response(r) for r in runs],
        total=total,
        page=page,
        size=size,
        pages=pages,
    )


@router.get(
    "/calculations/{run_id}",
    response_model=CalculationRunResponse,
    summary="Get calculation run summary",
)
def get_calculation_run(
    run_id: UUID,
    current_user: UserProfile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CalculationRunResponse:
    run = _get_run_with_rbac(db, run_id, current_user, ALL_ROLES)
    return _to_run_response(run)


@router.get(
    "/calculations/{run_id}/results",
    response_model=PaginatedCalculationResultResponse,
    summary="List granular calculation results for a run",
)
def list_calculation_results(
    run_id: UUID,
    calculation_status: Optional[str] = Query(None),
    scope: Optional[str] = Query(None),
    is_stale: Optional[bool] = Query(None),
    page: int = Query(1, ge=1),
    size: int = Query(50, ge=1, le=200),
    current_user: UserProfile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> PaginatedCalculationResultResponse:
    run = _get_run_with_rbac(db, run_id, current_user, ALL_ROLES)

    stmt = select(CalculationResult).where(
        CalculationResult.run_id == run.id,
        CalculationResult.org_id == run.org_id,
    )
    if calculation_status:
        stmt = stmt.where(CalculationResult.calculation_status == calculation_status)
    if scope:
        stmt = stmt.where(CalculationResult.scope == scope)
    if is_stale is not None:
        stmt = stmt.where(CalculationResult.is_stale == is_stale)

    total = db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    rows = db.execute(
        stmt.order_by(CalculationResult.created_at, CalculationResult.id)
        .offset((page - 1) * size)
        .limit(size)
    ).scalars().all()

    act_ids = [r.activity_record_id for r in rows]
    activities_map = {}
    if act_ids:
        acts = db.execute(select(ActivityRecord).where(ActivityRecord.id.in_(act_ids))).scalars().all()
        activities_map = {a.id: a for a in acts}

    pages = math.ceil(total / size) if total > 0 else 0
    return PaginatedCalculationResultResponse(
        items=[_to_result_response(r, activities_map.get(r.activity_record_id)) for r in rows],
        total=total,
        page=page,
        size=size,
        pages=pages,
    )


@router.get(
    "/calculations/{run_id}/logs",
    response_model=List[CalculationLogResponse],
    summary="List calculation execution and factor matching logs for a run",
)
def list_calculation_logs(
    run_id: UUID,
    current_user: UserProfile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> List[CalculationLogResponse]:
    run = _get_run_with_rbac(db, run_id, current_user, ALL_ROLES)
    logs = db.execute(
        select(CalculationLog)
        .where(CalculationLog.run_id == run.id, CalculationLog.org_id == run.org_id)
        .order_by(CalculationLog.created_at)
    ).scalars().all()
    return [CalculationLogResponse.model_validate(l) for l in logs]


@router.get(
    "/activities/{activity_id}/factor-matches",
    response_model=ActivityFactorMatchesResponse,
    summary="Inspect candidate emission factor matches for an activity record",
)
def get_activity_factor_matches(
    activity_id: UUID,
    factor_set_id: Optional[UUID] = Query(None),
    current_user: UserProfile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ActivityFactorMatchesResponse:
    record = _get_record_with_rbac(db, activity_id, current_user, ALL_ROLES)
    decision = match_emission_factor(db=db, record=record, factor_set_id=factor_set_id)

    return ActivityFactorMatchesResponse(
        activity_record_id=record.id,
        outcome=decision.outcome.value,
        matched_factor=(
            serialize_factor_candidate(decision.matched_factor)
            if decision.matched_factor
            else None
        ),
        candidates=decision.candidates,
        reasons=decision.reasons,
        diagnostics={
            k: (v.isoformat() if hasattr(v, "isoformat") else v)
            for k, v in decision.diagnostics.items()
        },
    )


@router.post(
    "/activities/{activity_id}/select-factor",
    response_model=ActivityFactorMatchesResponse,
    summary="Authorize manual emission factor selection for disambiguation",
    description="Permits Analyst or Admin to explicitly choose an approved factor when multiple match. Logs audit event and marks prior calculations stale.",
)
def select_manual_factor(
    activity_id: UUID,
    payload: SelectManualFactorRequest,
    current_user: UserProfile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ActivityFactorMatchesResponse:
    record = _get_record_with_rbac(db, activity_id, current_user, WRITE_ROLES)

    factor = db.execute(
        select(EmissionFactor).where(
            EmissionFactor.id == payload.emission_factor_id,
            or_(
                EmissionFactor.org_id == record.org_id,
                EmissionFactor.ownership_scope == FactorOwnershipScope.PUBLIC_SHARED.value,
            ),
        )
    ).scalar_one_or_none()

    if not factor:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Emission factor '{payload.emission_factor_id}' not found in authorized organization scope",
        )

    decision = match_emission_factor(
        db=db,
        record=record,
        manual_factor_id=payload.emission_factor_id,
    )
    if decision.outcome.value != "MATCHED":
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Selected factor cannot be applied ({decision.outcome.value}): {'; '.join(decision.reasons)}",
        )

    record.manual_factor_id = payload.emission_factor_id
    record.manual_factor_set_by = current_user.id
    record.manual_factor_reason = payload.reason.strip()
    record.manual_factor_selected_at = _utc_now()

    mark_calculations_stale_for_activity(
        db,
        record.id,
        reason=f"Manual emission factor '{factor.factor_id}' selected: {payload.reason.strip()}",
    )
    mark_submitted_worksheets_stale(
        db,
        org_id=record.org_id,
        period_id=record.period_id,
        reason=f"Manual emission factor changed on activity '{record.id}'.",
        actor_id=current_user.id,
        commit=False,
    )

    db.add(
        AuditEvent(
            id=uuid.uuid4(),
            org_id=record.org_id,
            user_id=current_user.id,
            action="activity.select_factor",
            entity_type="activity_record",
            entity_id=str(record.id),
            new_values={
                "manual_factor_id": str(factor.id),
                "factor_id": factor.factor_id,
                "reason": payload.reason.strip(),
            },
        )
    )
    db.commit()

    return ActivityFactorMatchesResponse(
        activity_record_id=record.id,
        outcome=decision.outcome.value,
        matched_factor=serialize_factor_candidate(factor),
        candidates=decision.candidates,
        reasons=decision.reasons,
        diagnostics={
            k: (v.isoformat() if hasattr(v, "isoformat") else v)
            for k, v in decision.diagnostics.items()
        },
    )

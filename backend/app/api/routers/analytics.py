"""
CarbonLedger AI — Scope Classification & Carbon Analytics Router (Phase 9)
==========================================================================
Exposes deterministic Scope 1/2/3 classification endpoints, GHG Protocol Scope 3
category registry & applicability management, boundary settings, carbon analytics,
year-on-year comparisons, and verified emissions intensity metrics.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import List, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.routers.activities import (
    _get_accessible_org_ids,
    _get_record_with_rbac,
    _require_org_membership,
)
from app.core.auth import get_current_user
from app.core.database import get_db
from app.models.analytics import EmissionsIntensityMetric, ReportingBoundarySetting
from app.models.audit import AuditEvent
from app.models.enums import UserRole
from app.models.organization import UserProfile
from app.models.reporting_period import ReportingPeriod
from app.schemas.analytics import (
    ActivityScopeClassificationResponse,
    AnalyticsOverviewResponse,
    BoundarySettingResponse,
    BoundarySettingUpsertRequest,
    CategoryBreakdownResponse,
    ClassifyScopeRequest,
    IntensityMetricCreateRequest,
    IntensityMetricResultItem,
    IntensityMetricsResponse,
    MonthlyTrendResponse,
    ReportingPeriodComparisonResponse,
    ReviewClassificationRequest,
    Scope3CategoryDefinition,
    Scope3CategoryStatusResponse,
    Scope3CategoryUpdateRequest,
    ScopeBreakdownResponse,
    TopEmissionSourcesResponse,
    YearOnYearComparisonResponse,
)
from app.services.carbon_analytics import (
    create_intensity_metric,
    get_analytics_overview,
    get_category_breakdown,
    get_intensity_metrics,
    get_monthly_trend,
    get_reporting_period_comparison,
    get_scope_breakdown,
    get_top_emission_sources,
    get_year_on_year_comparison,
    verify_intensity_metric,
)
from app.services.scope_classifier import (
    GHG_SCOPE3_CATEGORIES,
    ScopeClassificationLockError,
    ScopeClassificationValidationError,
    classify_activity_scope,
    get_effective_boundary_setting,
    list_scope3_category_statuses,
    review_activity_scope_classification,
    upsert_scope3_category_status,
)

router = APIRouter(tags=["Carbon Analytics & Scope Classification"])

ALL_ROLES = [UserRole.ADMIN.value, UserRole.ANALYST.value, UserRole.AUDITOR.value]
ANALYST_OR_ADMIN = [UserRole.ADMIN.value, UserRole.ANALYST.value]
AUDITOR_OR_ADMIN = [UserRole.ADMIN.value, UserRole.AUDITOR.value]


def _resolve_org_scope(
    db: Session,
    user: UserProfile,
    organization_id: Optional[UUID],
    reporting_period_id: Optional[UUID],
    allowed_roles: List[str],
) -> UUID:
    if reporting_period_id is not None:
        period = db.query(ReportingPeriod).filter(ReportingPeriod.id == reporting_period_id).first()
        if not period:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Reporting period '{reporting_period_id}' not found",
            )
        if organization_id is not None and period.org_id != organization_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Reporting period does not belong to the specified organization",
            )
        _require_org_membership(db, user, period.org_id, allowed_roles)
        return period.org_id

    if organization_id is not None:
        _require_org_membership(db, user, organization_id, allowed_roles)
        return organization_id

    accessible = _get_accessible_org_ids(db, user.id)
    if not accessible:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User has no active organization memberships",
        )
    _require_org_membership(db, user, accessible[0], allowed_roles)
    return accessible[0]


@router.get("/analytics/overview", response_model=AnalyticsOverviewResponse)
def analytics_overview(
    organization_id: Optional[UUID] = Query(default=None),
    reporting_period_id: Optional[UUID] = Query(default=None),
    calculation_run_id: Optional[UUID] = Query(default=None),
    worksheet_version_id: Optional[UUID] = Query(default=None),
    save_snapshot: bool = Query(default=False),
    current_user: UserProfile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AnalyticsOverviewResponse:
    org_id = _resolve_org_scope(db, current_user, organization_id, reporting_period_id, ALL_ROLES)
    data = get_analytics_overview(
        db,
        org_id=org_id,
        period_id=reporting_period_id,
        calculation_run_id=calculation_run_id,
        worksheet_version_id=worksheet_version_id,
        persist_snapshot=save_snapshot,
        actor=current_user,
    )
    return AnalyticsOverviewResponse(**data)


@router.get("/analytics/scope-breakdown", response_model=ScopeBreakdownResponse)
def analytics_scope_breakdown(
    organization_id: Optional[UUID] = Query(default=None),
    reporting_period_id: Optional[UUID] = Query(default=None),
    calculation_run_id: Optional[UUID] = Query(default=None),
    worksheet_version_id: Optional[UUID] = Query(default=None),
    current_user: UserProfile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ScopeBreakdownResponse:
    org_id = _resolve_org_scope(db, current_user, organization_id, reporting_period_id, ALL_ROLES)
    data = get_scope_breakdown(
        db,
        org_id=org_id,
        period_id=reporting_period_id,
        calculation_run_id=calculation_run_id,
        worksheet_version_id=worksheet_version_id,
    )
    return ScopeBreakdownResponse(**data)


@router.get("/analytics/monthly-trend", response_model=MonthlyTrendResponse)
def analytics_monthly_trend(
    organization_id: Optional[UUID] = Query(default=None),
    reporting_period_id: Optional[UUID] = Query(default=None),
    calculation_run_id: Optional[UUID] = Query(default=None),
    worksheet_version_id: Optional[UUID] = Query(default=None),
    current_user: UserProfile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> MonthlyTrendResponse:
    org_id = _resolve_org_scope(db, current_user, organization_id, reporting_period_id, ALL_ROLES)
    data = get_monthly_trend(
        db,
        org_id=org_id,
        period_id=reporting_period_id,
        calculation_run_id=calculation_run_id,
        worksheet_version_id=worksheet_version_id,
    )
    return MonthlyTrendResponse(**data)


@router.get("/analytics/category-breakdown", response_model=CategoryBreakdownResponse)
def analytics_category_breakdown(
    organization_id: Optional[UUID] = Query(default=None),
    reporting_period_id: Optional[UUID] = Query(default=None),
    calculation_run_id: Optional[UUID] = Query(default=None),
    worksheet_version_id: Optional[UUID] = Query(default=None),
    current_user: UserProfile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CategoryBreakdownResponse:
    org_id = _resolve_org_scope(db, current_user, organization_id, reporting_period_id, ALL_ROLES)
    data = get_category_breakdown(
        db,
        org_id=org_id,
        period_id=reporting_period_id,
        calculation_run_id=calculation_run_id,
        worksheet_version_id=worksheet_version_id,
    )
    return CategoryBreakdownResponse(**data)


@router.get("/analytics/top-emission-sources", response_model=TopEmissionSourcesResponse)
def analytics_top_sources(
    organization_id: Optional[UUID] = Query(default=None),
    reporting_period_id: Optional[UUID] = Query(default=None),
    calculation_run_id: Optional[UUID] = Query(default=None),
    worksheet_version_id: Optional[UUID] = Query(default=None),
    page: int = Query(default=1, ge=1),
    size: int = Query(default=10, ge=1, le=100),
    current_user: UserProfile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> TopEmissionSourcesResponse:
    org_id = _resolve_org_scope(db, current_user, organization_id, reporting_period_id, ALL_ROLES)
    data = get_top_emission_sources(
        db,
        org_id=org_id,
        period_id=reporting_period_id,
        calculation_run_id=calculation_run_id,
        worksheet_version_id=worksheet_version_id,
        page=page,
        size=size,
    )
    return TopEmissionSourcesResponse(**data)


@router.get("/analytics/reporting-period-comparison", response_model=ReportingPeriodComparisonResponse)
def analytics_period_comparison(
    organization_id: Optional[UUID] = Query(default=None),
    current_user: UserProfile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ReportingPeriodComparisonResponse:
    org_id = _resolve_org_scope(db, current_user, organization_id, None, ALL_ROLES)
    data = get_reporting_period_comparison(db, org_id=org_id)
    return ReportingPeriodComparisonResponse(**data)


@router.get("/analytics/year-on-year", response_model=YearOnYearComparisonResponse)
def analytics_year_on_year(
    organization_id: Optional[UUID] = Query(default=None),
    current_period_id: Optional[UUID] = Query(default=None),
    previous_period_id: Optional[UUID] = Query(default=None),
    current_user: UserProfile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> YearOnYearComparisonResponse:
    org_id = _resolve_org_scope(db, current_user, organization_id, current_period_id, ALL_ROLES)
    if previous_period_id is not None:
        _resolve_org_scope(db, current_user, org_id, previous_period_id, ALL_ROLES)
    data = get_year_on_year_comparison(
        db,
        org_id=org_id,
        current_period_id=current_period_id,
        previous_period_id=previous_period_id,
    )
    return YearOnYearComparisonResponse(**data)


@router.get("/analytics/intensity", response_model=IntensityMetricsResponse)
def analytics_intensity(
    organization_id: Optional[UUID] = Query(default=None),
    reporting_period_id: Optional[UUID] = Query(default=None),
    calculation_run_id: Optional[UUID] = Query(default=None),
    worksheet_version_id: Optional[UUID] = Query(default=None),
    current_user: UserProfile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> IntensityMetricsResponse:
    org_id = _resolve_org_scope(db, current_user, organization_id, reporting_period_id, ALL_ROLES)
    data = get_intensity_metrics(
        db,
        org_id=org_id,
        period_id=reporting_period_id,
        calculation_run_id=calculation_run_id,
        worksheet_version_id=worksheet_version_id,
    )
    return IntensityMetricsResponse(**data)


@router.post(
    "/analytics/intensity",
    response_model=IntensityMetricResultItem,
    status_code=status.HTTP_201_CREATED,
)
def create_intensity_denominator(
    payload: IntensityMetricCreateRequest,
    current_user: UserProfile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> IntensityMetricResultItem:
    _require_org_membership(db, current_user, payload.organization_id, ANALYST_OR_ADMIN)
    try:
        create_intensity_metric(
            db,
            org_id=payload.organization_id,
            reporting_period_id=payload.reporting_period_id,
            metric_name=payload.metric_name,
            numerator_scope=payload.numerator_scope,
            denominator_value=payload.denominator_value,
            denominator_unit=payload.denominator_unit,
            source_evidence_id=payload.source_evidence_id,
            source_reference=payload.source_reference,
            methodology=payload.methodology,
            actor=current_user,
        )
        res = get_intensity_metrics(
            db,
            org_id=payload.organization_id,
            period_id=payload.reporting_period_id,
        )
        return IntensityMetricResultItem(**res["metrics"][0])
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc


@router.post(
    "/analytics/intensity/{metric_id}/verify",
    response_model=IntensityMetricResultItem,
)
def verify_intensity_denominator_endpoint(
    metric_id: UUID,
    current_user: UserProfile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> IntensityMetricResultItem:
    metric = db.query(EmissionsIntensityMetric).filter(EmissionsIntensityMetric.id == metric_id).first()
    if not metric:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Intensity metric not found")
    _require_org_membership(db, current_user, metric.org_id, AUDITOR_OR_ADMIN)
    try:
        updated = verify_intensity_metric(db, metric=metric, actor=current_user)
        res = get_intensity_metrics(
            db,
            org_id=updated.org_id,
            period_id=updated.reporting_period_id,
        )
        matched = next(m for m in res["metrics"] if m["id"] == updated.id)
        return IntensityMetricResultItem(**matched)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc


@router.post(
    "/activities/{activity_id}/classify-scope",
    response_model=ActivityScopeClassificationResponse,
)
def classify_activity_scope_endpoint(
    activity_id: UUID,
    payload: Optional[ClassifyScopeRequest] = None,
    current_user: UserProfile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ActivityScopeClassificationResponse:
    record = _get_record_with_rbac(db, activity_id, current_user, ANALYST_OR_ADMIN)
    membership = _require_org_membership(db, current_user, record.org_id, ANALYST_OR_ADMIN)
    try:
        cls_row = classify_activity_scope(
            db,
            record=record,
            actor=current_user,
            actor_role=membership.role,
            ownership_control=payload.ownership_control if payload else None,
            activity_category=payload.activity_category if payload else None,
            methodology=payload.methodology if payload else None,
            analyst_scope=payload.analyst_scope if payload else None,
            scope3_category_number=payload.scope3_category_number if payload else None,
            calculation_result_id=payload.calculation_result_id if payload else None,
            notes=payload.notes if payload else None,
        )
        return ActivityScopeClassificationResponse.model_validate(cls_row)
    except ScopeClassificationLockError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except ScopeClassificationValidationError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc


@router.post(
    "/activities/{activity_id}/review-classification",
    response_model=ActivityScopeClassificationResponse,
)
def review_activity_scope_endpoint(
    activity_id: UUID,
    payload: ReviewClassificationRequest,
    current_user: UserProfile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ActivityScopeClassificationResponse:
    record = _get_record_with_rbac(db, activity_id, current_user, AUDITOR_OR_ADMIN)
    membership = _require_org_membership(db, current_user, record.org_id, AUDITOR_OR_ADMIN)
    try:
        cls_row = review_activity_scope_classification(
            db,
            record=record,
            actor=current_user,
            actor_role=membership.role,
            decision=payload.decision,
            review_comments=payload.review_comments,
            override_scope=payload.override_scope,
            scope3_category_number=payload.scope3_category_number,
        )
        return ActivityScopeClassificationResponse.model_validate(cls_row)
    except ScopeClassificationLockError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except ScopeClassificationValidationError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc


@router.get("/scope3/categories", response_model=List[Scope3CategoryDefinition])
def list_scope3_categories_catalog(
    current_user: UserProfile = Depends(get_current_user),  # noqa: ARG001
) -> List[Scope3CategoryDefinition]:
    return [
        Scope3CategoryDefinition(
            category_number=num,
            name=meta["name"],
            direction=meta["direction"],
            description=meta["description"],
        )
        for num, meta in sorted(GHG_SCOPE3_CATEGORIES.items())
    ]


@router.get("/scope3/category-status", response_model=List[Scope3CategoryStatusResponse])
def get_scope3_category_status(
    organization_id: Optional[UUID] = Query(default=None),
    reporting_period_id: Optional[UUID] = Query(default=None),
    current_user: UserProfile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> List[Scope3CategoryStatusResponse]:
    org_id = _resolve_org_scope(db, current_user, organization_id, reporting_period_id, ALL_ROLES)
    items = list_scope3_category_statuses(db, org_id=org_id, reporting_period_id=reporting_period_id)
    return [Scope3CategoryStatusResponse(**it) for it in items]


@router.put("/scope3/category-status/{category_number}", response_model=Scope3CategoryStatusResponse)
def update_scope3_category_status_endpoint(
    category_number: int,
    payload: Scope3CategoryUpdateRequest,
    organization_id: Optional[UUID] = Query(default=None),
    current_user: UserProfile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Scope3CategoryStatusResponse:
    org_id = _resolve_org_scope(
        db, current_user, organization_id, payload.reporting_period_id, ANALYST_OR_ADMIN
    )
    try:
        upsert_scope3_category_status(
            db,
            org_id=org_id,
            reporting_period_id=payload.reporting_period_id,
            category_number=category_number,
            applicability_status=payload.applicability_status,
            justification=payload.justification,
            methodology=payload.methodology,
            actor=current_user,
        )
        statuses = list_scope3_category_statuses(
            db, org_id=org_id, reporting_period_id=payload.reporting_period_id
        )
        matched = next(s for s in statuses if s["category_number"] == category_number)
        return Scope3CategoryStatusResponse(**matched)
    except ScopeClassificationValidationError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc


@router.get("/organizations/{org_id}/boundary-settings", response_model=Optional[BoundarySettingResponse])
def get_org_boundary_settings(
    org_id: UUID,
    reporting_period_id: Optional[UUID] = Query(default=None),
    current_user: UserProfile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Optional[BoundarySettingResponse]:
    _require_org_membership(db, current_user, org_id, ALL_ROLES)
    setting = get_effective_boundary_setting(db, org_id, reporting_period_id)
    return BoundarySettingResponse.model_validate(setting) if setting else None


@router.put("/organizations/{org_id}/boundary-settings", response_model=BoundarySettingResponse)
def upsert_org_boundary_settings(
    org_id: UUID,
    payload: BoundarySettingUpsertRequest,
    current_user: UserProfile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> BoundarySettingResponse:
    _require_org_membership(db, current_user, org_id, ANALYST_OR_ADMIN)
    prior = (
        db.query(ReportingBoundarySetting)
        .filter(
            ReportingBoundarySetting.org_id == org_id,
            ReportingBoundarySetting.reporting_period_id == payload.reporting_period_id,
            ReportingBoundarySetting.is_active == True,  # noqa: E712
        )
        .all()
    )
    for row in prior:
        row.is_active = False

    now = datetime.now(timezone.utc)
    setting = ReportingBoundarySetting(
        id=uuid.uuid4(),
        org_id=org_id,
        reporting_period_id=payload.reporting_period_id,
        consolidation_approach=payload.consolidation_approach.value,
        include_scope1=payload.include_scope1,
        include_scope2=payload.include_scope2,
        include_scope3=payload.include_scope3,
        equity_share_pct=payload.equity_share_pct,
        ownership_notes=payload.ownership_notes,
        version="1.0",
        is_active=True,
        updated_by=current_user.id,
        created_at=now,
        updated_at=now,
    )
    db.add(setting)
    db.add(
        AuditEvent(
            id=uuid.uuid4(),
            org_id=org_id,
            user_id=current_user.id,
            action="boundary_setting.update",
            entity_type="reporting_boundary_setting",
            entity_id=str(setting.id),
            new_values={
                "consolidation_approach": setting.consolidation_approach,
                "reporting_period_id": str(payload.reporting_period_id) if payload.reporting_period_id else None,
            },
        )
    )
    db.commit()
    db.refresh(setting)
    return BoundarySettingResponse.model_validate(setting)

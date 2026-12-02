"""
CarbonLedger AI — Phase 9 Scope Classification & Carbon Analytics Schemas
=========================================================================
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any, Dict, List, Literal, Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import ConsolidationApproach, Scope3ApplicabilityStatus


class ClassifyScopeRequest(BaseModel):
    ownership_control: Optional[str] = Field(
        default=None,
        description="e.g. owned_controlled, purchased_energy, value_chain, leased_upstream, leased_downstream, third_party",
    )
    activity_category: Optional[str] = None
    methodology: Optional[str] = None
    analyst_scope: Optional[Literal["scope_1", "scope_2", "scope_3"]] = None
    scope3_category_number: Optional[int] = Field(default=None, ge=1, le=15)
    calculation_result_id: Optional[UUID] = None
    notes: Optional[str] = Field(default=None, max_length=2000)


class ReviewClassificationRequest(BaseModel):
    decision: Literal["APPROVE", "REJECT", "OVERRIDE"]
    review_comments: str = Field(..., min_length=3, max_length=2000)
    override_scope: Optional[Literal["scope_1", "scope_2", "scope_3"]] = None
    scope3_category_number: Optional[int] = Field(default=None, ge=1, le=15)


class ActivityScopeClassificationResponse(BaseModel):
    id: UUID
    org_id: UUID
    activity_record_id: UUID
    calculation_result_id: Optional[UUID] = None
    reporting_period_id: Optional[UUID] = None
    scope: str
    scope3_category_number: Optional[int] = None
    scope3_category_name: Optional[str] = None
    rule_id: Optional[UUID] = None
    rule_code: str
    classification_version: str
    classification_status: str
    classification_source: str
    ownership_control: Optional[str] = None
    boundary_approach: Optional[str] = None
    rationale: Optional[Dict[str, Any]] = None
    reviewer_id: Optional[UUID] = None
    reviewed_at: Optional[datetime] = None
    review_comments: Optional[str] = None
    is_active: bool
    is_locked: bool
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class Scope3CategoryDefinition(BaseModel):
    category_number: int
    name: str
    direction: str
    description: str


class Scope3CategoryStatusResponse(BaseModel):
    category_number: int
    category_name: str
    direction: str
    description: str
    applicability_status: str
    justification: Optional[str] = None
    methodology: Optional[str] = None
    classification_version: str
    reporting_period_id: Optional[UUID] = None
    updated_at: Optional[datetime] = None


class Scope3CategoryUpdateRequest(BaseModel):
    reporting_period_id: Optional[UUID] = None
    applicability_status: Scope3ApplicabilityStatus
    justification: Optional[str] = Field(default=None, max_length=2000)
    methodology: Optional[str] = Field(default=None, max_length=255)


class BoundarySettingUpsertRequest(BaseModel):
    reporting_period_id: Optional[UUID] = None
    consolidation_approach: ConsolidationApproach = ConsolidationApproach.OPERATIONAL_CONTROL
    include_scope1: bool = True
    include_scope2: bool = True
    include_scope3: bool = True
    equity_share_pct: Decimal = Field(default=Decimal("100.000"), ge=Decimal("0"), le=Decimal("100"))
    ownership_notes: Optional[str] = None


class BoundarySettingResponse(BaseModel):
    id: UUID
    org_id: UUID
    reporting_period_id: Optional[UUID] = None
    consolidation_approach: str
    include_scope1: bool
    include_scope2: bool
    include_scope3: bool
    equity_share_pct: Decimal
    ownership_notes: Optional[str] = None
    version: str
    is_active: bool
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class AnalyticsOverviewResponse(BaseModel):
    org_id: UUID
    reporting_period_id: Optional[UUID] = None
    period_name: Optional[str] = None
    calculation_run_id: Optional[UUID] = None
    worksheet_version_id: Optional[UUID] = None
    worksheet_workflow_status: Optional[str] = None
    is_approved_baseline: bool
    classification_version: str
    total_emissions_kg_co2e: Decimal
    total_emissions_t_co2e: Decimal
    scope1_t_co2e: Decimal
    scope2_t_co2e: Decimal
    scope3_t_co2e: Decimal
    unclassified_t_co2e: Decimal
    scope1_pct: Decimal
    scope2_pct: Decimal
    scope3_pct: Decimal
    record_count: int
    unclassified_count: int
    unclassified_activity_ids: List[str] = Field(default_factory=list)
    excluded_duplicate_count: int
    completeness_pct: Decimal
    open_critical_gaps: int
    data_quality_warnings: List[str] = Field(default_factory=list)


class ScopeShareItem(BaseModel):
    scope: str
    kg_co2e: Decimal
    t_co2e: Decimal
    pct_of_total: Decimal
    record_count: int


class Scope3CategoryBreakdownItem(Scope3CategoryStatusResponse):
    kg_co2e: Decimal
    t_co2e: Decimal
    pct_of_total: Decimal
    record_count: int


class ScopeBreakdownResponse(BaseModel):
    org_id: UUID
    reporting_period_id: Optional[UUID] = None
    is_approved_baseline: bool
    total_emissions_t_co2e: Decimal
    scopes: List[ScopeShareItem]
    scope3_categories: List[Scope3CategoryBreakdownItem]
    data_quality_warnings: List[str] = Field(default_factory=list)


class MonthlyTrendPoint(BaseModel):
    month: str
    total_kg_co2e: Decimal
    total_t_co2e: Decimal
    scope1_t_co2e: Decimal
    scope2_t_co2e: Decimal
    scope3_t_co2e: Decimal
    unclassified_t_co2e: Decimal
    record_count: int


class MonthlyTrendResponse(BaseModel):
    org_id: UUID
    reporting_period_id: Optional[UUID] = None
    is_approved_baseline: bool
    points: List[MonthlyTrendPoint]
    data_quality_warnings: List[str] = Field(default_factory=list)


class ActivityCategoryBreakdownItem(BaseModel):
    activity_type: str
    scope: str
    kg_co2e: Decimal
    t_co2e: Decimal
    pct_of_total: Decimal
    record_count: int
    activity_ids: List[str] = Field(default_factory=list)


class CategoryBreakdownResponse(BaseModel):
    org_id: UUID
    reporting_period_id: Optional[UUID] = None
    is_approved_baseline: bool
    categories: List[ActivityCategoryBreakdownItem]
    data_quality_warnings: List[str] = Field(default_factory=list)


class TopEmissionSourceItem(BaseModel):
    calculation_result_id: UUID
    activity_record_id: UUID
    activity_type: str
    supplier_name: Optional[str] = None
    scope: str
    scope3_category_number: Optional[int] = None
    factor_name: Optional[str] = None
    factor_version: Optional[str] = None
    evidence_file_id: Optional[UUID] = None
    source_locator: Optional[str] = None
    kg_co2e: Decimal
    t_co2e: Decimal
    pct_of_total: Decimal


class TopEmissionSourcesResponse(BaseModel):
    org_id: UUID
    reporting_period_id: Optional[UUID] = None
    is_approved_baseline: bool
    items: List[TopEmissionSourceItem]
    total: int
    page: int
    size: int
    data_quality_warnings: List[str] = Field(default_factory=list)


class ReportingPeriodComparisonItem(BaseModel):
    reporting_period_id: UUID
    period_name: str
    start_date: str
    end_date: str
    duration_days: int
    is_approved_baseline: bool
    consolidation_approach: str
    factor_set_version: Optional[str] = None
    total_t_co2e: Decimal
    scope1_t_co2e: Decimal
    scope2_t_co2e: Decimal
    scope3_t_co2e: Decimal
    completeness_pct: Decimal
    unclassified_count: int


class ReportingPeriodComparisonResponse(BaseModel):
    org_id: UUID
    periods: List[ReportingPeriodComparisonItem]
    comparison_warnings: List[str] = Field(default_factory=list)


class ScopeYoYChangeItem(BaseModel):
    scope: str
    current_t_co2e: Decimal
    previous_t_co2e: Decimal
    absolute_change_t_co2e: Decimal
    percentage_change: Optional[Decimal] = None


class YearOnYearComparisonResponse(BaseModel):
    org_id: UUID
    baseline_available: bool
    is_reliable: bool
    current_period_id: Optional[UUID] = None
    current_period_name: Optional[str] = None
    previous_period_id: Optional[UUID] = None
    previous_period_name: Optional[str] = None
    current_emissions_t_co2e: Optional[Decimal] = None
    previous_emissions_t_co2e: Optional[Decimal] = None
    absolute_change_t_co2e: Optional[Decimal] = None
    percentage_change: Optional[Decimal] = None
    scope_changes: List[ScopeYoYChangeItem] = Field(default_factory=list)
    comparison_warnings: List[str] = Field(default_factory=list)


class IntensityMetricCreateRequest(BaseModel):
    organization_id: UUID
    reporting_period_id: UUID
    metric_name: str = Field(..., min_length=2, max_length=255)
    numerator_scope: Literal["all", "scope_1", "scope_2", "scope_3"] = "all"
    denominator_value: Optional[Decimal] = Field(default=None, ge=Decimal("0"))
    denominator_unit: str = Field(..., min_length=1, max_length=80)
    source_evidence_id: Optional[UUID] = None
    source_reference: Optional[str] = Field(default=None, max_length=255)
    methodology: Optional[str] = Field(default=None, max_length=2000)


class IntensityMetricResultItem(BaseModel):
    id: UUID
    org_id: UUID
    reporting_period_id: UUID
    metric_name: str
    numerator_scope: str
    numerator_emissions_kg_co2e: Decimal
    numerator_emissions_t_co2e: Decimal
    denominator_value: Optional[Decimal] = None
    denominator_unit: str
    result_kg_co2e_per_unit: Optional[Decimal] = None
    result_t_co2e_per_unit: Optional[Decimal] = None
    result_unit: str
    status: str
    status_reason: Optional[str] = None
    is_verified: bool
    source_evidence_id: Optional[UUID] = None
    source_reference: Optional[str] = None
    methodology: Optional[str] = None
    created_at: datetime


class IntensityMetricsResponse(BaseModel):
    org_id: UUID
    reporting_period_id: Optional[UUID] = None
    metrics: List[IntensityMetricResultItem]
    data_quality_warnings: List[str] = Field(default_factory=list)

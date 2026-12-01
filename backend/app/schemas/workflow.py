"""
CarbonLedger AI — Evidence Gaps & Approval Workflow Schemas (Phase 7)
=====================================================================
Strict Pydantic v2 schemas for gap scanning, coverage reports, resolution
audits, worksheet snapshots, approval requests, and workflow decisions.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any, Dict, List, Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import GapResolutionType


class CoverageBucketResponse(BaseModel):
    label: str
    start_date: str
    end_date: str
    status: str
    activity_ids: List[str] = Field(default_factory=list)
    evidence_ids: List[str] = Field(default_factory=list)
    note: str


class PeriodCoverageResponse(BaseModel):
    frequency: str
    total_expected_buckets: int
    applicable_buckets: int
    not_applicable_buckets: int
    covered_buckets: int
    zero_consumption_buckets: int
    unverified_buckets: int
    missing_buckets: int
    coverage_pct: float
    buckets: List[CoverageBucketResponse]


class GapResolutionHistoryItem(BaseModel):
    id: UUID
    org_id: UUID
    gap_id: UUID
    action: str
    previous_status: str
    new_status: str
    resolution_note: str
    evidence_file_id: Optional[UUID] = None
    actor_id: Optional[UUID] = None
    actor_role: Optional[str] = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class EvidenceGapResponse(BaseModel):
    id: UUID
    org_id: UUID
    reporting_period_id: UUID
    issue_type: str
    severity: str
    title: str
    description: str
    affected_activity_id: Optional[UUID] = None
    affected_evidence_id: Optional[UUID] = None
    affected_calculation_id: Optional[UUID] = None
    recommended_action: str
    status: str
    resolution_note: Optional[str] = None
    resolved_by: Optional[UUID] = None
    resolved_at: Optional[datetime] = None
    details: Optional[Dict[str, Any]] = None
    detected_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class EvidenceGapDetailResponse(EvidenceGapResponse):
    resolutions: List[GapResolutionHistoryItem] = Field(default_factory=list)


class GapSummaryResponse(BaseModel):
    reporting_period_id: UUID
    org_id: UUID
    period_name: str
    total_gaps: int
    open_critical_count: int
    unresolved_high_count: int
    open_warning_count: int
    resolved_count: int
    documented_exception_count: int
    can_approve: bool
    coverage: PeriodCoverageResponse
    gaps: List[EvidenceGapResponse]


class ResolveGapRequest(BaseModel):
    resolution_type: GapResolutionType = Field(
        default=GapResolutionType.FIXED_IN_LEDGER,
        description="Resolution action (DOCUMENTED_EXCEPTION not allowed for CRITICAL gaps).",
    )
    resolution_note: str = Field(..., min_length=3, max_length=2000)
    evidence_file_id: Optional[UUID] = None


class ReopenGapRequest(BaseModel):
    reason: str = Field(..., min_length=3, max_length=2000)


class WorksheetSubmitRequest(BaseModel):
    note: Optional[str] = Field(default=None, max_length=2000)


class WorksheetCommentRequest(BaseModel):
    comment: Optional[str] = Field(default=None, max_length=2000)


class WorksheetRequestChangesRequest(BaseModel):
    comment: str = Field(..., min_length=3, max_length=2000)


class WorksheetRejectRequest(BaseModel):
    reason: str = Field(..., min_length=3, max_length=2000)


class WorksheetVersionSummary(BaseModel):
    id: UUID
    org_id: UUID
    period_id: UUID
    version_number: int
    total_emissions_t_co2e: Decimal
    scope1_t_co2e: Decimal
    scope2_t_co2e: Decimal
    scope3_t_co2e: Decimal
    status: str
    workflow_status: str
    calculation_run_id: Optional[UUID] = None
    is_stale: bool
    stale_reason: Optional[str] = None
    enforce_separation_of_duties: bool
    submitted_by: Optional[UUID] = None
    submitted_at: Optional[datetime] = None
    approved_by: Optional[UUID] = None
    approved_at: Optional[datetime] = None
    finalized_by: Optional[UUID] = None
    finalized_at: Optional[datetime] = None
    snapshot_data: Optional[Dict[str, Any]] = None
    created_by: Optional[UUID] = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True, protected_namespaces=())


class ApprovalRequestResponse(BaseModel):
    id: UUID
    org_id: UUID
    reporting_period_id: UUID
    worksheet_version_id: UUID
    submitted_by: Optional[UUID] = None
    submitted_at: datetime
    assigned_auditor_id: Optional[UUID] = None
    status: str
    submission_note: Optional[str] = None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class ApprovalDecisionResponse(BaseModel):
    id: UUID
    org_id: UUID
    approval_request_id: UUID
    worksheet_version_id: UUID
    actor_id: Optional[UUID] = None
    actor_role: Optional[str] = None
    action: str
    from_status: str
    to_status: str
    comment: Optional[str] = None
    reason: Optional[str] = None
    blocking_gaps_checked: Optional[Dict[str, Any]] = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class WorkflowEventResponse(BaseModel):
    id: UUID
    org_id: UUID
    reporting_period_id: Optional[UUID] = None
    worksheet_version_id: Optional[UUID] = None
    gap_id: Optional[UUID] = None
    actor_id: Optional[UUID] = None
    actor_role: Optional[str] = None
    event_type: str
    from_status: Optional[str] = None
    to_status: Optional[str] = None
    message: str
    metadata_json: Optional[Dict[str, Any]] = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class BlockingGateSummary(BaseModel):
    can_approve: bool
    blocking_critical_count: int
    blocking_high_count: int
    blocking_critical_ids: List[str] = Field(default_factory=list)
    blocking_high_ids: List[str] = Field(default_factory=list)
    warning_ids: List[str] = Field(default_factory=list)
    blocking_titles: List[str] = Field(default_factory=list)


class WorksheetApprovalStatusResponse(BaseModel):
    worksheet: WorksheetVersionSummary
    period_name: str
    latest_request: Optional[ApprovalRequestResponse] = None
    gate: BlockingGateSummary
    coverage: PeriodCoverageResponse
    available_versions: List[WorksheetVersionSummary] = Field(default_factory=list)


class WorksheetApprovalHistoryResponse(BaseModel):
    worksheet_id: UUID
    period_id: UUID
    decisions: List[ApprovalDecisionResponse]
    events: List[WorkflowEventResponse]

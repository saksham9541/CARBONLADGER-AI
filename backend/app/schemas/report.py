"""
CarbonLedger AI — Phase 10 Report, Narrative & Voice Summary Schemas
==================================================================
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import ReportType


class ReportGenerateRequest(BaseModel):
    organization_id: UUID
    reporting_period_id: UUID
    title: Optional[str] = Field(default=None, max_length=255)
    report_type: ReportType = ReportType.FULL_INVENTORY
    worksheet_version_id: Optional[UUID] = None
    calculation_run_id: Optional[UUID] = None


class ReportArtifactMetaResponse(BaseModel):
    id: UUID
    report_id: UUID
    file_type: str
    file_name: str
    mime_type: str
    size_bytes: int
    file_checksum: str
    approval_status: str
    generated_at: datetime


class NarrativeCitationItem(BaseModel):
    section: str
    claim_summary: str
    ref_type: str
    ref_id: str


class ReportNarrativeResponse(BaseModel):
    model_config = ConfigDict(protected_namespaces=())

    id: UUID
    report_id: UUID
    snapshot_id: UUID
    report_version: int
    source_type: str
    provider: Optional[str] = None
    model_used: Optional[str] = None
    validation_passed: bool
    validation_issues: List[str] = Field(default_factory=list)
    sections: Dict[str, Any] = Field(default_factory=dict)
    citations: List[Dict[str, Any]] = Field(default_factory=list)
    full_text: str
    created_at: datetime


class ManualNarrativeRequest(BaseModel):
    sections: Dict[str, str] = Field(..., min_length=1)
    citations: List[NarrativeCitationItem] = Field(default_factory=list)


class VoiceSummaryRequest(BaseModel):
    voice: Optional[str] = Field(default=None, max_length=60)


class ReportVoiceSummaryResponse(BaseModel):
    id: UUID
    report_id: UUID
    narrative_id: Optional[UUID] = None
    report_version: int
    status: str
    summary_text: str
    word_count: int
    provider: str
    voice_config: Dict[str, Any] = Field(default_factory=dict)
    audio_available: bool = False
    audio_mime_type: Optional[str] = None
    audio_file_checksum: Optional[str] = None
    audio_size_bytes: Optional[int] = None
    actual_duration_seconds: Optional[float] = None
    error_message: Optional[str] = None
    created_at: datetime


class ReportSummaryResponse(BaseModel):
    id: UUID
    org_id: UUID
    period_id: UUID
    worksheet_version_id: Optional[UUID] = None
    calculation_run_id: Optional[UUID] = None
    snapshot_id: Optional[UUID] = None
    report_version: int
    report_type: str
    status: str
    workflow_status: str
    generation_status: str
    is_draft_label: bool
    is_stale: bool
    stale_reason: Optional[str] = None
    error_message: Optional[str] = None
    title: str
    total_emissions_t_co2e: Optional[str] = None
    has_pdf: bool = False
    has_xlsx: bool = False
    has_narrative: bool = False
    has_voice_summary: bool = False
    generated_at: datetime
    finalized_at: Optional[datetime] = None


class ReportDetailResponse(ReportSummaryResponse):
    period_name: Optional[str] = None
    organization_name: Optional[str] = None
    snapshot_hash: Optional[str] = None
    artifacts: List[ReportArtifactMetaResponse] = Field(default_factory=list)
    latest_narrative: Optional[ReportNarrativeResponse] = None
    latest_voice_summary: Optional[ReportVoiceSummaryResponse] = None


class ReportSnapshotResponse(BaseModel):
    id: UUID
    report_id: UUID
    org_id: UUID
    period_id: UUID
    worksheet_version_id: Optional[UUID] = None
    calculation_run_id: Optional[UUID] = None
    methodology_version: str
    snapshot_hash: str
    snapshot_data: Dict[str, Any]
    created_at: datetime

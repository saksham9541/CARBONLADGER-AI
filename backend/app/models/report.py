"""
CarbonLedger AI — Report Generation, Snapshots, Narratives & Voice Summaries
============================================================================
Formal greenhouse gas inventory reports, immutable report snapshots, private
PDF/XLSX artifacts, grounded AI/manual management narratives with citations,
and ~60-second TTS voice management summaries.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Dict, List, Optional

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.types import JSON

from app.core.database import Base
from app.models.enums import (
    ApprovalDecision,
    NarrativeSourceType,
    ReportGenerationStatus,
    ReportStatus,
    ReportType,
    VoiceSummaryStatus,
    WorksheetWorkflowStatus,
)


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class Report(Base):
    """
    Generated audit report container referencing an immutable ReportSnapshot,
    version number, approval/draft status, and generated PDF/XLSX/Narrative/Voice outputs.
    AI commentary is strictly separated from deterministic backend calculation outputs.
    """

    __tablename__ = "reports"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    org_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    period_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("reporting_periods.id", ondelete="CASCADE"), nullable=False, index=True
    )
    worksheet_version_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("worksheet_versions.id", ondelete="SET NULL"), nullable=True
    )
    calculation_run_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("calculation_runs.id", ondelete="SET NULL"), nullable=True
    )
    snapshot_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("report_snapshots.id", ondelete="SET NULL"), nullable=True
    )

    report_version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    report_type: Mapped[str] = mapped_column(
        String(50), default=ReportType.FULL_INVENTORY.value, nullable=False
    )
    status: Mapped[str] = mapped_column(
        String(50), default=ReportStatus.DRAFT.value, nullable=False
    )
    workflow_status: Mapped[str] = mapped_column(
        String(50), default=WorksheetWorkflowStatus.DRAFT.value, nullable=False
    )
    generation_status: Mapped[str] = mapped_column(
        String(40), default=ReportGenerationStatus.COMPLETED.value, nullable=False
    )
    is_draft_label: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    is_stale: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    stale_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    title: Mapped[str] = mapped_column(String(255), nullable=False)
    total_emissions_t_co2e: Mapped[Optional[Decimal]] = mapped_column(Numeric(18, 6), nullable=True)
    file_path: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    summary_narrative: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    generated_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("user_profiles.id", ondelete="SET NULL"), nullable=True
    )
    generated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    finalized_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )

    approvals: Mapped[List["ReportApproval"]] = relationship(
        "ReportApproval", back_populates="report", cascade="all, delete-orphan"
    )
    artifacts: Mapped[List["ReportArtifact"]] = relationship(
        "ReportArtifact", back_populates="report", cascade="all, delete-orphan"
    )
    narratives: Mapped[List["ReportNarrative"]] = relationship(
        "ReportNarrative", back_populates="report", cascade="all, delete-orphan",
        order_by="ReportNarrative.created_at.desc()",
    )
    voice_summaries: Mapped[List["ReportVoiceSummary"]] = relationship(
        "ReportVoiceSummary", back_populates="report", cascade="all, delete-orphan",
        order_by="ReportVoiceSummary.created_at.desc()",
    )

    __table_args__ = (
        Index("ix_reports_org_period_status", "org_id", "period_id", "status"),
        Index("ix_reports_org_period_ver", "org_id", "period_id", "report_version"),
    )


class ReportSnapshot(Base):
    """
    Immutable point-in-time structured inventory snapshot bound to a generated report.
    Captures exact calculation IDs, activity IDs, emission factors & versions,
    evidence files & source locators, scope classifications, gaps, exceptions,
    approval history, and methodology version.
    """

    __tablename__ = "report_snapshots"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    org_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    period_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("reporting_periods.id", ondelete="CASCADE"), nullable=False, index=True
    )
    worksheet_version_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("worksheet_versions.id", ondelete="SET NULL"), nullable=True
    )
    calculation_run_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("calculation_runs.id", ondelete="SET NULL"), nullable=True
    )
    methodology_version: Mapped[str] = mapped_column(String(80), nullable=False)
    snapshot_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    snapshot_data: Mapped[Dict[str, Any]] = mapped_column(
        JSONB().with_variant(JSON(), "sqlite"), nullable=False
    )
    created_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("user_profiles.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )

    __table_args__ = (
        Index("ix_report_snapshots_org_period", "org_id", "period_id", "created_at"),
    )


class ReportArtifact(Base):
    """Private storage artifact metadata (PDF / XLSX) tied to a Report & Snapshot."""

    __tablename__ = "report_artifacts"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    report_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("reports.id", ondelete="CASCADE"), nullable=False, index=True
    )
    org_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    period_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("reporting_periods.id", ondelete="CASCADE"), nullable=False
    )
    snapshot_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("report_snapshots.id", ondelete="CASCADE"), nullable=False
    )
    report_version: Mapped[int] = mapped_column(Integer, nullable=False)
    file_type: Mapped[str] = mapped_column(String(20), nullable=False)  # pdf | xlsx
    file_name: Mapped[str] = mapped_column(String(255), nullable=False)
    storage_path: Mapped[str] = mapped_column(String(500), nullable=False)
    mime_type: Mapped[str] = mapped_column(String(120), nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    file_checksum: Mapped[str] = mapped_column(String(64), nullable=False)
    approval_status: Mapped[str] = mapped_column(String(50), nullable=False)
    generated_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("user_profiles.id", ondelete="SET NULL"), nullable=True
    )
    generated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )

    report: Mapped["Report"] = relationship("Report", back_populates="artifacts")

    __table_args__ = (
        UniqueConstraint("report_id", "file_type", name="uq_report_artifact_type"),
        Index("ix_report_artifacts_org_report", "org_id", "report_id"),
    )


class ReportNarrative(Base):
    """
    AI-generated or manually authored management narrative for a Report.
    Stores structured sections, claim-level citations into snapshot records,
    and numerical grounding validation outcome.
    """

    __tablename__ = "report_narratives"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    report_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("reports.id", ondelete="CASCADE"), nullable=False, index=True
    )
    org_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    snapshot_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("report_snapshots.id", ondelete="CASCADE"), nullable=False
    )
    report_version: Mapped[int] = mapped_column(Integer, nullable=False)
    source_type: Mapped[str] = mapped_column(
        String(30), default=NarrativeSourceType.NEXUS_AI.value, nullable=False
    )
    provider: Mapped[Optional[str]] = mapped_column(String(60), nullable=True)
    model_used: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    validation_passed: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    validation_issues: Mapped[Optional[List[str]]] = mapped_column(
        JSONB().with_variant(JSON(), "sqlite"), nullable=True
    )
    sections_json: Mapped[Dict[str, Any]] = mapped_column(
        JSONB().with_variant(JSON(), "sqlite"), nullable=False
    )
    citations_json: Mapped[List[Dict[str, Any]]] = mapped_column(
        JSONB().with_variant(JSON(), "sqlite"), nullable=False
    )
    full_text: Mapped[str] = mapped_column(Text, nullable=False)
    generated_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("user_profiles.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )

    report: Mapped["Report"] = relationship("Report", back_populates="narratives")

    __table_args__ = (
        Index("ix_report_narratives_report_created", "report_id", "created_at"),
    )


class ReportVoiceSummary(Base):
    """
    ~60-second spoken executive management summary audio stored in private storage.
    Records actual measured duration when available (never fabricates fixed duration).
    """

    __tablename__ = "report_voice_summaries"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    report_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("reports.id", ondelete="CASCADE"), nullable=False, index=True
    )
    org_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    narrative_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("report_narratives.id", ondelete="SET NULL"), nullable=True
    )
    report_version: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(
        String(40), default=VoiceSummaryStatus.COMPLETED.value, nullable=False
    )
    summary_text: Mapped[str] = mapped_column(Text, nullable=False)
    word_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    provider: Mapped[str] = mapped_column(String(60), nullable=False)
    voice_config: Mapped[Dict[str, Any]] = mapped_column(
        JSONB().with_variant(JSON(), "sqlite"), nullable=False
    )
    audio_storage_path: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    audio_mime_type: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    audio_file_checksum: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    audio_size_bytes: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    actual_duration_seconds: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    generated_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("user_profiles.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )

    report: Mapped["Report"] = relationship("Report", back_populates="voice_summaries")

    __table_args__ = (
        Index("ix_report_voice_summaries_report_created", "report_id", "created_at"),
    )


class ReportApproval(Base):
    """
    Formal sign-off by designated lead analyst or auditor before publishing.
    """

    __tablename__ = "report_approvals"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    report_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("reports.id", ondelete="CASCADE"), nullable=False, index=True
    )
    org_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    approved_by: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("user_profiles.id", ondelete="RESTRICT"), nullable=False
    )
    decision: Mapped[str] = mapped_column(
        String(50), default=ApprovalDecision.APPROVED.value, nullable=False
    )
    comments: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    approved_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )

    report: Mapped["Report"] = relationship("Report", back_populates="approvals")

"""
CarbonLedger AI — Evidence, Activity Ledger & Conversion Models
=================================================================
Evidence Files (immutable originals), AI Extraction Jobs, Activity Records,
Human Correction Revisions, and Deterministic Unit Conversion Logs.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any, Dict, List, Optional

from sqlalchemy import (
    BigInteger,
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    Uuid,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.types import JSON

from app.core.database import Base
from app.models.enums import (
    ActivityRecordStatus,
    ConversionStatus,
    DuplicateReviewStatus,
    EvidenceFileType,
    ExtractionJobStatus,
    ExtractionSourceStatus,
    SourceLocatorStatus,
    VerificationStatus,
)


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class EvidenceFile(Base):
    """
    Original document metadata.
    Evidence files are immutable after upload (soft-delete only).
    """
    __tablename__ = "evidence_files"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    org_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    period_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("reporting_periods.id", ondelete="SET NULL"), nullable=True, index=True
    )
    facility_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("facilities.id", ondelete="SET NULL"), nullable=True
    )
    original_name: Mapped[str] = mapped_column(String(255), nullable=False)
    storage_path: Mapped[str] = mapped_column(String(500), nullable=False)
    file_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)  # SHA-256
    file_type: Mapped[str] = mapped_column(
        String(50), default=EvidenceFileType.PDF.value, nullable=False
    )
    mime_type: Mapped[str] = mapped_column(String(100), nullable=False)
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    uploaded_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("user_profiles.id", ondelete="SET NULL"), nullable=True
    )
    uploaded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    is_deleted: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    # Relationships
    extraction_jobs: Mapped[List["ExtractionJob"]] = relationship(
        "ExtractionJob", back_populates="file", cascade="all, delete-orphan"
    )
    activity_records: Mapped[List["ActivityRecord"]] = relationship(
        "ActivityRecord", back_populates="file"
    )


class ExtractionJob(Base):
    """
    Tracks AI extraction executions and raw structured output.
    """
    __tablename__ = "extraction_jobs"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    org_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    file_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("evidence_files.id", ondelete="CASCADE"), nullable=False, index=True
    )
    status: Mapped[str] = mapped_column(
        String(50), default=ExtractionJobStatus.PENDING.value, nullable=False
    )
    model_name: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    model_version: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    extracted_data: Mapped[Optional[Dict[str, Any]]] = mapped_column(
        JSONB().with_variant(JSON(), "sqlite"), nullable=True
    )
    started_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )

    file: Mapped["EvidenceFile"] = relationship("EvidenceFile", back_populates="extraction_jobs")


class ActivityRecord(Base):
    """
    Granular auditable activity entry in the Source Ledger.
    Tracks original extracted/measured values, deterministic unit normalisations,
    source provenance locators, human correction overrides, and verification state.
    """
    __tablename__ = "activity_records"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    org_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    period_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("reporting_periods.id", ondelete="SET NULL"), nullable=True, index=True
    )
    file_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("evidence_files.id", ondelete="SET NULL"), nullable=True, index=True
    )
    facility_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("facilities.id", ondelete="SET NULL"), nullable=True
    )
    job_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("extraction_jobs.id", ondelete="SET NULL"), nullable=True
    )

    # Provenance & Activity Classification
    evidence_reference: Mapped[Optional[str]] = mapped_column(
        String(255), nullable=True
    )  # Human-friendly ref e.g. "Page 2" or "Supplier Declarations!D2"
    evidence_type: Mapped[str] = mapped_column(String(50), nullable=False)  # electricity | diesel | supplier_declaration | voice_note_explanation
    activity_type: Mapped[Optional[str]] = mapped_column(String(100), nullable=True, index=True)
    scope: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    geography: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    supplier_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True, index=True)
    invoice_number: Mapped[Optional[str]] = mapped_column(String(100), nullable=True, index=True)
    source_locator: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    source_locator_status: Mapped[str] = mapped_column(
        String(30), default=SourceLocatorStatus.MISSING.value, nullable=False
    )
    source_text: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # Original extracted / measured values (immutable after initial creation)
    raw_value: Mapped[Optional[Decimal]] = mapped_column(Numeric(24, 10), nullable=True)
    raw_unit: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    raw_date_start: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    raw_date_end: Mapped[Optional[date]] = mapped_column(Date, nullable=True)

    # Extraction audit metadata (confidence only supplied by AI provider, null for manual)
    confidence: Mapped[Optional[Decimal]] = mapped_column(Numeric(5, 4), nullable=True)
    extraction_model: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    extraction_status: Mapped[str] = mapped_column(
        String(50), default=ExtractionSourceStatus.EXTRACTED.value, nullable=False
    )

    # Human correction fields (never overwrite raw_value/raw_unit)
    is_corrected: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    corrected_value: Mapped[Optional[Decimal]] = mapped_column(Numeric(24, 10), nullable=True)
    corrected_unit: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)

    # Deterministic normalised values (computed by backend Decimal registry only)
    normalised_value: Mapped[Optional[Decimal]] = mapped_column(Numeric(24, 10), nullable=True)
    normalised_unit: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)

    # Verification & Lifecycle Status
    status: Mapped[str] = mapped_column(
        String(50), default=ActivityRecordStatus.PENDING.value, nullable=False
    )
    verification_status: Mapped[str] = mapped_column(
        String(50), default=VerificationStatus.UNVERIFIED.value, nullable=False, index=True
    )
    verified_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("user_profiles.id", ondelete="SET NULL"), nullable=True
    )
    verified_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    verification_notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # Duplicate Detection Flags (reviewable; never silently dropped)
    has_duplicate_warning: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False, index=True)
    duplicate_review_status: Mapped[str] = mapped_column(
        String(50), default=DuplicateReviewStatus.NONE.value, nullable=False
    )
    duplicate_warnings: Mapped[Optional[List[Dict[str, Any]]]] = mapped_column(
        JSONB().with_variant(JSON(), "sqlite"), nullable=True
    )
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # Phase 6: Authorized manual factor selection (when disambiguating multiple valid factors)
    manual_factor_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("emission_factors.id", ondelete="SET NULL"), nullable=True
    )
    manual_factor_set_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("user_profiles.id", ondelete="SET NULL"), nullable=True
    )
    manual_factor_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    manual_factor_selected_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )

    # Relationships
    file: Mapped[Optional["EvidenceFile"]] = relationship("EvidenceFile", back_populates="activity_records")
    revisions: Mapped[List["ActivityRevision"]] = relationship(
        "ActivityRevision",
        back_populates="activity_record",
        cascade="all, delete-orphan",
        order_by="ActivityRevision.revision_number",
    )
    conversion_logs: Mapped[List["ConversionLog"]] = relationship(
        "ConversionLog",
        back_populates="activity_record",
        cascade="all, delete-orphan",
        order_by="ConversionLog.created_at.desc()",
    )

    __table_args__ = (
        Index("ix_activity_records_period_status", "org_id", "period_id", "status"),
        Index("ix_activity_records_org_invoice", "org_id", "invoice_number"),
        Index("ix_activity_records_org_verification", "org_id", "verification_status"),
    )

    # Domain alias properties for clean semantic access
    @property
    def organization_id(self) -> uuid.UUID:
        return self.org_id

    @property
    def evidence_file_id(self) -> Optional[uuid.UUID]:
        return self.file_id

    @property
    def reporting_period_id(self) -> Optional[uuid.UUID]:
        return self.period_id

    @property
    def extraction_job_id(self) -> Optional[uuid.UUID]:
        return self.job_id

    @property
    def original_quantity(self) -> Optional[Decimal]:
        return self.raw_value

    @property
    def original_unit(self) -> Optional[str]:
        return self.raw_unit

    @property
    def normalized_quantity(self) -> Optional[Decimal]:
        return self.normalised_value

    @property
    def normalized_unit(self) -> Optional[str]:
        return self.normalised_unit

    @property
    def effective_quantity(self) -> Optional[Decimal]:
        return self.corrected_value if self.is_corrected else self.raw_value

    @property
    def effective_unit(self) -> Optional[str]:
        return self.corrected_unit if self.is_corrected else self.raw_unit


class ActivityRevision(Base):
    """
    Immutable audit trail for human corrections.
    Rather than overwriting original activity data, each manual edit creates
    an immutable revision record with mandatory justification.
    """
    __tablename__ = "activity_revisions"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    org_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    activity_record_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("activity_records.id", ondelete="CASCADE"), nullable=False, index=True
    )
    revision_number: Mapped[int] = mapped_column(Integer, nullable=False)
    field_changed: Mapped[str] = mapped_column(String(100), default="quantity_and_unit", nullable=False)
    previous_value: Mapped[Optional[Decimal]] = mapped_column(Numeric(24, 10), nullable=True)
    previous_unit: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    new_value: Mapped[Optional[Decimal]] = mapped_column(Numeric(24, 10), nullable=True)
    new_unit: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    previous_normalized_value: Mapped[Optional[Decimal]] = mapped_column(Numeric(24, 10), nullable=True)
    previous_normalized_unit: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    new_normalized_value: Mapped[Optional[Decimal]] = mapped_column(Numeric(24, 10), nullable=True)
    new_normalized_unit: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    previous_data: Mapped[Optional[Dict[str, Any]]] = mapped_column(
        JSONB().with_variant(JSON(), "sqlite"), nullable=True
    )
    new_data: Mapped[Optional[Dict[str, Any]]] = mapped_column(
        JSONB().with_variant(JSON(), "sqlite"), nullable=True
    )
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    corrected_by: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("user_profiles.id", ondelete="RESTRICT"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )

    activity_record: Mapped["ActivityRecord"] = relationship("ActivityRecord", back_populates="revisions")


class ConversionLog(Base):
    """
    Immutable execution record for every deterministic unit normalization.
    Stores exact formula, rule ID, rule version, and conversion factor.
    """
    __tablename__ = "conversion_logs"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    org_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    activity_record_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("activity_records.id", ondelete="CASCADE"), nullable=False, index=True
    )
    input_quantity: Mapped[Decimal] = mapped_column(Numeric(24, 10), nullable=False)
    input_unit: Mapped[str] = mapped_column(String(50), nullable=False)
    output_quantity: Mapped[Optional[Decimal]] = mapped_column(Numeric(24, 10), nullable=True)
    output_unit: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    conversion_factor: Mapped[Optional[Decimal]] = mapped_column(Numeric(24, 10), nullable=True)
    formula: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    rule_id: Mapped[str] = mapped_column(String(100), nullable=False)
    rule_version: Mapped[str] = mapped_column(String(50), nullable=False)
    dimension: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    status: Mapped[str] = mapped_column(
        String(50), default=ConversionStatus.SUCCESS.value, nullable=False
    )
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("user_profiles.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )

    activity_record: Mapped["ActivityRecord"] = relationship("ActivityRecord", back_populates="conversion_logs")

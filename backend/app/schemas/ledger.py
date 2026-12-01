"""
CarbonLedger AI — Source Activity Ledger & Provenance Schemas
=============================================================
Strict Pydantic v2 schemas for activity CRUD, unit normalization logs,
revision history, provenance inspection, duplicate warnings, and verification.
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any, Dict, List, Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.models.enums import ActivityRecordStatus, DuplicateReviewStatus
from app.services.normalization import parse_strict_decimal


class DuplicateWarningItem(BaseModel):
    warning_type: str
    severity: str
    message: str
    conflicting_record_id: Optional[str] = None
    conflicting_file_id: Optional[str] = None


class ConversionLogResponse(BaseModel):
    id: UUID
    org_id: UUID
    activity_record_id: UUID
    input_quantity: Decimal
    input_unit: str
    output_quantity: Optional[Decimal] = None
    output_unit: Optional[str] = None
    conversion_factor: Optional[Decimal] = None
    formula: Optional[str] = None
    rule_id: str
    rule_version: str
    dimension: Optional[str] = None
    status: str
    error_message: Optional[str] = None
    created_by: Optional[UUID] = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True, protected_namespaces=())


class ActivityRevisionResponse(BaseModel):
    id: UUID
    org_id: UUID
    activity_record_id: UUID
    revision_number: int
    field_changed: str
    previous_value: Optional[Decimal] = None
    previous_unit: Optional[str] = None
    new_value: Optional[Decimal] = None
    new_unit: Optional[str] = None
    previous_normalized_value: Optional[Decimal] = None
    previous_normalized_unit: Optional[str] = None
    new_normalized_value: Optional[Decimal] = None
    new_normalized_unit: Optional[str] = None
    previous_data: Optional[Dict[str, Any]] = None
    new_data: Optional[Dict[str, Any]] = None
    reason: str
    corrected_by: UUID
    corrected_by_email: Optional[str] = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True, protected_namespaces=())


class ActivityCreateRequest(BaseModel):
    organization_id: UUID
    evidence_file_id: Optional[UUID] = None
    reporting_period_id: Optional[UUID] = None
    facility_id: Optional[UUID] = None
    activity_type: str = Field(..., min_length=2, max_length=100)
    scope: Optional[str] = Field(None, max_length=20)
    geography: Optional[str] = Field(None, max_length=100)
    original_quantity: Decimal = Field(..., description="Measured or extracted non-negative quantity")
    original_unit: str = Field(..., min_length=1, max_length=50)
    target_unit: Optional[str] = Field(None, max_length=50)
    density_kg_per_litre: Optional[Decimal] = None
    density_verified: bool = False
    material_name: Optional[str] = Field(None, max_length=100)
    date_start: Optional[date] = None
    date_end: Optional[date] = None
    supplier_name: Optional[str] = Field(None, max_length=255)
    invoice_number: Optional[str] = Field(None, max_length=100)
    source_locator: Optional[str] = Field(None, max_length=500)
    source_text: Optional[str] = None
    notes: Optional[str] = Field(None, max_length=2000)

    @field_validator("original_quantity")
    @classmethod
    def validate_quantity(cls, v: Decimal) -> Decimal:
        parse_strict_decimal(v)
        return v

    @model_validator(mode="after")
    def validate_dates(self) -> "ActivityCreateRequest":
        if self.date_start and self.date_end and self.date_end < self.date_start:
            raise ValueError("date_end cannot be earlier than date_start")
        return self


class ActivityUpdateRequest(BaseModel):
    reason: str = Field(
        ...,
        min_length=3,
        max_length=1000,
        description="Mandatory audit justification for modifying this record",
    )
    quantity: Optional[Decimal] = None
    unit: Optional[str] = Field(None, min_length=1, max_length=50)
    target_unit: Optional[str] = Field(None, max_length=50)
    density_kg_per_litre: Optional[Decimal] = None
    density_verified: bool = False
    material_name: Optional[str] = Field(None, max_length=100)
    activity_type: Optional[str] = Field(None, min_length=2, max_length=100)
    scope: Optional[str] = Field(None, max_length=20)
    geography: Optional[str] = Field(None, max_length=100)
    date_start: Optional[date] = None
    date_end: Optional[date] = None
    supplier_name: Optional[str] = Field(None, max_length=255)
    invoice_number: Optional[str] = Field(None, max_length=100)
    reporting_period_id: Optional[UUID] = None
    facility_id: Optional[UUID] = None
    source_locator: Optional[str] = Field(None, max_length=500)
    source_text: Optional[str] = None
    duplicate_review_status: Optional[DuplicateReviewStatus] = None
    notes: Optional[str] = Field(None, max_length=2000)
    status: Optional[ActivityRecordStatus] = None

    @field_validator("quantity")
    @classmethod
    def validate_quantity(cls, v: Optional[Decimal]) -> Optional[Decimal]:
        if v is not None:
            parse_strict_decimal(v)
        return v

    @field_validator("reason")
    @classmethod
    def validate_reason(cls, v: str) -> str:
        stripped = v.strip()
        if len(stripped) < 3:
            raise ValueError("Correction reason must be at least 3 non-whitespace characters")
        return stripped

    @model_validator(mode="after")
    def validate_dates(self) -> "ActivityUpdateRequest":
        if self.date_start and self.date_end and self.date_end < self.date_start:
            raise ValueError("date_end cannot be earlier than date_start")
        return self


class ActivityVerifyRequest(BaseModel):
    notes: Optional[str] = Field(None, max_length=1000)


class ActivityLedgerItemResponse(BaseModel):
    id: UUID
    organization_id: UUID
    evidence_file_id: Optional[UUID] = None
    reporting_period_id: Optional[UUID] = None
    facility_id: Optional[UUID] = None
    extraction_job_id: Optional[UUID] = None
    activity_type: str
    evidence_type: str
    scope: Optional[str] = None
    geography: Optional[str] = None
    supplier_name: Optional[str] = None
    invoice_number: Optional[str] = None

    original_quantity: Optional[Decimal] = None
    original_unit: Optional[str] = None
    is_corrected: bool
    corrected_quantity: Optional[Decimal] = None
    corrected_unit: Optional[str] = None
    effective_quantity: Optional[Decimal] = None
    effective_unit: Optional[str] = None

    normalized_quantity: Optional[Decimal] = None
    normalized_unit: Optional[str] = None

    date_start: Optional[date] = None
    date_end: Optional[date] = None

    source_locator: Optional[str] = None
    source_locator_status: str
    source_text: Optional[str] = None
    evidence_reference: Optional[str] = None
    source_filename: Optional[str] = None
    source_file_hash: Optional[str] = None
    source_file_type: Optional[str] = None

    extraction_model: Optional[str] = None
    extraction_status: str
    confidence: Optional[Decimal] = None

    status: str
    verification_status: str
    verified_by: Optional[UUID] = None
    verified_at: Optional[datetime] = None
    verification_notes: Optional[str] = None

    has_duplicate_warning: bool
    duplicate_review_status: str
    duplicate_warnings: List[DuplicateWarningItem] = Field(default_factory=list)

    latest_conversion: Optional[ConversionLogResponse] = None
    revision_count: int = 0
    notes: Optional[str] = None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True, protected_namespaces=())


class PaginatedActivityResponse(BaseModel):
    items: List[ActivityLedgerItemResponse]
    total: int
    page: int
    size: int
    pages: int


class LedgerSummary(BaseModel):
    total_records: int
    verified_count: int
    pending_count: int
    needs_review_count: int
    rejected_count: int
    duplicate_warning_count: int
    missing_provenance_count: int
    corrected_count: int


class LedgerResponse(BaseModel):
    items: List[ActivityLedgerItemResponse]
    total: int
    page: int
    size: int
    pages: int
    summary: LedgerSummary


class ParsedLocatorDetail(BaseModel):
    modality: Optional[str] = None
    page_number: Optional[int] = None
    bounding_box: Optional[List[float]] = None
    filename: Optional[str] = None
    worksheet: Optional[str] = None
    cell_coordinate: Optional[str] = None
    row_number: Optional[int] = None
    timestamp_range: Optional[str] = None
    image_identifier: Optional[str] = None
    missing_fields: List[str] = Field(default_factory=list)


class ActivitySourceProvenanceResponse(BaseModel):
    activity_record_id: UUID
    organization_id: UUID
    evidence_file_id: Optional[UUID] = None
    has_source_file: bool
    file_exists_in_storage: bool
    original_filename: Optional[str] = None
    file_type: Optional[str] = None
    mime_type: Optional[str] = None
    file_hash_sha256: Optional[str] = None
    size_bytes: Optional[int] = None
    uploaded_at: Optional[datetime] = None
    source_locator: Optional[str] = None
    source_locator_status: str
    source_text: Optional[str] = None
    evidence_reference: Optional[str] = None
    parsed_locator: ParsedLocatorDetail
    extraction_job_id: Optional[UUID] = None
    extraction_model: Optional[str] = None
    extraction_status: str
    extraction_confidence: Optional[Decimal] = None
    preview_url: Optional[str] = None
    download_url: Optional[str] = None

    model_config = ConfigDict(protected_namespaces=())

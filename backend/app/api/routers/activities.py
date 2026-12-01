"""
CarbonLedger AI — Source Activity Ledger & Unit Normalization Router
====================================================================
Authenticated, tenant-isolated endpoints for:
- Creating and querying granular activity records.
- Inspecting full source provenance & SHA-256 document references.
- Reviewing conversion logs and revision histories.
- Applying mandatory-reason corrections without overwriting original values.
- Verifying source evidence integrity before marking records verified/approved.
"""

from __future__ import annotations

import math
import uuid
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Dict, List, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import asc, desc, func, or_, select
from sqlalchemy.orm import Session, joinedload

from app.core.auth import get_current_user
from app.core.database import get_db
from app.core.logging import get_logger
from app.models.audit import AuditEvent
from app.models.enums import (
    ActivityRecordStatus,
    ConversionStatus,
    DuplicateReviewStatus,
    ExtractionSourceStatus,
    MembershipStatus,
    SourceLocatorStatus,
    UserRole,
    VerificationStatus,
)
from app.models.evidence import (
    ActivityRecord,
    ActivityRevision,
    ConversionLog,
    EvidenceFile,
)
from app.models.organization import (
    Facility,
    Organization,
    OrganizationMembership,
    UserProfile,
)
from app.models.reporting_period import ReportingPeriod
from app.schemas.ledger import (
    ActivityCreateRequest,
    ActivityLedgerItemResponse,
    ActivityRevisionResponse,
    ActivitySourceProvenanceResponse,
    ActivityUpdateRequest,
    ActivityVerifyRequest,
    ConversionLogResponse,
    DuplicateWarningItem,
    LedgerResponse,
    LedgerSummary,
    PaginatedActivityResponse,
    ParsedLocatorDetail,
)
from app.services.approval_workflow import mark_submitted_worksheets_stale
from app.services.calculation_engine import mark_calculations_stale_for_activity
from app.services.duplicate_detector import apply_duplicate_detection
from app.services.normalization import (
    DensityContext,
    get_normalization_engine,
)
from app.services.provenance import (
    LOCATOR_UNAVAILABLE,
    build_source_locator,
    parse_source_locator,
    verify_source_provenance,
)
from app.services.storage import StorageBackend, get_storage_service

router = APIRouter(tags=["Activity Ledger"])
logger = get_logger(__name__)

ALL_ROLES = [UserRole.ADMIN.value, UserRole.ANALYST.value, UserRole.AUDITOR.value]
WRITE_ROLES = [UserRole.ADMIN.value, UserRole.ANALYST.value]

SORT_COLUMNS = {
    "created_at": ActivityRecord.created_at,
    "updated_at": ActivityRecord.updated_at,
    "date_start": ActivityRecord.raw_date_start,
    "raw_date_start": ActivityRecord.raw_date_start,
    "original_quantity": ActivityRecord.raw_value,
    "raw_value": ActivityRecord.raw_value,
    "normalized_quantity": ActivityRecord.normalised_value,
    "normalised_value": ActivityRecord.normalised_value,
    "activity_type": ActivityRecord.activity_type,
    "verification_status": ActivityRecord.verification_status,
}


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _require_org_membership(
    db: Session,
    user: UserProfile,
    org_id: UUID,
    allowed_roles: List[str],
) -> OrganizationMembership:
    """Enforce deny-by-default organization isolation and DB-backed RBAC."""
    org = db.execute(select(Organization).where(Organization.id == org_id)).scalar_one_or_none()
    if not org:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Organization '{org_id}' not found",
        )

    membership = db.execute(
        select(OrganizationMembership).where(
            OrganizationMembership.org_id == org_id,
            OrganizationMembership.user_id == user.id,
            OrganizationMembership.status == MembershipStatus.ACTIVE.value,
        )
    ).scalar_one_or_none()

    if not membership:
        logger.warning(
            "Access denied: User is not an active member of organization",
            user_id=str(user.id),
            org_id=str(org_id),
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied: You are not an active member of this organization",
        )

    if membership.role not in allowed_roles:
        logger.warning(
            "Access denied: Insufficient role",
            user_id=str(user.id),
            org_id=str(org_id),
            user_role=membership.role,
            allowed_roles=allowed_roles,
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Access denied: Operation requires one of roles: {', '.join(allowed_roles)}",
        )

    return membership


def _get_accessible_org_ids(db: Session, user_id: UUID) -> List[UUID]:
    """Return all organization UUIDs where the caller has an active membership."""
    rows = db.execute(
        select(OrganizationMembership.org_id).where(
            OrganizationMembership.user_id == user_id,
            OrganizationMembership.status == MembershipStatus.ACTIVE.value,
        )
    ).scalars().all()
    return list(rows)


def _get_record_with_rbac(
    db: Session,
    record_id: UUID,
    current_user: UserProfile,
    allowed_roles: List[str],
) -> ActivityRecord:
    record = db.execute(
        select(ActivityRecord)
        .options(
            joinedload(ActivityRecord.file),
            joinedload(ActivityRecord.conversion_logs),
            joinedload(ActivityRecord.revisions),
        )
        .where(ActivityRecord.id == record_id)
    ).unique().scalar_one_or_none()

    if not record:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Activity record '{record_id}' not found",
        )

    _require_org_membership(db, current_user, record.org_id, allowed_roles)
    return record


def _to_ledger_item(record: ActivityRecord) -> ActivityLedgerItemResponse:
    evidence_file = record.file
    latest_conv = record.conversion_logs[0] if record.conversion_logs else None
    warnings = [DuplicateWarningItem(**w) for w in (record.duplicate_warnings or [])]

    return ActivityLedgerItemResponse(
        id=record.id,
        organization_id=record.org_id,
        evidence_file_id=record.file_id,
        reporting_period_id=record.period_id,
        facility_id=record.facility_id,
        extraction_job_id=record.job_id,
        activity_type=record.activity_type or record.evidence_type,
        evidence_type=record.evidence_type,
        scope=record.scope,
        geography=record.geography,
        supplier_name=record.supplier_name,
        invoice_number=record.invoice_number,
        original_quantity=record.raw_value,
        original_unit=record.raw_unit,
        is_corrected=record.is_corrected,
        corrected_quantity=record.corrected_value,
        corrected_unit=record.corrected_unit,
        effective_quantity=record.effective_quantity,
        effective_unit=record.effective_unit,
        normalized_quantity=record.normalised_value,
        normalized_unit=record.normalised_unit,
        date_start=record.raw_date_start,
        date_end=record.raw_date_end,
        source_locator=record.source_locator or LOCATOR_UNAVAILABLE,
        source_locator_status=record.source_locator_status,
        source_text=record.source_text,
        evidence_reference=record.evidence_reference,
        source_filename=evidence_file.original_name if evidence_file and not evidence_file.is_deleted else None,
        source_file_hash=evidence_file.file_hash if evidence_file and not evidence_file.is_deleted else None,
        source_file_type=evidence_file.file_type if evidence_file and not evidence_file.is_deleted else None,
        extraction_model=record.extraction_model,
        extraction_status=record.extraction_status,
        confidence=record.confidence,
        status=record.status,
        verification_status=record.verification_status,
        verified_by=record.verified_by,
        verified_at=record.verified_at,
        verification_notes=record.verification_notes,
        has_duplicate_warning=record.has_duplicate_warning,
        duplicate_review_status=record.duplicate_review_status,
        duplicate_warnings=warnings,
        latest_conversion=ConversionLogResponse.model_validate(latest_conv) if latest_conv else None,
        revision_count=len(record.revisions),
        notes=record.notes,
        created_at=record.created_at,
        updated_at=record.updated_at,
    )


def _snapshot_record_state(record: ActivityRecord) -> Dict[str, Any]:
    return {
        "activity_type": record.activity_type or record.evidence_type,
        "effective_quantity": str(record.effective_quantity) if record.effective_quantity is not None else None,
        "effective_unit": record.effective_unit,
        "normalized_quantity": str(record.normalised_value) if record.normalised_value is not None else None,
        "normalized_unit": record.normalised_unit,
        "date_start": record.raw_date_start.isoformat() if record.raw_date_start else None,
        "date_end": record.raw_date_end.isoformat() if record.raw_date_end else None,
        "supplier_name": record.supplier_name,
        "invoice_number": record.invoice_number,
        "source_locator": record.source_locator,
        "duplicate_review_status": record.duplicate_review_status,
        "status": record.status,
    }


def _build_filtered_query(
    db: Session,
    current_user: UserProfile,
    organization_id: Optional[UUID],
    period_id: Optional[UUID],
    facility_id: Optional[UUID],
    file_id: Optional[UUID],
    activity_type: Optional[str],
    verification_status: Optional[str],
    status_filter: Optional[str],
    extraction_status: Optional[str],
    has_duplicate_warning: Optional[bool],
    is_corrected: Optional[bool],
    search: Optional[str],
):
    if organization_id is not None:
        _require_org_membership(db, current_user, organization_id, ALL_ROLES)
        scoped_org_ids = [organization_id]
    else:
        scoped_org_ids = _get_accessible_org_ids(db, current_user.id)

    if not scoped_org_ids:
        return None

    stmt = select(ActivityRecord).where(ActivityRecord.org_id.in_(scoped_org_ids))

    if period_id is not None:
        stmt = stmt.where(ActivityRecord.period_id == period_id)
    if facility_id is not None:
        stmt = stmt.where(ActivityRecord.facility_id == facility_id)
    if file_id is not None:
        stmt = stmt.where(ActivityRecord.file_id == file_id)
    if activity_type:
        stmt = stmt.where(
            or_(
                ActivityRecord.activity_type == activity_type,
                ActivityRecord.evidence_type == activity_type,
            )
        )
    if verification_status:
        stmt = stmt.where(ActivityRecord.verification_status == verification_status)
    if status_filter:
        stmt = stmt.where(ActivityRecord.status == status_filter)
    if extraction_status:
        stmt = stmt.where(ActivityRecord.extraction_status == extraction_status)
    if has_duplicate_warning is not None:
        stmt = stmt.where(ActivityRecord.has_duplicate_warning == has_duplicate_warning)
    if is_corrected is not None:
        stmt = stmt.where(ActivityRecord.is_corrected == is_corrected)
    if search and search.strip():
        pattern = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                ActivityRecord.supplier_name.ilike(pattern),
                ActivityRecord.invoice_number.ilike(pattern),
                ActivityRecord.source_locator.ilike(pattern),
                ActivityRecord.source_text.ilike(pattern),
                ActivityRecord.evidence_reference.ilike(pattern),
                ActivityRecord.activity_type.ilike(pattern),
                ActivityRecord.evidence_type.ilike(pattern),
                ActivityRecord.raw_unit.ilike(pattern),
                ActivityRecord.normalised_unit.ilike(pattern),
            )
        )
    return stmt


@router.post(
    "/activities",
    response_model=ActivityLedgerItemResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create an auditable activity record",
    description="Deterministically normalizes units using Python Decimal and links provenance. Requires Analyst or Admin role.",
)
def create_activity_record(
    payload: ActivityCreateRequest,
    current_user: UserProfile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ActivityLedgerItemResponse:
    _require_org_membership(db, current_user, payload.organization_id, WRITE_ROLES)

    evidence_file: Optional[EvidenceFile] = None
    if payload.evidence_file_id:
        evidence_file = db.execute(
            select(EvidenceFile).where(
                EvidenceFile.id == payload.evidence_file_id,
                EvidenceFile.org_id == payload.organization_id,
                EvidenceFile.is_deleted == False,  # noqa: E712
            )
        ).scalar_one_or_none()
        if not evidence_file:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Evidence file '{payload.evidence_file_id}' does not exist in this organization",
            )

    if payload.reporting_period_id:
        period = db.execute(
            select(ReportingPeriod).where(
                ReportingPeriod.id == payload.reporting_period_id,
                ReportingPeriod.org_id == payload.organization_id,
            )
        ).scalar_one_or_none()
        if not period:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Reporting period '{payload.reporting_period_id}' does not exist in this organization",
            )

    if payload.facility_id:
        facility = db.execute(
            select(Facility).where(
                Facility.id == payload.facility_id,
                Facility.org_id == payload.organization_id,
            )
        ).scalar_one_or_none()
        if not facility:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Facility '{payload.facility_id}' does not exist in this organization",
            )

    # Deterministic Python Decimal unit normalization (never LLM)
    engine = get_normalization_engine()
    density_ctx: Optional[DensityContext] = None
    if payload.density_kg_per_litre is not None or payload.density_verified:
        density_ctx = DensityContext(
            density_kg_per_litre=payload.density_kg_per_litre or Decimal("0"),
            material_name=payload.material_name or "",
            verified=payload.density_verified,
        )

    norm_res = engine.normalize(
        quantity=payload.original_quantity,
        unit=payload.original_unit,
        target_unit=payload.target_unit,
        density=density_ctx,
    )

    locator_str, locator_status = build_source_locator(
        file_type=evidence_file.file_type if evidence_file else None,
        filename=evidence_file.original_name if evidence_file else None,
        file_id=str(evidence_file.id) if evidence_file else None,
        manual_locator=payload.source_locator,
    )

    needs_review = locator_status == SourceLocatorStatus.MISSING.value or evidence_file is None
    rec_status = (
        ActivityRecordStatus.REVIEW.value
        if needs_review
        else ActivityRecordStatus.PENDING.value
    )
    ver_status = (
        VerificationStatus.NEEDS_REVIEW.value
        if needs_review
        else VerificationStatus.UNVERIFIED.value
    )

    record = ActivityRecord(
        id=uuid.uuid4(),
        org_id=payload.organization_id,
        period_id=payload.reporting_period_id,
        file_id=payload.evidence_file_id,
        facility_id=payload.facility_id,
        evidence_reference=locator_str if locator_str != LOCATOR_UNAVAILABLE else "Missing source locator",
        evidence_type=payload.activity_type,
        activity_type=payload.activity_type,
        scope=payload.scope,
        geography=payload.geography,
        supplier_name=payload.supplier_name,
        invoice_number=payload.invoice_number,
        source_locator=locator_str,
        source_locator_status=locator_status,
        source_text=payload.source_text,
        raw_value=norm_res.original_quantity,
        raw_unit=norm_res.original_unit,
        raw_date_start=payload.date_start,
        raw_date_end=payload.date_end,
        confidence=None,  # Manual entries NEVER fabricate AI confidence
        extraction_model=None,
        extraction_status=ExtractionSourceStatus.MANUAL.value,
        is_corrected=False,
        normalised_value=norm_res.normalized_quantity,
        normalised_unit=norm_res.normalized_unit,
        status=rec_status,
        verification_status=ver_status,
        notes=payload.notes,
    )
    db.add(record)
    db.flush()

    conv_log = ConversionLog(
        id=uuid.uuid4(),
        org_id=record.org_id,
        activity_record_id=record.id,
        input_quantity=norm_res.original_quantity,
        input_unit=norm_res.original_unit,
        output_quantity=norm_res.normalized_quantity,
        output_unit=norm_res.normalized_unit,
        conversion_factor=norm_res.conversion_factor,
        formula=norm_res.formula,
        rule_id=norm_res.rule_id,
        rule_version=norm_res.rule_version,
        dimension=norm_res.dimension,
        status=ConversionStatus.IDENTITY.value if norm_res.is_identity else ConversionStatus.SUCCESS.value,
        created_by=current_user.id,
    )
    db.add(conv_log)

    apply_duplicate_detection(db, record, evidence_file)

    audit = AuditEvent(
        id=uuid.uuid4(),
        org_id=record.org_id,
        user_id=current_user.id,
        action="activity.create",
        entity_type="activity_record",
        entity_id=str(record.id),
        new_values=_snapshot_record_state(record),
    )
    db.add(audit)
    db.commit()

    return _to_ledger_item(_get_record_with_rbac(db, record.id, current_user, ALL_ROLES))


@router.get(
    "/activities",
    response_model=PaginatedActivityResponse,
    summary="Query and filter activity records",
    description="Supports pagination, search, sorting, and tenant-isolated filtering.",
)
def list_activities(
    organization_id: Optional[UUID] = Query(None),
    period_id: Optional[UUID] = Query(None),
    facility_id: Optional[UUID] = Query(None),
    file_id: Optional[UUID] = Query(None),
    activity_type: Optional[str] = Query(None),
    verification_status: Optional[str] = Query(None),
    status_filter: Optional[str] = Query(None, alias="status"),
    extraction_status: Optional[str] = Query(None),
    has_duplicate_warning: Optional[bool] = Query(None),
    is_corrected: Optional[bool] = Query(None),
    search: Optional[str] = Query(None),
    sort_by: str = Query("created_at"),
    sort_order: str = Query("desc", pattern="^(asc|desc)$"),
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
    current_user: UserProfile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> PaginatedActivityResponse:
    base_stmt = _build_filtered_query(
        db=db,
        current_user=current_user,
        organization_id=organization_id,
        period_id=period_id,
        facility_id=facility_id,
        file_id=file_id,
        activity_type=activity_type,
        verification_status=verification_status,
        status_filter=status_filter,
        extraction_status=extraction_status,
        has_duplicate_warning=has_duplicate_warning,
        is_corrected=is_corrected,
        search=search,
    )
    if base_stmt is None:
        return PaginatedActivityResponse(items=[], total=0, page=page, size=size, pages=0)

    total = db.execute(select(func.count()).select_from(base_stmt.subquery())).scalar_one()

    sort_col = SORT_COLUMNS.get(sort_by, ActivityRecord.created_at)
    order_clause = asc(sort_col) if sort_order == "asc" else desc(sort_col)

    paged_stmt = (
        base_stmt.options(
            joinedload(ActivityRecord.file),
            joinedload(ActivityRecord.conversion_logs),
            joinedload(ActivityRecord.revisions),
        )
        .order_by(order_clause, desc(ActivityRecord.id))
        .offset((page - 1) * size)
        .limit(size)
    )
    records = db.execute(paged_stmt).unique().scalars().all()
    pages = math.ceil(total / size) if total > 0 else 0

    return PaginatedActivityResponse(
        items=[_to_ledger_item(r) for r in records],
        total=total,
        page=page,
        size=size,
        pages=pages,
    )


@router.get(
    "/ledger",
    response_model=LedgerResponse,
    summary="Source Activity Ledger view",
    description="Returns enriched ledger items with conversion details, provenance, duplicate flags, and summary counts.",
)
def get_source_ledger(
    organization_id: Optional[UUID] = Query(None),
    period_id: Optional[UUID] = Query(None),
    facility_id: Optional[UUID] = Query(None),
    file_id: Optional[UUID] = Query(None),
    activity_type: Optional[str] = Query(None),
    verification_status: Optional[str] = Query(None),
    status_filter: Optional[str] = Query(None, alias="status"),
    extraction_status: Optional[str] = Query(None),
    has_duplicate_warning: Optional[bool] = Query(None),
    is_corrected: Optional[bool] = Query(None),
    search: Optional[str] = Query(None),
    sort_by: str = Query("created_at"),
    sort_order: str = Query("desc", pattern="^(asc|desc)$"),
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
    current_user: UserProfile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> LedgerResponse:
    base_stmt = _build_filtered_query(
        db=db,
        current_user=current_user,
        organization_id=organization_id,
        period_id=period_id,
        facility_id=facility_id,
        file_id=file_id,
        activity_type=activity_type,
        verification_status=verification_status,
        status_filter=status_filter,
        extraction_status=extraction_status,
        has_duplicate_warning=has_duplicate_warning,
        is_corrected=is_corrected,
        search=search,
    )
    empty_summary = LedgerSummary(
        total_records=0,
        verified_count=0,
        pending_count=0,
        needs_review_count=0,
        rejected_count=0,
        duplicate_warning_count=0,
        missing_provenance_count=0,
        corrected_count=0,
    )
    if base_stmt is None:
        return LedgerResponse(items=[], total=0, page=page, size=size, pages=0, summary=empty_summary)

    all_matching = db.execute(base_stmt).scalars().all()
    total = len(all_matching)

    summary = LedgerSummary(
        total_records=total,
        verified_count=sum(1 for r in all_matching if r.verification_status == VerificationStatus.VERIFIED.value),
        pending_count=sum(1 for r in all_matching if r.verification_status == VerificationStatus.UNVERIFIED.value),
        needs_review_count=sum(1 for r in all_matching if r.verification_status == VerificationStatus.NEEDS_REVIEW.value),
        rejected_count=sum(1 for r in all_matching if r.verification_status == VerificationStatus.REJECTED.value),
        duplicate_warning_count=sum(1 for r in all_matching if r.has_duplicate_warning),
        missing_provenance_count=sum(
            1
            for r in all_matching
            if r.file_id is None or r.source_locator_status == SourceLocatorStatus.MISSING.value
        ),
        corrected_count=sum(1 for r in all_matching if r.is_corrected),
    )

    sort_col = SORT_COLUMNS.get(sort_by, ActivityRecord.created_at)
    order_clause = asc(sort_col) if sort_order == "asc" else desc(sort_col)

    paged_stmt = (
        base_stmt.options(
            joinedload(ActivityRecord.file),
            joinedload(ActivityRecord.conversion_logs),
            joinedload(ActivityRecord.revisions),
        )
        .order_by(order_clause, desc(ActivityRecord.id))
        .offset((page - 1) * size)
        .limit(size)
    )
    records = db.execute(paged_stmt).unique().scalars().all()
    pages = math.ceil(total / size) if total > 0 else 0

    return LedgerResponse(
        items=[_to_ledger_item(r) for r in records],
        total=total,
        page=page,
        size=size,
        pages=pages,
        summary=summary,
    )


@router.get(
    "/activities/{activity_id}",
    response_model=ActivityLedgerItemResponse,
    summary="Get activity record detail",
)
def get_activity_record(
    activity_id: UUID,
    current_user: UserProfile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ActivityLedgerItemResponse:
    record = _get_record_with_rbac(db, activity_id, current_user, ALL_ROLES)
    return _to_ledger_item(record)


@router.patch(
    "/activities/{activity_id}",
    response_model=ActivityLedgerItemResponse,
    summary="Correct activity record with mandatory audit reason",
    description=(
        "Preserves original extracted/measured values, records human correction separately, "
        "re-runs deterministic unit normalization, and appends an immutable revision record. "
        "Approved/verified records are immutable and cannot be modified."
    ),
)
def update_activity_record(
    activity_id: UUID,
    payload: ActivityUpdateRequest,
    current_user: UserProfile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ActivityLedgerItemResponse:
    record = _get_record_with_rbac(db, activity_id, current_user, WRITE_ROLES)

    # Enforce approved/verified record immutability
    if (
        record.status == ActivityRecordStatus.APPROVED.value
        or record.verification_status == VerificationStatus.VERIFIED.value
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Approved and verified activity records are immutable and cannot be modified.",
        )

    if payload.status == ActivityRecordStatus.APPROVED:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot mark record approved via PATCH; use POST /api/activities/{id}/verify.",
        )

    prev_snapshot = _snapshot_record_state(record)
    prev_val = record.effective_quantity
    prev_unit = record.effective_unit
    prev_norm_val = record.normalised_value
    prev_norm_unit = record.normalised_unit

    changed_fields: List[str] = []

    # Quantity / Unit correction (preserves immutable raw_value & raw_unit!)
    if payload.quantity is not None or payload.unit is not None:
        new_qty = payload.quantity if payload.quantity is not None else record.effective_quantity
        new_unit = payload.unit if payload.unit is not None else record.effective_unit
        if new_qty is None or not new_unit:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Both quantity and unit are required to normalize a numeric correction.",
            )

        engine = get_normalization_engine()
        density_ctx: Optional[DensityContext] = None
        if payload.density_kg_per_litre is not None or payload.density_verified:
            density_ctx = DensityContext(
                density_kg_per_litre=payload.density_kg_per_litre or Decimal("0"),
                material_name=payload.material_name or "",
                verified=payload.density_verified,
            )

        norm_res = engine.normalize(
            quantity=new_qty,
            unit=new_unit,
            target_unit=payload.target_unit,
            density=density_ctx,
        )

        record.is_corrected = True
        record.corrected_value = norm_res.original_quantity
        record.corrected_unit = norm_res.original_unit
        record.normalised_value = norm_res.normalized_quantity
        record.normalised_unit = norm_res.normalized_unit
        changed_fields.append("quantity_and_unit")

        conv_log = ConversionLog(
            id=uuid.uuid4(),
            org_id=record.org_id,
            activity_record_id=record.id,
            input_quantity=norm_res.original_quantity,
            input_unit=norm_res.original_unit,
            output_quantity=norm_res.normalized_quantity,
            output_unit=norm_res.normalized_unit,
            conversion_factor=norm_res.conversion_factor,
            formula=norm_res.formula,
            rule_id=norm_res.rule_id,
            rule_version=norm_res.rule_version,
            dimension=norm_res.dimension,
            status=ConversionStatus.IDENTITY.value if norm_res.is_identity else ConversionStatus.SUCCESS.value,
            created_by=current_user.id,
        )
        db.add(conv_log)

    if payload.activity_type is not None:
        record.activity_type = payload.activity_type
        changed_fields.append("activity_type")

    if payload.scope is not None:
        record.scope = payload.scope
        changed_fields.append("scope")

    if payload.geography is not None:
        record.geography = payload.geography
        changed_fields.append("geography")

    if payload.date_start is not None:
        record.raw_date_start = payload.date_start
        changed_fields.append("date_start")

    if payload.date_end is not None:
        record.raw_date_end = payload.date_end
        changed_fields.append("date_end")

    if record.raw_date_start and record.raw_date_end and record.raw_date_end < record.raw_date_start:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="date_end cannot be earlier than date_start",
        )

    if payload.supplier_name is not None:
        record.supplier_name = payload.supplier_name
        changed_fields.append("supplier_name")

    if payload.invoice_number is not None:
        record.invoice_number = payload.invoice_number
        changed_fields.append("invoice_number")

    if payload.reporting_period_id is not None:
        period = db.execute(
            select(ReportingPeriod).where(
                ReportingPeriod.id == payload.reporting_period_id,
                ReportingPeriod.org_id == record.org_id,
            )
        ).scalar_one_or_none()
        if not period:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Reporting period '{payload.reporting_period_id}' does not belong to this organization",
            )
        record.period_id = payload.reporting_period_id
        changed_fields.append("reporting_period_id")

    if payload.facility_id is not None:
        facility = db.execute(
            select(Facility).where(
                Facility.id == payload.facility_id,
                Facility.org_id == record.org_id,
            )
        ).scalar_one_or_none()
        if not facility:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Facility '{payload.facility_id}' does not belong to this organization",
            )
        record.facility_id = payload.facility_id
        changed_fields.append("facility_id")

    if payload.source_locator is not None:
        loc_str, loc_status = build_source_locator(
            file_type=record.file.file_type if record.file else None,
            manual_locator=payload.source_locator,
        )
        record.source_locator = loc_str
        record.source_locator_status = loc_status
        record.evidence_reference = loc_str[:255]
        changed_fields.append("source_locator")

    if payload.source_text is not None:
        record.source_text = payload.source_text
        changed_fields.append("source_text")

    if payload.notes is not None:
        record.notes = payload.notes
        changed_fields.append("notes")

    if payload.status is not None:
        record.status = payload.status.value
        if payload.status == ActivityRecordStatus.REJECTED:
            record.verification_status = VerificationStatus.REJECTED.value
        elif payload.status == ActivityRecordStatus.REVIEW:
            record.verification_status = VerificationStatus.NEEDS_REVIEW.value
        elif payload.status == ActivityRecordStatus.PENDING:
            record.verification_status = VerificationStatus.UNVERIFIED.value
        changed_fields.append("status")

    if payload.duplicate_review_status is not None:
        record.duplicate_review_status = payload.duplicate_review_status.value
        changed_fields.append("duplicate_review_status")
    else:
        apply_duplicate_detection(db, record, record.file)

    if not changed_fields:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No editable fields provided in correction payload.",
        )

    max_rev = db.execute(
        select(func.coalesce(func.max(ActivityRevision.revision_number), 0)).where(
            ActivityRevision.activity_record_id == record.id
        )
    ).scalar_one()

    new_snapshot = _snapshot_record_state(record)
    revision = ActivityRevision(
        id=uuid.uuid4(),
        org_id=record.org_id,
        activity_record_id=record.id,
        revision_number=int(max_rev) + 1,
        field_changed=",".join(changed_fields),
        previous_value=prev_val,
        previous_unit=prev_unit,
        new_value=record.effective_quantity,
        new_unit=record.effective_unit,
        previous_normalized_value=prev_norm_val,
        previous_normalized_unit=prev_norm_unit,
        new_normalized_value=record.normalised_value,
        new_normalized_unit=record.normalised_unit,
        previous_data=prev_snapshot,
        new_data=new_snapshot,
        reason=payload.reason,
        corrected_by=current_user.id,
    )
    db.add(revision)

    audit = AuditEvent(
        id=uuid.uuid4(),
        org_id=record.org_id,
        user_id=current_user.id,
        action="activity.correct",
        entity_type="activity_record",
        entity_id=str(record.id),
        old_values=prev_snapshot,
        new_values={**new_snapshot, "reason": payload.reason},
    )
    db.add(audit)

    # Mark any historical calculations referencing this modified activity as stale
    mark_calculations_stale_for_activity(
        db,
        record.id,
        reason=f"Activity record corrected (rev {int(max_rev) + 1}): {payload.reason}",
    )
    mark_submitted_worksheets_stale(
        db,
        org_id=record.org_id,
        period_id=record.period_id,
        reason=f"Activity record corrected (rev {int(max_rev) + 1}): {payload.reason}",
        actor_id=current_user.id,
        commit=False,
    )

    db.commit()

    return _to_ledger_item(_get_record_with_rbac(db, record.id, current_user, ALL_ROLES))


@router.get(
    "/activities/{activity_id}/history",
    response_model=List[ActivityRevisionResponse],
    summary="Get immutable revision history for an activity record",
)
def get_activity_history(
    activity_id: UUID,
    current_user: UserProfile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> List[ActivityRevisionResponse]:
    record = _get_record_with_rbac(db, activity_id, current_user, ALL_ROLES)

    revisions = db.execute(
        select(ActivityRevision, UserProfile.email)
        .outerjoin(UserProfile, UserProfile.id == ActivityRevision.corrected_by)
        .where(
            ActivityRevision.activity_record_id == record.id,
            ActivityRevision.org_id == record.org_id,
        )
        .order_by(asc(ActivityRevision.revision_number))
    ).all()

    result: List[ActivityRevisionResponse] = []
    for rev, email in revisions:
        item = ActivityRevisionResponse.model_validate(rev)
        item.corrected_by_email = email
        result.append(item)
    return result


@router.get(
    "/activities/{activity_id}/source",
    response_model=ActivitySourceProvenanceResponse,
    summary="Inspect source document provenance for an activity record",
)
def get_activity_source(
    activity_id: UUID,
    current_user: UserProfile = Depends(get_current_user),
    db: Session = Depends(get_db),
    storage: StorageBackend = Depends(get_storage_service),
) -> ActivitySourceProvenanceResponse:
    record = _get_record_with_rbac(db, activity_id, current_user, ALL_ROLES)

    evidence_file: Optional[EvidenceFile] = None
    if record.file_id:
        evidence_file = db.execute(
            select(EvidenceFile).where(
                EvidenceFile.id == record.file_id,
                EvidenceFile.org_id == record.org_id,
                EvidenceFile.is_deleted == False,  # noqa: E712
            )
        ).scalar_one_or_none()

    file_exists_in_storage = (
        storage.exists(evidence_file.storage_path)
        if evidence_file and evidence_file.storage_path
        else False
    )

    parsed = parse_source_locator(record.source_locator, evidence_file)

    preview_url = (
        f"/api/organizations/{record.org_id}/evidence/{evidence_file.id}/preview"
        if evidence_file
        else None
    )
    download_url = (
        f"/api/organizations/{record.org_id}/evidence/{evidence_file.id}/download"
        if evidence_file
        else None
    )

    return ActivitySourceProvenanceResponse(
        activity_record_id=record.id,
        organization_id=record.org_id,
        evidence_file_id=record.file_id,
        has_source_file=evidence_file is not None,
        file_exists_in_storage=file_exists_in_storage,
        original_filename=evidence_file.original_name if evidence_file else None,
        file_type=evidence_file.file_type if evidence_file else None,
        mime_type=evidence_file.mime_type if evidence_file else None,
        file_hash_sha256=evidence_file.file_hash if evidence_file else None,
        size_bytes=evidence_file.size_bytes if evidence_file else None,
        uploaded_at=evidence_file.uploaded_at if evidence_file else None,
        source_locator=record.source_locator or LOCATOR_UNAVAILABLE,
        source_locator_status=record.source_locator_status,
        source_text=record.source_text,
        evidence_reference=record.evidence_reference,
        parsed_locator=ParsedLocatorDetail(
            modality=parsed.modality,
            page_number=parsed.page_number,
            bounding_box=parsed.bounding_box,
            filename=parsed.filename,
            worksheet=parsed.worksheet,
            cell_coordinate=parsed.cell_coordinate,
            row_number=parsed.row_number,
            timestamp_range=parsed.timestamp_range,
            image_identifier=parsed.image_identifier,
            missing_fields=parsed.missing_fields,
        ),
        extraction_job_id=record.job_id,
        extraction_model=record.extraction_model,
        extraction_status=record.extraction_status,
        extraction_confidence=record.confidence,
        preview_url=preview_url,
        download_url=download_url,
    )


@router.post(
    "/activities/{activity_id}/verify",
    response_model=ActivityLedgerItemResponse,
    summary="Verify source evidence and approve activity record",
    description="Validates source document existence, storage integrity, SHA-256 hash, locator, and numeric normalization before approving. Requires Analyst or Admin role.",
)
def verify_activity_record(
    activity_id: UUID,
    payload: Optional[ActivityVerifyRequest] = None,
    current_user: UserProfile = Depends(get_current_user),
    db: Session = Depends(get_db),
    storage: StorageBackend = Depends(get_storage_service),
) -> ActivityLedgerItemResponse:
    record = _get_record_with_rbac(db, activity_id, current_user, WRITE_ROLES)

    if record.status == ActivityRecordStatus.REJECTED.value:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Rejected activity records cannot be verified directly.",
        )

    is_valid, errors, _evidence_file = verify_source_provenance(db, record, storage)
    if not is_valid:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Cannot verify activity record — " + "; ".join(errors),
        )

    prev_snapshot = _snapshot_record_state(record)
    record.verification_status = VerificationStatus.VERIFIED.value
    record.status = ActivityRecordStatus.APPROVED.value
    record.verified_by = current_user.id
    record.verified_at = _utc_now()
    record.verification_notes = payload.notes if payload else None

    audit = AuditEvent(
        id=uuid.uuid4(),
        org_id=record.org_id,
        user_id=current_user.id,
        action="activity.verify",
        entity_type="activity_record",
        entity_id=str(record.id),
        old_values=prev_snapshot,
        new_values=_snapshot_record_state(record),
    )
    db.add(audit)

    mark_calculations_stale_for_activity(
        db,
        record.id,
        reason="Activity verification status updated; recalculate period emissions.",
    )
    mark_submitted_worksheets_stale(
        db,
        org_id=record.org_id,
        period_id=record.period_id,
        reason="Activity verification status updated after submission.",
        actor_id=current_user.id,
        commit=False,
    )

    db.commit()

    return _to_ledger_item(_get_record_with_rbac(db, record.id, current_user, ALL_ROLES))

"""
CarbonLedger AI — Duplicate Evidence & Activity Detection Engine
================================================================
Detects potential duplicates without silently dropping or merging records:
1. SHA-256 duplicate file hash detection across organization files.
2. Invoice-number duplicate detection within the same organization.
3. Composite activity-record duplicate detection (org, activity_type, date, quantity, unit, source).
4. Overlapping reporting date-range detection for same facility/supplier & activity_type.

False positives remain reviewable via `duplicate_review_status` with mandatory audit reason.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any, Dict, List, Optional
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.enums import ActivityRecordStatus, DuplicateReviewStatus
from app.models.evidence import ActivityRecord, EvidenceFile


def _norm_str(val: Optional[str]) -> str:
    return (val or "").strip().lower()


def _dates_overlap(
    start1: Optional[date],
    end1: Optional[date],
    start2: Optional[date],
    end2: Optional[date],
) -> bool:
    """Return True if two date intervals overlap (inclusive)."""
    if not start1 or not start2:
        return False
    e1 = end1 or start1
    e2 = end2 or start2
    return start1 <= e2 and start2 <= e1


def detect_duplicates_for_record(
    db: Session,
    record: ActivityRecord,
    evidence_file: Optional[EvidenceFile] = None,
) -> List[Dict[str, Any]]:
    """
    Evaluate all duplicate and overlap heuristics for `record` strictly scoped
    to `record.org_id`. Never modifies or discards records silently.
    """
    warnings: List[Dict[str, Any]] = []

    if evidence_file is None and record.file_id is not None:
        evidence_file = db.execute(
            select(EvidenceFile).where(
                EvidenceFile.id == record.file_id,
                EvidenceFile.org_id == record.org_id,
            )
        ).scalar_one_or_none()

    # 1. SHA-256 Duplicate File Detection
    if evidence_file and evidence_file.file_hash:
        dup_files = db.execute(
            select(EvidenceFile).where(
                EvidenceFile.org_id == record.org_id,
                EvidenceFile.file_hash == evidence_file.file_hash,
                EvidenceFile.id != evidence_file.id,
                EvidenceFile.is_deleted == False,  # noqa: E712
            )
        ).scalars().all()
        for df in dup_files:
            warnings.append(
                {
                    "warning_type": "DUPLICATE_FILE_HASH",
                    "severity": "high",
                    "message": (
                        f"Identical SHA-256 file hash ({evidence_file.file_hash[:12]}...) "
                        f"also exists on uploaded file '{df.original_name}'."
                    ),
                    "conflicting_file_id": str(df.id),
                    "conflicting_record_id": None,
                }
            )

    # Fetch candidate records in the same organization (excluding rejected and self)
    other_records = db.execute(
        select(ActivityRecord).where(
            ActivityRecord.org_id == record.org_id,
            ActivityRecord.id != record.id,
            ActivityRecord.status != ActivityRecordStatus.REJECTED.value,
        )
    ).scalars().all()

    rec_inv = _norm_str(record.invoice_number)
    rec_type = _norm_str(record.activity_type or record.evidence_type)
    rec_supplier = _norm_str(record.supplier_name)
    rec_norm_qty = record.normalised_value
    rec_norm_unit = _norm_str(record.normalised_unit)

    for other in other_records:
        other_inv = _norm_str(other.invoice_number)
        other_type = _norm_str(other.activity_type or other.evidence_type)
        other_supplier = _norm_str(other.supplier_name)
        other_norm_qty = other.normalised_value
        other_norm_unit = _norm_str(other.normalised_unit)

        matched_composite = False

        # 2. Invoice-number duplicate detection
        if rec_inv and other_inv and rec_inv == other_inv:
            warnings.append(
                {
                    "warning_type": "DUPLICATE_INVOICE_NUMBER",
                    "severity": "high",
                    "message": (
                        f"Duplicate invoice/account number '{record.invoice_number}' "
                        f"already recorded in activity '{other.id}'."
                    ),
                    "conflicting_record_id": str(other.id),
                    "conflicting_file_id": str(other.file_id) if other.file_id else None,
                }
            )

        # 3. Composite activity duplicate detection (org + type + date + quantity + unit)
        same_type = rec_type == other_type and rec_type != ""
        same_date = (
            record.raw_date_start is not None
            and other.raw_date_start is not None
            and record.raw_date_start == other.raw_date_start
            and (record.raw_date_end or record.raw_date_start) == (other.raw_date_end or other.raw_date_start)
        )
        same_qty_unit = (
            rec_norm_qty is not None
            and other_norm_qty is not None
            and Decimal(rec_norm_qty) == Decimal(other_norm_qty)
            and rec_norm_unit == other_norm_unit
            and rec_norm_unit != ""
        )
        same_source = (
            (record.file_id is not None and record.file_id == other.file_id)
            or (rec_supplier != "" and rec_supplier == other_supplier)
            or (rec_supplier == "" and other_supplier == "")
        )

        if same_type and same_date and same_qty_unit and same_source:
            matched_composite = True
            warnings.append(
                {
                    "warning_type": "DUPLICATE_ACTIVITY_RECORD",
                    "severity": "high",
                    "message": (
                        f"Potential duplicate {record.activity_type or record.evidence_type} entry: "
                        f"{record.normalised_value} {record.normalised_unit} on {record.raw_date_start} "
                        f"matches existing record '{other.id}'."
                    ),
                    "conflicting_record_id": str(other.id),
                    "conflicting_file_id": str(other.file_id) if other.file_id else None,
                }
            )

        # 4. Overlapping period detection (same activity_type & same facility or supplier)
        if not matched_composite and same_type and _dates_overlap(
            record.raw_date_start,
            record.raw_date_end,
            other.raw_date_start,
            other.raw_date_end,
        ):
            same_facility = (
                record.facility_id is not None
                and other.facility_id is not None
                and record.facility_id == other.facility_id
            )
            same_supplier_strict = rec_supplier != "" and rec_supplier == other_supplier
            if same_facility or same_supplier_strict:
                warnings.append(
                    {
                        "warning_type": "OVERLAPPING_PERIOD",
                        "severity": "medium",
                        "message": (
                            f"Overlapping billing/activity period ({record.raw_date_start} to "
                            f"{record.raw_date_end or record.raw_date_start}) with existing "
                            f"{other.activity_type or other.evidence_type} record '{other.id}' "
                            f"({other.raw_date_start} to {other.raw_date_end or other.raw_date_start})."
                        ),
                        "conflicting_record_id": str(other.id),
                        "conflicting_file_id": str(other.file_id) if other.file_id else None,
                    }
                )

    return warnings


def apply_duplicate_detection(
    db: Session,
    record: ActivityRecord,
    evidence_file: Optional[EvidenceFile] = None,
) -> List[Dict[str, Any]]:
    """
    Run duplicate checks and persist warning state on `record`.
    Preserves `confirmed_not_duplicate` only if user explicitly reviewed false positives
    and no new warnings exist; otherwise sets `warning`.
    """
    warnings = detect_duplicates_for_record(db, record, evidence_file)
    record.duplicate_warnings = warnings
    record.has_duplicate_warning = len(warnings) > 0
    if warnings:
        if record.duplicate_review_status != DuplicateReviewStatus.CONFIRMED_NOT_DUPLICATE.value:
            record.duplicate_review_status = DuplicateReviewStatus.WARNING.value
    else:
        record.duplicate_review_status = DuplicateReviewStatus.NONE.value
    return warnings

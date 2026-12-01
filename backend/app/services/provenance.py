"""
CarbonLedger AI — Source Provenance & Evidence Reference Service
================================================================
Builds, parses, and validates immutable links between numerical activity
records and their underlying original evidence documents.

RULES:
- Every numerical activity value must retain original source provenance.
- NEVER fabricate unavailable page numbers, bounding boxes, cells, or timestamps.
- Mark missing locators explicitly (`LOCATOR_UNAVAILABLE` / `source_locator_status="missing"`).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.enums import EvidenceFileType, SourceLocatorStatus
from app.models.evidence import ActivityRecord, EvidenceFile
from app.services.storage import StorageBackend

LOCATOR_UNAVAILABLE = "LOCATOR_UNAVAILABLE"


@dataclass
class ParsedLocator:
    modality: Optional[str] = None
    page_number: Optional[int] = None
    bounding_box: Optional[List[float]] = None
    filename: Optional[str] = None
    worksheet: Optional[str] = None
    cell_coordinate: Optional[str] = None
    row_number: Optional[int] = None
    timestamp_range: Optional[str] = None
    image_identifier: Optional[str] = None
    missing_fields: List[str] = None  # type: ignore[assignment]

    def __post_init__(self) -> None:
        if self.missing_fields is None:
            self.missing_fields = []


def build_source_locator(
    file_type: Optional[str],
    filename: Optional[str] = None,
    file_id: Optional[str] = None,
    page_number: Optional[int] = None,
    bounding_box: Optional[List[float]] = None,
    cell_coordinate: Optional[str] = None,
    timestamp_range: Optional[str] = None,
    manual_locator: Optional[str] = None,
) -> Tuple[Optional[str], str]:
    """
    Construct canonical source_locator string and status ('present', 'partial', 'missing')
    strictly from genuinely observed evidence coordinates.
    """
    if manual_locator and manual_locator.strip():
        loc = manual_locator.strip()
        if loc == LOCATOR_UNAVAILABLE:
            return LOCATOR_UNAVAILABLE, SourceLocatorStatus.MISSING.value
        return loc, SourceLocatorStatus.PRESENT.value

    if not file_type:
        return LOCATOR_UNAVAILABLE, SourceLocatorStatus.MISSING.value

    ft = file_type.lower()

    if ft == EvidenceFileType.PDF.value:
        if page_number is not None:
            parts = [f"pdf:page={page_number}"]
            if bounding_box:
                parts.append(f"bbox={bounding_box}")
                return ";".join(parts), SourceLocatorStatus.PRESENT.value
            return ";".join(parts), SourceLocatorStatus.PRESENT.value
        return LOCATOR_UNAVAILABLE, SourceLocatorStatus.MISSING.value

    if ft == EvidenceFileType.IMAGE.value:
        img_id = filename or file_id
        if img_id:
            parts = [f"image:id={img_id}"]
            if bounding_box:
                parts.append(f"bbox={bounding_box}")
                return ";".join(parts), SourceLocatorStatus.PRESENT.value
            parts.append("bbox=unavailable")
            return ";".join(parts), SourceLocatorStatus.PARTIAL.value
        return LOCATOR_UNAVAILABLE, SourceLocatorStatus.MISSING.value

    if ft in (EvidenceFileType.EXCEL.value, EvidenceFileType.CSV.value):
        if cell_coordinate:
            sheet = None
            cell = cell_coordinate
            if "!" in cell_coordinate:
                sheet, cell = cell_coordinate.split("!", 1)
            row_match = re.search(r"(\d+)$", cell.strip())
            row_num = int(row_match.group(1)) if row_match else None
            parts = [f"{ft}:file={filename or 'unknown'}"]
            if sheet:
                parts.append(f"sheet={sheet}")
            parts.append(f"cell={cell}")
            if row_num is not None:
                parts.append(f"row={row_num}")
            return ";".join(parts), SourceLocatorStatus.PRESENT.value
        return LOCATOR_UNAVAILABLE, SourceLocatorStatus.MISSING.value

    if ft == EvidenceFileType.AUDIO.value:
        if timestamp_range:
            return f"audio:timestamp={timestamp_range}", SourceLocatorStatus.PRESENT.value
        return LOCATOR_UNAVAILABLE, SourceLocatorStatus.MISSING.value

    return LOCATOR_UNAVAILABLE, SourceLocatorStatus.MISSING.value


def parse_source_locator(
    source_locator: Optional[str],
    evidence_file: Optional[EvidenceFile] = None,
) -> ParsedLocator:
    """
    Parse a canonical or human-readable source locator into structured fields,
    marking absent components explicitly rather than inventing them.
    """
    parsed = ParsedLocator(
        modality=evidence_file.file_type if evidence_file else None,
        filename=evidence_file.original_name if evidence_file else None,
        image_identifier=str(evidence_file.id) if evidence_file and evidence_file.file_type == EvidenceFileType.IMAGE.value else None,
    )

    if not source_locator or source_locator.strip() == LOCATOR_UNAVAILABLE:
        parsed.missing_fields.append("source_locator")
        return parsed

    loc = source_locator.strip()

    # PDF page pattern: pdf:page=1;bbox=[...] or "Page 1"
    page_match = re.search(r"(?:page=|Page\s+)(\d+)", loc, re.IGNORECASE)
    if page_match:
        parsed.page_number = int(page_match.group(1))
        parsed.modality = parsed.modality or "pdf"

    bbox_match = re.search(r"bbox=\[([^\]]+)\]", loc)
    if bbox_match:
        try:
            parsed.bounding_box = [float(x.strip()) for x in bbox_match.group(1).split(",")]
        except ValueError:
            parsed.missing_fields.append("bounding_box")
    elif parsed.modality in ("pdf", "image"):
        parsed.missing_fields.append("bounding_box")

    # Spreadsheet sheet & cell pattern
    sheet_match = re.search(r"sheet=([^;]+)", loc)
    if sheet_match:
        parsed.worksheet = sheet_match.group(1).strip()
    elif "!" in loc:
        parsed.worksheet = loc.split("!", 1)[0].strip()

    cell_match = re.search(r"cell=([A-Za-z]+\d+)", loc)
    if cell_match:
        parsed.cell_coordinate = cell_match.group(1).upper()
    elif "!" in loc:
        cell_part = loc.split("!", 1)[1].strip()
        if re.match(r"^[A-Za-z]+\d+$", cell_part):
            parsed.cell_coordinate = cell_part.upper()

    row_match = re.search(r"row=(\d+)", loc)
    if row_match:
        parsed.row_number = int(row_match.group(1))
    elif parsed.cell_coordinate:
        r_m = re.search(r"(\d+)$", parsed.cell_coordinate)
        if r_m:
            parsed.row_number = int(r_m.group(1))

    # Audio timestamp pattern
    ts_match = re.search(r"timestamp=([^;]+)", loc)
    if ts_match:
        parsed.timestamp_range = ts_match.group(1).strip()
    elif re.match(r"^\d{2}:\d{2}\s*-\s*\d{2}:\d{2}$", loc):
        parsed.timestamp_range = loc

    return parsed


def verify_source_provenance(
    db: Session,
    record: ActivityRecord,
    storage: StorageBackend,
) -> Tuple[bool, List[str], Optional[EvidenceFile]]:
    """
    Validate that an ActivityRecord has complete, intact source evidence before
    it can be marked verified/approved.
    Returns (is_valid, list_of_errors, evidence_file_or_none).
    """
    errors: List[str] = []

    if not record.file_id:
        errors.append("Activity record is not linked to an uploaded evidence file.")
        return False, errors, None

    evidence_file = db.execute(
        select(EvidenceFile).where(
            EvidenceFile.id == record.file_id,
            EvidenceFile.org_id == record.org_id,
            EvidenceFile.is_deleted == False,  # noqa: E712
        )
    ).scalar_one_or_none()

    if not evidence_file:
        errors.append(
            f"Linked evidence file '{record.file_id}' does not exist or has been deleted."
        )
        return False, errors, None

    if not evidence_file.file_hash or len(evidence_file.file_hash) != 64:
        errors.append("Linked evidence file lacks a valid SHA-256 content hash.")

    if not storage.exists(evidence_file.storage_path):
        errors.append(
            f"Original evidence file binary is missing from private storage ('{evidence_file.storage_path}')."
        )

    if (
        not record.source_locator
        or record.source_locator == LOCATOR_UNAVAILABLE
        or record.source_locator_status == SourceLocatorStatus.MISSING.value
    ):
        errors.append(
            "Source provenance locator is missing. Verify or attach exact page, cell, image, or timestamp reference."
        )

    active_qty = record.effective_quantity
    active_unit = record.effective_unit
    if active_qty is None or not active_unit:
        errors.append("Activity record lacks a numerical quantity and unit to verify.")

    if record.normalised_value is None or not record.normalised_unit:
        errors.append("Activity record has not been deterministically normalized.")

    return len(errors) == 0, errors, evidence_file

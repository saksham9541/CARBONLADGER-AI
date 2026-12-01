"""
CarbonLedger AI — Nexus Multimodal Extraction Service
=====================================================
Orchestrates AI extraction for evidence files, enforces Pydantic schemas,
runs deterministic Python Decimal unit normalization, persists full provenance
and duplicate warnings on ActivityRecord rows, and flags anomalies for review.
"""

from __future__ import annotations

import time
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.core.exceptions import UnitConversionError
from app.core.logging import get_logger
from app.models.enums import (
    ActivityRecordStatus,
    ConversionStatus,
    EvidenceFileType,
    ExtractionJobStatus,
    ExtractionSourceStatus,
    VerificationStatus,
)
from app.models.evidence import (
    ActivityRecord,
    ConversionLog,
    EvidenceFile,
    ExtractionJob,
)
from app.schemas.extraction import (
    ExtractedActivityItem,
    ExtractionResultResponse,
    ReviewFlagType,
)
from app.services.duplicate_detector import apply_duplicate_detection
from app.services.extractors import (
    extract_diesel_from_invoice,
    extract_electricity_from_pdf,
    extract_supplier_spreadsheet,
    extract_voice_note_explanation,
)
from app.services.nexus_client import NexusClient, get_nexus_client
from app.services.normalization import RULE_ENGINE_VERSION, get_normalization_engine
from app.services.provenance import build_source_locator
from app.services.storage import StorageBackend, get_storage_service

logger = get_logger(__name__)


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def run_nexus_extraction(
    db: Session,
    evidence_file: EvidenceFile,
    nexus_client: Optional[NexusClient] = None,
    storage: Optional[StorageBackend] = None,
) -> ExtractionResultResponse:
    """
    Executes multimodal structured extraction on an ingested evidence document
    using Nexus AI, followed by deterministic unit normalization and provenance linking.
    """
    client = nexus_client or get_nexus_client()
    _storage_svc = storage or get_storage_service()
    norm_engine = get_normalization_engine()

    start_time = time.time()

    # Find the latest intake job to retrieve parsed content
    intake_job = db.execute(
        select(ExtractionJob)
        .where(ExtractionJob.file_id == evidence_file.id)
        .order_by(desc(ExtractionJob.created_at))
    ).scalars().first()

    raw_parsed_data: Dict[str, Any] = {}
    if intake_job and intake_job.extracted_data:
        raw_parsed_data = intake_job.extracted_data.get("data", {})

    # Create new extraction job specifically for Nexus AI execution
    ai_job = ExtractionJob(
        id=uuid.uuid4(),
        org_id=evidence_file.org_id,
        file_id=evidence_file.id,
        status=ExtractionJobStatus.RUNNING.value,
        model_name=f"nexus:{client.extraction_model}",
        model_version="1.0.0",
        started_at=utc_now(),
    )
    db.add(ai_job)
    db.commit()
    db.refresh(ai_job)

    try:
        extracted_items: List[ExtractedActivityItem] = []
        file_type = evidence_file.file_type

        if file_type == EvidenceFileType.PDF.value or file_type == EvidenceFileType.PDF:
            extracted_items = extract_electricity_from_pdf(raw_parsed_data, client)

        elif file_type == EvidenceFileType.IMAGE.value or file_type == EvidenceFileType.IMAGE:
            extracted_items = extract_diesel_from_invoice(raw_parsed_data, client)

        elif file_type in (EvidenceFileType.EXCEL.value, EvidenceFileType.CSV.value, EvidenceFileType.EXCEL, EvidenceFileType.CSV):
            extracted_items = extract_supplier_spreadsheet(raw_parsed_data, client)

        elif file_type == EvidenceFileType.AUDIO.value or file_type == EvidenceFileType.AUDIO:
            extracted_items = extract_voice_note_explanation(raw_parsed_data, client)

        else:
            raise ValueError(f"Unsupported evidence file type for Nexus extraction: {file_type}")

        # Collect unresolved gaps & overall review status
        overall_needs_review = any(item.needs_human_review for item in extracted_items)
        gaps: List[str] = []
        for item in extracted_items:
            if item.needs_human_review:
                gaps.extend(item.review_reasons)

        latency_ms = round((time.time() - start_time) * 1000, 2)

        # Persist structured output in ai_job
        items_dump = [item.model_dump(mode="json") for item in extracted_items]
        ai_job.extracted_data = {
            "file_id": str(evidence_file.id),
            "file_type": str(file_type),
            "provider": "nexus-ai",
            "model_used": client.extraction_model,
            "latency_ms": latency_ms,
            "items": items_dump,
            "unresolved_gaps": gaps,
            "needs_human_review": overall_needs_review,
        }
        ai_job.status = ExtractionJobStatus.COMPLETED.value
        ai_job.completed_at = utc_now()
        ai_job.error_message = None

        # Insert ActivityRecord rows into DB with deterministic normalization & full provenance
        for item in extracted_items:
            evidence_ref = (
                item.location.cell_coordinate
                or (f"Page {item.location.page_number}" if item.location.page_number else None)
                or item.location.timestamp_range
                or item.location.raw_text_snippet
                or "Document evidence"
            )

            source_locator, locator_status = build_source_locator(
                file_type=str(file_type),
                filename=evidence_file.original_name,
                file_id=str(evidence_file.id),
                page_number=item.location.page_number,
                bounding_box=item.location.bounding_box,
                cell_coordinate=item.location.cell_coordinate,
                timestamp_range=item.location.timestamp_range,
            )

            norm_val = item.normalised_value
            norm_unit = item.normalised_unit
            conv_log: Optional[ConversionLog] = None

            # Deterministic backend unit normalization for every extracted numerical value
            if item.raw_value is not None and item.raw_unit:
                # If diesel in mass unit was already flagged for missing density, log rejection
                if (
                    item.evidence_type == "diesel"
                    and ReviewFlagType.AMBIGUOUS_UNIT.value in item.review_flags
                ):
                    conv_log = ConversionLog(
                        id=uuid.uuid4(),
                        org_id=evidence_file.org_id,
                        activity_record_id=uuid.uuid4(),  # placeholder updated below
                        input_quantity=item.raw_value,
                        input_unit=item.raw_unit,
                        output_quantity=None,
                        output_unit=None,
                        conversion_factor=None,
                        formula=None,
                        rule_id="NORM_DENSITY_REQUIRED",
                        rule_version=RULE_ENGINE_VERSION,
                        dimension="mass->volume",
                        status=ConversionStatus.REJECTED.value,
                        error_message="; ".join(item.review_reasons),
                    )
                    norm_val = None
                    norm_unit = None
                else:
                    try:
                        norm_res = norm_engine.normalize(
                            quantity=item.raw_value,
                            unit=item.raw_unit,
                        )
                        norm_val = norm_res.normalized_quantity
                        norm_unit = norm_res.normalized_unit
                        item.normalised_value = norm_val
                        item.normalised_unit = norm_unit
                        conv_log = ConversionLog(
                            id=uuid.uuid4(),
                            org_id=evidence_file.org_id,
                            activity_record_id=uuid.uuid4(),  # placeholder updated below
                            input_quantity=norm_res.original_quantity,
                            input_unit=norm_res.original_unit,
                            output_quantity=norm_res.normalized_quantity,
                            output_unit=norm_res.normalized_unit,
                            conversion_factor=norm_res.conversion_factor,
                            formula=norm_res.formula,
                            rule_id=norm_res.rule_id,
                            rule_version=norm_res.rule_version,
                            dimension=norm_res.dimension,
                            status=(
                                ConversionStatus.IDENTITY.value
                                if norm_res.is_identity
                                else ConversionStatus.SUCCESS.value
                            ),
                        )
                    except UnitConversionError as uce:
                        item.needs_human_review = True
                        if ReviewFlagType.AMBIGUOUS_UNIT.value not in item.review_flags:
                            item.review_flags.append(ReviewFlagType.AMBIGUOUS_UNIT.value)
                        item.review_reasons.append(uce.message)
                        norm_val = None
                        norm_unit = None
                        conv_log = ConversionLog(
                            id=uuid.uuid4(),
                            org_id=evidence_file.org_id,
                            activity_record_id=uuid.uuid4(),
                            input_quantity=item.raw_value,
                            input_unit=item.raw_unit,
                            rule_id="NORM_REJECTED",
                            rule_version=RULE_ENGINE_VERSION,
                            status=ConversionStatus.REJECTED.value,
                            error_message=uce.message,
                        )

            rec_status = (
                ActivityRecordStatus.REVIEW.value
                if item.needs_human_review
                else ActivityRecordStatus.PENDING.value
            )
            ver_status = (
                VerificationStatus.NEEDS_REVIEW.value
                if item.needs_human_review
                else VerificationStatus.UNVERIFIED.value
            )
            ext_status = (
                ExtractionSourceStatus.NEEDS_REVIEW.value
                if item.needs_human_review
                else ExtractionSourceStatus.EXTRACTED.value
            )

            activity_rec = ActivityRecord(
                id=uuid.uuid4(),
                org_id=evidence_file.org_id,
                period_id=evidence_file.period_id,
                file_id=evidence_file.id,
                facility_id=evidence_file.facility_id,
                job_id=ai_job.id,
                evidence_reference=evidence_ref[:255] if evidence_ref else None,
                evidence_type=item.evidence_type,
                activity_type=item.evidence_type,
                supplier_name=item.supplier_name,
                invoice_number=item.invoice_or_account_number,
                source_locator=source_locator,
                source_locator_status=locator_status,
                source_text=item.location.raw_text_snippet,
                raw_value=item.raw_value,
                raw_unit=item.raw_unit,
                raw_date_start=item.period_start,
                raw_date_end=item.period_end,
                confidence=item.confidence,
                extraction_model=client.extraction_model,
                extraction_status=ext_status,
                is_corrected=False,
                normalised_value=norm_val,
                normalised_unit=norm_unit,
                status=rec_status,
                verification_status=ver_status,
            )
            db.add(activity_rec)
            db.flush()

            if conv_log is not None:
                conv_log.activity_record_id = activity_rec.id
                db.add(conv_log)

            apply_duplicate_detection(db, activity_rec, evidence_file)

        db.commit()
        db.refresh(ai_job)

        return ExtractionResultResponse(
            job_id=ai_job.id,
            file_id=evidence_file.id,
            status=ai_job.status,
            document_type=str(file_type),
            provider="nexus-ai",
            model_used=client.extraction_model,
            items=extracted_items,
            unresolved_gaps=gaps,
            needs_human_review=overall_needs_review,
            execution_latency_ms=latency_ms,
            created_at=ai_job.created_at,
        )

    except Exception as exc:
        logger.error("Nexus extraction engine failed", file_id=str(evidence_file.id), error=str(exc))
        ai_job.status = ExtractionJobStatus.FAILED.value
        ai_job.completed_at = utc_now()
        ai_job.error_message = str(exc)
        db.commit()
        raise

"""
CarbonLedger AI — Audit Reports, Narratives & Voice Summaries Router (Phase 10)
================================================================================
Generates immutable snapshots, ReportLab PDFs, openpyxl Excel workbooks,
grounded Nexus AI management narratives, and ~60-second TTS executive summaries.
All artifact downloads stream through authenticated RBAC endpoints — no public URLs.
"""

from __future__ import annotations

from typing import List, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session

from app.api.routers.activities import _get_accessible_org_ids, _require_org_membership
from app.core.auth import get_current_user
from app.core.database import get_db
from app.models.enums import ReportArtifactType, UserRole, VoiceSummaryStatus
from app.models.organization import Organization, UserProfile
from app.models.report import (
    Report,
    ReportArtifact,
    ReportNarrative,
    ReportSnapshot,
    ReportVoiceSummary,
)
from app.models.reporting_period import ReportingPeriod
from app.schemas.report import (
    ManualNarrativeRequest,
    ReportArtifactMetaResponse,
    ReportDetailResponse,
    ReportGenerateRequest,
    ReportNarrativeResponse,
    ReportSnapshotResponse,
    ReportSummaryResponse,
    ReportVoiceSummaryResponse,
    VoiceSummaryRequest,
)
from app.services.narrative_generator import (
    NarrativeProviderError,
    NarrativeValidationError,
    generate_ai_narrative,
    save_manual_narrative,
)
from app.services.report_generator import (
    detect_and_refresh_report_staleness,
    generate_audit_report,
)
from app.services.storage import get_storage_service
from app.services.voice_summary import TTSProviderError, generate_voice_summary

router = APIRouter(tags=["Audit Reports & Narratives"])

ALL_ROLES = [UserRole.ADMIN.value, UserRole.ANALYST.value, UserRole.AUDITOR.value]
ANALYST_OR_ADMIN = [UserRole.ADMIN.value, UserRole.ANALYST.value]


def _serialize_narrative(n: ReportNarrative) -> ReportNarrativeResponse:
    return ReportNarrativeResponse(
        id=n.id,
        report_id=n.report_id,
        snapshot_id=n.snapshot_id,
        report_version=n.report_version,
        source_type=n.source_type,
        provider=n.provider,
        model_used=n.model_used,
        validation_passed=n.validation_passed,
        validation_issues=n.validation_issues or [],
        sections=n.sections_json or {},
        citations=n.citations_json or [],
        full_text=n.full_text,
        created_at=n.created_at,
    )


def _serialize_voice(v: ReportVoiceSummary) -> ReportVoiceSummaryResponse:
    return ReportVoiceSummaryResponse(
        id=v.id,
        report_id=v.report_id,
        narrative_id=v.narrative_id,
        report_version=v.report_version,
        status=v.status,
        summary_text=v.summary_text,
        word_count=v.word_count,
        provider=v.provider,
        voice_config=v.voice_config or {},
        audio_available=bool(v.audio_storage_path and v.status == VoiceSummaryStatus.COMPLETED.value),
        audio_mime_type=v.audio_mime_type,
        audio_file_checksum=v.audio_file_checksum,
        audio_size_bytes=v.audio_size_bytes,
        actual_duration_seconds=v.actual_duration_seconds,
        error_message=v.error_message,
        created_at=v.created_at,
    )


def _to_summary(db: Session, r: Report) -> ReportSummaryResponse:
    arts = db.query(ReportArtifact).filter(ReportArtifact.report_id == r.id).all()
    has_pdf = any(a.file_type == ReportArtifactType.PDF.value for a in arts)
    has_xlsx = any(a.file_type == ReportArtifactType.XLSX.value for a in arts)
    has_narr = (
        db.query(ReportNarrative.id).filter(ReportNarrative.report_id == r.id).first() is not None
    )
    has_voice = (
        db.query(ReportVoiceSummary.id)
        .filter(
            ReportVoiceSummary.report_id == r.id,
            ReportVoiceSummary.status == VoiceSummaryStatus.COMPLETED.value,
        )
        .first()
        is not None
    )
    return ReportSummaryResponse(
        id=r.id,
        org_id=r.org_id,
        period_id=r.period_id,
        worksheet_version_id=r.worksheet_version_id,
        calculation_run_id=r.calculation_run_id,
        snapshot_id=r.snapshot_id,
        report_version=r.report_version,
        report_type=r.report_type,
        status=r.status,
        workflow_status=r.workflow_status,
        generation_status=r.generation_status,
        is_draft_label=r.is_draft_label,
        is_stale=r.is_stale,
        stale_reason=r.stale_reason,
        error_message=r.error_message,
        title=r.title,
        total_emissions_t_co2e=format(r.total_emissions_t_co2e, "f") if r.total_emissions_t_co2e is not None else None,
        has_pdf=has_pdf,
        has_xlsx=has_xlsx,
        has_narrative=has_narr,
        has_voice_summary=has_voice,
        generated_at=r.generated_at,
        finalized_at=r.finalized_at,
    )


def _to_detail(db: Session, r: Report) -> ReportDetailResponse:
    summary = _to_summary(db, r)
    org = db.query(Organization).filter(Organization.id == r.org_id).first()
    period = db.query(ReportingPeriod).filter(ReportingPeriod.id == r.period_id).first()
    snap = db.query(ReportSnapshot).filter(ReportSnapshot.id == r.snapshot_id).first() if r.snapshot_id else None
    arts = db.query(ReportArtifact).filter(ReportArtifact.report_id == r.id).all()
    latest_narr = (
        db.query(ReportNarrative)
        .filter(ReportNarrative.report_id == r.id)
        .order_by(ReportNarrative.created_at.desc())
        .first()
    )
    latest_voice = (
        db.query(ReportVoiceSummary)
        .filter(ReportVoiceSummary.report_id == r.id)
        .order_by(ReportVoiceSummary.created_at.desc())
        .first()
    )
    return ReportDetailResponse(
        **summary.model_dump(),
        organization_name=org.name if org else None,
        period_name=period.name if period else None,
        snapshot_hash=snap.snapshot_hash if snap else None,
        artifacts=[
            ReportArtifactMetaResponse(
                id=a.id,
                report_id=a.report_id,
                file_type=a.file_type,
                file_name=a.file_name,
                mime_type=a.mime_type,
                size_bytes=a.size_bytes,
                file_checksum=a.file_checksum,
                approval_status=a.approval_status,
                generated_at=a.generated_at,
            )
            for a in arts
        ],
        latest_narrative=_serialize_narrative(latest_narr) if latest_narr else None,
        latest_voice_summary=_serialize_voice(latest_voice) if latest_voice else None,
    )


def _get_report_with_rbac(
    db: Session,
    report_id: UUID,
    user: UserProfile,
    allowed_roles: List[str],
):
    report = db.query(Report).filter(Report.id == report_id).first()
    if not report:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Report '{report_id}' not found",
        )
    membership = _require_org_membership(db, user, report.org_id, allowed_roles)
    report = detect_and_refresh_report_staleness(db, report)
    return report, membership


@router.post(
    "/reports/generate",
    response_model=ReportDetailResponse,
    status_code=status.HTTP_201_CREATED,
)
def generate_report_endpoint(
    payload: ReportGenerateRequest,
    user: UserProfile = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    membership = _require_org_membership(db, user, payload.organization_id, ANALYST_OR_ADMIN)
    try:
        report = generate_audit_report(
            db,
            org_id=payload.organization_id,
            period_id=payload.reporting_period_id,
            actor=user,
            actor_role=membership.role,
            title=payload.title,
            report_type=payload.report_type.value,
            worksheet_version_id=payload.worksheet_version_id,
            calculation_run_id=payload.calculation_run_id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return _to_detail(db, report)


@router.get("/reports", response_model=List[ReportSummaryResponse])
def list_reports_endpoint(
    organization_id: Optional[UUID] = Query(None),
    reporting_period_id: Optional[UUID] = Query(None),
    user: UserProfile = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if organization_id is not None:
        _require_org_membership(db, user, organization_id, ALL_ROLES)
        q = db.query(Report).filter(Report.org_id == organization_id)
    else:
        org_ids = _get_accessible_org_ids(db, user)
        if not org_ids:
            return []
        q = db.query(Report).filter(Report.org_id.in_(org_ids))

    if reporting_period_id is not None:
        q = q.filter(Report.period_id == reporting_period_id)

    reports = q.order_by(Report.generated_at.desc(), Report.report_version.desc()).all()
    refreshed = [detect_and_refresh_report_staleness(db, r) for r in reports]
    return [_to_summary(db, r) for r in refreshed]


@router.get("/reports/{report_id}", response_model=ReportDetailResponse)
def get_report_detail_endpoint(
    report_id: UUID,
    user: UserProfile = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    report, _ = _get_report_with_rbac(db, report_id, user, ALL_ROLES)
    return _to_detail(db, report)


@router.get("/reports/{report_id}/snapshot", response_model=ReportSnapshotResponse)
def get_report_snapshot_endpoint(
    report_id: UUID,
    user: UserProfile = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    report, _ = _get_report_with_rbac(db, report_id, user, ALL_ROLES)
    if not report.snapshot_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Snapshot not attached to report")
    snap = db.query(ReportSnapshot).filter(ReportSnapshot.id == report.snapshot_id).first()
    if not snap:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Report snapshot not found")
    return ReportSnapshotResponse(
        id=snap.id,
        report_id=report.id,
        org_id=snap.org_id,
        period_id=snap.period_id,
        worksheet_version_id=snap.worksheet_version_id,
        calculation_run_id=snap.calculation_run_id,
        methodology_version=snap.methodology_version,
        snapshot_hash=snap.snapshot_hash,
        snapshot_data=snap.snapshot_data,
        created_at=snap.created_at,
    )


def _stream_artifact(db: Session, report: Report, file_type: str) -> Response:
    art = (
        db.query(ReportArtifact)
        .filter(
            ReportArtifact.report_id == report.id,
            ReportArtifact.org_id == report.org_id,
            ReportArtifact.file_type == file_type,
        )
        .first()
    )
    if not art:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Artifact '{file_type}' does not exist for report '{report.id}'",
        )
    storage = get_storage_service()
    try:
        content = storage.get(art.storage_path)
    except FileNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Stored file for '{art.file_name}' is missing",
        ) from exc

    return Response(
        content=content,
        media_type=art.mime_type,
        headers={
            "Content-Disposition": f'attachment; filename="{art.file_name}"',
            "X-Content-Type-Options": "nosniff",
            "X-File-Checksum-SHA256": art.file_checksum,
            "Cache-Control": "no-store",
        },
    )


@router.get("/reports/{report_id}/download/pdf")
def download_report_pdf_endpoint(
    report_id: UUID,
    user: UserProfile = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    report, _ = _get_report_with_rbac(db, report_id, user, ALL_ROLES)
    return _stream_artifact(db, report, ReportArtifactType.PDF.value)


@router.get("/reports/{report_id}/download/xlsx")
def download_report_xlsx_endpoint(
    report_id: UUID,
    user: UserProfile = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    report, _ = _get_report_with_rbac(db, report_id, user, ALL_ROLES)
    return _stream_artifact(db, report, ReportArtifactType.XLSX.value)


@router.post("/reports/{report_id}/generate-narrative", response_model=ReportNarrativeResponse)
def generate_report_narrative_endpoint(
    report_id: UUID,
    user: UserProfile = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    report, membership = _get_report_with_rbac(db, report_id, user, ANALYST_OR_ADMIN)
    try:
        narrative = generate_ai_narrative(
            db,
            report=report,
            actor=user,
            actor_role=membership.role,
        )
    except NarrativeProviderError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    except NarrativeValidationError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return _serialize_narrative(narrative)


@router.post("/reports/{report_id}/narrative/manual", response_model=ReportNarrativeResponse)
def save_manual_narrative_endpoint(
    report_id: UUID,
    payload: ManualNarrativeRequest,
    user: UserProfile = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    report, membership = _get_report_with_rbac(db, report_id, user, ANALYST_OR_ADMIN)
    try:
        narrative = save_manual_narrative(
            db,
            report=report,
            sections=payload.sections,
            citations=[c.model_dump() for c in payload.citations],
            actor=user,
            actor_role=membership.role,
        )
    except NarrativeValidationError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return _serialize_narrative(narrative)


@router.get("/reports/{report_id}/narrative", response_model=ReportNarrativeResponse)
def get_report_narrative_endpoint(
    report_id: UUID,
    user: UserProfile = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    report, _ = _get_report_with_rbac(db, report_id, user, ALL_ROLES)
    latest = (
        db.query(ReportNarrative)
        .filter(ReportNarrative.report_id == report.id)
        .order_by(ReportNarrative.created_at.desc())
        .first()
    )
    if not latest:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No narrative generated for this report yet")
    return _serialize_narrative(latest)


@router.post("/reports/{report_id}/generate-voice-summary", response_model=ReportVoiceSummaryResponse)
def generate_report_voice_summary_endpoint(
    report_id: UUID,
    payload: Optional[VoiceSummaryRequest] = None,
    user: UserProfile = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    report, membership = _get_report_with_rbac(db, report_id, user, ANALYST_OR_ADMIN)
    try:
        summary = generate_voice_summary(
            db,
            report=report,
            actor=user,
            actor_role=membership.role,
            voice=payload.voice if payload else None,
        )
    except TTSProviderError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return _serialize_voice(summary)


@router.get("/reports/{report_id}/voice-summary", response_model=ReportVoiceSummaryResponse)
def get_report_voice_summary_endpoint(
    report_id: UUID,
    user: UserProfile = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    report, _ = _get_report_with_rbac(db, report_id, user, ALL_ROLES)
    latest = (
        db.query(ReportVoiceSummary)
        .filter(ReportVoiceSummary.report_id == report.id)
        .order_by(ReportVoiceSummary.created_at.desc())
        .first()
    )
    if not latest:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No voice summary generated for this report yet")
    return _serialize_voice(latest)


@router.get("/reports/{report_id}/voice-summary/audio")
def stream_report_voice_audio_endpoint(
    report_id: UUID,
    user: UserProfile = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    report, _ = _get_report_with_rbac(db, report_id, user, ALL_ROLES)
    latest = (
        db.query(ReportVoiceSummary)
        .filter(
            ReportVoiceSummary.report_id == report.id,
            ReportVoiceSummary.status == VoiceSummaryStatus.COMPLETED.value,
        )
        .order_by(ReportVoiceSummary.created_at.desc())
        .first()
    )
    if not latest or not latest.audio_storage_path:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Voice summary audio file does not exist")

    storage = get_storage_service()
    try:
        audio_bytes = storage.get(latest.audio_storage_path)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Stored audio file is missing") from exc

    ext = "wav" if "wav" in (latest.audio_mime_type or "") else "mp3"
    return Response(
        content=audio_bytes,
        media_type=latest.audio_mime_type or "audio/mpeg",
        headers={
            "Content-Disposition": f'inline; filename="carbonledger_summary_v{report.report_version}.{ext}"',
            "X-Content-Type-Options": "nosniff",
            "X-Audio-Checksum-SHA256": latest.audio_file_checksum or "",
            "Cache-Control": "no-store",
        },
    )

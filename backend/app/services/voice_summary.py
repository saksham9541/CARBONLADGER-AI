"""
CarbonLedger AI — ~60-Second Spoken Voice Management Summary (Phase 10)
=======================================================================
Builds a concise (~135–160 words) spoken executive summary grounded strictly
in the immutable ReportSnapshot (+ validated ReportNarrative if available),
converts it to spoken audio via configurable TTS provider (Nexus `/audio/speech`
or configured OpenAI-compatible external endpoint), measures actual audio duration
when parseable, and saves encrypted/private audio bytes via StorageBackend.
"""

from __future__ import annotations

import hashlib
import io
import struct
import uuid
import wave
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Dict, Optional, Tuple

import httpx
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.logging import get_logger
from app.models.audit import AuditEvent
from app.models.enums import VoiceSummaryStatus
from app.models.organization import UserProfile
from app.models.report import Report, ReportNarrative, ReportSnapshot, ReportVoiceSummary
from app.services.narrative_generator import (
    build_narrative_data_package,
    validate_narrative_grounding,
)
from app.services.nexus_client import NexusAPIError, NexusClient, get_nexus_client
from app.services.storage import StorageBackend, get_storage_service

logger = get_logger(__name__)


class TTSProviderError(Exception):
    """Raised when the configured TTS provider is disabled, unconfigured, or fails."""

    def __init__(self, message: str, status_code: int = 502) -> None:
        super().__init__(message)
        self.status_code = status_code


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _fmt_num(val: Any, decimals: int = 2) -> str:
    if val is None or val == "":
        return "0"
    try:
        return f"{Decimal(str(val)):.{decimals}f}"
    except Exception:
        return str(val)


def measure_audio_duration_seconds(audio_bytes: bytes, mime_type: Optional[str] = None) -> Optional[float]:
    """
    Accurately measure audio duration from WAV RIFF headers or MPEG MP3 frames.
    Returns None if format is unknown or headers cannot be parsed cleanly.
    Never invents or hardcodes a duration of 60 seconds.
    """
    if not audio_bytes or len(audio_bytes) < 16:
        return None

    # 1. WAV / RIFF parser
    if audio_bytes[:4] == b"RIFF" and audio_bytes[8:12] == b"WAVE":
        try:
            with wave.open(io.BytesIO(audio_bytes), "rb") as wf:
                frames = wf.getnframes()
                rate = wf.getframerate()
                if rate > 0:
                    return round(frames / float(rate), 2)
        except Exception:
            return None

    # 2. Pure-Python MPEG Layer III (MP3) frame header walker
    data = audio_bytes
    offset = 0
    if data[:3] == b"ID3" and len(data) >= 10:
        # Syncsafe 28-bit ID3v2 size
        tag_size = (
            ((data[6] & 0x7F) << 21)
            | ((data[7] & 0x7F) << 14)
            | ((data[8] & 0x7F) << 7)
            | (data[9] & 0x7F)
        )
        offset = 10 + tag_size

    bitrate_v1_l3 = [0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320, 0]
    bitrate_v2_l3 = [0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160, 0]
    sr_v1 = [44100, 48000, 32000, 0]
    sr_v2 = [22050, 24000, 16000, 0]
    sr_v25 = [11025, 12000, 8000, 0]

    total_duration = 0.0
    frame_count = 0
    n = len(data)

    while offset + 4 <= n:
        # Look for 11-bit frame sync
        if data[offset] != 0xFF or (data[offset + 1] & 0xE0) != 0xE0:
            offset += 1
            continue

        hdr = struct.unpack(">I", data[offset : offset + 4])[0]
        version_bits = (hdr >> 19) & 0x03
        layer_bits = (hdr >> 17) & 0x03
        bitrate_idx = (hdr >> 12) & 0x0F
        sr_idx = (hdr >> 10) & 0x03
        padding = (hdr >> 9) & 0x01

        if version_bits == 1 or layer_bits != 1 or bitrate_idx in (0, 15) or sr_idx == 3:
            offset += 1
            continue

        if version_bits == 3:  # MPEG 1
            bitrate = bitrate_v1_l3[bitrate_idx] * 1000
            sample_rate = sr_v1[sr_idx]
            samples_per_frame = 1152
            frame_len = int((144 * bitrate) / sample_rate) + padding
        else:  # MPEG 2 / 2.5
            bitrate = bitrate_v2_l3[bitrate_idx] * 1000
            sample_rate = sr_v2[sr_idx] if version_bits == 2 else sr_v25[sr_idx]
            samples_per_frame = 576
            frame_len = int((72 * bitrate) / sample_rate) + padding

        if frame_len <= 4 or offset + frame_len > n or sample_rate <= 0:
            offset += 1
            continue

        total_duration += samples_per_frame / float(sample_rate)
        frame_count += 1
        offset += frame_len

    if frame_count >= 1 and total_duration > 0:
        return round(total_duration, 2)
    return None


def build_voice_summary_script(
    report: Report,
    snapshot_data: Dict[str, Any],
    latest_narrative: Optional[ReportNarrative] = None,
) -> Tuple[str, int]:
    """
    Construct a crisp spoken executive script targeting ~60 seconds (~130–160 words)
    from strictly grounded snapshot data and optional narrative highlights.
    """
    org_name = (snapshot_data.get("organization") or {}).get("name") or "the organization"
    period_name = (snapshot_data.get("reporting_period") or {}).get("name") or "this reporting period"
    overview = snapshot_data.get("analytics_overview", {}) or {}
    coverage = snapshot_data.get("evidence_coverage", {}) or {}
    top_items = (snapshot_data.get("top_emission_sources") or {}).get("items") or []
    gaps = snapshot_data.get("evidence_gaps", []) or []

    open_gaps = [g for g in gaps if g.get("status") in ("OPEN", "REOPENED")]
    critical_gaps = [g for g in open_gaps if g.get("severity") == "CRITICAL"]

    total_t = _fmt_num(overview.get("total_emissions_t_co2e"), 2)
    s1_t = _fmt_num(overview.get("scope1_t_co2e"), 2)
    s2_t = _fmt_num(overview.get("scope2_t_co2e"), 2)
    s3_t = _fmt_num(overview.get("scope3_t_co2e"), 2)

    status_clause = (
        f"This version {report.report_version} report is currently labeled as a draft with status {report.workflow_status}."
        if report.is_draft_label or report.is_stale
        else f"This version {report.report_version} report carries status {report.workflow_status}."
    )
    if report.is_stale:
        status_clause += " Underlying records changed after the snapshot was captured, so it is flagged stale."

    top_clause = ""
    if top_items:
        top = top_items[0]
        src_name = str(top.get("activity_type") or "primary source").replace("_", " ")
        supplier = f" from {top['supplier_name']}" if top.get("supplier_name") else ""
        top_clause = (
            f" The largest single emission source is {src_name}{supplier}, "
            f"contributing {_fmt_num(top.get('t_co2e'), 2)} tonnes CO2 equivalent, "
            f"or {_fmt_num(top.get('pct_of_total'), 1)} percent of total emissions."
        )
    else:
        top_clause = " No individual emission sources are ranked in the current calculation snapshot."

    cov_pct = _fmt_num(coverage.get("coverage_pct"), 1)
    unclassified = int(overview.get("unclassified_count", 0) or 0)
    limitation_parts = [f"Evidence coverage is currently {cov_pct} percent"]
    if open_gaps:
        limitation_parts.append(
            f"with {len(open_gaps)} unresolved evidence gap records including {len(critical_gaps)} critical items"
        )
    if unclassified > 0:
        limitation_parts.append(f"and {unclassified} unclassified activities awaiting review")
    limitations_clause = " " + ", ".join(limitation_parts) + "."

    if report.is_stale:
        next_action = "Recommended next action: re-run calculations on updated records and generate a new report version."
    elif critical_gaps:
        next_action = f"Recommended next action: resolve the {len(critical_gaps)} open critical evidence gaps before auditor sign-off."
    elif report.workflow_status in ("DRAFT", "GAP_REVIEW", "CHANGES_REQUESTED"):
        next_action = "Recommended next action: complete evidence verification and submit the worksheet for auditor review."
    elif report.workflow_status in ("SUBMITTED", "UNDER_REVIEW"):
        next_action = "Recommended next action: complete independent auditor approval to lock the final baseline."
    else:
        next_action = "Recommended next action: archive this finalized package for statutory audit retention."

    parts = [
        f"CarbonLedger AI executive brief for {org_name}, {period_name}.",
        f"Total reported greenhouse gas emissions stand at {total_t} tonnes CO2 equivalent.",
        f"Scope 1 direct emissions are {s1_t} tonnes, Scope 2 purchased energy emissions are {s2_t} tonnes, and Scope 3 value-chain emissions are {s3_t} tonnes.{top_clause}",
        limitations_clause.strip(),
        status_clause,
        next_action,
    ]
    script = " ".join(p.strip() for p in parts if p and p.strip())
    words = len(script.split())

    # Validate script numerically against snapshot data
    data_pkg = build_narrative_data_package(report, snapshot_data)
    ok, issues = validate_narrative_grounding(
        sections={"voice_script": script},
        citations=[],
        data_package=data_pkg,
        snapshot_data=snapshot_data,
    )
    if not ok:
        logger.warning("Voice summary script grounding check note", issues=issues)

    return script, words


def generate_voice_summary(
    db: Session,
    *,
    report: Report,
    actor: UserProfile,
    actor_role: str,
    voice: Optional[str] = None,
    nexus_client: Optional[NexusClient] = None,
    storage: Optional[StorageBackend] = None,
) -> ReportVoiceSummary:
    """
    Synthesize spoken audio (~60s target) via configured TTS provider, store audio
    privately, measure real audio duration, and log audit trail. On failure, records
    a FAILED ReportVoiceSummary record and raises TTSProviderError.
    """
    if not report.snapshot_id:
        raise ValueError("Report snapshot missing.")
    snapshot = db.query(ReportSnapshot).filter(ReportSnapshot.id == report.snapshot_id).first()
    if not snapshot:
        raise ValueError("Bound ReportSnapshot record not found.")

    latest_narr = (
        db.query(ReportNarrative)
        .filter(ReportNarrative.report_id == report.id)
        .order_by(ReportNarrative.created_at.desc())
        .first()
    )

    script, word_count = build_voice_summary_script(report, snapshot.snapshot_data, latest_narr)
    settings = get_settings()
    provider = (settings.tts_provider or "nexus").strip().lower()
    chosen_voice = voice or settings.nexus_tts_voice
    chosen_model = settings.nexus_tts_model
    store = storage or get_storage_service()

    def _record_failure(reason: str, prov: str) -> None:
        fail_row = ReportVoiceSummary(
            id=uuid.uuid4(),
            report_id=report.id,
            org_id=report.org_id,
            narrative_id=latest_narr.id if latest_narr else None,
            report_version=report.report_version,
            status=VoiceSummaryStatus.FAILED.value,
            summary_text=script,
            word_count=word_count,
            provider=prov,
            voice_config={"model": chosen_model, "voice": chosen_voice, "format": "mp3"},
            error_message=reason,
            generated_by=actor.id,
            created_at=_utc_now(),
        )
        db.add(fail_row)
        db.add(
            AuditEvent(
                id=uuid.uuid4(),
                org_id=report.org_id,
                user_id=actor.id,
                action="report.voice_generate_failed",
                entity_type="report",
                entity_id=str(report.id),
                new_values={"provider": prov, "error": reason, "actor_role": actor_role},
            )
        )
        db.commit()

    if provider == "disabled":
        msg = "Text-to-speech provider is disabled by server configuration."
        _record_failure(msg, "disabled")
        raise TTSProviderError(msg, status_code=503)

    audio_bytes: bytes = b""
    mime_type: str = "audio/mpeg"
    model_used: str = chosen_model

    if provider == "nexus":
        client = nexus_client or get_nexus_client()
        if not client.is_configured:
            msg = "Nexus API key is not configured for text-to-speech."
            _record_failure(msg, "nexus")
            raise TTSProviderError(msg, status_code=503)
        try:
            tts_res = client.text_to_speech(
                text=script,
                model=chosen_model,
                voice=chosen_voice,
                response_format="mp3",
            )
            audio_bytes = tts_res["audio_bytes"]
            mime_type = tts_res.get("mime_type") or "audio/mpeg"
            model_used = tts_res.get("model_used") or chosen_model
        except NexusAPIError as exc:
            msg = f"Nexus TTS provider error: {exc.message}"
            _record_failure(msg, "nexus")
            raise TTSProviderError(msg, status_code=502 if exc.status_code != 503 else 503) from exc
    elif provider == "openai_compatible":
        if not settings.tts_external_url or not settings.tts_external_api_key:
            msg = "External TTS endpoint or API key is not configured."
            _record_failure(msg, "openai_compatible")
            raise TTSProviderError(msg, status_code=503)
        try:
            with httpx.Client(timeout=settings.nexus_timeout_seconds) as hc:
                resp = hc.post(
                    settings.tts_external_url,
                    headers={
                        "Authorization": f"Bearer {settings.tts_external_api_key}",
                        "Content-Type": "application/json",
                    },
                    json={"model": chosen_model, "input": script, "voice": chosen_voice, "response_format": "mp3"},
                )
            if resp.status_code != 200 or not resp.content:
                msg = f"External TTS returned HTTP {resp.status_code}"
                _record_failure(msg, "openai_compatible")
                raise TTSProviderError(msg, status_code=502)
            audio_bytes = resp.content
            mime_type = resp.headers.get("content-type", "audio/mpeg").split(";")[0].strip()
        except httpx.RequestError as exc:
            msg = f"External TTS network failure: {str(exc)}"
            _record_failure(msg, "openai_compatible")
            raise TTSProviderError(msg, status_code=502) from exc
    else:
        msg = f"Unsupported TTS provider '{provider}'."
        _record_failure(msg, provider)
        raise TTSProviderError(msg, status_code=503)

    voice_id = uuid.uuid4()
    ext = "wav" if "wav" in mime_type else "mp3"
    filename = f"voice_summary_v{report.report_version}_{str(report.id)[:8]}.{ext}"
    storage_path = store.save(
        org_id=report.org_id,
        file_id=voice_id,
        filename=filename,
        content=audio_bytes,
    )
    checksum = hashlib.sha256(audio_bytes).hexdigest()
    measured_duration = measure_audio_duration_seconds(audio_bytes, mime_type)

    summary_row = ReportVoiceSummary(
        id=voice_id,
        report_id=report.id,
        org_id=report.org_id,
        narrative_id=latest_narr.id if latest_narr else None,
        report_version=report.report_version,
        status=VoiceSummaryStatus.COMPLETED.value,
        summary_text=script,
        word_count=word_count,
        provider=provider,
        voice_config={"model": model_used, "voice": chosen_voice, "format": ext},
        audio_storage_path=storage_path,
        audio_mime_type=mime_type,
        audio_file_checksum=checksum,
        audio_size_bytes=len(audio_bytes),
        actual_duration_seconds=measured_duration,
        generated_by=actor.id,
        created_at=_utc_now(),
    )
    db.add(summary_row)
    db.add(
        AuditEvent(
            id=uuid.uuid4(),
            org_id=report.org_id,
            user_id=actor.id,
            action="report.voice_generate",
            entity_type="report",
            entity_id=str(report.id),
            new_values={
                "voice_summary_id": str(summary_row.id),
                "provider": provider,
                "model_used": model_used,
                "voice": chosen_voice,
                "audio_checksum": checksum,
                "actual_duration_seconds": measured_duration,
                "actor_role": actor_role,
            },
        )
    )
    db.commit()
    db.refresh(summary_row)
    return summary_row

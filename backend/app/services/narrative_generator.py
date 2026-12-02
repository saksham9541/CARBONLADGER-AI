"""
CarbonLedger AI — Grounded AI Management Narrative Generator (Phase 10)
=======================================================================
Uses the configured Nexus AI client to generate clear executive commentary
strictly grounded in an immutable ReportSnapshot. Validates every numerical claim
and citation reference against backend structured data, rejects/regenerates
ungrounded text, and never silently substitutes fake AI responses on failure.
"""

from __future__ import annotations

import json
import re
import uuid
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Any, Dict, List, Optional, Set, Tuple
from uuid import UUID

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.logging import get_logger
from app.models.audit import AuditEvent
from app.models.enums import NarrativeSourceType, WorksheetWorkflowStatus
from app.models.organization import UserProfile
from app.models.report import Report, ReportNarrative, ReportSnapshot
from app.services.nexus_client import NexusAPIError, NexusClient, get_nexus_client

logger = get_logger(__name__)


class NarrativeProviderError(Exception):
    """Raised when Nexus is unconfigured or fails (HTTP 503 / 502)."""

    def __init__(self, message: str, status_code: int = 503) -> None:
        super().__init__(message)
        self.status_code = status_code


class NarrativeValidationError(Exception):
    """Raised when generated narrative fails numerical or citation grounding."""


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def build_narrative_data_package(
    report: Report,
    snapshot_data: Dict[str, Any],
) -> Dict[str, Any]:
    """Extract the strictly verified structured data package sent to AI."""
    overview = snapshot_data.get("analytics_overview", {}) or {}
    yoy = snapshot_data.get("yoy_comparison", {}) or {}
    coverage = snapshot_data.get("evidence_coverage", {}) or {}
    top_sources_resp = snapshot_data.get("top_emission_sources", {}) or {}
    methodology = snapshot_data.get("methodology", {}) or {}
    period = snapshot_data.get("reporting_period", {}) or {}
    org = snapshot_data.get("organization", {}) or {}
    gaps = snapshot_data.get("evidence_gaps", []) or []
    exceptions = snapshot_data.get("documented_exceptions", []) or []
    scope_bd = snapshot_data.get("scope_breakdown", {}) or {}

    open_gaps = [g for g in gaps if g.get("status") in ("OPEN", "REOPENED")]
    top_sources = [
        {
            "calculation_result_id": s.get("calculation_result_id"),
            "activity_record_id": s.get("activity_record_id"),
            "activity_type": s.get("activity_type"),
            "supplier_name": s.get("supplier_name"),
            "scope": s.get("scope"),
            "t_co2e": s.get("t_co2e"),
            "kg_co2e": s.get("kg_co2e"),
            "pct_of_total": s.get("pct_of_total"),
            "source_locator": s.get("source_locator"),
        }
        for s in (top_sources_resp.get("items") or [])[:5]
    ]

    return {
        "report_id": str(report.id),
        "report_version": report.report_version,
        "snapshot_id": str(report.snapshot_id) if report.snapshot_id else None,
        "organization_name": org.get("name"),
        "reporting_period": period,
        "approval_status": {
            "workflow_status": report.workflow_status,
            "is_draft_label": report.is_draft_label,
            "is_stale": report.is_stale,
            "is_approved_baseline": overview.get("is_approved_baseline", False),
            "worksheet_version_id": str(report.worksheet_version_id) if report.worksheet_version_id else None,
        },
        "approved_reporting_period_totals": {
            "total_emissions_t_co2e": overview.get("total_emissions_t_co2e"),
            "total_emissions_kg_co2e": overview.get("total_emissions_kg_co2e"),
            "record_count": overview.get("record_count", 0),
            "unclassified_count": overview.get("unclassified_count", 0),
            "excluded_duplicate_count": overview.get("excluded_duplicate_count", 0),
        },
        "scope_totals_and_percentages": {
            "scope_1_t_co2e": overview.get("scope1_t_co2e"),
            "scope_1_pct": overview.get("scope1_pct"),
            "scope_2_t_co2e": overview.get("scope2_t_co2e"),
            "scope_2_pct": overview.get("scope2_pct"),
            "scope_3_t_co2e": overview.get("scope3_t_co2e"),
            "scope_3_pct": overview.get("scope3_pct"),
            "unclassified_t_co2e": overview.get("unclassified_t_co2e"),
            "scope_records": [
                {
                    "ref_id": f"scope:{s.get('scope')}",
                    "scope": s.get("scope"),
                    "t_co2e": s.get("t_co2e"),
                    "pct_of_total": s.get("pct_of_total"),
                    "record_count": s.get("record_count"),
                }
                for s in (scope_bd.get("scopes") or [])
            ],
        },
        "top_emission_sources": top_sources,
        "reporting_period_comparison": {
            "ref_id": "yoy_comparison",
            "baseline_available": yoy.get("baseline_available"),
            "previous_period_name": yoy.get("previous_period_name"),
            "previous_emissions_t_co2e": yoy.get("previous_emissions_t_co2e"),
            "current_emissions_t_co2e": yoy.get("current_emissions_t_co2e"),
            "absolute_change_t_co2e": yoy.get("absolute_change_t_co2e"),
            "percentage_change": yoy.get("percentage_change"),
            "comparison_warnings": yoy.get("comparison_warnings") or [],
        },
        "evidence_coverage": {
            "ref_id": "evidence_coverage",
            "coverage_pct": coverage.get("coverage_pct"),
            "covered_buckets": coverage.get("covered_buckets"),
            "total_buckets": coverage.get("applicable_buckets", coverage.get("total_expected_buckets")),
            "missing_buckets": coverage.get("missing_buckets"),
            "unverified_buckets": coverage.get("unverified_buckets"),
        },
        "open_gaps": [
            {
                "id": g.get("id"),
                "severity": g.get("severity"),
                "issue_type": g.get("issue_type"),
                "title": g.get("title"),
            }
            for g in open_gaps[:15]
        ],
        "documented_exceptions": exceptions[:15],
        "data_quality_warnings": overview.get("data_quality_warnings") or [],
        "methodology": methodology,
    }


def _collect_allowed_numbers_and_refs(
    data_package: Dict[str, Any],
    snapshot_data: Dict[str, Any],
) -> Tuple[List[Decimal], Set[str]]:
    """Collect every numeric value present in the structured data + valid reference IDs."""
    nums: List[Decimal] = []

    def _walk(obj: Any) -> None:
        if isinstance(obj, bool):
            return
        if isinstance(obj, (int, float, Decimal)):
            nums.append(Decimal(str(obj)))
            return
        if isinstance(obj, str):
            # Extract numeric literals inside string fields like formatted decimals or dates
            for match in re.findall(r"(?<![A-Za-z0-9_-])-?\d+(?:\.\d+)?(?![A-Za-z0-9_-])", obj):
                try:
                    nums.append(Decimal(match))
                except InvalidOperation:
                    pass
            return
        if isinstance(obj, list):
            for item in obj:
                _walk(item)
        elif isinstance(obj, dict):
            for k, v in obj.items():
                if k in ("id", "calculation_result_id", "activity_record_id", "snapshot_id", "report_id", "worksheet_version_id", "ref_id", "evidence_file_id"):
                    continue
                _walk(v)

    _walk(data_package)
    # Include base zero and common percentages (0, 100) only if meaningful counts exist
    nums.append(Decimal("0"))

    refs: Set[str] = {
        "evidence_coverage",
        "yoy_comparison",
        "analytics_overview",
        "scope:SCOPE_1",
        "scope:SCOPE_2",
        "scope:SCOPE_3",
        "scope:UNCLASSIFIED",
        "scope:scope_1",
        "scope:scope_2",
        "scope:scope_3",
        "methodology",
    }
    if data_package.get("snapshot_id"):
        refs.add(str(data_package["snapshot_id"]))
    if data_package.get("report_id"):
        refs.add(str(data_package["report_id"]))
    ws_id = (data_package.get("approval_status") or {}).get("worksheet_version_id")
    if ws_id:
        refs.add(str(ws_id))

    id_refs = snapshot_data.get("id_references", {}) or {}
    for key in (
        "calculation_result_ids",
        "activity_record_ids",
        "emission_factor_ids",
        "evidence_file_ids",
        "gap_ids",
        "approval_decision_ids",
    ):
        for rid in id_refs.get(key) or []:
            refs.add(str(rid))

    return nums, refs


def validate_narrative_grounding(
    *,
    sections: Dict[str, str],
    citations: List[Dict[str, Any]],
    data_package: Dict[str, Any],
    snapshot_data: Dict[str, Any],
) -> Tuple[bool, List[str]]:
    """
    Verify that every quantitative number and citation reference in the narrative
    is strictly grounded in `data_package` / `snapshot_data`, and check status accuracy.
    Returns (is_valid, list_of_issues).
    """
    issues: List[str] = []
    full_text = "\n".join(str(v) for v in sections.values() if v)
    if not full_text.strip():
        return False, ["Narrative output is empty."]

    allowed_nums, valid_refs = _collect_allowed_numbers_and_refs(data_package, snapshot_data)

    # Strip non-metric identifiers before extracting numerical tokens:
    # - UUIDs / hex hashes
    # - Scope 1/2/3 labels, Category 1..15, version tags (v1.0.0), ISO dates
    scrubbed = re.sub(
        r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b",
        " ",
        full_text,
    )
    scrubbed = re.sub(r"\b\d{4}-\d{2}-\d{2}\b", " ", scrubbed)
    scrubbed = re.sub(r"\b(?:Scope|Category|Cat\.?)\s*\d{1,2}\b", " ", scrubbed, flags=re.IGNORECASE)
    scrubbed = re.sub(r"\bv\d+(?:\.\d+)*\b", " ", scrubbed, flags=re.IGNORECASE)
    scrubbed = re.sub(r"\bCO2e?\b", "CO2", scrubbed, flags=re.IGNORECASE)

    raw_tokens = re.findall(r"(?<![A-Za-z0-9.])[-+]?\d[\d,]*(?:\.\d+)?%?", scrubbed)
    for tok in raw_tokens:
        clean_tok = tok.rstrip("%").replace(",", "")
        try:
            cand = Decimal(clean_tok)
        except InvalidOperation:
            continue

        matched = False
        abs_cand = abs(cand)
        for allowed in allowed_nums:
            # Exact match or rounding within 0.05 (handles 1-dp/2-dp formatting of backend numbers)
            if cand == allowed or abs(cand - allowed) <= Decimal("0.05"):
                matched = True
                break
            # Also allow signed match for negative YoY changes spoken as absolute delta
            if abs(abs_cand - abs(allowed)) <= Decimal("0.05"):
                matched = True
                break
        if not matched:
            issues.append(f"Unsupported numeric claim '{tok}' not present in structured snapshot data.")

    # Check approval/verification false claims on unapproved/draft/stale reports
    app_status = data_package.get("approval_status", {}) or {}
    is_unapproved = bool(app_status.get("is_draft_label", True)) or bool(app_status.get("is_stale", False))
    lowered = full_text.lower()
    if is_unapproved:
        prohibited_phrases = [
            "report is verified and approved",
            "formally approved by an auditor",
            "finalized and verified report",
            "has been formally approved",
            "certified as verified",
        ]
        for phrase in prohibited_phrases:
            if phrase in lowered:
                issues.append(f"Report is Draft/Unapproved/Stale; narrative cannot claim '{phrase}'.")

    # Check prohibited conflation of missing evidence with zero emissions
    zero_evidence_patterns = [
        r"missing evidence\s+(?:means|equals|represents|indicates)\s+zero emissions",
        r"no evidence\s+(?:means|implies)\s+zero emissions",
    ]
    for pat in zero_evidence_patterns:
        if re.search(pat, lowered):
            issues.append("Narrative improperly describes missing evidence as zero emissions.")

    # Validate citation ref_ids (reject fabricated refs)
    for cit in citations:
        ref_id = str(cit.get("ref_id") or "").strip()
        if ref_id and ref_id not in valid_refs:
            issues.append(f"Fabricated or unknown citation reference ID '{ref_id}'.")

    return len(issues) == 0, issues


def _render_full_text(sections: Dict[str, str]) -> str:
    ordered_titles = [
        ("executive_overview", "Executive Overview"),
        ("scope_analysis", "Scope Breakdown Highlights"),
        ("top_drivers", "Primary Emission Drivers"),
        ("limitations_and_gaps", "Evidence Coverage, Gaps & Limitations"),
        ("approval_and_next_steps", "Approval Status & Next Steps"),
    ]
    parts: List[str] = []
    for key, heading in ordered_titles:
        txt = (sections.get(key) or "").strip()
        if txt:
            parts.append(f"{heading}: {txt}")
    return "\n\n".join(parts)


def generate_ai_narrative(
    db: Session,
    *,
    report: Report,
    actor: UserProfile,
    actor_role: str,
    nexus_client: Optional[NexusClient] = None,
) -> ReportNarrative:
    """
    Generate a grounded AI management narrative via NexusClient, validate all numbers
    and citation references against the immutable ReportSnapshot (with 1 automatic
    regeneration attempt on validation failure), and store the structured ReportNarrative.
    """
    if not report.snapshot_id:
        raise ValueError("Report does not have an immutable snapshot bound to it.")
    snapshot = db.query(ReportSnapshot).filter(ReportSnapshot.id == report.snapshot_id).first()
    if not snapshot:
        raise ValueError("Bound ReportSnapshot record was not found.")

    client = nexus_client or get_nexus_client()
    if not client.is_configured:
        raise NarrativeProviderError(
            "Nexus AI API key is not configured. Configure NEXUS_API_KEY or submit a manual narrative.",
            status_code=503,
        )

    settings = get_settings()
    model_override = settings.nexus_narrative_model.strip() or None
    data_pkg = build_narrative_data_package(report, snapshot.snapshot_data)

    system_prompt = (
        "You are an ESG audit reporting assistant writing concise executive management commentary "
        "for CARBONLEDGER AI.\n"
        "STRICT RULES:\n"
        "1. Use ONLY the exact numbers, percentages, IDs, and facts supplied in the JSON data package.\n"
        "2. NEVER invent numbers, emission factors, causes, or percentages.\n"
        "3. NEVER compute totals or percentages independently; cite the supplied values.\n"
        "4. NEVER describe missing evidence as zero emissions.\n"
        "5. NEVER claim the report is verified/approved/finalized when is_draft_label is true or workflow_status is not APPROVED/FINALIZED.\n"
        "6. Return valid JSON ONLY matching schema:\n"
        "{\n"
        '  "sections": {\n'
        '    "executive_overview": "string",\n'
        '    "scope_analysis": "string",\n'
        '    "top_drivers": "string",\n'
        '    "limitations_and_gaps": "string",\n'
        '    "approval_and_next_steps": "string"\n'
        "  },\n"
        '  "citations": [\n'
        '    {"section": "scope_analysis", "claim_summary": "short label", "ref_type": "scope|calculation_result|evidence_coverage|yoy_comparison|gap|worksheet", "ref_id": "exact supplied ref_id or id"}\n'
        "  ]\n"
        "}"
    )

    user_content = f"Structured Report Data Package:\n{json.dumps(data_pkg, default=str)}"
    last_issues: List[str] = []
    parsed_sections: Dict[str, str] = {}
    parsed_citations: List[Dict[str, Any]] = []
    model_used: Optional[str] = None

    for attempt in range(2):
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_content},
        ]
        if attempt == 1 and last_issues:
            messages.append(
                {
                    "role": "user",
                    "content": (
                        "Your previous draft was REJECTED due to grounding validation failures:\n"
                        + "\n".join(f"- {iss}" for iss in last_issues)
                        + "\nRegenerate using strictly the supplied numbers and valid ref_ids only."
                    ),
                }
            )

        try:
            resp = client.chat_completion(
                messages=messages,
                model=model_override,
                temperature=0.0,
                max_tokens=1600,
                response_format={"type": "json_object"},
            )
        except NexusAPIError as exc:
            logger.error("Nexus API error during narrative generation", report_id=str(report.id), error=exc.message)
            raise NarrativeProviderError(
                f"Nexus narrative generation unavailable: {exc.message}",
                status_code=503 if exc.status_code == 503 else 502,
            ) from exc

        model_used = resp.get("model_used")
        payload = resp.get("data") or {}
        raw_sections = payload.get("sections") or {}
        parsed_sections = {
            str(k): str(v)
            for k, v in raw_sections.items()
            if v is not None
        }
        raw_cits = payload.get("citations") or []
        parsed_citations = [c for c in raw_cits if isinstance(c, dict)]

        is_valid, last_issues = validate_narrative_grounding(
            sections=parsed_sections,
            citations=parsed_citations,
            data_package=data_pkg,
            snapshot_data=snapshot.snapshot_data,
        )
        if is_valid:
            break

    if last_issues:
        raise NarrativeValidationError(
            "Generated narrative rejected due to ungrounded claims: " + "; ".join(last_issues)
        )

    full_text = _render_full_text(parsed_sections)
    narrative = ReportNarrative(
        id=uuid.uuid4(),
        report_id=report.id,
        org_id=report.org_id,
        snapshot_id=snapshot.id,
        report_version=report.report_version,
        source_type=NarrativeSourceType.NEXUS_AI.value,
        provider="nexus",
        model_used=model_used,
        validation_passed=True,
        validation_issues=[],
        sections_json=parsed_sections,
        citations_json=parsed_citations,
        full_text=full_text,
        generated_by=actor.id,
        created_at=_utc_now(),
    )
    db.add(narrative)
    report.summary_narrative = full_text
    db.add(
        AuditEvent(
            id=uuid.uuid4(),
            org_id=report.org_id,
            user_id=actor.id,
            action="report.narrative_generate",
            entity_type="report",
            entity_id=str(report.id),
            new_values={
                "narrative_id": str(narrative.id),
                "source_type": NarrativeSourceType.NEXUS_AI.value,
                "model_used": model_used,
                "citation_count": len(parsed_citations),
                "actor_role": actor_role,
            },
        )
    )
    db.commit()
    db.refresh(narrative)
    return narrative


def save_manual_narrative(
    db: Session,
    *,
    report: Report,
    sections: Dict[str, str],
    citations: List[Dict[str, Any]],
    actor: UserProfile,
    actor_role: str,
) -> ReportNarrative:
    """Persist a manually authored management narrative when Nexus is unavailable or overridden."""
    if not report.snapshot_id:
        raise ValueError("Report does not have an immutable snapshot bound to it.")
    snapshot = db.query(ReportSnapshot).filter(ReportSnapshot.id == report.snapshot_id).first()
    if not snapshot:
        raise ValueError("Bound ReportSnapshot record was not found.")

    data_pkg = build_narrative_data_package(report, snapshot.snapshot_data)
    is_valid, issues = validate_narrative_grounding(
        sections=sections,
        citations=citations,
        data_package=data_pkg,
        snapshot_data=snapshot.snapshot_data,
    )
    if not is_valid:
        raise NarrativeValidationError(
            "Manual narrative failed grounding check: " + "; ".join(issues)
        )

    full_text = _render_full_text(sections)
    narrative = ReportNarrative(
        id=uuid.uuid4(),
        report_id=report.id,
        org_id=report.org_id,
        snapshot_id=snapshot.id,
        report_version=report.report_version,
        source_type=NarrativeSourceType.MANUAL.value,
        provider="manual_author",
        model_used=None,
        validation_passed=True,
        validation_issues=[],
        sections_json=sections,
        citations_json=citations,
        full_text=full_text,
        generated_by=actor.id,
        created_at=_utc_now(),
    )
    db.add(narrative)
    report.summary_narrative = full_text
    db.add(
        AuditEvent(
            id=uuid.uuid4(),
            org_id=report.org_id,
            user_id=actor.id,
            action="report.narrative_manual",
            entity_type="report",
            entity_id=str(report.id),
            new_values={
                "narrative_id": str(narrative.id),
                "source_type": NarrativeSourceType.MANUAL.value,
                "citation_count": len(citations),
                "actor_role": actor_role,
            },
        )
    )
    db.commit()
    db.refresh(narrative)
    return narrative

"""
CarbonLedger AI — Immutable Report Snapshot & ReportLab PDF Generator (Phase 10)
================================================================================
Generates immutable point-in-time report snapshots referencing exact calculation,
activity, factor version, evidence provenance, gap, and approval records, and
renders a multi-section 17-part audit PDF via ReportLab plus companion XLSX
audit workbook via `workbook_generator.py`.
"""

from __future__ import annotations

import hashlib
import io
import json
import uuid
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Dict, List, Optional, Tuple
from uuid import UUID
from xml.sax.saxutils import escape as xml_escape

from reportlab.graphics.charts.barcharts import VerticalBarChart
from reportlab.graphics.shapes import Drawing, String as RLString
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.logging import get_logger
from app.models.analytics import ActivityScopeClassification
from app.models.audit import AuditEvent
from app.models.calculation import CalculationResult, CalculationRun, WorksheetVersion
from app.models.enums import (
    EvidenceGapStatus,
    ReportArtifactType,
    ReportGenerationStatus,
    ReportStatus,
    ReportType,
    ScopeLabel,
    WorksheetWorkflowStatus,
)
from app.models.evidence import ActivityRecord, EvidenceFile
from app.models.factor import EmissionFactor
from app.models.organization import Organization, ReportingBoundary, UserProfile
from app.models.reporting_period import ReportingPeriod
from app.models.report import Report, ReportArtifact, ReportNarrative, ReportSnapshot
from app.models.workflow import ApprovalDecisionRecord, EvidenceGap, GapResolution
from app.services.carbon_analytics import (
    get_analytics_overview,
    get_category_breakdown,
    get_intensity_metrics,
    get_monthly_trend,
    get_scope_breakdown,
    get_top_emission_sources,
    get_year_on_year_comparison,
)
from app.services.evidence_gap_detector import _is_active_activity, compute_period_coverage
from app.services.scope_classifier import (
    SCOPE_CLASSIFICATION_VERSION,
    get_effective_boundary_setting,
)
from app.services.storage import StorageBackend, get_storage_service
from app.services.workbook_generator import generate_workbook_bytes

logger = get_logger(__name__)

METHODOLOGY_VERSION = "ghg-protocol-audit-v1.0"


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(dt: Optional[Any]) -> Optional[str]:
    if dt is None:
        return None
    if hasattr(dt, "isoformat"):
        return dt.isoformat()
    return str(dt)


def _safe_text(val: Any, default: str = "—") -> str:
    if val is None or val == "":
        return default
    return xml_escape(str(val))


def _num_str(val: Any, decimals: int = 4) -> str:
    if val is None or val == "":
        return "0"
    try:
        d = Decimal(str(val))
        fmt = f"{{:,.{decimals}f}}"
        return fmt.format(d)
    except Exception:
        return str(val)


def _build_scope_chart(overview: Dict[str, Any]) -> Drawing:
    """Create a vector ReportLab bar chart for Scope 1 / 2 / 3 / Unclassified tCO2e."""
    drawing = Drawing(460, 175)
    drawing.add(
        RLString(
            10,
            158,
            "Emissions Breakdown by Scope (tCO2e)",
            fontSize=10,
            fillColor=colors.HexColor("#0F2E22"),
            fontName="Helvetica-Bold",
        )
    )
    values = [
        float(Decimal(str(overview.get("scope1_t_co2e") or "0"))),
        float(Decimal(str(overview.get("scope2_t_co2e") or "0"))),
        float(Decimal(str(overview.get("scope3_t_co2e") or "0"))),
        float(Decimal(str(overview.get("unclassified_t_co2e") or "0"))),
    ]
    max_val = max(values) if any(v > 0 for v in values) else 1.0

    bc = VerticalBarChart()
    bc.x = 45
    bc.y = 30
    bc.height = 115
    bc.width = 395
    bc.data = [values]
    bc.strokeColor = colors.HexColor("#D1D5DB")
    bc.valueAxis.valueMin = 0
    bc.valueAxis.valueMax = max_val * 1.2
    bc.valueAxis.valueStep = max(round((max_val * 1.2) / 4, 2), 0.1)
    bc.categoryAxis.labels.boxAnchor = "n"
    bc.categoryAxis.labels.dy = -4
    bc.categoryAxis.categoryNames = [
        "Scope 1\n(Direct)",
        "Scope 2\n(Energy)",
        "Scope 3\n(Value Chain)",
        "Unclassified",
    ]
    bc.bars[0].fillColor = colors.HexColor("#059669")
    bc.bars[(0, 0)].fillColor = colors.HexColor("#059669")
    bc.bars[(0, 1)].fillColor = colors.HexColor("#0284C7")
    bc.bars[(0, 2)].fillColor = colors.HexColor("#D97706")
    bc.bars[(0, 3)].fillColor = colors.HexColor("#94A3B8")
    drawing.add(bc)
    return drawing


def build_immutable_report_snapshot(
    db: Session,
    *,
    org_id: UUID,
    period_id: UUID,
    worksheet_version_id: Optional[UUID] = None,
    calculation_run_id: Optional[UUID] = None,
    created_by: Optional[UUID] = None,
) -> Tuple[ReportSnapshot, Dict[str, Any]]:
    """
    Build and persist an immutable ReportSnapshot referencing exact organization,
    period, worksheet, calculation run & results, activity records, factors & versions,
    evidence files & source locators, classifications, gaps, exceptions, approvals,
    and analytics results. Returns (ReportSnapshot ORM object, evaluation_flags).
    """
    org = db.query(Organization).filter(Organization.id == org_id).first()
    if not org:
        raise ValueError(f"Organization '{org_id}' not found")

    period = (
        db.query(ReportingPeriod)
        .filter(ReportingPeriod.id == period_id, ReportingPeriod.org_id == org_id)
        .first()
    )
    if not period:
        raise ValueError(f"Reporting period '{period_id}' not found in organization")

    # Select WorksheetVersion if specified or latest for period
    selected_ws: Optional[WorksheetVersion] = None
    if worksheet_version_id is not None:
        selected_ws = (
            db.query(WorksheetVersion)
            .filter(
                WorksheetVersion.id == worksheet_version_id,
                WorksheetVersion.org_id == org_id,
                WorksheetVersion.period_id == period_id,
            )
            .first()
        )
        if not selected_ws:
            raise ValueError("Selected worksheet version does not belong to this organization/period")
    else:
        selected_ws = (
            db.query(WorksheetVersion)
            .filter(WorksheetVersion.org_id == org_id, WorksheetVersion.period_id == period_id)
            .order_by(WorksheetVersion.version_number.desc())
            .first()
        )

    eff_run_id = calculation_run_id or (selected_ws.calculation_run_id if selected_ws else None)

    # Pull authoritative Phase 9 analytics
    overview = get_analytics_overview(
        db,
        org_id=org_id,
        period_id=period_id,
        calculation_run_id=eff_run_id,
        worksheet_version_id=selected_ws.id if selected_ws else None,
    )
    scope_breakdown = get_scope_breakdown(
        db,
        org_id=org_id,
        period_id=period_id,
        calculation_run_id=eff_run_id,
        worksheet_version_id=selected_ws.id if selected_ws else None,
    )
    category_breakdown = get_category_breakdown(
        db,
        org_id=org_id,
        period_id=period_id,
        calculation_run_id=eff_run_id,
        worksheet_version_id=selected_ws.id if selected_ws else None,
    )
    monthly_trend = get_monthly_trend(
        db,
        org_id=org_id,
        period_id=period_id,
        calculation_run_id=eff_run_id,
        worksheet_version_id=selected_ws.id if selected_ws else None,
    )
    top_sources = get_top_emission_sources(
        db,
        org_id=org_id,
        period_id=period_id,
        calculation_run_id=eff_run_id,
        worksheet_version_id=selected_ws.id if selected_ws else None,
        page=1,
        size=25,
    )
    yoy = get_year_on_year_comparison(db, org_id=org_id, current_period_id=period_id)
    intensity = get_intensity_metrics(
        db,
        org_id=org_id,
        period_id=period_id,
        calculation_run_id=eff_run_id,
        worksheet_version_id=selected_ws.id if selected_ws else None,
    )
    boundary_setting = get_effective_boundary_setting(db, org_id=org_id, period_id=period_id)

    resolved_run_id: Optional[UUID] = (
        UUID(str(overview["calculation_run_id"])) if overview.get("calculation_run_id") else eff_run_id
    )
    calc_run = (
        db.query(CalculationRun).filter(CalculationRun.id == resolved_run_id).first()
        if resolved_run_id
        else None
    )

    # Deduplicated calculation results for the chosen run
    calc_rows: List[CalculationResult] = []
    if calc_run is not None:
        raw_crs = (
            db.query(CalculationResult)
            .filter(
                CalculationResult.org_id == org_id,
                CalculationResult.run_id == calc_run.id,
            )
            .order_by(CalculationResult.created_at.asc())
            .all()
        )
        seen_act: set[UUID] = set()
        for cr in raw_crs:
            if cr.activity_record_id not in seen_act:
                seen_act.add(cr.activity_record_id)
                calc_rows.append(cr)

    # Activities & evidence files for the period (used for coverage & snapshot)
    all_activities = (
        db.query(ActivityRecord)
        .filter(ActivityRecord.org_id == org_id, ActivityRecord.period_id == period_id)
        .order_by(ActivityRecord.created_at.asc())
        .all()
    )
    period_ev_files = (
        db.query(EvidenceFile)
        .filter(EvidenceFile.org_id == org_id, EvidenceFile.period_id == period_id)
        .all()
    )
    coverage = compute_period_coverage(
        period=period,
        evidence_files=period_ev_files,
        activities=all_activities,
    )
    active_activities = [a for a in all_activities if _is_active_activity(a)]
    act_map = {a.id: a for a in active_activities}

    # Referenced Evidence files (scoped to org)
    ev_ids = sorted({a.file_id for a in active_activities if a.file_id is not None})
    ev_rows = (
        db.query(EvidenceFile)
        .filter(EvidenceFile.org_id == org_id, EvidenceFile.id.in_(ev_ids))
        .all()
        if ev_ids
        else []
    )
    ev_locators: Dict[UUID, set[str]] = {}
    ev_act_counts: Dict[UUID, int] = {}
    for a in active_activities:
        if a.file_id:
            ev_act_counts[a.file_id] = ev_act_counts.get(a.file_id, 0) + 1
            if a.source_locator:
                ev_locators.setdefault(a.file_id, set()).add(a.source_locator)

    # Referenced Emission factors
    factor_ids = sorted({cr.emission_factor_id for cr in calc_rows if cr.emission_factor_id is not None})
    ef_rows = (
        db.query(EmissionFactor).filter(EmissionFactor.id.in_(factor_ids)).all()
        if factor_ids
        else []
    )

    # Scope classifications
    act_ids = [a.id for a in active_activities]
    cls_rows = (
        db.query(ActivityScopeClassification)
        .filter(
            ActivityScopeClassification.org_id == org_id,
            ActivityScopeClassification.activity_record_id.in_(act_ids),
        )
        .all()
        if act_ids
        else []
    )
    cls_map = {c.activity_record_id: c for c in cls_rows}

    # Evidence gaps & documented exceptions
    gap_rows = (
        db.query(EvidenceGap)
        .filter(EvidenceGap.org_id == org_id, EvidenceGap.reporting_period_id == period_id)
        .order_by(EvidenceGap.detected_at.desc())
        .all()
    )
    gap_ids = [g.id for g in gap_rows]
    doc_exceptions = (
        db.query(GapResolution)
        .filter(
            GapResolution.org_id == org_id,
            GapResolution.gap_id.in_(gap_ids),
            GapResolution.new_status == EvidenceGapStatus.DOCUMENTED_EXCEPTION.value,
        )
        .order_by(GapResolution.created_at.desc())
        .all()
        if gap_ids
        else []
    )

    # Approval decisions
    ws_ids = (
        [selected_ws.id]
        if selected_ws
        else [
            row[0]
            for row in db.query(WorksheetVersion.id)
            .filter(WorksheetVersion.org_id == org_id, WorksheetVersion.period_id == period_id)
            .all()
        ]
    )
    decision_rows = (
        db.query(ApprovalDecisionRecord)
        .filter(
            ApprovalDecisionRecord.org_id == org_id,
            ApprovalDecisionRecord.worksheet_version_id.in_(ws_ids),
        )
        .order_by(ApprovalDecisionRecord.created_at.asc())
        .all()
        if ws_ids
        else []
    )
    actor_ids = sorted({d.actor_id for d in decision_rows if d.actor_id is not None})
    user_map = (
        {
            u.id: u.full_name or u.email
            for u in db.query(UserProfile).filter(UserProfile.id.in_(actor_ids)).all()
        }
        if actor_ids
        else {}
    )

    # Boundary record
    rb = (
        db.query(ReportingBoundary).filter(ReportingBoundary.id == period.boundary_id).first()
        if period.boundary_id
        else None
    )

    workflow_status = (
        selected_ws.workflow_status
        if selected_ws
        else WorksheetWorkflowStatus.DRAFT.value
    )
    ws_is_stale = bool(selected_ws.is_stale) if selected_ws else False
    has_unapproved_or_stale = (
        selected_ws is None
        or workflow_status not in (WorksheetWorkflowStatus.APPROVED.value, WorksheetWorkflowStatus.FINALIZED.value)
        or ws_is_stale
    )

    serialized_activities: List[Dict[str, Any]] = []
    for a in active_activities:
        eff_qty = a.corrected_value if a.is_corrected and a.corrected_value is not None else a.raw_value
        eff_unit = a.corrected_unit if a.is_corrected and a.corrected_unit else a.raw_unit
        c = cls_map.get(a.id)
        serialized_activities.append(
            {
                "id": str(a.id),
                "activity_type": a.activity_type,
                "evidence_type": a.evidence_type,
                "supplier_name": a.supplier_name,
                "invoice_number": a.invoice_number,
                "raw_value": format(a.raw_value, "f") if a.raw_value is not None else None,
                "raw_unit": a.raw_unit,
                "effective_original_quantity": format(eff_qty, "f") if eff_qty is not None else None,
                "effective_original_unit": eff_unit,
                "normalised_value": format(a.normalised_value, "f") if a.normalised_value is not None else None,
                "normalised_unit": a.normalised_unit,
                "verification_status": a.verification_status,
                "file_id": str(a.file_id) if a.file_id else None,
                "source_locator": a.source_locator,
                "source_text": a.source_text,
                "scope": c.scope if c else (a.scope or ScopeLabel.UNCLASSIFIED.value),
                "scope3_category_number": c.scope3_category_number if c else None,
                "notes": a.notes,
            }
        )

    serialized_calcs: List[Dict[str, Any]] = []
    for cr in calc_rows:
        act_obj = act_map.get(cr.activity_record_id)
        c = cls_map.get(cr.activity_record_id)
        scope_val = c.scope if c else (cr.scope or ScopeLabel.UNCLASSIFIED.value)
        serialized_calcs.append(
            {
                "id": str(cr.id),
                "activity_record_id": str(cr.activity_record_id),
                "activity_type": act_obj.activity_type if act_obj else None,
                "supplier_name": act_obj.supplier_name if act_obj else None,
                "scope": scope_val,
                "scope3_category_number": c.scope3_category_number if c else None,
                "emission_factor_id": str(cr.emission_factor_id) if cr.emission_factor_id else None,
                "factor_set_id": str(cr.factor_set_id) if cr.factor_set_id else None,
                "factor_name": cr.factor_name,
                "factor_version": cr.factor_version,
                "factor_source": cr.factor_source,
                "activity_quantity": format(cr.activity_quantity, "f") if cr.activity_quantity is not None else None,
                "activity_unit": cr.activity_unit,
                "emission_factor_value": format(cr.emission_factor_value, "f") if cr.emission_factor_value is not None else None,
                "emission_factor_unit": cr.emission_factor_unit,
                "formula": cr.formula,
                "unrounded_emissions": format(cr.unrounded_emissions, "f") if cr.unrounded_emissions is not None else None,
                "rounded_emissions": format(cr.rounded_emissions, "f") if cr.rounded_emissions is not None else None,
                "emissions_t_co2e": format(cr.emissions_t_co2e, "f") if cr.emissions_t_co2e is not None else None,
                "result_unit": cr.result_unit,
                "calculation_status": cr.calculation_status,
                "match_outcome": cr.match_outcome,
                "is_manual_factor_override": cr.is_manual_factor_override,
                "override_reason": cr.override_reason,
                "is_stale": cr.is_stale,
                "stale_reason": cr.stale_reason,
                "warnings": cr.warnings or [],
                "evidence_file_id": str(cr.evidence_file_id) if cr.evidence_file_id else None,
                "source_locator": cr.source_locator or (act_obj.source_locator if act_obj else None),
                "normalization_rule_id": cr.normalization_rule_id,
            }
        )

    snapshot_data: Dict[str, Any] = {
        "schema_version": "1.0",
        "organization": {
            "id": str(org.id),
            "name": org.name,
            "slug": org.slug,
            "country": org.country,
        },
        "reporting_period": {
            "id": str(period.id),
            "name": period.name,
            "start_date": period.start_date.isoformat(),
            "end_date": period.end_date.isoformat(),
            "status": period.status,
        },
        "reporting_boundary": {
            "boundary_id": str(rb.id) if rb else None,
            "name": rb.name if rb else "Default Organization Boundary",
            "consolidation_approach": (
                boundary_setting.consolidation_approach
                if boundary_setting
                else (rb.consolidation_approach if rb else "operational_control")
            ),
            "include_scope1": boundary_setting.include_scope1 if boundary_setting else True,
            "include_scope2": boundary_setting.include_scope2 if boundary_setting else True,
            "include_scope3": boundary_setting.include_scope3 if boundary_setting else True,
            "operational_control_notes": boundary_setting.operational_control_notes if boundary_setting else None,
            "financial_control_notes": boundary_setting.financial_control_notes if boundary_setting else None,
        },
        "worksheet_version": (
            {
                "id": str(selected_ws.id),
                "version_number": selected_ws.version_number,
                "workflow_status": selected_ws.workflow_status,
                "status": selected_ws.status,
                "is_stale": selected_ws.is_stale,
                "stale_reason": selected_ws.stale_reason,
                "calculation_run_id": str(selected_ws.calculation_run_id) if selected_ws.calculation_run_id else None,
                "submitted_at": _iso(selected_ws.submitted_at),
                "approved_at": _iso(selected_ws.approved_at),
                "finalized_at": _iso(selected_ws.finalized_at),
            }
            if selected_ws
            else None
        ),
        "calculation_run": (
            {
                "id": str(calc_run.id),
                "status": calc_run.status,
                "factor_set_version": calc_run.factor_set_version,
                "calc_engine_version": calc_run.calc_engine_version,
                "rounding_policy": calc_run.rounding_policy,
                "total_emissions_t_co2e": format(calc_run.total_emissions_t_co2e, "f"),
                "completed_at": _iso(calc_run.completed_at),
            }
            if calc_run
            else None
        ),
        "methodology": {
            "protocol": "GHG Protocol Corporate Accounting & Reporting Standard",
            "methodology_version": METHODOLOGY_VERSION,
            "calc_engine_version": calc_run.calc_engine_version if calc_run else "calc-engine-v1.0.0",
            "scope_classification_version": SCOPE_CLASSIFICATION_VERSION,
            "rounding_policy": calc_run.rounding_policy if calc_run else "ROUND_HALF_UP_6DP_DISPLAY_EXACT_INTERNAL",
        },
        "analytics_overview": overview,
        "scope_breakdown": scope_breakdown,
        "category_breakdown": category_breakdown,
        "monthly_trend": monthly_trend,
        "top_emission_sources": top_sources,
        "yoy_comparison": yoy,
        "intensity_metrics": intensity,
        "evidence_coverage": coverage,
        "activity_records": serialized_activities,
        "calculations": serialized_calcs,
        "emission_factors": [
            {
                "id": str(ef.id),
                "factor_set_id": str(ef.factor_set_id) if ef.factor_set_id else None,
                "factor_name": ef.factor_name,
                "activity_type": ef.activity_type,
                "activity_unit": ef.activity_unit,
                "value": format(ef.value, "f"),
                "factor_unit": ef.factor_unit,
                "geography": ef.geography,
                "scope": ef.scope,
                "applicable_year": ef.applicable_year,
                "source_name": ef.source_name,
                "source_reference": ef.source_reference,
                "methodology": ef.methodology,
                "version": ef.version,
                "approval_status": ef.approval_status,
            }
            for ef in ef_rows
        ],
        "evidence_files": [
            {
                "id": str(ev.id),
                "original_name": ev.original_name,
                "file_type": ev.file_type,
                "mime_type": ev.mime_type,
                "file_hash": ev.file_hash,
                "uploaded_at": _iso(ev.uploaded_at),
                "linked_activity_count": ev_act_counts.get(ev.id, 0),
                "source_locators": sorted(ev_locators.get(ev.id, set())),
            }
            for ev in ev_rows
        ],
        "scope_classifications": [
            {
                "id": str(c.id),
                "activity_record_id": str(c.activity_record_id),
                "scope": c.scope,
                "scope3_category_number": c.scope3_category_number,
                "scope3_category_name": c.scope3_category_name,
                "classification_status": c.classification_status,
                "classification_source": c.classification_source,
                "ownership_control": c.ownership_control,
                "boundary_approach": c.boundary_approach,
                "rule_code": c.rule_code,
                "rationale": c.rationale,
                "classification_version": c.classification_version,
                "is_locked": c.is_locked,
            }
            for c in cls_rows
        ],
        "evidence_gaps": [
            {
                "id": str(g.id),
                "issue_type": g.issue_type,
                "severity": g.severity,
                "status": g.status,
                "title": g.title,
                "description": g.description,
                "affected_activity_id": str(g.affected_activity_id) if g.affected_activity_id else None,
                "affected_evidence_id": str(g.affected_evidence_id) if g.affected_evidence_id else None,
                "affected_calculation_id": str(g.affected_calculation_id) if g.affected_calculation_id else None,
                "recommended_action": g.recommended_action,
                "resolution_note": g.resolution_note,
                "resolved_at": _iso(g.resolved_at),
                "detected_at": _iso(g.detected_at),
            }
            for g in gap_rows
        ],
        "documented_exceptions": [
            {
                "id": str(res.id),
                "gap_id": str(res.gap_id),
                "action": res.action,
                "new_status": res.new_status,
                "resolution_note": res.resolution_note,
                "actor_id": str(res.actor_id) if res.actor_id else None,
                "actor_role": res.actor_role,
                "created_at": _iso(res.created_at),
            }
            for res in doc_exceptions
        ],
        "approval_decisions": [
            {
                "id": str(d.id),
                "approval_request_id": str(d.approval_request_id),
                "worksheet_version_id": str(d.worksheet_version_id),
                "action": d.action,
                "from_status": d.from_status,
                "to_status": d.to_status,
                "actor_id": str(d.actor_id) if d.actor_id else None,
                "actor_name": user_map.get(d.actor_id, str(d.actor_id)) if d.actor_id else "System",
                "actor_role": d.actor_role,
                "comment": d.comment,
                "reason": d.reason,
                "created_at": _iso(d.created_at),
            }
            for d in decision_rows
        ],
        "id_references": {
            "calculation_result_ids": [str(cr.id) for cr in calc_rows],
            "activity_record_ids": [str(a.id) for a in active_activities],
            "emission_factor_ids": [str(ef.id) for ef in ef_rows],
            "evidence_file_ids": [str(ev.id) for ev in ev_rows],
            "gap_ids": [str(g.id) for g in gap_rows],
            "approval_decision_ids": [str(d.id) for d in decision_rows],
        },
    }

    canonical_json = json.dumps(snapshot_data, sort_keys=True, default=str)
    snapshot_hash = hashlib.sha256(canonical_json.encode("utf-8")).hexdigest()
    json_safe_snapshot = json.loads(canonical_json)

    snapshot = ReportSnapshot(
        id=uuid.uuid4(),
        org_id=org_id,
        period_id=period_id,
        worksheet_version_id=selected_ws.id if selected_ws else None,
        calculation_run_id=calc_run.id if calc_run else None,
        methodology_version=METHODOLOGY_VERSION,
        snapshot_hash=snapshot_hash,
        snapshot_data=json_safe_snapshot,
        created_by=created_by,
        created_at=_utc_now(),
    )
    db.add(snapshot)
    db.flush()

    flags = {
        "workflow_status": workflow_status,
        "is_draft_label": has_unapproved_or_stale,
        "is_stale": ws_is_stale,
        "stale_reason": selected_ws.stale_reason if selected_ws and ws_is_stale else None,
        "finalized_at": selected_ws.finalized_at if (selected_ws and not ws_is_stale and selected_ws.workflow_status == WorksheetWorkflowStatus.FINALIZED.value) else None,
        "total_emissions_t_co2e": Decimal(str(overview.get("total_emissions_t_co2e") or "0")),
        "calculation_run_id": calc_run.id if calc_run else None,
        "worksheet_version_id": selected_ws.id if selected_ws else None,
    }
    return snapshot, flags


def generate_pdf_bytes(
    snapshot_data: Dict[str, Any],
    report_meta: Dict[str, Any],
    narrative_data: Optional[Dict[str, Any]] = None,
) -> Tuple[bytes, str]:
    """
    Render the complete 17-section Audit GHG Report PDF using ReportLab.
    Returns (pdf_bytes, sha256_hex).
    """
    buf = io.BytesIO()
    org = snapshot_data.get("organization", {}) or {}
    period = snapshot_data.get("reporting_period", {}) or {}
    boundary = snapshot_data.get("reporting_boundary", {}) or {}
    ws_ver = snapshot_data.get("worksheet_version", {}) or {}
    calc_run = snapshot_data.get("calculation_run", {}) or {}
    methodology = snapshot_data.get("methodology", {}) or {}
    overview = snapshot_data.get("analytics_overview", {}) or {}
    scope_bd = snapshot_data.get("scope_breakdown", {}) or {}
    coverage = snapshot_data.get("evidence_coverage", {}) or {}
    yoy = snapshot_data.get("yoy_comparison", {}) or {}

    is_draft = bool(report_meta.get("is_draft_label", True))
    is_stale = bool(report_meta.get("is_stale", False))
    report_ver = report_meta.get("report_version", 1)
    title = report_meta.get("title") or f"GHG Audit Report - {period.get('name', '')}"

    status_label = (
        "STALE / DRAFT — UNDERLYING DATA CHANGED"
        if is_stale
        else ("DRAFT — UNAPPROVED DATA" if is_draft else f"OFFICIAL AUDIT REPORT ({report_meta.get('workflow_status', 'APPROVED')})")
    )

    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=18 * mm,
        rightMargin=18 * mm,
        topMargin=22 * mm,
        bottomMargin=18 * mm,
        title=title,
        author="CarbonLedger AI",
    )

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "CLTitle",
        parent=styles["Title"],
        fontSize=22,
        leading=26,
        textColor=colors.HexColor("#0F2E22"),
        spaceAfter=10,
    )
    h1_style = ParagraphStyle(
        "CLH1",
        parent=styles["Heading1"],
        fontSize=13,
        leading=17,
        textColor=colors.HexColor("#0F2E22"),
        spaceBefore=12,
        spaceAfter=6,
    )
    body_style = ParagraphStyle(
        "CLBody",
        parent=styles["Normal"],
        fontSize=9.5,
        leading=13.5,
        textColor=colors.HexColor("#1F2937"),
        spaceAfter=5,
    )
    small_style = ParagraphStyle(
        "CLSmall",
        parent=styles["Normal"],
        fontSize=8,
        leading=10.5,
        textColor=colors.HexColor("#4B5563"),
    )
    warn_box_style = ParagraphStyle(
        "CLWarn",
        parent=styles["Normal"],
        fontSize=10,
        leading=14,
        textColor=colors.HexColor("#92400E"),
        backColor=colors.HexColor("#FEF3C7"),
        borderPadding=8,
    )

    def _tbl(data: List[List[Any]], col_widths: Optional[List[float]] = None) -> Table:
        t = Table(data, colWidths=col_widths, repeatRows=1)
        t.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0F2E22")),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                    ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                    ("FONTSIZE", (0, 0), (-1, 0), 8.5),
                    ("FONTSIZE", (0, 1), (-1, -1), 8),
                    ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#D1D5DB")),
                    ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F8FAF9")]),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("LEFTPADDING", (0, 0), (-1, -1), 5),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 5),
                    ("TOPPADDING", (0, 0), (-1, -1), 4),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ]
            )
        )
        return t

    def _draw_header_footer(canvas_obj, doc_obj):
        canvas_obj.saveState()
        w, h = A4
        canvas_obj.setFont("Helvetica", 7.5)
        canvas_obj.setFillColor(colors.HexColor("#6B7280"))
        canvas_obj.drawString(
            18 * mm,
            h - 12 * mm,
            f"CARBONLEDGER AI · {org.get('name', '')} · {period.get('name', '')} · v{report_ver}",
        )
        if is_draft or is_stale:
            canvas_obj.setFont("Helvetica-Bold", 8)
            canvas_obj.setFillColor(colors.HexColor("#B45309"))
            canvas_obj.drawRightString(w - 18 * mm, h - 12 * mm, status_label)
        canvas_obj.setFont("Helvetica", 7.5)
        canvas_obj.setFillColor(colors.HexColor("#6B7280"))
        canvas_obj.drawString(18 * mm, 10 * mm, f"Snapshot Hash: {str(report_meta.get('snapshot_hash', ''))[:24]}...")
        canvas_obj.drawRightString(w - 18 * mm, 10 * mm, f"Page {doc_obj.page}")
        canvas_obj.restoreState()

    story: List[Any] = []

    # ── 1. Cover Page ────────────────────────────────────────────────────────
    story.append(Spacer(1, 25 * mm))
    story.append(Paragraph("CARBONLEDGER AI", ParagraphStyle("Brand", parent=styles["Normal"], fontSize=11, textColor=colors.HexColor("#059669"), fontName="Helvetica-Bold")))
    story.append(Spacer(1, 4 * mm))
    story.append(Paragraph(_safe_text(title), title_style))
    story.append(Paragraph(f"Auditable Greenhouse Gas Emissions Report — Version v{report_ver}", body_style))
    story.append(Spacer(1, 8 * mm))
    if is_draft or is_stale:
        story.append(Paragraph(f"<b>NOTICE: { _safe_text(status_label) }</b> — This report reflects pre-final or stale data and does not represent an approved statutory sign-off.", warn_box_style))
        story.append(Spacer(1, 8 * mm))

    cover_rows = [
        ["Field", "Value"],
        ["Organization", _safe_text(org.get("name"))],
        ["Reporting Period", _safe_text(f"{period.get('name', '')} ({period.get('start_date', '')} to {period.get('end_date', '')})")],
        ["Report Version", f"v{report_ver}"],
        ["Workflow Approval Status", _safe_text(report_meta.get("workflow_status", "DRAFT"))],
        ["Total Emissions (t CO2e)", f"{_num_str(overview.get('total_emissions_t_co2e'), 4)} t CO2e"],
        ["Generated Timestamp (UTC)", _safe_text(report_meta.get("generated_at"))],
        ["Snapshot ID", _safe_text(report_meta.get("snapshot_id"))],
        ["Methodology Version", _safe_text(methodology.get("methodology_version"))],
    ]
    story.append(_tbl(cover_rows, col_widths=[55 * mm, 118 * mm]))
    story.append(PageBreak())

    # ── 2. Organization & Reporting Period ───────────────────────────────────
    story.append(Paragraph("2. Organization and Reporting Period", h1_style))
    story.append(
        Paragraph(
            f"Organization: <b>{_safe_text(org.get('name'))}</b> (ID: {_safe_text(org.get('id'))}, "
            f"Country: {_safe_text(org.get('country'))}, Slug: {_safe_text(org.get('slug'))}).<br/>"
            f"Reporting Period: <b>{_safe_text(period.get('name'))}</b> covering "
            f"{_safe_text(period.get('start_date'))} through {_safe_text(period.get('end_date'))} "
            f"(Period Status: {_safe_text(period.get('status'))}).",
            body_style,
        )
    )

    # ── 3. Report Version & Generation Timestamp ─────────────────────────────
    story.append(Paragraph("3. Report Version and Generation Timestamp", h1_style))
    story.append(
        Paragraph(
            f"Report ID: {_safe_text(report_meta.get('report_id'))} · Report Version: <b>v{report_ver}</b> · "
            f"Generated At: {_safe_text(report_meta.get('generated_at'))} · "
            f"Snapshot SHA-256: {_safe_text(report_meta.get('snapshot_hash'))} · "
            f"Calculation Run ID: {_safe_text(calc_run.get('id'))}.",
            body_style,
        )
    )

    # ── 4. Executive Summary ─────────────────────────────────────────────────
    story.append(Paragraph("4. Executive Summary", h1_style))
    kpi_tbl = [
        ["Scope Category", "Emissions (t CO2e)", "Share (%)"],
        ["Scope 1 — Direct Emissions", _num_str(overview.get("scope1_t_co2e"), 4), f"{overview.get('scope1_pct', '0.00')}%"],
        ["Scope 2 — Purchased Energy", _num_str(overview.get("scope2_t_co2e"), 4), f"{overview.get('scope2_pct', '0.00')}%"],
        ["Scope 3 — Value Chain", _num_str(overview.get("scope3_t_co2e"), 4), f"{overview.get('scope3_pct', '0.00')}%"],
        ["Unclassified (Needs Review)", _num_str(overview.get("unclassified_t_co2e"), 4), "Excluded from Scope totals"],
        ["TOTAL INVENTORY", _num_str(overview.get("total_emissions_t_co2e"), 4), "100.00%"],
    ]
    story.append(_tbl(kpi_tbl, col_widths=[72 * mm, 48 * mm, 53 * mm]))
    story.append(Spacer(1, 5 * mm))
    story.append(_build_scope_chart(overview))
    if narrative_data and narrative_data.get("full_text"):
        story.append(Spacer(1, 3 * mm))
        story.append(
            Paragraph(
                f"<i>Grounded Management Narrative ({_safe_text(narrative_data.get('source_type'))}):</i><br/>"
                f"{_safe_text(narrative_data.get('full_text'))}",
                body_style,
            )
        )

    # ── 5. Reporting Boundary ────────────────────────────────────────────────
    story.append(Paragraph("5. Reporting Boundary", h1_style))
    story.append(
        Paragraph(
            f"Boundary: <b>{_safe_text(boundary.get('name'))}</b> · Consolidation Approach: "
            f"<b>{_safe_text(boundary.get('consolidation_approach'))}</b>.<br/>"
            f"Inclusions: Scope 1={boundary.get('include_scope1', True)}, "
            f"Scope 2={boundary.get('include_scope2', True)}, Scope 3={boundary.get('include_scope3', True)}.",
            body_style,
        )
    )

    # ── 6. Methodology ───────────────────────────────────────────────────────
    story.append(Paragraph("6. Methodology", h1_style))
    story.append(
        Paragraph(
            f"Standard: {_safe_text(methodology.get('protocol'))} ({_safe_text(methodology.get('methodology_version'))}).<br/>"
            f"Calculation Engine: {_safe_text(methodology.get('calc_engine_version'))} using deterministic Python Decimal arithmetic "
            f"with rounding policy {_safe_text(methodology.get('rounding_policy'))}.<br/>"
            f"Scope Classification Engine: {_safe_text(methodology.get('scope_classification_version'))} (multi-signal deterministic rules; no AI scope assignment).",
            body_style,
        )
    )

    # ── 7, 8, 9. Scope 1, Scope 2, Scope 3 Breakdown ─────────────────────────
    calcs = snapshot_data.get("calculations", [])
    s1_calcs = [c for c in calcs if c.get("scope") == ScopeLabel.SCOPE_1.value]
    s2_calcs = [c for c in calcs if c.get("scope") == ScopeLabel.SCOPE_2.value]
    s3_calcs = [c for c in calcs if c.get("scope") == ScopeLabel.SCOPE_3.value]

    def _scope_section(sec_num: int, title_txt: str, total_t: Any, items: List[Dict[str, Any]]):
        story.append(Paragraph(f"{sec_num}. {title_txt}", h1_style))
        story.append(Paragraph(f"Total {title_txt}: <b>{_num_str(total_t, 4)} t CO2e</b> ({len(items)} calculation record(s)).", body_style))
        if items:
            rows = [["Activity Type", "Supplier", "Factor & Version", "t CO2e", "Locator"]]
            for c in items[:25]:
                rows.append([
                    _safe_text(c.get("activity_type")),
                    _safe_text(c.get("supplier_name")),
                    _safe_text(f"{c.get('factor_name') or ''} ({c.get('factor_version') or ''})"),
                    _num_str(c.get("emissions_t_co2e"), 4),
                    _safe_text(c.get("source_locator")),
                ])
            story.append(_tbl(rows, col_widths=[36 * mm, 35 * mm, 50 * mm, 22 * mm, 30 * mm]))

    _scope_section(7, "Scope 1 Emissions", overview.get("scope1_t_co2e"), s1_calcs)
    _scope_section(8, "Scope 2 Emissions", overview.get("scope2_t_co2e"), s2_calcs)
    _scope_section(9, "Scope 3 Emissions", overview.get("scope3_t_co2e"), s3_calcs)

    s3_cats = scope_bd.get("scope3_categories", [])
    if s3_cats:
        s3_rows = [["Cat #", "GHG Protocol Category", "Applicability", "t CO2e"]]
        for cat in s3_cats:
            s3_rows.append([
                str(cat.get("category_number", "")),
                _safe_text(cat.get("category_name")),
                _safe_text(cat.get("applicability_status")),
                _num_str(cat.get("t_co2e"), 4),
            ])
        story.append(Spacer(1, 3 * mm))
        story.append(_tbl(s3_rows, col_widths=[14 * mm, 88 * mm, 45 * mm, 26 * mm]))

    # ── 10. Activity Data Summary ────────────────────────────────────────────
    story.append(Paragraph("10. Activity Data Summary", h1_style))
    acts = snapshot_data.get("activity_records", [])
    if not acts:
        story.append(Paragraph("No active activity records found for this reporting period.", body_style))
    else:
        act_rows = [["Activity ID", "Type", "Supplier", "Normalized Qty & Unit", "Verification"]]
        for a in acts[:40]:
            act_rows.append([
                str(a.get("id", ""))[:12],
                _safe_text(a.get("activity_type")),
                _safe_text(a.get("supplier_name")),
                f"{_num_str(a.get('normalised_value'), 3)} {_safe_text(a.get('normalised_unit'), '')}",
                _safe_text(a.get("verification_status")),
            ])
        story.append(_tbl(act_rows, col_widths=[28 * mm, 36 * mm, 40 * mm, 40 * mm, 29 * mm]))

    # ── 11. Emission Factor References and Versions ──────────────────────────
    story.append(Paragraph("11. Emission Factor References and Versions", h1_style))
    factors = snapshot_data.get("emission_factors", [])
    if not factors:
        story.append(Paragraph("No emission factors referenced by active calculation results.", body_style))
    else:
        ef_rows = [["Factor Name", "Version", "Value & Unit", "Source", "Year"]]
        for ef in factors:
            ef_rows.append([
                _safe_text(ef.get("factor_name")),
                _safe_text(ef.get("version")),
                f"{_num_str(ef.get('value'), 4)} {_safe_text(ef.get('factor_unit'), '')}",
                _safe_text(ef.get("source_name")),
                _safe_text(ef.get("applicable_year")),
            ])
        story.append(_tbl(ef_rows, col_widths=[50 * mm, 22 * mm, 45 * mm, 38 * mm, 18 * mm]))

    # ── 12. Calculation Formulas and Results ─────────────────────────────────
    story.append(Paragraph("12. Calculation Formulas and Results", h1_style))
    if not calcs:
        story.append(Paragraph("No calculation results recorded.", body_style))
    else:
        calc_rows = [["Activity", "Formula", "kg CO2e", "t CO2e", "Status"]]
        for cr in calcs[:40]:
            calc_rows.append([
                _safe_text(cr.get("activity_type")),
                Paragraph(_safe_text(cr.get("formula")), small_style),
                _num_str(cr.get("unrounded_emissions") or cr.get("rounded_emissions"), 3),
                _num_str(cr.get("emissions_t_co2e"), 4),
                _safe_text(cr.get("calculation_status")),
            ])
        story.append(_tbl(calc_rows, col_widths=[30 * mm, 76 * mm, 24 * mm, 22 * mm, 21 * mm]))

    # ── 13. Evidence Coverage ────────────────────────────────────────────────
    story.append(Paragraph("13. Evidence Coverage", h1_style))
    story.append(
        Paragraph(
            f"Coverage Percentage: <b>{_safe_text(coverage.get('coverage_pct', '0'))}%</b> · "
            f"Covered Buckets: {coverage.get('covered_buckets', 0)} / {coverage.get('applicable_buckets', coverage.get('total_expected_buckets', 0))} · "
            f"Missing Buckets: {coverage.get('missing_buckets', 0)} · "
            f"Unverified Buckets: {coverage.get('unverified_buckets', 0)}.",
            body_style,
        )
    )

    # ── 14. Evidence Gaps and Documented Exceptions ──────────────────────────
    story.append(Paragraph("14. Evidence Gaps and Documented Exceptions", h1_style))
    gaps = snapshot_data.get("evidence_gaps", [])
    exceptions = snapshot_data.get("documented_exceptions", [])
    if not gaps and not exceptions:
        story.append(Paragraph("Zero evidence gaps or documented exceptions recorded.", body_style))
    else:
        g_rows = [["Severity", "Issue Type", "Status", "Title", "Resolution Note"]]
        for g in gaps[:30]:
            g_rows.append([
                _safe_text(g.get("severity")),
                _safe_text(g.get("issue_type")),
                _safe_text(g.get("status")),
                Paragraph(_safe_text(g.get("title")), small_style),
                Paragraph(_safe_text(g.get("resolution_note")), small_style),
            ])
        story.append(_tbl(g_rows, col_widths=[20 * mm, 36 * mm, 28 * mm, 45 * mm, 44 * mm]))

    # ── 15. Assumptions and Limitations ──────────────────────────────────────
    story.append(Paragraph("15. Assumptions and Limitations", h1_style))
    warnings: List[str] = list(overview.get("data_quality_warnings") or []) + list(yoy.get("comparison_warnings") or [])
    if is_draft:
        warnings.insert(0, "Report generated while worksheet is unapproved or draft; figures remain provisional.")
    if is_stale:
        warnings.insert(0, f"Stale warning: {_safe_text(report_meta.get('stale_reason', 'Underlying records changed after snapshot'))}.")
    if not warnings:
        story.append(Paragraph("No unresolved methodology warnings or limitations flagged in this snapshot.", body_style))
    else:
        for w in warnings:
            story.append(Paragraph(f"• {_safe_text(w)}", body_style))

    # ── 16. Approval Status and Approval History ─────────────────────────────
    story.append(Paragraph("16. Approval Status and Approval History", h1_style))
    story.append(
        Paragraph(
            f"Worksheet ID: {_safe_text(ws_ver.get('id'))} · Worksheet Version: v{_safe_text(ws_ver.get('version_number'))} · "
            f"Workflow Status: <b>{_safe_text(report_meta.get('workflow_status'))}</b> · "
            f"Approved At: {_safe_text(ws_ver.get('approved_at'))} · Finalized At: {_safe_text(ws_ver.get('finalized_at'))}.",
            body_style,
        )
    )
    decisions = snapshot_data.get("approval_decisions", [])
    if decisions:
        dec_rows = [["Action", "Transition", "Actor", "Role", "Timestamp"]]
        for d in decisions:
            dec_rows.append([
                _safe_text(d.get("action")),
                f"{_safe_text(d.get('from_status'))} -> {_safe_text(d.get('to_status'))}",
                _safe_text(d.get("actor_name")),
                _safe_text(d.get("actor_role")),
                _safe_text(d.get("created_at")),
            ])
        story.append(_tbl(dec_rows, col_widths=[28 * mm, 44 * mm, 40 * mm, 22 * mm, 39 * mm]))

    # ── 17. Source References and Appendices ─────────────────────────────────
    story.append(Paragraph("17. Source References and Appendices", h1_style))
    ev_files = snapshot_data.get("evidence_files", [])
    if not ev_files:
        story.append(Paragraph("No evidence files attached in this snapshot.", body_style))
    else:
        ev_rows = [["File ID", "Filename", "Type", "SHA-256 (prefix)", "Locators"]]
        for ef in ev_files[:35]:
            ev_rows.append([
                str(ef.get("id", ""))[:12],
                _safe_text(ef.get("original_name")),
                _safe_text(ef.get("file_type")),
                str(ef.get("file_hash", ""))[:16],
                Paragraph(_safe_text("; ".join(ef.get("source_locators") or [])), small_style),
            ])
        story.append(_tbl(ev_rows, col_widths=[26 * mm, 46 * mm, 20 * mm, 32 * mm, 49 * mm]))

    doc.build(story, onFirstPage=_draw_header_footer, onLaterPages=_draw_header_footer)
    pdf_bytes = buf.getvalue()
    checksum = hashlib.sha256(pdf_bytes).hexdigest()
    return pdf_bytes, checksum


def generate_audit_report(
    db: Session,
    *,
    org_id: UUID,
    period_id: UUID,
    actor: UserProfile,
    actor_role: str,
    title: Optional[str] = None,
    report_type: str = ReportType.FULL_INVENTORY.value,
    worksheet_version_id: Optional[UUID] = None,
    calculation_run_id: Optional[UUID] = None,
    storage: Optional[StorageBackend] = None,
) -> Report:
    """
    Create a versioned Report bound to a fresh immutable ReportSnapshot, render
    and persist PDF + XLSX ReportArtifacts into private storage, and record an AuditEvent.
    Never modifies previous approved/historical Report rows or artifacts.
    """
    store = storage or get_storage_service()

    max_ver = (
        db.query(func.max(Report.report_version))
        .filter(Report.org_id == org_id, Report.period_id == period_id)
        .scalar()
        or 0
    )
    next_version = int(max_ver) + 1

    snapshot, flags = build_immutable_report_snapshot(
        db,
        org_id=org_id,
        period_id=period_id,
        worksheet_version_id=worksheet_version_id,
        calculation_run_id=calculation_run_id,
        created_by=actor.id,
    )

    period_name = snapshot.snapshot_data.get("reporting_period", {}).get("name", "Period")
    report_title = (title or "").strip() or f"GHG Audit Report — {period_name} (v{next_version})"
    now = _utc_now()

    wf_status = flags["workflow_status"]
    mapped_report_status = (
        ReportStatus.APPROVED.value
        if (not flags["is_draft_label"] and wf_status in (WorksheetWorkflowStatus.APPROVED.value, WorksheetWorkflowStatus.FINALIZED.value))
        else ReportStatus.DRAFT.value
    )

    report = Report(
        id=uuid.uuid4(),
        org_id=org_id,
        period_id=period_id,
        worksheet_version_id=flags["worksheet_version_id"],
        calculation_run_id=flags["calculation_run_id"],
        snapshot_id=snapshot.id,
        report_version=next_version,
        report_type=report_type,
        status=mapped_report_status,
        workflow_status=wf_status,
        generation_status=ReportGenerationStatus.GENERATING.value,
        is_draft_label=flags["is_draft_label"],
        is_stale=flags["is_stale"],
        stale_reason=flags["stale_reason"],
        title=report_title,
        total_emissions_t_co2e=flags["total_emissions_t_co2e"],
        generated_by=actor.id,
        generated_at=now,
        finalized_at=flags["finalized_at"],
    )
    db.add(report)
    db.flush()

    report_meta = {
        "report_id": str(report.id),
        "report_version": next_version,
        "title": report_title,
        "snapshot_id": str(snapshot.id),
        "snapshot_hash": snapshot.snapshot_hash,
        "workflow_status": wf_status,
        "is_draft_label": flags["is_draft_label"],
        "is_stale": flags["is_stale"],
        "stale_reason": flags["stale_reason"],
        "generated_at": now.isoformat(),
    }

    try:
        pdf_bytes, pdf_hash = generate_pdf_bytes(snapshot.snapshot_data, report_meta)
        xlsx_bytes, xlsx_hash = generate_workbook_bytes(snapshot.snapshot_data, report_meta)

        pdf_id = uuid.uuid4()
        pdf_name = f"carbonledger_report_v{next_version}_{str(report.id)[:8]}.pdf"
        pdf_path = store.save(org_id=org_id, file_id=pdf_id, filename=pdf_name, content=pdf_bytes)

        xlsx_id = uuid.uuid4()
        xlsx_name = f"carbonledger_workbook_v{next_version}_{str(report.id)[:8]}.xlsx"
        xlsx_path = store.save(org_id=org_id, file_id=xlsx_id, filename=xlsx_name, content=xlsx_bytes)

        pdf_artifact = ReportArtifact(
            id=pdf_id,
            report_id=report.id,
            org_id=org_id,
            period_id=period_id,
            snapshot_id=snapshot.id,
            report_version=next_version,
            file_type=ReportArtifactType.PDF.value,
            file_name=pdf_name,
            storage_path=pdf_path,
            mime_type="application/pdf",
            size_bytes=len(pdf_bytes),
            file_checksum=pdf_hash,
            approval_status=wf_status,
            generated_by=actor.id,
            generated_at=now,
        )
        xlsx_artifact = ReportArtifact(
            id=xlsx_id,
            report_id=report.id,
            org_id=org_id,
            period_id=period_id,
            snapshot_id=snapshot.id,
            report_version=next_version,
            file_type=ReportArtifactType.XLSX.value,
            file_name=xlsx_name,
            storage_path=xlsx_path,
            mime_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            size_bytes=len(xlsx_bytes),
            file_checksum=xlsx_hash,
            approval_status=wf_status,
            generated_by=actor.id,
            generated_at=now,
        )
        db.add_all([pdf_artifact, xlsx_artifact])

        report.file_path = pdf_path
        report.generation_status = ReportGenerationStatus.COMPLETED.value

        db.add(
            AuditEvent(
                id=uuid.uuid4(),
                org_id=org_id,
                user_id=actor.id,
                action="report.generate",
                entity_type="report",
                entity_id=str(report.id),
                new_values={
                    "report_version": next_version,
                    "snapshot_id": str(snapshot.id),
                    "snapshot_hash": snapshot.snapshot_hash,
                    "workflow_status": wf_status,
                    "is_draft_label": flags["is_draft_label"],
                    "pdf_checksum": pdf_hash,
                    "xlsx_checksum": xlsx_hash,
                    "actor_role": actor_role,
                },
            )
        )
        db.commit()
        db.refresh(report)
        return report
    except Exception as exc:
        report.generation_status = ReportGenerationStatus.FAILED.value
        report.error_message = str(exc)
        db.commit()
        raise


def detect_and_refresh_report_staleness(db: Session, report: Report) -> Report:
    """
    Detect if underlying data changed after report snapshot creation (without altering
    immutable snapshots or artifacts). Marks report.is_stale = True with explanation.
    """
    if report.is_stale:
        return report

    reasons: List[str] = []

    if report.worksheet_version_id:
        ws = db.query(WorksheetVersion).filter(WorksheetVersion.id == report.worksheet_version_id).first()
        if ws and ws.is_stale:
            reasons.append(ws.stale_reason or "Linked worksheet version has been marked stale.")

    # Check for newer calculation runs created after this report
    newer_run = (
        db.query(CalculationRun)
        .filter(
            CalculationRun.org_id == report.org_id,
            CalculationRun.period_id == report.period_id,
            CalculationRun.created_at > report.generated_at,
        )
        .first()
    )
    if newer_run:
        reasons.append(f"Newer calculation run ({newer_run.id}) executed after report generation.")

    # Check if active period activities were created/modified after report generation
    newer_act = (
        db.query(ActivityRecord)
        .filter(
            ActivityRecord.org_id == report.org_id,
            ActivityRecord.period_id == report.period_id,
            ActivityRecord.updated_at > report.generated_at,
        )
        .first()
    )
    if newer_act:
        reasons.append("Underlying activity records updated after report snapshot was captured.")

    if reasons:
        report.is_stale = True
        report.stale_reason = " | ".join(reasons)
        db.commit()
        db.refresh(report)
    return report

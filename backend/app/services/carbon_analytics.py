"""
CarbonLedger AI — Carbon Analytics, YoY Comparison & Intensity Engine (Phase 9)
=================================================================================
Computes auditable analytics strictly from persisted CalculationRun / CalculationResult
records and verified ActivityScopeClassification rows using Python Decimal.

CRITICAL INVARIANTS:
  - Uses explicit approved/finalized baseline or caller-selected calculation version.
  - Never mixes historical calculation runs in the same reporting total.
  - Deduplicates CalculationResult rows strictly by activity_record_id.
  - Converts kg CO2e -> tonnes CO2e explicitly via Decimal("1000").
  - Flags incompatible units and UNCLASSIFIED activities instead of silently omitting/assigning.
  - Never fabricates YoY baselines or intensity denominators.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Dict, List, Optional, Tuple
from uuid import UUID

from sqlalchemy.orm import Session

from app.models.analytics import (
    ActivityScopeClassification,
    EmissionsAnalyticsSnapshot,
    EmissionsIntensityMetric,
)
from app.models.audit import AuditEvent
from app.models.calculation import CalculationResult, CalculationRun, WorksheetVersion
from app.models.enums import (
    ActivityRecordStatus,
    CalculationResultStatus,
    CalculationRunStatus,
    DuplicateReviewStatus,
    IntensityStatus,
    ScopeLabel,
    VerificationStatus,
    WorksheetWorkflowStatus,
)
from app.models.evidence import ActivityRecord, EvidenceFile
from app.models.organization import UserProfile
from app.models.reporting_period import ReportingPeriod
from app.models.workflow import EvidenceGap
from app.services.evidence_gap_detector import _is_active_activity, compute_period_coverage
from app.services.scope_classifier import (
    SCOPE_CLASSIFICATION_VERSION,
    get_effective_boundary_setting,
    list_scope3_category_statuses,
)

KG_PER_TONNE = Decimal("1000")
DP6 = Decimal("0.000001")
DP2 = Decimal("0.01")


def _q6(val: Decimal) -> Decimal:
    return val.quantize(DP6, rounding=ROUND_HALF_UP)


def _q2(val: Decimal) -> Decimal:
    return val.quantize(DP2, rounding=ROUND_HALF_UP)


def _to_kg_co2e(cr: CalculationResult) -> Tuple[Optional[Decimal], Optional[str]]:
    """
    Convert a CalculationResult's emissions strictly into kg CO2e without assuming units.
    Returns (kg_value, incompatible_unit_warning).
    """
    unit = (cr.result_unit or "").strip().lower()
    raw_val = cr.unrounded_emissions if cr.unrounded_emissions is not None else cr.rounded_emissions
    if raw_val is None:
        if cr.emissions_t_co2e is not None:
            return cr.emissions_t_co2e * KG_PER_TONNE, None
        return None, f"CalculationResult {cr.id} has no emission numeric output."

    if unit in ("kg co2e", "kgco2e", "kg"):
        return raw_val, None
    if unit in ("t co2e", "tco2e", "tonnes co2e", "metric tons co2e", "t"):
        return raw_val * KG_PER_TONNE, None
    return None, f"Incompatible result_unit '{cr.result_unit}' on CalculationResult {cr.id}; excluded from total."


def _select_period_run_and_worksheet(
    db: Session,
    *,
    org_id: UUID,
    period_id: Optional[UUID] = None,
    calculation_run_id: Optional[UUID] = None,
    worksheet_version_id: Optional[UUID] = None,
) -> Tuple[Optional[ReportingPeriod], Optional[CalculationRun], Optional[WorksheetVersion], bool, List[str]]:
    """
    Deterministically select a single calculation version for analytics so historical
    runs are never mixed inside one total.
    """
    warnings: List[str] = []
    period: Optional[ReportingPeriod] = None

    if period_id is not None:
        period = (
            db.query(ReportingPeriod)
            .filter(ReportingPeriod.id == period_id, ReportingPeriod.org_id == org_id)
            .first()
        )
    else:
        period = (
            db.query(ReportingPeriod)
            .filter(ReportingPeriod.org_id == org_id)
            .order_by(ReportingPeriod.end_date.desc())
            .first()
        )

    if period is None and calculation_run_id is None and worksheet_version_id is None:
        return None, None, None, False, ["No reporting period configured for this organization."]

    selected_ws: Optional[WorksheetVersion] = None
    selected_run: Optional[CalculationRun] = None
    is_approved_baseline = False

    if worksheet_version_id is not None:
        selected_ws = (
            db.query(WorksheetVersion)
            .filter(WorksheetVersion.id == worksheet_version_id, WorksheetVersion.org_id == org_id)
            .first()
        )
        if selected_ws:
            if period is None:
                period = db.get(ReportingPeriod, selected_ws.period_id)
            is_approved_baseline = selected_ws.workflow_status in (
                WorksheetWorkflowStatus.APPROVED.value,
                WorksheetWorkflowStatus.FINALIZED.value,
            )
            if selected_ws.calculation_run_id:
                selected_run = db.get(CalculationRun, selected_ws.calculation_run_id)
    elif calculation_run_id is not None:
        selected_run = (
            db.query(CalculationRun)
            .filter(CalculationRun.id == calculation_run_id, CalculationRun.org_id == org_id)
            .first()
        )
        if selected_run and period is None and selected_run.period_id:
            period = db.get(ReportingPeriod, selected_run.period_id)
        if selected_run and period:
            matching_ws = (
                db.query(WorksheetVersion)
                .filter(
                    WorksheetVersion.org_id == org_id,
                    WorksheetVersion.period_id == period.id,
                    WorksheetVersion.calculation_run_id == selected_run.id,
                )
                .order_by(WorksheetVersion.version_number.desc())
                .first()
            )
            if matching_ws:
                selected_ws = matching_ws
                is_approved_baseline = matching_ws.workflow_status in (
                    WorksheetWorkflowStatus.APPROVED.value,
                    WorksheetWorkflowStatus.FINALIZED.value,
                )
    elif period is not None:
        # Prefer latest FINALIZED or APPROVED worksheet baseline first
        approved_ws = (
            db.query(WorksheetVersion)
            .filter(
                WorksheetVersion.org_id == org_id,
                WorksheetVersion.period_id == period.id,
                WorksheetVersion.workflow_status.in_(
                    [
                        WorksheetWorkflowStatus.FINALIZED.value,
                        WorksheetWorkflowStatus.APPROVED.value,
                    ]
                ),
            )
            .order_by(WorksheetVersion.version_number.desc())
            .first()
        )
        if approved_ws:
            selected_ws = approved_ws
            is_approved_baseline = True
            if approved_ws.calculation_run_id:
                selected_run = db.get(CalculationRun, approved_ws.calculation_run_id)

        if selected_run is None:
            selected_run = (
                db.query(CalculationRun)
                .filter(
                    CalculationRun.org_id == org_id,
                    CalculationRun.period_id == period.id,
                    CalculationRun.status.in_(
                        [
                            CalculationRunStatus.COMPLETED.value,
                            CalculationRunStatus.COMPLETED_WITH_WARNINGS.value,
                        ]
                    ),
                )
                .order_by(CalculationRun.created_at.desc())
                .first()
            )
            if selected_run is None:
                selected_run = (
                    db.query(CalculationRun)
                    .filter(
                        CalculationRun.org_id == org_id,
                        CalculationRun.period_id == period.id,
                    )
                    .order_by(CalculationRun.created_at.desc())
                    .first()
                )
            if selected_ws is None:
                selected_ws = (
                    db.query(WorksheetVersion)
                    .filter(
                        WorksheetVersion.org_id == org_id,
                        WorksheetVersion.period_id == period.id,
                    )
                    .order_by(WorksheetVersion.version_number.desc())
                    .first()
                )

    if selected_ws and selected_ws.is_stale:
        warnings.append(
            f"Selected worksheet v{selected_ws.version_number} is marked STALE: "
            f"{selected_ws.stale_reason or 'recalculation recommended'}."
        )
    if selected_run and not is_approved_baseline:
        warnings.append("Analytics are computed from draft/unapproved calculation run data (no approved worksheet baseline).")
    if selected_run is None:
        warnings.append("No calculation run available for the selected period.")

    return period, selected_run, selected_ws, is_approved_baseline, warnings


def _collect_deduplicated_period_data(
    db: Session,
    *,
    org_id: UUID,
    period_id: Optional[UUID] = None,
    calculation_run_id: Optional[UUID] = None,
    worksheet_version_id: Optional[UUID] = None,
) -> Dict[str, Any]:
    period, run, ws, is_approved_baseline, warnings = _select_period_run_and_worksheet(
        db,
        org_id=org_id,
        period_id=period_id,
        calculation_run_id=calculation_run_id,
        worksheet_version_id=worksheet_version_id,
    )

    activities: List[ActivityRecord] = []
    evidence_files: List[EvidenceFile] = []
    if period is not None:
        activities = (
            db.query(ActivityRecord)
            .filter(ActivityRecord.org_id == org_id, ActivityRecord.period_id == period.id)
            .all()
        )
        evidence_files = (
            db.query(EvidenceFile)
            .filter(
                EvidenceFile.org_id == org_id,
                EvidenceFile.period_id == period.id,
                EvidenceFile.is_deleted == False,  # noqa: E712
            )
            .all()
        )

    active_activities = [a for a in activities if _is_active_activity(a)]
    activities_by_id = {a.id: a for a in activities}

    # Active classifications for these activities
    cls_by_activity: Dict[UUID, ActivityScopeClassification] = {}
    if activities:
        act_ids = list(activities_by_id.keys())
        cls_rows = (
            db.query(ActivityScopeClassification)
            .filter(
                ActivityScopeClassification.org_id == org_id,
                ActivityScopeClassification.activity_record_id.in_(act_ids),
                ActivityScopeClassification.is_active == True,  # noqa: E712
            )
            .order_by(ActivityScopeClassification.created_at.desc())
            .all()
        )
        for row in cls_rows:
            if row.activity_record_id not in cls_by_activity:
                cls_by_activity[row.activity_record_id] = row

    raw_results: List[CalculationResult] = []
    if run is not None:
        raw_results = (
            db.query(CalculationResult)
            .filter(CalculationResult.run_id == run.id, CalculationResult.org_id == org_id)
            .order_by(CalculationResult.created_at.desc())
            .all()
        )

    # Deduplicate strictly by activity_record_id and exclude rejected/confirmed duplicates
    deduped_items: List[Dict[str, Any]] = []
    seen_activity_ids: set[UUID] = set()
    excluded_duplicate_count = 0
    excluded_unit_errors = 0
    total_kg = Decimal("0")
    scope_kg: Dict[str, Decimal] = {
        ScopeLabel.SCOPE_1.value: Decimal("0"),
        ScopeLabel.SCOPE_2.value: Decimal("0"),
        ScopeLabel.SCOPE_3.value: Decimal("0"),
        ScopeLabel.UNCLASSIFIED.value: Decimal("0"),
    }
    scope_counts: Dict[str, int] = {
        ScopeLabel.SCOPE_1.value: 0,
        ScopeLabel.SCOPE_2.value: 0,
        ScopeLabel.SCOPE_3.value: 0,
        ScopeLabel.UNCLASSIFIED.value: 0,
    }
    unclassified_activity_ids: List[str] = []
    cls_versions_used: set[str] = set()

    for cr in raw_results:
        if cr.activity_record_id in seen_activity_ids:
            excluded_duplicate_count += 1
            continue

        act = activities_by_id.get(cr.activity_record_id) or db.get(ActivityRecord, cr.activity_record_id)
        if act is not None:
            if (
                act.status == ActivityRecordStatus.REJECTED.value
                or act.verification_status == VerificationStatus.REJECTED.value
                or act.duplicate_review_status == DuplicateReviewStatus.CONFIRMED_DUPLICATE.value
            ):
                excluded_duplicate_count += 1
                continue

        if cr.calculation_status != CalculationResultStatus.CALCULATED.value:
            continue

        kg_val, unit_err = _to_kg_co2e(cr)
        if unit_err is not None or kg_val is None:
            excluded_unit_errors += 1
            if unit_err:
                warnings.append(unit_err)
            continue

        seen_activity_ids.add(cr.activity_record_id)

        cls_row = cls_by_activity.get(cr.activity_record_id)
        if cls_row:
            cls_versions_used.add(cls_row.classification_version)
            effective_scope = cls_row.scope
            s3_num = cls_row.scope3_category_number
            s3_name = cls_row.scope3_category_name
            cls_status = cls_row.classification_status
        else:
            raw_scope = cr.scope or (act.scope if act else None)
            if raw_scope in (
                ScopeLabel.SCOPE_1.value,
                ScopeLabel.SCOPE_2.value,
                ScopeLabel.SCOPE_3.value,
            ):
                effective_scope = raw_scope
                cls_status = "FACTOR_DERIVED"
            else:
                effective_scope = ScopeLabel.UNCLASSIFIED.value
                cls_status = "UNCLASSIFIED"
            s3_num = None
            s3_name = None

        if effective_scope not in scope_kg:
            effective_scope = ScopeLabel.UNCLASSIFIED.value

        if effective_scope == ScopeLabel.UNCLASSIFIED.value:
            unclassified_activity_ids.append(str(cr.activity_record_id))

        total_kg += kg_val
        scope_kg[effective_scope] += kg_val
        scope_counts[effective_scope] += 1

        t_val = _q6(kg_val / KG_PER_TONNE)
        deduped_items.append(
            {
                "calculation_result_id": cr.id,
                "activity_record_id": cr.activity_record_id,
                "activity_type": (act.activity_type or act.evidence_type) if act else (cr.factor_name or "activity"),
                "supplier_name": act.supplier_name if act else None,
                "date_start": act.raw_date_start.isoformat() if (act and act.raw_date_start) else None,
                "month": act.raw_date_start.isoformat()[:7] if (act and act.raw_date_start) else "Undated",
                "scope": effective_scope,
                "scope3_category_number": s3_num,
                "scope3_category_name": s3_name,
                "classification_status": cls_status,
                "factor_id": cr.emission_factor_id,
                "factor_name": cr.factor_name,
                "factor_version": cr.factor_version,
                "evidence_file_id": cr.evidence_file_id or (act.file_id if act else None),
                "source_locator": cr.source_locator or (act.source_locator if act else None),
                "kg_co2e": kg_val,
                "t_co2e": t_val,
                "is_stale": cr.is_stale,
            }
        )

    # Also detect active period activities that have no classification record or UNCLASSIFIED yet (even before calculation)
    for act in active_activities:
        cls_row = cls_by_activity.get(act.id)
        if cls_row and cls_row.scope == ScopeLabel.UNCLASSIFIED.value:
            if str(act.id) not in unclassified_activity_ids:
                unclassified_activity_ids.append(str(act.id))
        elif cls_row is None and act.scope not in (
            ScopeLabel.SCOPE_1.value,
            ScopeLabel.SCOPE_2.value,
            ScopeLabel.SCOPE_3.value,
        ):
            if str(act.id) not in unclassified_activity_ids:
                unclassified_activity_ids.append(str(act.id))

    if excluded_duplicate_count > 0:
        warnings.append(
            f"Excluded {excluded_duplicate_count} duplicate or rejected calculation result row(s) cleanly."
        )
    if unclassified_activity_ids:
        warnings.append(
            f"{len(unclassified_activity_ids)} activity record(s) are UNCLASSIFIED and require scope review."
        )
    if any(i["is_stale"] for i in deduped_items):
        warnings.append("One or more included calculation results are marked STALE.")

    # Completeness & gaps
    completeness_pct = Decimal("0")
    open_critical_gaps = 0
    if period is not None:
        cov = compute_period_coverage(period, evidence_files, active_activities)
        completeness_pct = _q2(Decimal(str(cov["coverage_pct"])))
        if cov["missing_buckets"] > 0:
            warnings.append(
                f"Incomplete reporting period coverage: {cov['missing_buckets']} expected interval(s) missing verified evidence."
            )
        open_critical_gaps = (
            db.query(EvidenceGap)
            .filter(
                EvidenceGap.org_id == org_id,
                EvidenceGap.reporting_period_id == period.id,
                EvidenceGap.severity == "CRITICAL",
                EvidenceGap.status != "RESOLVED",
            )
            .count()
        )
        if open_critical_gaps > 0:
            warnings.append(f"{open_critical_gaps} unresolved CRITICAL evidence gap(s) open in period.")

    return {
        "period": period,
        "run": run,
        "worksheet": ws,
        "is_approved_baseline": is_approved_baseline,
        "items": deduped_items,
        "total_kg": total_kg,
        "total_t": _q6(total_kg / KG_PER_TONNE),
        "scope_kg": scope_kg,
        "scope_counts": scope_counts,
        "unclassified_activity_ids": unclassified_activity_ids,
        "excluded_duplicate_count": excluded_duplicate_count,
        "excluded_unit_errors": excluded_unit_errors,
        "completeness_pct": completeness_pct,
        "open_critical_gaps": open_critical_gaps,
        "cls_versions_used": sorted(cls_versions_used) or [SCOPE_CLASSIFICATION_VERSION],
        "warnings": warnings,
    }


def _pct_of(part: Decimal, total: Decimal) -> Decimal:
    if total <= Decimal("0"):
        return Decimal("0.00")
    return _q2((part / total) * Decimal("100"))


def get_analytics_overview(
    db: Session,
    *,
    org_id: UUID,
    period_id: Optional[UUID] = None,
    calculation_run_id: Optional[UUID] = None,
    worksheet_version_id: Optional[UUID] = None,
    persist_snapshot: bool = False,
    actor: Optional[UserProfile] = None,
) -> Dict[str, Any]:
    bundle = _collect_deduplicated_period_data(
        db,
        org_id=org_id,
        period_id=period_id,
        calculation_run_id=calculation_run_id,
        worksheet_version_id=worksheet_version_id,
    )
    total_kg = bundle["total_kg"]
    total_t = bundle["total_t"]
    s1_t = _q6(bundle["scope_kg"][ScopeLabel.SCOPE_1.value] / KG_PER_TONNE)
    s2_t = _q6(bundle["scope_kg"][ScopeLabel.SCOPE_2.value] / KG_PER_TONNE)
    s3_t = _q6(bundle["scope_kg"][ScopeLabel.SCOPE_3.value] / KG_PER_TONNE)
    unc_t = _q6(bundle["scope_kg"][ScopeLabel.UNCLASSIFIED.value] / KG_PER_TONNE)

    period = bundle["period"]
    run = bundle["run"]
    ws = bundle["worksheet"]

    payload = {
        "org_id": org_id,
        "reporting_period_id": period.id if period else None,
        "period_name": period.name if period else None,
        "calculation_run_id": run.id if run else None,
        "worksheet_version_id": ws.id if ws else None,
        "worksheet_workflow_status": ws.workflow_status if ws else None,
        "is_approved_baseline": bundle["is_approved_baseline"],
        "classification_version": bundle["cls_versions_used"][0],
        "total_emissions_kg_co2e": total_kg.quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP),
        "total_emissions_t_co2e": total_t,
        "scope1_t_co2e": s1_t,
        "scope2_t_co2e": s2_t,
        "scope3_t_co2e": s3_t,
        "unclassified_t_co2e": unc_t,
        "scope1_pct": _pct_of(bundle["scope_kg"][ScopeLabel.SCOPE_1.value], total_kg),
        "scope2_pct": _pct_of(bundle["scope_kg"][ScopeLabel.SCOPE_2.value], total_kg),
        "scope3_pct": _pct_of(bundle["scope_kg"][ScopeLabel.SCOPE_3.value], total_kg),
        "record_count": len(bundle["items"]),
        "unclassified_count": len(bundle["unclassified_activity_ids"]),
        "unclassified_activity_ids": bundle["unclassified_activity_ids"],
        "excluded_duplicate_count": bundle["excluded_duplicate_count"],
        "completeness_pct": bundle["completeness_pct"],
        "open_critical_gaps": bundle["open_critical_gaps"],
        "data_quality_warnings": bundle["warnings"],
    }

    if persist_snapshot and period is not None:
        snap = EmissionsAnalyticsSnapshot(
            id=uuid.uuid4(),
            org_id=org_id,
            reporting_period_id=period.id,
            calculation_run_id=run.id if run else None,
            worksheet_version_id=ws.id if ws else None,
            is_approved_baseline=bundle["is_approved_baseline"],
            classification_version=payload["classification_version"],
            total_emissions_kg_co2e=total_kg,
            total_emissions_t_co2e=total_t,
            scope1_t_co2e=s1_t,
            scope2_t_co2e=s2_t,
            scope3_t_co2e=s3_t,
            unclassified_count=payload["unclassified_count"],
            completeness_pct=bundle["completeness_pct"],
            analytics_payload={
                "warnings": bundle["warnings"],
                "record_count": len(bundle["items"]),
            },
            created_by=actor.id if actor else None,
        )
        db.add(snap)
        db.commit()

    return payload


def get_scope_breakdown(
    db: Session,
    *,
    org_id: UUID,
    period_id: Optional[UUID] = None,
    calculation_run_id: Optional[UUID] = None,
    worksheet_version_id: Optional[UUID] = None,
) -> Dict[str, Any]:
    bundle = _collect_deduplicated_period_data(
        db,
        org_id=org_id,
        period_id=period_id,
        calculation_run_id=calculation_run_id,
        worksheet_version_id=worksheet_version_id,
    )
    total_kg = bundle["total_kg"]
    period = bundle["period"]

    scopes = []
    for key in (
        ScopeLabel.SCOPE_1.value,
        ScopeLabel.SCOPE_2.value,
        ScopeLabel.SCOPE_3.value,
        ScopeLabel.UNCLASSIFIED.value,
    ):
        kg = bundle["scope_kg"][key]
        scopes.append(
            {
                "scope": key,
                "kg_co2e": kg.quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP),
                "t_co2e": _q6(kg / KG_PER_TONNE),
                "pct_of_total": _pct_of(kg, total_kg),
                "record_count": bundle["scope_counts"][key],
            }
        )

    # Aggregate Scope 3 categories 1..15
    cat_kg: Dict[int, Decimal] = {}
    cat_counts: Dict[int, int] = {}
    for item in bundle["items"]:
        if item["scope"] == ScopeLabel.SCOPE_3.value and item["scope3_category_number"]:
            cnum = int(item["scope3_category_number"])
            cat_kg[cnum] = cat_kg.get(cnum, Decimal("0")) + item["kg_co2e"]
            cat_counts[cnum] = cat_counts.get(cnum, 0) + 1

    cat_statuses = list_scope3_category_statuses(
        db,
        org_id=org_id,
        reporting_period_id=period.id if period else None,
    )
    scope3_breakdown = []
    for st in cat_statuses:
        cnum = st["category_number"]
        kg = cat_kg.get(cnum, Decimal("0"))
        scope3_breakdown.append(
            {
                **st,
                "kg_co2e": kg.quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP),
                "t_co2e": _q6(kg / KG_PER_TONNE),
                "pct_of_total": _pct_of(kg, total_kg),
                "record_count": cat_counts.get(cnum, 0),
            }
        )

    return {
        "org_id": org_id,
        "reporting_period_id": period.id if period else None,
        "is_approved_baseline": bundle["is_approved_baseline"],
        "total_emissions_t_co2e": bundle["total_t"],
        "scopes": scopes,
        "scope3_categories": scope3_breakdown,
        "data_quality_warnings": bundle["warnings"],
    }


def get_monthly_trend(
    db: Session,
    *,
    org_id: UUID,
    period_id: Optional[UUID] = None,
    calculation_run_id: Optional[UUID] = None,
    worksheet_version_id: Optional[UUID] = None,
) -> Dict[str, Any]:
    bundle = _collect_deduplicated_period_data(
        db,
        org_id=org_id,
        period_id=period_id,
        calculation_run_id=calculation_run_id,
        worksheet_version_id=worksheet_version_id,
    )
    buckets: Dict[str, Dict[str, Any]] = {}
    for item in bundle["items"]:
        month = item["month"]
        if month not in buckets:
            buckets[month] = {
                "month": month,
                "total_kg": Decimal("0"),
                "scope1_kg": Decimal("0"),
                "scope2_kg": Decimal("0"),
                "scope3_kg": Decimal("0"),
                "unclassified_kg": Decimal("0"),
                "record_count": 0,
            }
        b = buckets[month]
        kg = item["kg_co2e"]
        b["total_kg"] += kg
        b["record_count"] += 1
        if item["scope"] == ScopeLabel.SCOPE_1.value:
            b["scope1_kg"] += kg
        elif item["scope"] == ScopeLabel.SCOPE_2.value:
            b["scope2_kg"] += kg
        elif item["scope"] == ScopeLabel.SCOPE_3.value:
            b["scope3_kg"] += kg
        else:
            b["unclassified_kg"] += kg

    points = []
    for month in sorted(buckets.keys()):
        b = buckets[month]
        points.append(
            {
                "month": month,
                "total_kg_co2e": b["total_kg"].quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP),
                "total_t_co2e": _q6(b["total_kg"] / KG_PER_TONNE),
                "scope1_t_co2e": _q6(b["scope1_kg"] / KG_PER_TONNE),
                "scope2_t_co2e": _q6(b["scope2_kg"] / KG_PER_TONNE),
                "scope3_t_co2e": _q6(b["scope3_kg"] / KG_PER_TONNE),
                "unclassified_t_co2e": _q6(b["unclassified_kg"] / KG_PER_TONNE),
                "record_count": b["record_count"],
            }
        )

    return {
        "org_id": org_id,
        "reporting_period_id": bundle["period"].id if bundle["period"] else None,
        "is_approved_baseline": bundle["is_approved_baseline"],
        "points": points,
        "data_quality_warnings": bundle["warnings"],
    }


def get_category_breakdown(
    db: Session,
    *,
    org_id: UUID,
    period_id: Optional[UUID] = None,
    calculation_run_id: Optional[UUID] = None,
    worksheet_version_id: Optional[UUID] = None,
) -> Dict[str, Any]:
    bundle = _collect_deduplicated_period_data(
        db,
        org_id=org_id,
        period_id=period_id,
        calculation_run_id=calculation_run_id,
        worksheet_version_id=worksheet_version_id,
    )
    total_kg = bundle["total_kg"]
    grouped: Dict[Tuple[str, str], Dict[str, Any]] = {}
    for item in bundle["items"]:
        key = (item["activity_type"], item["scope"])
        if key not in grouped:
            grouped[key] = {
                "activity_type": item["activity_type"],
                "scope": item["scope"],
                "kg": Decimal("0"),
                "record_count": 0,
                "activity_ids": [],
            }
        grouped[key]["kg"] += item["kg_co2e"]
        grouped[key]["record_count"] += 1
        grouped[key]["activity_ids"].append(str(item["activity_record_id"]))

    categories = []
    for entry in sorted(grouped.values(), key=lambda x: x["kg"], reverse=True):
        categories.append(
            {
                "activity_type": entry["activity_type"],
                "scope": entry["scope"],
                "kg_co2e": entry["kg"].quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP),
                "t_co2e": _q6(entry["kg"] / KG_PER_TONNE),
                "pct_of_total": _pct_of(entry["kg"], total_kg),
                "record_count": entry["record_count"],
                "activity_ids": entry["activity_ids"],
            }
        )

    return {
        "org_id": org_id,
        "reporting_period_id": bundle["period"].id if bundle["period"] else None,
        "is_approved_baseline": bundle["is_approved_baseline"],
        "categories": categories,
        "data_quality_warnings": bundle["warnings"],
    }


def get_top_emission_sources(
    db: Session,
    *,
    org_id: UUID,
    period_id: Optional[UUID] = None,
    calculation_run_id: Optional[UUID] = None,
    worksheet_version_id: Optional[UUID] = None,
    page: int = 1,
    size: int = 10,
) -> Dict[str, Any]:
    bundle = _collect_deduplicated_period_data(
        db,
        org_id=org_id,
        period_id=period_id,
        calculation_run_id=calculation_run_id,
        worksheet_version_id=worksheet_version_id,
    )
    total_kg = bundle["total_kg"]
    sorted_items = sorted(bundle["items"], key=lambda x: x["kg_co2e"], reverse=True)
    total = len(sorted_items)
    start = max((page - 1) * size, 0)
    slice_items = sorted_items[start : start + size]

    formatted = [
        {
            "calculation_result_id": it["calculation_result_id"],
            "activity_record_id": it["activity_record_id"],
            "activity_type": it["activity_type"],
            "supplier_name": it["supplier_name"],
            "scope": it["scope"],
            "scope3_category_number": it["scope3_category_number"],
            "factor_name": it["factor_name"],
            "factor_version": it["factor_version"],
            "evidence_file_id": it["evidence_file_id"],
            "source_locator": it["source_locator"],
            "kg_co2e": it["kg_co2e"].quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP),
            "t_co2e": it["t_co2e"],
            "pct_of_total": _pct_of(it["kg_co2e"], total_kg),
        }
        for it in slice_items
    ]

    return {
        "org_id": org_id,
        "reporting_period_id": bundle["period"].id if bundle["period"] else None,
        "is_approved_baseline": bundle["is_approved_baseline"],
        "items": formatted,
        "total": total,
        "page": page,
        "size": size,
        "data_quality_warnings": bundle["warnings"],
    }


def get_reporting_period_comparison(
    db: Session,
    *,
    org_id: UUID,
    period_ids: Optional[List[UUID]] = None,
) -> Dict[str, Any]:
    query = db.query(ReportingPeriod).filter(ReportingPeriod.org_id == org_id)
    if period_ids:
        query = query.filter(ReportingPeriod.id.in_(period_ids))
    periods = query.order_by(ReportingPeriod.start_date.asc()).all()

    rows = []
    factor_sets_seen: set[str] = set()
    approaches_seen: set[str] = set()
    has_unapproved = False

    for p in periods:
        ov = get_analytics_overview(db, org_id=org_id, period_id=p.id)
        boundary = get_effective_boundary_setting(db, org_id, p.id)
        approach = boundary.consolidation_approach if boundary else "default"
        approaches_seen.add(approach)
        run = db.get(CalculationRun, ov["calculation_run_id"]) if ov["calculation_run_id"] else None
        if run:
            factor_sets_seen.add(f"{run.factor_set_id}:{run.factor_set_version}")
        if not ov["is_approved_baseline"]:
            has_unapproved = True

        days = (p.end_date - p.start_date).days + 1
        rows.append(
            {
                "reporting_period_id": p.id,
                "period_name": p.name,
                "start_date": p.start_date.isoformat(),
                "end_date": p.end_date.isoformat(),
                "duration_days": days,
                "is_approved_baseline": ov["is_approved_baseline"],
                "consolidation_approach": approach,
                "factor_set_version": run.factor_set_version if run else None,
                "total_t_co2e": ov["total_emissions_t_co2e"],
                "scope1_t_co2e": ov["scope1_t_co2e"],
                "scope2_t_co2e": ov["scope2_t_co2e"],
                "scope3_t_co2e": ov["scope3_t_co2e"],
                "completeness_pct": ov["completeness_pct"],
                "unclassified_count": ov["unclassified_count"],
            }
        )

    warnings: List[str] = []
    if len(factor_sets_seen) > 1:
        warnings.append("Different emission factor sets/versions are used across compared reporting periods.")
    if len(approaches_seen) > 1:
        warnings.append("Organizational consolidation boundary changed across compared reporting periods.")
    if has_unapproved and rows:
        warnings.append("Comparison includes at least one draft/unapproved reporting period.")

    return {
        "org_id": org_id,
        "periods": rows,
        "comparison_warnings": warnings,
    }


def get_year_on_year_comparison(
    db: Session,
    *,
    org_id: UUID,
    current_period_id: Optional[UUID] = None,
    previous_period_id: Optional[UUID] = None,
) -> Dict[str, Any]:
    all_periods = (
        db.query(ReportingPeriod)
        .filter(ReportingPeriod.org_id == org_id)
        .order_by(ReportingPeriod.start_date.desc())
        .all()
    )

    current_period: Optional[ReportingPeriod] = None
    if current_period_id:
        current_period = next((p for p in all_periods if p.id == current_period_id), None)
    elif all_periods:
        current_period = all_periods[0]

    if current_period is None:
        return {
            "org_id": org_id,
            "baseline_available": False,
            "is_reliable": False,
            "current_period_id": None,
            "current_period_name": None,
            "previous_period_id": None,
            "previous_period_name": None,
            "current_emissions_t_co2e": None,
            "previous_emissions_t_co2e": None,
            "absolute_change_t_co2e": None,
            "percentage_change": None,
            "scope_changes": [],
            "comparison_warnings": ["No reporting periods found for organization; baseline not fabricated."],
        }

    previous_period: Optional[ReportingPeriod] = None
    if previous_period_id:
        previous_period = next((p for p in all_periods if p.id == previous_period_id), None)
    else:
        prior_candidates = [p for p in all_periods if p.end_date < current_period.start_date or p.start_date < current_period.start_date]
        if prior_candidates:
            previous_period = prior_candidates[0]

    curr_ov = get_analytics_overview(db, org_id=org_id, period_id=current_period.id)
    if previous_period is None:
        return {
            "org_id": org_id,
            "baseline_available": False,
            "is_reliable": False,
            "current_period_id": current_period.id,
            "current_period_name": current_period.name,
            "previous_period_id": None,
            "previous_period_name": None,
            "current_emissions_t_co2e": curr_ov["total_emissions_t_co2e"],
            "previous_emissions_t_co2e": None,
            "absolute_change_t_co2e": None,
            "percentage_change": None,
            "scope_changes": [],
            "comparison_warnings": [
                f"No previous reporting period exists prior to '{current_period.name}'; baseline not fabricated."
            ],
        }

    prev_ov = get_analytics_overview(db, org_id=org_id, period_id=previous_period.id)
    curr_t = curr_ov["total_emissions_t_co2e"]
    prev_t = prev_ov["total_emissions_t_co2e"]
    warnings: List[str] = []

    curr_days = (current_period.end_date - current_period.start_date).days + 1
    prev_days = (previous_period.end_date - previous_period.start_date).days + 1
    if curr_days != prev_days:
        warnings.append(
            f"Reporting period lengths differ ({current_period.name}: {curr_days} days vs "
            f"{previous_period.name}: {prev_days} days)."
        )

    if curr_ov["completeness_pct"] < Decimal("100") or prev_ov["completeness_pct"] < Decimal("100"):
        warnings.append(
            f"Incomplete evidence coverage detected (current: {curr_ov['completeness_pct']}%, "
            f"previous: {prev_ov['completeness_pct']}%)."
        )
    if curr_ov["open_critical_gaps"] > 0 or prev_ov["open_critical_gaps"] > 0:
        warnings.append("Unresolved CRITICAL evidence gaps exist in one or both compared periods.")

    curr_boundary = get_effective_boundary_setting(db, org_id, current_period.id)
    prev_boundary = get_effective_boundary_setting(db, org_id, previous_period.id)
    curr_approach = curr_boundary.consolidation_approach if curr_boundary else None
    prev_approach = prev_boundary.consolidation_approach if prev_boundary else None
    if current_period.boundary_id != previous_period.boundary_id or curr_approach != prev_approach:
        warnings.append("Organizational reporting boundary or consolidation approach changed between periods.")

    curr_run = db.get(CalculationRun, curr_ov["calculation_run_id"]) if curr_ov["calculation_run_id"] else None
    prev_run = db.get(CalculationRun, prev_ov["calculation_run_id"]) if prev_ov["calculation_run_id"] else None
    if curr_run and prev_run:
        if (
            curr_run.factor_set_id != prev_run.factor_set_id
            or curr_run.factor_set_version != prev_run.factor_set_version
        ):
            warnings.append("Emission factor set or factor version methodology changed between periods.")
    elif curr_run is None or prev_run is None:
        warnings.append("Missing calculation run in one of the compared periods.")

    if curr_ov["classification_version"] != prev_ov["classification_version"]:
        warnings.append("Scope classification rule version changed between periods.")
    if curr_ov["unclassified_count"] > 0 or prev_ov["unclassified_count"] > 0:
        warnings.append("Unclassified activity records exist in one or both compared periods.")

    if prev_t == Decimal("0"):
        warnings.append(
            f"Previous period '{previous_period.name}' has 0 tCO2e emissions; percentage change cannot be computed (division by zero)."
        )
        pct_change = None
    else:
        pct_change = _q2(((curr_t - prev_t) / prev_t) * Decimal("100"))

    abs_change = _q6(curr_t - prev_t)
    scope_changes = []
    for label, c_val, p_val in [
        ("scope_1", curr_ov["scope1_t_co2e"], prev_ov["scope1_t_co2e"]),
        ("scope_2", curr_ov["scope2_t_co2e"], prev_ov["scope2_t_co2e"]),
        ("scope_3", curr_ov["scope3_t_co2e"], prev_ov["scope3_t_co2e"]),
    ]:
        s_pct = None if p_val == Decimal("0") else _q2(((c_val - p_val) / p_val) * Decimal("100"))
        scope_changes.append(
            {
                "scope": label,
                "current_t_co2e": c_val,
                "previous_t_co2e": p_val,
                "absolute_change_t_co2e": _q6(c_val - p_val),
                "percentage_change": s_pct,
            }
        )

    is_reliable = len(warnings) == 0 and pct_change is not None
    return {
        "org_id": org_id,
        "baseline_available": True,
        "is_reliable": is_reliable,
        "current_period_id": current_period.id,
        "current_period_name": current_period.name,
        "previous_period_id": previous_period.id,
        "previous_period_name": previous_period.name,
        "current_emissions_t_co2e": curr_t,
        "previous_emissions_t_co2e": prev_t,
        "absolute_change_t_co2e": abs_change,
        "percentage_change": pct_change,
        "scope_changes": scope_changes,
        "comparison_warnings": warnings,
    }


def create_intensity_metric(
    db: Session,
    *,
    org_id: UUID,
    reporting_period_id: UUID,
    metric_name: str,
    numerator_scope: str,
    denominator_value: Optional[Decimal],
    denominator_unit: str,
    source_evidence_id: Optional[UUID] = None,
    source_reference: Optional[str] = None,
    methodology: Optional[str] = None,
    actor: UserProfile,
) -> EmissionsIntensityMetric:
    period = (
        db.query(ReportingPeriod)
        .filter(ReportingPeriod.id == reporting_period_id, ReportingPeriod.org_id == org_id)
        .first()
    )
    if not period:
        raise ValueError(f"Reporting period {reporting_period_id} not found in organization {org_id}")

    if denominator_value is not None and denominator_value < Decimal("0"):
        raise ValueError("Denominator value cannot be negative.")

    if source_evidence_id is not None:
        ev = (
            db.query(EvidenceFile)
            .filter(
                EvidenceFile.id == source_evidence_id,
                EvidenceFile.org_id == org_id,
                EvidenceFile.is_deleted == False,  # noqa: E712
            )
            .first()
        )
        if not ev:
            raise ValueError("Referenced source_evidence_id not found in organization.")

    row = EmissionsIntensityMetric(
        id=uuid.uuid4(),
        org_id=org_id,
        reporting_period_id=reporting_period_id,
        metric_name=metric_name.strip(),
        numerator_scope=numerator_scope,
        denominator_value=denominator_value,
        denominator_unit=denominator_unit.strip(),
        source_evidence_id=source_evidence_id,
        source_reference=(source_reference or "").strip() or None,
        methodology=(methodology or "").strip() or None,
        is_verified=False,
        created_by=actor.id,
    )
    db.add(row)
    db.add(
        AuditEvent(
            id=uuid.uuid4(),
            org_id=org_id,
            user_id=actor.id,
            action="intensity_metric.create",
            entity_type="emissions_intensity_metric",
            entity_id=str(row.id),
            new_values={
                "metric_name": row.metric_name,
                "denominator_value": str(denominator_value) if denominator_value is not None else None,
                "denominator_unit": row.denominator_unit,
            },
        )
    )
    db.commit()
    db.refresh(row)
    return row


def verify_intensity_metric(
    db: Session,
    *,
    metric: EmissionsIntensityMetric,
    actor: UserProfile,
) -> EmissionsIntensityMetric:
    if metric.denominator_value is None or metric.denominator_value <= Decimal("0"):
        raise ValueError("Cannot verify intensity metric without a strictly positive denominator_value.")
    metric.is_verified = True
    metric.verified_by = actor.id
    metric.verified_at = datetime.now(timezone.utc)
    db.add(
        AuditEvent(
            id=uuid.uuid4(),
            org_id=metric.org_id,
            user_id=actor.id,
            action="intensity_metric.verify",
            entity_type="emissions_intensity_metric",
            entity_id=str(metric.id),
            new_values={"is_verified": True},
        )
    )
    db.commit()
    db.refresh(metric)
    return metric


def get_intensity_metrics(
    db: Session,
    *,
    org_id: UUID,
    period_id: Optional[UUID] = None,
    calculation_run_id: Optional[UUID] = None,
    worksheet_version_id: Optional[UUID] = None,
) -> Dict[str, Any]:
    ov = get_analytics_overview(
        db,
        org_id=org_id,
        period_id=period_id,
        calculation_run_id=calculation_run_id,
        worksheet_version_id=worksheet_version_id,
    )
    target_period_id = ov["reporting_period_id"]
    if target_period_id is None:
        return {
            "org_id": org_id,
            "reporting_period_id": None,
            "metrics": [],
            "data_quality_warnings": ov["data_quality_warnings"],
        }

    stored = (
        db.query(EmissionsIntensityMetric)
        .filter(
            EmissionsIntensityMetric.org_id == org_id,
            EmissionsIntensityMetric.reporting_period_id == target_period_id,
        )
        .order_by(EmissionsIntensityMetric.created_at.desc())
        .all()
    )

    out_metrics = []
    for m in stored:
        if m.numerator_scope == ScopeLabel.SCOPE_1.value:
            num_t = ov["scope1_t_co2e"]
        elif m.numerator_scope == ScopeLabel.SCOPE_2.value:
            num_t = ov["scope2_t_co2e"]
        elif m.numerator_scope == ScopeLabel.SCOPE_3.value:
            num_t = ov["scope3_t_co2e"]
        else:
            num_t = ov["total_emissions_t_co2e"]

        num_kg = num_t * KG_PER_TONNE

        if ov["calculation_run_id"] is None:
            status_val = IntensityStatus.UNAVAILABLE_MISSING_EMISSIONS.value
            res_kg = None
            res_t = None
            reason = "No calculation run available for numerator emissions."
        elif m.denominator_value is None:
            status_val = IntensityStatus.UNAVAILABLE_MISSING_DENOMINATOR.value
            res_kg = None
            res_t = None
            reason = "Denominator value is missing; denominator cannot be estimated."
        elif m.denominator_value <= Decimal("0"):
            status_val = IntensityStatus.UNAVAILABLE_ZERO_DENOMINATOR.value
            res_kg = None
            res_t = None
            reason = "Denominator value is zero; intensity cannot be computed."
        elif not m.is_verified:
            status_val = IntensityStatus.UNAVAILABLE_UNVERIFIED_DENOMINATOR.value
            res_kg = None
            res_t = None
            reason = "Denominator data has not been verified; verify metric before reporting."
        else:
            status_val = IntensityStatus.AVAILABLE.value
            res_kg = _q6(num_kg / m.denominator_value)
            res_t = _q6(num_t / m.denominator_value)
            reason = None

        out_metrics.append(
            {
                "id": m.id,
                "org_id": m.org_id,
                "reporting_period_id": m.reporting_period_id,
                "metric_name": m.metric_name,
                "numerator_scope": m.numerator_scope,
                "numerator_emissions_kg_co2e": num_kg.quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP),
                "numerator_emissions_t_co2e": num_t,
                "denominator_value": m.denominator_value,
                "denominator_unit": m.denominator_unit,
                "result_kg_co2e_per_unit": res_kg,
                "result_t_co2e_per_unit": res_t,
                "result_unit": f"kg CO2e / {m.denominator_unit}",
                "status": status_val,
                "status_reason": reason,
                "is_verified": m.is_verified,
                "source_evidence_id": m.source_evidence_id,
                "source_reference": m.source_reference,
                "methodology": m.methodology,
                "created_at": m.created_at,
            }
        )

    return {
        "org_id": org_id,
        "reporting_period_id": target_period_id,
        "metrics": out_metrics,
        "data_quality_warnings": ov["data_quality_warnings"],
    }

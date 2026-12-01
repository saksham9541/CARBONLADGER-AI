"""
CarbonLedger AI — Evidence Gap Detection Engine (Phase 7)
=========================================================
Audits a reporting period's evidence files, activity records, provenance,
unit normalizations, emission factors, and deterministic calculation results
to detect completeness and compliance gaps before auditor approval.

Never auto-fills missing data with zero and never waives CRITICAL defects.
"""

from __future__ import annotations

import calendar
import uuid
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any, Dict, List, Optional, Tuple
from uuid import UUID

from sqlalchemy.orm import Session

from app.models.audit import AuditEvent
from app.models.calculation import CalculationResult, CalculationRun
from app.models.enums import (
    ActivityRecordStatus,
    CalculationResultStatus,
    CalculationRunStatus,
    ConversionStatus,
    DuplicateReviewStatus,
    EvidenceGapStatus,
    FactorMatchOutcome,
    FactorVersionStatus,
    GapIssueType,
    GapResolutionType,
    GapSeverity,
    SourceLocatorStatus,
    VerificationStatus,
)
from app.models.evidence import ActivityRecord, ConversionLog, EvidenceFile, ExtractionJob
from app.models.factor import EmissionFactor
from app.models.reporting_period import ReportingPeriod
from app.models.workflow import EvidenceGap, GapResolution, WorkflowEvent
from app.services.factor_matcher import match_emission_factor


def _ensure_utc(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


def _effective_quantity(act: ActivityRecord) -> Optional[Decimal]:
    if act.is_corrected and act.corrected_value is not None:
        return act.corrected_value
    if act.normalised_value is not None:
        return act.normalised_value
    return act.raw_value


def _is_active_activity(act: ActivityRecord) -> bool:
    return (
        act.status != ActivityRecordStatus.REJECTED.value
        and act.verification_status != VerificationStatus.REJECTED.value
    )


def _generate_period_buckets(period: ReportingPeriod) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """
    Build expected coverage intervals for a reporting period based on `coverage_config`.
    Supported frequencies: monthly (default), quarterly, annual, custom.
    """
    cfg = dict(period.coverage_config or {})
    frequency = str(cfg.get("frequency") or "monthly").lower()
    not_applicable = set(
        str(x) for x in (cfg.get("not_applicable_months") or cfg.get("not_applicable_buckets") or [])
    )

    buckets: List[Dict[str, Any]] = []
    start = period.start_date
    end = period.end_date

    if frequency == "custom" and isinstance(cfg.get("expected_intervals"), list):
        for idx, item in enumerate(cfg["expected_intervals"], start=1):
            try:
                b_start = date.fromisoformat(str(item["start_date"]))
                b_end = date.fromisoformat(str(item["end_date"]))
                label = str(item.get("label") or f"Interval-{idx}")
                buckets.append({"label": label, "start_date": b_start, "end_date": b_end})
            except Exception:
                continue
    elif frequency == "annual":
        for yr in range(start.year, end.year + 1):
            b_start = max(start, date(yr, 1, 1))
            b_end = min(end, date(yr, 12, 31))
            buckets.append({"label": f"{yr:04d}", "start_date": b_start, "end_date": b_end})
    elif frequency == "quarterly":
        yr, m = start.year, start.month
        q = (m - 1) // 3 + 1
        while True:
            q_start_month = (q - 1) * 3 + 1
            q_end_month = q * 3
            q_start = date(yr, q_start_month, 1)
            q_end = date(yr, q_end_month, calendar.monthrange(yr, q_end_month)[1])
            if q_start > end:
                break
            b_start = max(start, q_start)
            b_end = min(end, q_end)
            buckets.append({"label": f"{yr:04d}-Q{q}", "start_date": b_start, "end_date": b_end})
            q += 1
            if q > 4:
                q = 1
                yr += 1
    else:
        # Default: monthly
        frequency = "monthly"
        yr, m = start.year, start.month
        while True:
            m_start = date(yr, m, 1)
            m_end = date(yr, m, calendar.monthrange(yr, m)[1])
            if m_start > end:
                break
            b_start = max(start, m_start)
            b_end = min(end, m_end)
            buckets.append({"label": f"{yr:04d}-{m:02d}", "start_date": b_start, "end_date": b_end})
            m += 1
            if m > 12:
                m = 1
                yr += 1

    normalized_cfg = {
        "frequency": frequency,
        "not_applicable_months": sorted(not_applicable),
        "expected_categories": list(cfg.get("expected_categories") or []),
    }
    return buckets, normalized_cfg


def compute_period_coverage(
    period: ReportingPeriod,
    evidence_files: List[EvidenceFile],
    activities: List[ActivityRecord],
) -> Dict[str, Any]:
    """
    Evaluate coverage across expected time buckets while cleanly distinguishing:
    - COVERED (verified activity with valid evidence)
    - COVERED_ZERO_CONSUMPTION (verified zero-quantity record with valid evidence)
    - NOT_APPLICABLE (explicitly marked N/A in coverage_config)
    - UNVERIFIED_EVIDENCE (uploaded evidence / activity not yet verified)
    - MISSING (no valid evidence or activity for the expected interval)
    """
    buckets, cfg = _generate_period_buckets(period)
    not_applicable = set(cfg["not_applicable_months"])
    expected_categories = [str(c).lower() for c in cfg["expected_categories"]]

    active_activities = [a for a in activities if _is_active_activity(a)]
    active_evidence_ids = {ef.id for ef in evidence_files if not ef.is_deleted}

    bucket_reports: List[Dict[str, Any]] = []
    covered_count = 0
    zero_consumption_count = 0
    unverified_count = 0
    missing_count = 0
    na_count = 0

    for b in buckets:
        label = b["label"]
        b_start: date = b["start_date"]
        b_end: date = b["end_date"]

        if label in not_applicable:
            na_count += 1
            bucket_reports.append(
                {
                    "label": label,
                    "start_date": b_start.isoformat(),
                    "end_date": b_end.isoformat(),
                    "status": "NOT_APPLICABLE",
                    "activity_ids": [],
                    "evidence_ids": [],
                    "note": "Marked not applicable in reporting period coverage configuration.",
                }
            )
            continue

        overlapping: List[ActivityRecord] = []
        for act in active_activities:
            # Skip activities whose dates were excluded? No, check overlap strictly if dates exist.
            if act.raw_date_start is not None or act.raw_date_end is not None:
                a_start = act.raw_date_start or act.raw_date_end
                a_end = act.raw_date_end or act.raw_date_start
                if a_start <= b_end and a_end >= b_start:
                    overlapping.append(act)
            elif cfg["frequency"] == "annual" and len(buckets) == 1:
                overlapping.append(act)

        if expected_categories:
            # Verify each expected category has coverage if specified
            missing_cats = []
            unverified_cats = []
            zero_cats = []
            for cat in expected_categories:
                cat_acts = [
                    a for a in overlapping if (a.activity_type or "").lower() == cat or (a.evidence_type or "").lower() == cat
                ]
                verified_cat_acts = [
                    a
                    for a in cat_acts
                    if a.verification_status == VerificationStatus.VERIFIED.value
                    and (a.file_id in active_evidence_ids)
                ]
                if verified_cat_acts:
                    if all((_effective_quantity(a) or Decimal("0")) == Decimal("0") for a in verified_cat_acts):
                        zero_cats.append(cat)
                elif cat_acts:
                    unverified_cats.append(cat)
                else:
                    missing_cats.append(cat)

            act_ids = [str(a.id) for a in overlapping]
            ev_ids = sorted({str(a.file_id) for a in overlapping if a.file_id})

            if missing_cats:
                missing_count += 1
                status_str = "MISSING"
                note = f"Missing expected categories for {label}: {', '.join(missing_cats)}"
            elif unverified_cats:
                unverified_count += 1
                status_str = "UNVERIFIED_EVIDENCE"
                note = f"Unverified activity evidence for {label}: {', '.join(unverified_cats)}"
            elif zero_cats and len(zero_cats) == len(expected_categories):
                covered_count += 1
                zero_consumption_count += 1
                status_str = "COVERED_ZERO_CONSUMPTION"
                note = "Verified zero-consumption declaration supported by valid evidence."
            else:
                covered_count += 1
                status_str = "COVERED"
                note = "All expected categories verified with supporting evidence."
        else:
            verified_with_ev = [
                a
                for a in overlapping
                if a.verification_status == VerificationStatus.VERIFIED.value
                and a.file_id is not None
                and a.file_id in active_evidence_ids
            ]
            act_ids = [str(a.id) for a in overlapping]
            ev_ids = sorted({str(a.file_id) for a in overlapping if a.file_id})

            if verified_with_ev:
                covered_count += 1
                all_zero = all((_effective_quantity(a) or Decimal("0")) == Decimal("0") for a in verified_with_ev)
                if all_zero:
                    zero_consumption_count += 1
                    status_str = "COVERED_ZERO_CONSUMPTION"
                    note = "Zero consumption verified with valid uploaded evidence."
                else:
                    status_str = "COVERED"
                    note = f"{len(verified_with_ev)} verified activity record(s) with evidence."
            elif overlapping:
                unverified_count += 1
                status_str = "UNVERIFIED_EVIDENCE"
                note = f"{len(overlapping)} activity record(s) present for {label}, pending verification or supporting file."
            else:
                missing_count += 1
                status_str = "MISSING"
                note = f"No supporting activity evidence recorded for {label}."

        bucket_reports.append(
            {
                "label": label,
                "start_date": b_start.isoformat(),
                "end_date": b_end.isoformat(),
                "status": status_str,
                "activity_ids": act_ids,
                "evidence_ids": ev_ids,
                "note": note,
            }
        )

    applicable_total = len(buckets) - na_count
    coverage_pct = (
        round((covered_count / applicable_total) * 100, 2) if applicable_total > 0 else 100.0
    )

    return {
        "frequency": cfg["frequency"],
        "total_expected_buckets": len(buckets),
        "applicable_buckets": applicable_total,
        "not_applicable_buckets": na_count,
        "covered_buckets": covered_count,
        "zero_consumption_buckets": zero_consumption_count,
        "unverified_buckets": unverified_count,
        "missing_buckets": missing_count,
        "coverage_pct": coverage_pct,
        "buckets": bucket_reports,
    }


def _candidate(
    *,
    fingerprint: str,
    issue_type: GapIssueType,
    severity: GapSeverity,
    title: str,
    description: str,
    recommended_action: str,
    affected_activity_id: Optional[UUID] = None,
    affected_evidence_id: Optional[UUID] = None,
    affected_calculation_id: Optional[UUID] = None,
    details: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    return {
        "fingerprint": fingerprint,
        "issue_type": issue_type.value,
        "severity": severity.value,
        "title": title,
        "description": description,
        "recommended_action": recommended_action,
        "affected_activity_id": affected_activity_id,
        "affected_evidence_id": affected_evidence_id,
        "affected_calculation_id": affected_calculation_id,
        "details": details or {},
    }


def scan_reporting_period_gaps(
    db: Session,
    *,
    org_id: UUID,
    period_id: UUID,
    actor_id: Optional[UUID] = None,
    actor_role: Optional[str] = None,
    persist_audit_event: bool = True,
) -> Dict[str, Any]:
    """
    Run a full deterministic completeness and audit-readiness scan on a reporting period.
    Idempotently syncs detected issues into `evidence_gaps`:
      - New findings create `OPEN` gaps.
      - Previously `RESOLVED` findings that reappear are automatically `REOPENED`.
      - Disappeared `OPEN`/`REOPENED` findings are automatically marked `RESOLVED`.
      - `DOCUMENTED_EXCEPTION` stays preserved for non-CRITICAL issues (reopened if severity became CRITICAL).
    """
    period = (
        db.query(ReportingPeriod)
        .filter(ReportingPeriod.id == period_id, ReportingPeriod.org_id == org_id)
        .first()
    )
    if not period:
        raise ValueError(f"Reporting period {period_id} not found in organization {org_id}")

    evidence_files: List[EvidenceFile] = (
        db.query(EvidenceFile)
        .filter(
            EvidenceFile.org_id == org_id,
            EvidenceFile.period_id == period_id,
            EvidenceFile.is_deleted == False,  # noqa: E712
        )
        .all()
    )
    evidence_by_id = {ef.id: ef for ef in evidence_files}

    activities: List[ActivityRecord] = (
        db.query(ActivityRecord)
        .filter(ActivityRecord.org_id == org_id, ActivityRecord.period_id == period_id)
        .all()
    )
    active_activities = [a for a in activities if _is_active_activity(a)]

    latest_run: Optional[CalculationRun] = (
        db.query(CalculationRun)
        .filter(CalculationRun.org_id == org_id, CalculationRun.period_id == period_id)
        .order_by(CalculationRun.created_at.desc())
        .first()
    )

    calc_results_by_activity: Dict[UUID, CalculationResult] = {}
    if latest_run is not None:
        run_results = (
            db.query(CalculationResult)
            .filter(CalculationResult.run_id == latest_run.id)
            .all()
        )
        for cr in run_results:
            calc_results_by_activity[cr.activity_record_id] = cr

    candidates: Dict[str, Dict[str, Any]] = {}

    def add_candidate(item: Dict[str, Any]) -> None:
        candidates[item["fingerprint"]] = item

    # 1. Period-level MISSING_EVIDENCE
    if not evidence_files:
        fp = f"{GapIssueType.MISSING_EVIDENCE.value}:period:{period_id}"
        add_candidate(
            _candidate(
                fingerprint=fp,
                issue_type=GapIssueType.MISSING_EVIDENCE,
                severity=GapSeverity.CRITICAL,
                title="No supporting evidence files uploaded for reporting period",
                description=(
                    f"Reporting period '{period.name}' ({period.start_date} to {period.end_date}) "
                    "currently has zero active evidence documents."
                ),
                recommended_action="Upload utility bills, fuel invoices, or supplier declarations for this reporting period.",
            )
        )

    # 2. Evidence-file level checks: MISSING_ACTIVITY_RECORD & DUPLICATE_EVIDENCE (hash duplicates)
    activities_by_file: Dict[UUID, List[ActivityRecord]] = {}
    for act in active_activities:
        if act.file_id:
            activities_by_file.setdefault(act.file_id, []).append(act)

    jobs_by_file: Dict[UUID, ExtractionJob] = {}
    if evidence_files:
        file_ids = [ef.id for ef in evidence_files]
        all_jobs = (
            db.query(ExtractionJob)
            .filter(ExtractionJob.file_id.in_(file_ids))
            .order_by(ExtractionJob.created_at.desc())
            .all()
        )
        for job in all_jobs:
            if job.file_id not in jobs_by_file:
                jobs_by_file[job.file_id] = job

    files_by_hash: Dict[str, List[EvidenceFile]] = {}
    for ef in evidence_files:
        files_by_hash.setdefault(ef.file_hash, []).append(ef)

        linked = activities_by_file.get(ef.id, [])
        if not linked:
            job = jobs_by_file.get(ef.id)
            failed_or_empty = job is None or job.status in ("failed", "completed")
            sev = GapSeverity.CRITICAL if failed_or_empty else GapSeverity.HIGH
            fp = f"{GapIssueType.MISSING_ACTIVITY_RECORD.value}:evidence:{ef.id}"
            add_candidate(
                _candidate(
                    fingerprint=fp,
                    issue_type=GapIssueType.MISSING_ACTIVITY_RECORD,
                    severity=sev,
                    title=f"Evidence '{ef.original_name}' has no active activity record",
                    description=(
                        f"Evidence file '{ef.original_name}' ({ef.file_type}) is uploaded to period "
                        f"'{period.name}' but has zero active activity ledger records."
                    ),
                    recommended_action=(
                        "Run AI extraction or manually record the verified activity quantity from this document."
                    ),
                    affected_evidence_id=ef.id,
                    details={"file_name": ef.original_name, "job_status": job.status if job else None},
                )
            )

    for file_hash, dup_files in files_by_hash.items():
        if len(dup_files) > 1:
            sorted_dups = sorted(dup_files, key=lambda x: x.uploaded_at)
            primary = sorted_dups[0]
            for extra in sorted_dups[1:]:
                fp = f"{GapIssueType.DUPLICATE_EVIDENCE.value}:file:{extra.id}"
                add_candidate(
                    _candidate(
                        fingerprint=fp,
                        issue_type=GapIssueType.DUPLICATE_EVIDENCE,
                        severity=GapSeverity.HIGH,
                        title=f"Duplicate uploaded file '{extra.original_name}'",
                        description=(
                            f"File '{extra.original_name}' matches the exact SHA-256 hash ({file_hash[:12]}...) "
                            f"of earlier upload '{primary.original_name}'."
                        ),
                        recommended_action="Remove or reject duplicate records, or document why both uploads are required.",
                        affected_evidence_id=extra.id,
                        details={
                            "duplicate_of_file_id": str(primary.id),
                            "duplicate_of_name": primary.original_name,
                            "file_hash": file_hash,
                        },
                    )
                )

    # 3. Activity-level checks
    # Prefetch conversion logs in batch
    rejected_conversion_activity_ids: set[UUID] = set()
    if active_activities:
        act_ids = [a.id for a in active_activities]
        conv_logs = (
            db.query(ConversionLog)
            .filter(ConversionLog.activity_record_id.in_(act_ids))
            .order_by(ConversionLog.created_at.desc())
            .all()
        )
        seen_conv: set[UUID] = set()
        for cl in conv_logs:
            if cl.activity_record_id not in seen_conv:
                seen_conv.add(cl.activity_record_id)
                if cl.status == ConversionStatus.REJECTED.value:
                    rejected_conversion_activity_ids.add(cl.activity_record_id)

    for act in active_activities:
        calc_res = calc_results_by_activity.get(act.id)
        calc_id = calc_res.id if calc_res else None
        ev_id = act.file_id

        # 3a. MISSING_EVIDENCE on activity without active EvidenceFile
        if act.file_id is None or act.file_id not in evidence_by_id:
            fp = f"{GapIssueType.MISSING_EVIDENCE.value}:activity:{act.id}"
            add_candidate(
                _candidate(
                    fingerprint=fp,
                    issue_type=GapIssueType.MISSING_EVIDENCE,
                    severity=GapSeverity.CRITICAL,
                    title=f"Activity '{act.activity_type or act.evidence_type}' lacks supporting evidence file",
                    description=(
                        f"Activity record {act.id} does not reference an active, non-deleted evidence file."
                    ),
                    recommended_action="Attach a valid supporting document to this activity record.",
                    affected_activity_id=act.id,
                    affected_calculation_id=calc_id,
                )
            )

        # 3b. MISSING_PROVENANCE
        has_locator = bool((act.source_locator or "").strip()) and (
            act.source_locator_status != SourceLocatorStatus.MISSING.value
        )
        if not has_locator:
            fp = f"{GapIssueType.MISSING_PROVENANCE.value}:activity:{act.id}"
            add_candidate(
                _candidate(
                    fingerprint=fp,
                    issue_type=GapIssueType.MISSING_PROVENANCE,
                    severity=GapSeverity.CRITICAL,
                    title=f"Missing source provenance locator on '{act.activity_type or act.evidence_type}'",
                    description=(
                        "Activity record is missing a verifiable document locator (PDF page, cell coordinate, "
                        "image region, or audio timestamp)."
                    ),
                    recommended_action="Inspect source document and record an exact source locator and excerpt.",
                    affected_activity_id=act.id,
                    affected_evidence_id=ev_id,
                    affected_calculation_id=calc_id,
                )
            )

        # 3c. UNVERIFIED_ACTIVITY
        if act.verification_status != VerificationStatus.VERIFIED.value:
            fp = f"{GapIssueType.UNVERIFIED_ACTIVITY.value}:activity:{act.id}"
            add_candidate(
                _candidate(
                    fingerprint=fp,
                    issue_type=GapIssueType.UNVERIFIED_ACTIVITY,
                    severity=GapSeverity.HIGH,
                    title=f"Unverified activity record ({act.activity_type or act.evidence_type})",
                    description=(
                        f"Activity record status is '{act.verification_status}'. All ledger quantities must be "
                        "human-verified against source evidence before audit sign-off."
                    ),
                    recommended_action="Verify extracted value, units, and dates in the Source Ledger.",
                    affected_activity_id=act.id,
                    affected_evidence_id=ev_id,
                    affected_calculation_id=calc_id,
                )
            )

        # 3d. DUPLICATE_EVIDENCE warning on activity
        if (
            act.has_duplicate_warning
            and act.duplicate_review_status != DuplicateReviewStatus.CONFIRMED_NOT_DUPLICATE.value
        ):
            fp = f"{GapIssueType.DUPLICATE_EVIDENCE.value}:activity:{act.id}"
            add_candidate(
                _candidate(
                    fingerprint=fp,
                    issue_type=GapIssueType.DUPLICATE_EVIDENCE,
                    severity=GapSeverity.HIGH,
                    title=f"Potential duplicate activity record ({act.invoice_number or act.supplier_name or act.id})",
                    description=(
                        "Activity matches supplier/invoice/date/quantity heuristics of another entry "
                        f"(duplicate review status: {act.duplicate_review_status})."
                    ),
                    recommended_action="Confirm whether entry is unique or reject the duplicate record.",
                    affected_activity_id=act.id,
                    affected_evidence_id=ev_id,
                    affected_calculation_id=calc_id,
                    details={"warnings": act.duplicate_warnings or []},
                )
            )

        # 3e. PERIOD_MISMATCH
        outside_completely = bool(
            (act.raw_date_end and act.raw_date_end < period.start_date)
            or (act.raw_date_start and act.raw_date_start > period.end_date)
        )
        outside_partially = bool(
            (act.raw_date_start and act.raw_date_start < period.start_date)
            or (act.raw_date_end and act.raw_date_end > period.end_date)
        )
        if outside_completely or outside_partially:
            sev = GapSeverity.CRITICAL if outside_completely else GapSeverity.HIGH
            fp = f"{GapIssueType.PERIOD_MISMATCH.value}:activity:{act.id}"
            add_candidate(
                _candidate(
                    fingerprint=fp,
                    issue_type=GapIssueType.PERIOD_MISMATCH,
                    severity=sev,
                    title=f"Activity dates fall outside reporting period ({act.raw_date_start} to {act.raw_date_end})",
                    description=(
                        f"Invoice/activity dates ({act.raw_date_start} to {act.raw_date_end}) fall "
                        f"{'completely ' if outside_completely else 'partially '}outside period "
                        f"'{period.name}' ({period.start_date} to {period.end_date})."
                    ),
                    recommended_action=(
                        "Move record to the correct reporting period, pro-rate/correct the billing window, "
                        "or reject out-of-period entries."
                    ),
                    affected_activity_id=act.id,
                    affected_evidence_id=ev_id,
                    affected_calculation_id=calc_id,
                )
            )

        # 3f. INCOMPATIBLE_UNIT
        eff_qty = _effective_quantity(act)
        raw_or_corr_unit = act.corrected_unit if act.is_corrected and act.corrected_unit else act.raw_unit
        unit_incompatible = (
            act.id in rejected_conversion_activity_ids
            or (calc_res is not None and calc_res.calculation_status == CalculationResultStatus.INCOMPATIBLE_UNIT.value)
            or (eff_qty is not None and raw_or_corr_unit and act.normalised_value is None)
        )
        if unit_incompatible:
            fp = f"{GapIssueType.INCOMPATIBLE_UNIT.value}:activity:{act.id}"
            add_candidate(
                _candidate(
                    fingerprint=fp,
                    issue_type=GapIssueType.INCOMPATIBLE_UNIT,
                    severity=GapSeverity.CRITICAL,
                    title=f"Incompatible or unnormalized unit '{raw_or_corr_unit}'",
                    description=(
                        "Deterministic unit normalization failed or calculation unit dimension does not match "
                        "available emission factor units."
                    ),
                    recommended_action="Correct the activity unit or register a compatible emission factor.",
                    affected_activity_id=act.id,
                    affected_evidence_id=ev_id,
                    affected_calculation_id=calc_id,
                )
            )

        # 3g. Factor & Calculation diagnostics
        if calc_res is not None:
            st = calc_res.calculation_status
            if st == CalculationResultStatus.MISSING_FACTOR.value:
                add_candidate(
                    _candidate(
                        fingerprint=f"{GapIssueType.MISSING_FACTOR.value}:activity:{act.id}",
                        issue_type=GapIssueType.MISSING_FACTOR,
                        severity=GapSeverity.CRITICAL,
                        title=f"Missing emission factor for '{act.activity_type or act.evidence_type}'",
                        description=(
                            f"No valid approved emission factor matched for geography='{act.geography}', "
                            f"unit='{act.normalised_unit or act.raw_unit}'."
                        ),
                        recommended_action="Upload/approve a matching emission factor and re-run calculations.",
                        affected_activity_id=act.id,
                        affected_evidence_id=ev_id,
                        affected_calculation_id=calc_id,
                    )
                )
            elif st == CalculationResultStatus.UNAPPROVED_FACTOR.value:
                add_candidate(
                    _candidate(
                        fingerprint=f"{GapIssueType.UNAPPROVED_FACTOR.value}:activity:{act.id}",
                        issue_type=GapIssueType.UNAPPROVED_FACTOR,
                        severity=GapSeverity.CRITICAL,
                        title=f"Unapproved emission factor referenced for '{act.activity_type or act.evidence_type}'",
                        description="Matched or selected emission factor has not been formally approved.",
                        recommended_action="Approve the emission factor set/factor or select an approved factor.",
                        affected_activity_id=act.id,
                        affected_evidence_id=ev_id,
                        affected_calculation_id=calc_id,
                    )
                )
            elif st in (
                CalculationResultStatus.ERROR.value,
                CalculationResultStatus.AMBIGUOUS_FACTOR.value,
                CalculationResultStatus.EXPIRED_FACTOR.value,
            ):
                add_candidate(
                    _candidate(
                        fingerprint=f"{GapIssueType.CALCULATION_FAILURE.value}:activity:{act.id}",
                        issue_type=GapIssueType.CALCULATION_FAILURE,
                        severity=GapSeverity.CRITICAL,
                        title=f"Calculation failed ({st}) for '{act.activity_type or act.evidence_type}'",
                        description=(
                            f"Calculation result ended with status '{st}' and could not produce deterministic CO2e totals."
                        ),
                        recommended_action="Resolve factor ambiguity/expiry or correct activity parameters and re-calculate.",
                        affected_activity_id=act.id,
                        affected_evidence_id=ev_id,
                        affected_calculation_id=calc_id,
                    )
                )

            # Check whether linked factor was subsequently unapproved or superseded/archived
            if calc_res.emission_factor_id:
                linked_factor = db.get(EmissionFactor, calc_res.emission_factor_id)
                if linked_factor and linked_factor.approval_status != FactorVersionStatus.APPROVED.value:
                    add_candidate(
                        _candidate(
                            fingerprint=f"{GapIssueType.UNAPPROVED_FACTOR.value}:activity:{act.id}",
                            issue_type=GapIssueType.UNAPPROVED_FACTOR,
                            severity=GapSeverity.CRITICAL,
                            title=f"Emission factor '{linked_factor.factor_name}' is {linked_factor.approval_status}",
                            description="The emission factor used by this calculation is no longer in APPROVED status.",
                            recommended_action="Select an approved emission factor and re-run calculations.",
                            affected_activity_id=act.id,
                            affected_evidence_id=ev_id,
                            affected_calculation_id=calc_id,
                        )
                    )

            # 3h. STALE_CALCULATION per result
            run_completed_at = _ensure_utc(latest_run.completed_at) if latest_run else None
            act_updated_at = _ensure_utc(act.updated_at)
            is_act_newer = bool(run_completed_at and act_updated_at and act_updated_at > run_completed_at)
            if calc_res.is_stale or is_act_newer:
                add_candidate(
                    _candidate(
                        fingerprint=f"{GapIssueType.STALE_CALCULATION.value}:activity:{act.id}",
                        issue_type=GapIssueType.STALE_CALCULATION,
                        severity=GapSeverity.HIGH,
                        title=f"Stale calculation for '{act.activity_type or act.evidence_type}'",
                        description=(
                            calc_res.stale_reason
                            or "Activity data or linked emission factor changed after the latest calculation run."
                        ),
                        recommended_action="Execute a fresh deterministic calculation run for this reporting period.",
                        affected_activity_id=act.id,
                        affected_evidence_id=ev_id,
                        affected_calculation_id=calc_id,
                    )
                )
        else:
            # No calculation result yet for this activity — inspect factor matcher read-only
            if not unit_incompatible:
                match = match_emission_factor(db, act, period)
                match_desc = "; ".join(match.reasons) or "Emission factor lookup did not resolve cleanly."
                if match.outcome == FactorMatchOutcome.MISSING_FACTOR:
                    add_candidate(
                        _candidate(
                            fingerprint=f"{GapIssueType.MISSING_FACTOR.value}:activity:{act.id}",
                            issue_type=GapIssueType.MISSING_FACTOR,
                            severity=GapSeverity.CRITICAL,
                            title=f"Missing emission factor for '{act.activity_type or act.evidence_type}'",
                            description=match_desc,
                            recommended_action="Upload/approve a matching emission factor and run calculations.",
                            affected_activity_id=act.id,
                            affected_evidence_id=ev_id,
                        )
                    )
                elif match.outcome == FactorMatchOutcome.UNAPPROVED_FACTOR:
                    add_candidate(
                        _candidate(
                            fingerprint=f"{GapIssueType.UNAPPROVED_FACTOR.value}:activity:{act.id}",
                            issue_type=GapIssueType.UNAPPROVED_FACTOR,
                            severity=GapSeverity.CRITICAL,
                            title=f"Only unapproved emission factor found for '{act.activity_type or act.evidence_type}'",
                            description=match_desc,
                            recommended_action="Approve the emission factor before calculating emissions.",
                            affected_activity_id=act.id,
                            affected_evidence_id=ev_id,
                        )
                    )
                elif match.outcome == FactorMatchOutcome.INCOMPATIBLE_UNIT:
                    add_candidate(
                        _candidate(
                            fingerprint=f"{GapIssueType.INCOMPATIBLE_UNIT.value}:activity:{act.id}",
                            issue_type=GapIssueType.INCOMPATIBLE_UNIT,
                            severity=GapSeverity.CRITICAL,
                            title=f"Unit incompatibility with emission factor for '{act.activity_type or act.evidence_type}'",
                            description=match_desc,
                            recommended_action="Align activity units or supply a compatible factor.",
                            affected_activity_id=act.id,
                            affected_evidence_id=ev_id,
                        )
                    )
                elif match.outcome in (
                    FactorMatchOutcome.AMBIGUOUS_FACTOR,
                    FactorMatchOutcome.EXPIRED_FACTOR,
                ):
                    add_candidate(
                        _candidate(
                            fingerprint=f"{GapIssueType.CALCULATION_FAILURE.value}:activity:{act.id}",
                            issue_type=GapIssueType.CALCULATION_FAILURE,
                            severity=GapSeverity.CRITICAL,
                            title=f"Factor resolution blocked ({match.outcome.value})",
                            description=match_desc,
                            recommended_action="Disambiguate/update emission factor and run calculations.",
                            affected_activity_id=act.id,
                            affected_evidence_id=ev_id,
                        )
                    )

            if latest_run is not None:
                add_candidate(
                    _candidate(
                        fingerprint=f"{GapIssueType.STALE_CALCULATION.value}:activity:{act.id}",
                        issue_type=GapIssueType.STALE_CALCULATION,
                        severity=GapSeverity.HIGH,
                        title=f"Activity '{act.activity_type or act.evidence_type}' omitted from latest calculation run",
                        description="This activity was created or modified after the latest calculation run.",
                        recommended_action="Re-run the calculation engine so this activity is included.",
                        affected_activity_id=act.id,
                        affected_evidence_id=ev_id,
                    )
                )

    # 4. Run-level STALE_CALCULATION / CALCULATION_FAILURE
    if latest_run is None and active_activities:
        add_candidate(
            _candidate(
                fingerprint=f"{GapIssueType.STALE_CALCULATION.value}:no_run:{period_id}",
                issue_type=GapIssueType.STALE_CALCULATION,
                severity=GapSeverity.HIGH,
                title="No calculation run executed for reporting period",
                description=(
                    f"Reporting period '{period.name}' has {len(active_activities)} active activity record(s) "
                    "but no deterministic calculation run yet."
                ),
                recommended_action="Run the emissions calculation engine for this reporting period.",
            )
        )
    elif latest_run is not None:
        if latest_run.status == CalculationRunStatus.FAILED.value:
            add_candidate(
                _candidate(
                    fingerprint=f"{GapIssueType.CALCULATION_FAILURE.value}:run:{latest_run.id}",
                    issue_type=GapIssueType.CALCULATION_FAILURE,
                    severity=GapSeverity.CRITICAL,
                    title="Latest calculation run failed",
                    description=latest_run.error_summary or "Calculation run terminated with FAILED status.",
                    recommended_action="Inspect failed activities/factors and re-run calculations.",
                )
            )
        elif latest_run.status == CalculationRunStatus.STALE.value:
            add_candidate(
                _candidate(
                    fingerprint=f"{GapIssueType.STALE_CALCULATION.value}:run:{latest_run.id}",
                    issue_type=GapIssueType.STALE_CALCULATION,
                    severity=GapSeverity.HIGH,
                    title="Latest calculation run is marked stale",
                    description="Underlying ledger records or emission factors changed after this calculation run.",
                    recommended_action="Execute a new calculation run to refresh period totals.",
                )
            )

    # 5. Period Coverage Check -> INCOMPLETE_PERIOD_COVERAGE
    coverage = compute_period_coverage(period, evidence_files, active_activities)
    for bucket in coverage["buckets"]:
        if bucket["status"] == "MISSING":
            add_candidate(
                _candidate(
                    fingerprint=f"{GapIssueType.INCOMPLETE_PERIOD_COVERAGE.value}:bucket:{bucket['label']}",
                    issue_type=GapIssueType.INCOMPLETE_PERIOD_COVERAGE,
                    severity=GapSeverity.HIGH,
                    title=f"Missing activity evidence for interval {bucket['label']}",
                    description=bucket["note"],
                    recommended_action=(
                        f"Upload and verify evidence covering {bucket['label']} ({bucket['start_date']} to "
                        f"{bucket['end_date']}), or configure {bucket['label']} as not applicable / documented exception."
                    ),
                    details=bucket,
                )
            )
        elif bucket["status"] == "UNVERIFIED_EVIDENCE":
            add_candidate(
                _candidate(
                    fingerprint=f"{GapIssueType.INCOMPLETE_PERIOD_COVERAGE.value}:unverified:{bucket['label']}",
                    issue_type=GapIssueType.INCOMPLETE_PERIOD_COVERAGE,
                    severity=GapSeverity.WARNING,
                    title=f"Coverage for {bucket['label']} relies on unverified evidence",
                    description=bucket["note"],
                    recommended_action=f"Complete verification for activity records in {bucket['label']}.",
                    details=bucket,
                )
            )

    # 6. Idempotently reconcile detected candidates with existing DB gaps
    now = datetime.now(timezone.utc)
    existing_gaps: List[EvidenceGap] = (
        db.query(EvidenceGap)
        .filter(EvidenceGap.org_id == org_id, EvidenceGap.reporting_period_id == period_id)
        .all()
    )
    existing_by_fp: Dict[str, EvidenceGap] = {
        g.fingerprint: g for g in existing_gaps if g.fingerprint
    }

    created_count = 0
    reopened_count = 0
    auto_resolved_count = 0

    for fp, cand in candidates.items():
        existing = existing_by_fp.get(fp)
        if existing is None:
            gap = EvidenceGap(
                id=uuid.uuid4(),
                org_id=org_id,
                reporting_period_id=period_id,
                issue_type=cand["issue_type"],
                severity=cand["severity"],
                title=cand["title"],
                description=cand["description"],
                affected_activity_id=cand["affected_activity_id"],
                affected_evidence_id=cand["affected_evidence_id"],
                affected_calculation_id=cand["affected_calculation_id"],
                recommended_action=cand["recommended_action"],
                status=EvidenceGapStatus.OPEN.value,
                fingerprint=fp,
                details=cand["details"],
                detected_at=now,
                updated_at=now,
            )
            db.add(gap)
            db.flush()
            db.add(
                WorkflowEvent(
                    id=uuid.uuid4(),
                    org_id=org_id,
                    reporting_period_id=period_id,
                    gap_id=gap.id,
                    actor_id=actor_id,
                    actor_role=actor_role,
                    event_type="gap.detected",
                    to_status=EvidenceGapStatus.OPEN.value,
                    message=f"Detected {gap.severity} {gap.issue_type}: {gap.title}",
                    metadata_json={"fingerprint": fp},
                )
            )
            created_count += 1
        else:
            existing.severity = cand["severity"]
            existing.title = cand["title"]
            existing.description = cand["description"]
            existing.affected_activity_id = cand["affected_activity_id"]
            existing.affected_evidence_id = cand["affected_evidence_id"]
            existing.affected_calculation_id = cand["affected_calculation_id"]
            existing.recommended_action = cand["recommended_action"]
            existing.details = cand["details"]
            existing.updated_at = now

            if existing.status == EvidenceGapStatus.RESOLVED.value:
                prev = existing.status
                existing.status = EvidenceGapStatus.REOPENED.value
                reopen_msg = "Automatically reopened on gap scan: underlying condition still present."
                existing.resolution_note = reopen_msg
                db.add(
                    GapResolution(
                        id=uuid.uuid4(),
                        org_id=org_id,
                        gap_id=existing.id,
                        action=GapResolutionType.REOPENED.value,
                        previous_status=prev,
                        new_status=EvidenceGapStatus.REOPENED.value,
                        resolution_note=reopen_msg,
                        actor_id=actor_id,
                        actor_role=actor_role,
                    )
                )
                db.add(
                    WorkflowEvent(
                        id=uuid.uuid4(),
                        org_id=org_id,
                        reporting_period_id=period_id,
                        gap_id=existing.id,
                        actor_id=actor_id,
                        actor_role=actor_role,
                        event_type="gap.auto_reopened",
                        from_status=prev,
                        to_status=EvidenceGapStatus.REOPENED.value,
                        message=reopen_msg,
                    )
                )
                reopened_count += 1
            elif (
                existing.status == EvidenceGapStatus.DOCUMENTED_EXCEPTION.value
                and cand["severity"] == GapSeverity.CRITICAL.value
            ):
                prev = existing.status
                existing.status = EvidenceGapStatus.REOPENED.value
                reopen_msg = "Reopened: CRITICAL severity gaps cannot remain dismissed as exceptions."
                existing.resolution_note = reopen_msg
                db.add(
                    GapResolution(
                        id=uuid.uuid4(),
                        org_id=org_id,
                        gap_id=existing.id,
                        action=GapResolutionType.REOPENED.value,
                        previous_status=prev,
                        new_status=EvidenceGapStatus.REOPENED.value,
                        resolution_note=reopen_msg,
                        actor_id=actor_id,
                        actor_role=actor_role,
                    )
                )
                reopened_count += 1

    # Auto-resolve previously OPEN/REOPENED gaps whose underlying cause cleared
    for fp, existing in existing_by_fp.items():
        if fp not in candidates and existing.status in (
            EvidenceGapStatus.OPEN.value,
            EvidenceGapStatus.REOPENED.value,
        ):
            prev = existing.status
            resolve_note = "Automatically resolved on gap scan: underlying condition cleared."
            existing.status = EvidenceGapStatus.RESOLVED.value
            existing.resolution_note = resolve_note
            existing.resolved_by = actor_id
            existing.resolved_at = now
            existing.updated_at = now
            db.add(
                GapResolution(
                    id=uuid.uuid4(),
                    org_id=org_id,
                    gap_id=existing.id,
                    action=GapResolutionType.FIXED_IN_LEDGER.value,
                    previous_status=prev,
                    new_status=EvidenceGapStatus.RESOLVED.value,
                    resolution_note=resolve_note,
                    actor_id=actor_id,
                    actor_role=actor_role,
                )
            )
            db.add(
                WorkflowEvent(
                    id=uuid.uuid4(),
                    org_id=org_id,
                    reporting_period_id=period_id,
                    gap_id=existing.id,
                    actor_id=actor_id,
                    actor_role=actor_role,
                    event_type="gap.auto_resolved",
                    from_status=prev,
                    to_status=EvidenceGapStatus.RESOLVED.value,
                    message=resolve_note,
                )
            )
            auto_resolved_count += 1

    if persist_audit_event:
        db.add(
            AuditEvent(
                id=uuid.uuid4(),
                org_id=org_id,
                user_id=actor_id,
                action="gaps.scan",
                entity_type="reporting_period",
                entity_id=str(period_id),
                new_values={
                    "detected_candidates": len(candidates),
                    "created": created_count,
                    "reopened": reopened_count,
                    "auto_resolved": auto_resolved_count,
                },
            )
        )

    db.commit()

    all_gaps = (
        db.query(EvidenceGap)
        .filter(EvidenceGap.org_id == org_id, EvidenceGap.reporting_period_id == period_id)
        .order_by(EvidenceGap.detected_at.desc())
        .all()
    )

    return build_gap_summary_payload(period=period, gaps=all_gaps, coverage=coverage)


def build_gap_summary_payload(
    *,
    period: ReportingPeriod,
    gaps: List[EvidenceGap],
    coverage: Dict[str, Any],
) -> Dict[str, Any]:
    open_critical = sum(
        1
        for g in gaps
        if g.severity == GapSeverity.CRITICAL.value
        and g.status != EvidenceGapStatus.RESOLVED.value
    )
    unresolved_high = sum(
        1
        for g in gaps
        if g.severity == GapSeverity.HIGH.value
        and g.status in (EvidenceGapStatus.OPEN.value, EvidenceGapStatus.REOPENED.value)
    )
    open_warning = sum(
        1
        for g in gaps
        if g.severity == GapSeverity.WARNING.value
        and g.status in (EvidenceGapStatus.OPEN.value, EvidenceGapStatus.REOPENED.value)
    )
    resolved_count = sum(1 for g in gaps if g.status == EvidenceGapStatus.RESOLVED.value)
    documented_exception_count = sum(
        1 for g in gaps if g.status == EvidenceGapStatus.DOCUMENTED_EXCEPTION.value
    )

    return {
        "reporting_period_id": period.id,
        "org_id": period.org_id,
        "period_name": period.name,
        "total_gaps": len(gaps),
        "open_critical_count": open_critical,
        "unresolved_high_count": unresolved_high,
        "open_warning_count": open_warning,
        "resolved_count": resolved_count,
        "documented_exception_count": documented_exception_count,
        "can_approve": open_critical == 0 and unresolved_high == 0,
        "coverage": coverage,
        "gaps": gaps,
    }

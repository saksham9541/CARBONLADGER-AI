"""
CarbonLedger AI — Deterministic Carbon Calculation Engine
=========================================================
Computes greenhouse gas emissions exclusively using Python Decimal arithmetic
and approved emission factors from the versioned registry.

ARCHITECTURAL GUARANTEES:
- NEVER calls AI models (Nexus or Gemini) for emission calculations.
- NEVER invents or substitutes missing emission factors or GWP multipliers.
- Rejects unverified activity records unless explicitly overridden by Admin.
- Preserves full unrounded Decimal precision internally and applies explicit
  rounding policy (`ROUND_HALF_UP` to 6 decimal places) for display/reporting.
- Retains historical runs/results immutably when new factor versions are released.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Dict, List, Optional
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.exceptions import UnitConversionError
from app.core.logging import get_logger
from app.models.audit import AuditEvent
from app.models.calculation import (
    CalculationLog,
    CalculationResult,
    CalculationRun,
)
from app.models.enums import (
    ActivityRecordStatus,
    CalculationResultStatus,
    CalculationRunStatus,
    FactorMatchOutcome,
    VerificationStatus,
)
from app.models.evidence import ActivityRecord, ConversionLog
from app.models.factor import EmissionFactor, EmissionFactorSet
from app.models.reporting_period import ReportingPeriod
from app.services.factor_matcher import FactorMatchDecision, match_emission_factor
from app.services.normalization import (
    format_decimal_exact,
    get_normalization_engine,
)

logger = get_logger(__name__)

CALC_ENGINE_VERSION = "calc-engine-v1.0.0"
ROUNDING_POLICY = "ROUND_HALF_UP_6DP_DISPLAY_EXACT_INTERNAL"


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def round_6dp(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.000001"), rounding=ROUND_HALF_UP)


def execute_calculation_run(
    db: Session,
    org_id: UUID,
    triggered_by: UUID,
    period_id: Optional[UUID] = None,
    factor_set_id: Optional[UUID] = None,
    activity_ids: Optional[List[UUID]] = None,
    manual_factor_selections: Optional[Dict[UUID, UUID]] = None,
    allow_unverified_override: bool = False,
    override_reason: Optional[str] = None,
) -> CalculationRun:
    """
    Execute a deterministic calculation run for an organization's activities.
    """
    period: Optional[ReportingPeriod] = None
    if period_id is not None:
        period = db.execute(
            select(ReportingPeriod).where(
                ReportingPeriod.id == period_id,
                ReportingPeriod.org_id == org_id,
            )
        ).scalar_one_or_none()
        if not period:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Reporting period '{period_id}' not found in this organization.",
            )

    factor_set: Optional[EmissionFactorSet] = None
    if factor_set_id is not None:
        factor_set = db.execute(
            select(EmissionFactorSet).where(EmissionFactorSet.id == factor_set_id)
        ).scalar_one_or_none()
        if not factor_set:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Emission factor set '{factor_set_id}' not found.",
            )

    # Fetch target activities strictly isolated to org_id
    stmt = select(ActivityRecord).where(
        ActivityRecord.org_id == org_id,
        ActivityRecord.status != ActivityRecordStatus.REJECTED.value,
    )
    if period_id is not None:
        stmt = stmt.where(ActivityRecord.period_id == period_id)
    if activity_ids:
        stmt = stmt.where(ActivityRecord.id.in_(activity_ids))

    activities = db.execute(stmt.order_by(ActivityRecord.created_at)).scalars().all()
    if not activities:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No eligible activity records found for calculation.",
        )

    run = CalculationRun(
        id=uuid.uuid4(),
        org_id=org_id,
        period_id=period_id,
        factor_set_id=factor_set_id,
        factor_set_version=factor_set.version if factor_set else None,
        status=CalculationRunStatus.RUNNING.value,
        calc_engine_version=CALC_ENGINE_VERSION,
        rounding_policy=ROUNDING_POLICY,
        triggered_by=triggered_by,
        started_at=utc_now(),
    )
    db.add(run)
    db.flush()

    norm_engine = get_normalization_engine()
    total_kg = Decimal("0")
    scope1_kg = Decimal("0")
    scope2_kg = Decimal("0")
    scope3_kg = Decimal("0")

    matched_count = 0
    missing_count = 0
    ambiguous_count = 0
    error_count = 0

    for rec in activities:
        warnings: List[str] = []
        is_verified = (
            rec.verification_status == VerificationStatus.VERIFIED.value
            and rec.status == ActivityRecordStatus.APPROVED.value
        )

        # Latest normalization rule ID for full provenance chain
        latest_conv = db.execute(
            select(ConversionLog)
            .where(ConversionLog.activity_record_id == rec.id)
            .order_by(ConversionLog.created_at.desc())
        ).scalars().first()
        norm_rule_id = latest_conv.rule_id if latest_conv else None

        # Reject unverified activities unless explicitly authorized override
        if not is_verified and not allow_unverified_override:
            error_count += 1
            msg = (
                f"Activity record '{rec.id}' is not verified (verification_status='{rec.verification_status}', "
                f"status='{rec.status}'). Verify source evidence before calculation."
            )
            db.add(
                CalculationResult(
                    id=uuid.uuid4(),
                    org_id=org_id,
                    period_id=period_id or rec.period_id,
                    run_id=run.id,
                    activity_record_id=rec.id,
                    activity_quantity=rec.normalised_value or rec.effective_quantity,
                    activity_unit=rec.normalised_unit or rec.effective_unit,
                    calculation_status=CalculationResultStatus.UNVERIFIED_ACTIVITY.value,
                    match_outcome="UNVERIFIED_ACTIVITY",
                    warnings=[msg],
                    evidence_file_id=rec.file_id,
                    source_locator=rec.source_locator,
                    normalization_rule_id=norm_rule_id,
                    calc_engine_version=CALC_ENGINE_VERSION,
                )
            )
            db.add(
                CalculationLog(
                    id=uuid.uuid4(),
                    org_id=org_id,
                    run_id=run.id,
                    activity_record_id=rec.id,
                    level="WARNING",
                    match_outcome="UNVERIFIED_ACTIVITY",
                    formula_version=CALC_ENGINE_VERSION,
                    message=msg,
                )
            )
            continue

        if not is_verified and allow_unverified_override:
            warnings.append(
                f"Authorized unverified override applied: {override_reason or 'No reason specified'}"
            )

        if rec.normalised_value is None or not rec.normalised_unit:
            error_count += 1
            msg = f"Activity record '{rec.id}' has no normalized quantity/unit."
            db.add(
                CalculationResult(
                    id=uuid.uuid4(),
                    org_id=org_id,
                    period_id=period_id or rec.period_id,
                    run_id=run.id,
                    activity_record_id=rec.id,
                    calculation_status=CalculationResultStatus.ERROR.value,
                    match_outcome="MISSING_NORMALIZED_QUANTITY",
                    warnings=[msg],
                    evidence_file_id=rec.file_id,
                    source_locator=rec.source_locator,
                    normalization_rule_id=norm_rule_id,
                    calc_engine_version=CALC_ENGINE_VERSION,
                )
            )
            db.add(
                CalculationLog(
                    id=uuid.uuid4(),
                    org_id=org_id,
                    run_id=run.id,
                    activity_record_id=rec.id,
                    level="ERROR",
                    match_outcome="MISSING_NORMALIZED_QUANTITY",
                    formula_version=CALC_ENGINE_VERSION,
                    message=msg,
                )
            )
            continue

        # Determine manual override if present
        manual_fid = (manual_factor_selections or {}).get(rec.id) or rec.manual_factor_id
        is_manual_override = manual_fid is not None

        decision: FactorMatchDecision = match_emission_factor(
            db=db,
            record=rec,
            period=period,
            factor_set_id=factor_set_id,
            manual_factor_id=manual_fid,
        )

        if decision.outcome != FactorMatchOutcome.MATCHED:
            if decision.outcome == FactorMatchOutcome.MISSING_FACTOR:
                missing_count += 1
                calc_status = CalculationResultStatus.MISSING_FACTOR.value
            elif decision.outcome == FactorMatchOutcome.AMBIGUOUS_FACTOR:
                ambiguous_count += 1
                calc_status = CalculationResultStatus.AMBIGUOUS_FACTOR.value
            elif decision.outcome == FactorMatchOutcome.INCOMPATIBLE_UNIT:
                error_count += 1
                calc_status = CalculationResultStatus.INCOMPATIBLE_UNIT.value
            elif decision.outcome == FactorMatchOutcome.EXPIRED_FACTOR:
                error_count += 1
                calc_status = CalculationResultStatus.EXPIRED_FACTOR.value
            elif decision.outcome == FactorMatchOutcome.UNAPPROVED_FACTOR:
                error_count += 1
                calc_status = CalculationResultStatus.UNAPPROVED_FACTOR.value
            else:
                error_count += 1
                calc_status = CalculationResultStatus.ERROR.value

            warnings.extend(decision.reasons)
            db.add(
                CalculationResult(
                    id=uuid.uuid4(),
                    org_id=org_id,
                    period_id=period_id or rec.period_id,
                    run_id=run.id,
                    activity_record_id=rec.id,
                    activity_quantity=rec.normalised_value,
                    activity_unit=rec.normalised_unit,
                    calculation_status=calc_status,
                    match_outcome=decision.outcome.value,
                    candidate_factor_ids=decision.candidates,
                    warnings=warnings,
                    is_manual_factor_override=is_manual_override,
                    override_reason=rec.manual_factor_reason if is_manual_override else None,
                    evidence_file_id=rec.file_id,
                    source_locator=rec.source_locator,
                    normalization_rule_id=norm_rule_id,
                    calc_engine_version=CALC_ENGINE_VERSION,
                )
            )
            db.add(
                CalculationLog(
                    id=uuid.uuid4(),
                    org_id=org_id,
                    run_id=run.id,
                    activity_record_id=rec.id,
                    level="WARNING" if decision.outcome in (FactorMatchOutcome.MISSING_FACTOR, FactorMatchOutcome.AMBIGUOUS_FACTOR) else "ERROR",
                    match_outcome=decision.outcome.value,
                    formula_version=CALC_ENGINE_VERSION,
                    message="; ".join(decision.reasons) or decision.outcome.value,
                    details={"candidates": decision.candidates, "context": decision.diagnostics},
                )
            )
            continue

        # ── MATCHED: Execute deterministic Python Decimal math ────
        factor: EmissionFactor = decision.matched_factor  # type: ignore[assignment]
        parsed_unit = decision.parsed_unit
        assert parsed_unit is not None

        act_qty = Decimal(rec.normalised_value)
        act_unit = rec.normalised_unit
        factor_val = Decimal(factor.value)

        try:
            # Convert activity_quantity to factor denominator unit if needed (e.g. litres -> kL)
            if act_unit.lower() != parsed_unit.denominator_unit.lower():
                conv_res = norm_engine.normalize(
                    quantity=act_qty,
                    unit=act_unit,
                    target_unit=parsed_unit.denominator_unit,
                )
                effective_act_qty = conv_res.normalized_quantity
                effective_act_unit = conv_res.normalized_unit
                denom_formula_note = f"[converted {format_decimal_exact(act_qty)} {act_unit} -> {format_decimal_exact(effective_act_qty)} {effective_act_unit} via {conv_res.rule_id}] "
            else:
                effective_act_qty = act_qty
                effective_act_unit = act_unit
                denom_formula_note = ""
        except UnitConversionError as uce:
            error_count += 1
            db.add(
                CalculationResult(
                    id=uuid.uuid4(),
                    org_id=org_id,
                    period_id=period_id or rec.period_id,
                    run_id=run.id,
                    activity_record_id=rec.id,
                    emission_factor_id=factor.id,
                    factor_set_id=factor.factor_set_id,
                    factor_version=factor.version,
                    activity_quantity=act_qty,
                    activity_unit=act_unit,
                    calculation_status=CalculationResultStatus.INCOMPATIBLE_UNIT.value,
                    match_outcome=FactorMatchOutcome.INCOMPATIBLE_UNIT.value,
                    warnings=[uce.message],
                    evidence_file_id=rec.file_id,
                    source_locator=rec.source_locator,
                    normalization_rule_id=norm_rule_id,
                    calc_engine_version=CALC_ENGINE_VERSION,
                )
            )
            continue

        # Compute emissions in kg of the factor's specified gas (CO2e / CO2 / CH4 / N2O)
        # Never re-apply GWP if already kg CO2e! Never invent GWP for CH4/N2O!
        unrounded_emissions = (
            effective_act_qty * factor_val * parsed_unit.numerator_to_kg_factor
        )
        rounded_emissions = round_6dp(unrounded_emissions)
        emissions_t_co2e = round_6dp(unrounded_emissions / Decimal("1000"))

        if parsed_unit.is_co2e:
            result_unit = "kg CO2e"
            gas_breakdown = {"CO2e_kg": format_decimal_exact(unrounded_emissions)}
        elif parsed_unit.gas_type == "CO2":
            result_unit = "kg CO2"
            gas_breakdown = {"CO2_kg": format_decimal_exact(unrounded_emissions)}
            warnings.append("Factor is expressed in kg CO2 (not CO2e); CH4 and N2O not included unless separately factored.")
        else:
            result_unit = f"kg {parsed_unit.gas_type}"
            gas_breakdown = {f"{parsed_unit.gas_type}_kg": format_decimal_exact(unrounded_emissions)}
            warnings.append(
                f"Gas-specific factor ({result_unit}) preserved without invented GWP conversion to CO2e."
            )

        num_scale_note = (
            f" * {format_decimal_exact(parsed_unit.numerator_to_kg_factor)} kg/{parsed_unit.numerator_mass_unit}"
            if parsed_unit.numerator_to_kg_factor != Decimal("1")
            else ""
        )
        formula = (
            f"{denom_formula_note}"
            f"{format_decimal_exact(effective_act_qty)} {effective_act_unit} * "
            f"{format_decimal_exact(factor_val)} {factor.factor_unit}"
            f"{num_scale_note} = {format_decimal_exact(unrounded_emissions)} {result_unit}"
        )

        # Aggregate into CO2e totals only when unit is CO2e or CO2
        if parsed_unit.is_co2e or parsed_unit.gas_type == "CO2":
            total_kg += unrounded_emissions
            if str(factor.scope) == "1":
                scope1_kg += unrounded_emissions
            elif str(factor.scope) == "2":
                scope2_kg += unrounded_emissions
            elif str(factor.scope) == "3":
                scope3_kg += unrounded_emissions

        matched_count += 1
        db.add(
            CalculationResult(
                id=uuid.uuid4(),
                org_id=org_id,
                period_id=period_id or rec.period_id,
                run_id=run.id,
                activity_record_id=rec.id,
                emission_factor_id=factor.id,
                factor_set_id=factor.factor_set_id,
                factor_version=factor.version,
                factor_name=factor.factor_name,
                factor_source=f"{factor.source_name}" + (f" ({factor.source_reference})" if factor.source_reference else ""),
                activity_quantity=effective_act_qty,
                activity_unit=effective_act_unit,
                emission_factor_value=factor_val,
                emission_factor_unit=factor.factor_unit,
                formula=formula[:500],
                unrounded_emissions=unrounded_emissions,
                rounded_emissions=rounded_emissions,
                emissions_t_co2e=emissions_t_co2e,
                result_unit=result_unit,
                scope=str(factor.scope),
                calculation_status=CalculationResultStatus.CALCULATED.value,
                match_outcome=FactorMatchOutcome.MATCHED.value,
                warnings=warnings,
                gas_breakdown=gas_breakdown,
                is_manual_factor_override=is_manual_override,
                override_reason=rec.manual_factor_reason if is_manual_override else None,
                is_stale=False,
                evidence_file_id=rec.file_id,
                source_locator=rec.source_locator,
                normalization_rule_id=norm_rule_id,
                calc_engine_version=CALC_ENGINE_VERSION,
            )
        )
        db.add(
            CalculationLog(
                id=uuid.uuid4(),
                org_id=org_id,
                run_id=run.id,
                activity_record_id=rec.id,
                emission_factor_id=factor.id,
                level="INFO",
                match_outcome=FactorMatchOutcome.MATCHED.value,
                formula_version=CALC_ENGINE_VERSION,
                message=f"Calculated using factor '{factor.factor_id}' v{factor.version}: {formula}",
                details={"factor_set_id": str(factor.factor_set_id) if factor.factor_set_id else None},
            )
        )

    run.total_records_processed = len(activities)
    run.matched_count = matched_count
    run.missing_count = missing_count
    run.ambiguous_count = ambiguous_count
    run.error_count = error_count
    run.total_emissions_kg_co2e = round_6dp(total_kg)
    run.total_emissions_t_co2e = round_6dp(total_kg / Decimal("1000"))
    run.scope1_kg_co2e = round_6dp(scope1_kg)
    run.scope2_kg_co2e = round_6dp(scope2_kg)
    run.scope3_kg_co2e = round_6dp(scope3_kg)
    run.completed_at = utc_now()

    if missing_count > 0 or ambiguous_count > 0 or error_count > 0:
        run.status = CalculationRunStatus.COMPLETED_WITH_WARNINGS.value
    else:
        run.status = CalculationRunStatus.COMPLETED.value

    db.add(
        AuditEvent(
            id=uuid.uuid4(),
            org_id=org_id,
            user_id=triggered_by,
            action="calculation.run",
            entity_type="calculation_run",
            entity_id=str(run.id),
            new_values={
                "status": run.status,
                "matched_count": matched_count,
                "missing_count": missing_count,
                "ambiguous_count": ambiguous_count,
                "error_count": error_count,
                "total_emissions_kg_co2e": str(run.total_emissions_kg_co2e),
            },
        )
    )
    db.commit()
    db.refresh(run)
    return run


def mark_calculations_stale_for_activity(
    db: Session,
    activity_record_id: UUID,
    reason: str,
) -> int:
    """
    Mark existing calculation results referencing `activity_record_id` as stale,
    and update their parent calculation runs to 'stale' without deleting history.
    """
    affected_results = db.execute(
        select(CalculationResult).where(
            CalculationResult.activity_record_id == activity_record_id,
            CalculationResult.is_stale == False,  # noqa: E712
        )
    ).scalars().all()

    if not affected_results:
        return 0

    run_ids = set()
    for res in affected_results:
        res.is_stale = True
        res.stale_reason = reason
        run_ids.add(res.run_id)

    if run_ids:
        runs = db.execute(
            select(CalculationRun).where(CalculationRun.id.in_(list(run_ids)))
        ).scalars().all()
        for r in runs:
            r.status = CalculationRunStatus.STALE.value

    return len(affected_results)

"""
CarbonLedger AI — Deterministic Emission Factor Matcher
=======================================================
Matches verified activity records to approved emission factors using:
- Activity type
- Normalized unit compatibility (dimension & registry resolution)
- Geography
- Reporting year
- Scope
- Approval status (must be 'approved')
- Effective date boundaries

Never silently selects the first factor on ambiguous matches.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Any, Dict, List, Optional
from uuid import UUID

from sqlalchemy import or_, select
from sqlalchemy.orm import Session, joinedload

from app.core.exceptions import UnitConversionError
from app.models.enums import (
    FactorMatchOutcome,
    FactorOwnershipScope,
    FactorSetStatus,
)
from app.models.evidence import ActivityRecord
from app.models.factor import EmissionFactor, EmissionFactorSet
from app.models.organization import Facility, Organization
from app.models.reporting_period import ReportingPeriod
from app.services.factor_registry import ParsedFactorUnit, parse_factor_unit
from app.services.normalization import UnitConversionRegistry, get_normalization_engine

GEOGRAPHY_ALIASES: Dict[str, str] = {
    "in": "IN",
    "india": "IN",
    "ind": "IN",
    "uk": "GB",
    "gb": "GB",
    "united kingdom": "GB",
    "great britain": "GB",
    "us": "US",
    "usa": "US",
    "united states": "US",
    "united states of america": "US",
    "global": "GLOBAL",
    "world": "GLOBAL",
}


def normalize_geography(geo: Optional[str]) -> str:
    if not geo:
        return ""
    tok = geo.strip().lower()
    return GEOGRAPHY_ALIASES.get(tok, geo.strip().upper())


def _normalize_scope_token(scope: Optional[str]) -> str:
    if not scope:
        return ""
    tok = str(scope).strip().lower().replace("-", "_").replace(" ", "_")
    mapping = {
        "1": "1",
        "scope_1": "1",
        "scope1": "1",
        "2": "2",
        "scope_2": "2",
        "scope2": "2",
        "3": "3",
        "scope_3": "3",
        "scope3": "3",
    }
    return mapping.get(tok, tok)


def serialize_factor_candidate(factor: EmissionFactor) -> Dict[str, Any]:
    return {
        "id": str(factor.id),
        "factor_set_id": str(factor.factor_set_id) if factor.factor_set_id else None,
        "factor_id": factor.factor_id,
        "factor_name": factor.factor_name,
        "activity_type": factor.activity_type,
        "activity_unit": factor.activity_unit,
        "factor_value": str(factor.value),
        "factor_unit": factor.factor_unit,
        "gas_type": factor.gas_type,
        "scope": factor.scope,
        "geography": factor.geography,
        "applicable_year": factor.applicable_year,
        "effective_from": factor.effective_from.isoformat() if factor.effective_from else None,
        "effective_to": factor.effective_to.isoformat() if factor.effective_to else None,
        "source_name": factor.source_name,
        "source_reference": factor.source_reference or factor.source_ref,
        "version": factor.version,
        "approval_status": factor.approval_status,
        "methodology": factor.methodology,
    }


@dataclass
class FactorMatchDecision:
    outcome: FactorMatchOutcome
    matched_factor: Optional[EmissionFactor] = None
    parsed_unit: Optional[ParsedFactorUnit] = None
    candidates: List[Dict[str, Any]] = field(default_factory=list)
    reasons: List[str] = field(default_factory=list)
    diagnostics: Dict[str, Any] = field(default_factory=dict)


def resolve_activity_context(
    db: Session,
    record: ActivityRecord,
    period: Optional[ReportingPeriod] = None,
) -> Dict[str, Any]:
    """Resolve effective geography, reporting year, reference date, and scope."""
    geo = record.geography
    if not geo and record.facility_id:
        fac = db.execute(select(Facility).where(Facility.id == record.facility_id)).scalar_one_or_none()
        if fac:
            geo = fac.country
    if not geo:
        org = db.execute(select(Organization).where(Organization.id == record.org_id)).scalar_one_or_none()
        if org:
            geo = org.country

    if period is None and record.period_id:
        period = db.execute(
            select(ReportingPeriod).where(ReportingPeriod.id == record.period_id)
        ).scalar_one_or_none()

    ref_date: Optional[date] = record.raw_date_start or record.raw_date_end
    if ref_date is None and period is not None:
        ref_date = period.start_date

    reporting_year: Optional[int] = None
    if period is not None:
        reporting_year = period.start_date.year
    elif ref_date is not None:
        reporting_year = ref_date.year

    return {
        "activity_type": (record.activity_type or record.evidence_type or "").strip().lower(),
        "activity_unit": record.normalised_unit or record.effective_unit,
        "geography": normalize_geography(geo),
        "reporting_year": reporting_year,
        "reference_date": ref_date,
        "reference_date_iso": ref_date.isoformat() if ref_date else None,
        "scope": record.scope.strip() if record.scope else None,
    }


def _evaluate_candidate_eligibility(
    factor: EmissionFactor,
    context: Dict[str, Any],
    registry: UnitConversionRegistry,
) -> Dict[str, Any]:
    """
    Evaluate single factor against activity context and return eligibility flags.
    """
    reasons: List[str] = []
    status_flags: List[str] = []

    # 1. Approval check (both factor and parent set if present)
    set_status = factor.factor_set.approval_status if factor.factor_set else factor.approval_status
    is_approved = (
        factor.approval_status == FactorSetStatus.APPROVED.value
        and set_status == FactorSetStatus.APPROVED.value
        and factor.is_active
    )
    if not is_approved:
        status_flags.append(FactorMatchOutcome.UNAPPROVED_FACTOR.value)
        reasons.append(
            f"Factor '{factor.factor_id}' (v{factor.version}) is '{factor.approval_status}' / set '{set_status}' (must be approved)."
        )

    # 2. Scope check (only when activity explicitly specifies scope)
    ctx_scope = _normalize_scope_token(context["scope"])
    fac_scope = _normalize_scope_token(factor.scope)
    if ctx_scope and ctx_scope != "unclassified" and fac_scope != ctx_scope:
        reasons.append(
            f"Scope mismatch on '{factor.factor_id}': factor is Scope {factor.scope}, activity requires Scope {context['scope']}."
        )

    # 3. Geography check
    act_geo = context["geography"]
    fac_geo = normalize_geography(factor.geography)
    geo_match = (act_geo == "" or fac_geo == act_geo)
    if not geo_match:
        reasons.append(
            f"Geography mismatch on '{factor.factor_id}': factor is '{factor.geography}', activity is '{act_geo}'."
        )

    # 4. Reporting year & effective date check
    act_year = context["reporting_year"]
    year_match = (act_year is None or factor.applicable_year == act_year)
    if not year_match:
        reasons.append(
            f"Reporting year mismatch on '{factor.factor_id}': factor is for {factor.applicable_year}, activity period is {act_year}."
        )

    ref_date: Optional[date] = context["reference_date"]
    date_expired = False
    if ref_date is not None:
        if factor.effective_from and ref_date < factor.effective_from:
            date_expired = True
            reasons.append(
                f"Factor '{factor.factor_id}' not yet effective on {ref_date} (effective_from={factor.effective_from})."
            )
        if factor.effective_to and ref_date > factor.effective_to:
            date_expired = True
            reasons.append(
                f"Factor '{factor.factor_id}' expired on {factor.effective_to} (activity date {ref_date})."
            )
    if date_expired:
        status_flags.append(FactorMatchOutcome.EXPIRED_FACTOR.value)

    # 5. Unit compatibility check
    parsed_unit: Optional[ParsedFactorUnit] = None
    unit_compatible = False
    act_unit = context["activity_unit"]
    try:
        parsed_unit = parse_factor_unit(factor.factor_unit, registry)
        if act_unit:
            act_rule = registry.resolve(act_unit)
            if act_rule.dimension == parsed_unit.denominator_dimension:
                unit_compatible = True
            else:
                status_flags.append(FactorMatchOutcome.INCOMPATIBLE_UNIT.value)
                reasons.append(
                    f"Unit dimension mismatch on '{factor.factor_id}': activity is '{act_unit}' ({act_rule.dimension}), "
                    f"factor denominator is '{parsed_unit.denominator_unit}' ({parsed_unit.denominator_dimension})."
                )
        else:
            status_flags.append(FactorMatchOutcome.INCOMPATIBLE_UNIT.value)
            reasons.append("Activity record has no normalized/effective unit.")
    except UnitConversionError as exc:
        status_flags.append(FactorMatchOutcome.INCOMPATIBLE_UNIT.value)
        reasons.append(exc.message)

    scope_match = (not ctx_scope or ctx_scope == "unclassified" or fac_scope == ctx_scope)
    fully_eligible = is_approved and scope_match and geo_match and year_match and (not date_expired) and unit_compatible

    return {
        "factor": factor,
        "parsed_unit": parsed_unit,
        "fully_eligible": fully_eligible,
        "is_approved": is_approved,
        "geo_match": geo_match,
        "year_match": year_match,
        "scope_match": scope_match,
        "date_expired": date_expired,
        "unit_compatible": unit_compatible,
        "status_flags": status_flags,
        "reasons": reasons,
    }


def match_emission_factor(
    db: Session,
    record: ActivityRecord,
    period: Optional[ReportingPeriod] = None,
    factor_set_id: Optional[UUID] = None,
    manual_factor_id: Optional[UUID] = None,
) -> FactorMatchDecision:
    """
    Deterministically match a single ActivityRecord to an approved EmissionFactor.
    Strictly scoped to `record.org_id` plus explicit `public_shared` factor sets.
    """
    registry = get_normalization_engine().registry
    context = resolve_activity_context(db, record, period)

    safe_diagnostics = {k: v for k, v in context.items() if k != "reference_date"}

    if not context["activity_type"]:
        return FactorMatchDecision(
            outcome=FactorMatchOutcome.MISSING_FACTOR,
            reasons=["Activity record has no activity_type."],
            diagnostics=safe_diagnostics,
        )

    # 1. Explicit manual factor selection (override / disambiguation)
    selected_manual_id = manual_factor_id or record.manual_factor_id
    if selected_manual_id is not None:
        manual_factor = db.execute(
            select(EmissionFactor)
            .options(joinedload(EmissionFactor.factor_set))
            .where(
                EmissionFactor.id == selected_manual_id,
                or_(
                    EmissionFactor.org_id == record.org_id,
                    EmissionFactor.ownership_scope == FactorOwnershipScope.PUBLIC_SHARED.value,
                ),
            )
        ).scalar_one_or_none()

        if not manual_factor:
            return FactorMatchDecision(
                outcome=FactorMatchOutcome.MISSING_FACTOR,
                reasons=[f"Manually selected factor '{selected_manual_id}' not found in authorized organization scope."],
                diagnostics=safe_diagnostics,
            )

        ev = _evaluate_candidate_eligibility(manual_factor, context, registry)
        if not ev["is_approved"]:
            return FactorMatchDecision(
                outcome=FactorMatchOutcome.UNAPPROVED_FACTOR,
                candidates=[serialize_factor_candidate(manual_factor)],
                reasons=ev["reasons"],
                diagnostics=safe_diagnostics,
            )
        if ev["date_expired"] or not ev["year_match"]:
            return FactorMatchDecision(
                outcome=FactorMatchOutcome.EXPIRED_FACTOR,
                candidates=[serialize_factor_candidate(manual_factor)],
                reasons=ev["reasons"],
                diagnostics=safe_diagnostics,
            )
        if not ev["unit_compatible"]:
            return FactorMatchDecision(
                outcome=FactorMatchOutcome.INCOMPATIBLE_UNIT,
                candidates=[serialize_factor_candidate(manual_factor)],
                reasons=ev["reasons"],
                diagnostics=safe_diagnostics,
            )
        if not ev["geo_match"] or not ev["scope_match"]:
            return FactorMatchDecision(
                outcome=FactorMatchOutcome.MISSING_FACTOR,
                candidates=[serialize_factor_candidate(manual_factor)],
                reasons=ev["reasons"],
                diagnostics=safe_diagnostics,
            )

        return FactorMatchDecision(
            outcome=FactorMatchOutcome.MATCHED,
            matched_factor=manual_factor,
            parsed_unit=ev["parsed_unit"],
            candidates=[serialize_factor_candidate(manual_factor)],
            reasons=["Matched via authorized manual factor selection."],
            diagnostics=safe_diagnostics,
        )

    # 2. Automated deterministic lookup within tenant org + public_shared
    stmt = (
        select(EmissionFactor)
        .options(joinedload(EmissionFactor.factor_set))
        .where(
            or_(
                EmissionFactor.org_id == record.org_id,
                EmissionFactor.ownership_scope == FactorOwnershipScope.PUBLIC_SHARED.value,
            )
        )
    )
    if factor_set_id is not None:
        stmt = stmt.where(EmissionFactor.factor_set_id == factor_set_id)

    all_org_factors = db.execute(stmt).scalars().all()
    type_matched = [
        f for f in all_org_factors
        if f.activity_type.strip().lower() == context["activity_type"]
    ]

    if not type_matched:
        return FactorMatchDecision(
            outcome=FactorMatchOutcome.MISSING_FACTOR,
            reasons=[
                f"No emission factor exists for activity_type='{context['activity_type']}'"
                + (f" in factor set '{factor_set_id}'." if factor_set_id else ".")
            ],
            diagnostics=safe_diagnostics,
        )

    evals = [_evaluate_candidate_eligibility(f, context, registry) for f in type_matched]
    eligible = [e for e in evals if e["fully_eligible"]]

    if len(eligible) == 1:
        winner = eligible[0]
        return FactorMatchDecision(
            outcome=FactorMatchOutcome.MATCHED,
            matched_factor=winner["factor"],
            parsed_unit=winner["parsed_unit"],
            candidates=[serialize_factor_candidate(winner["factor"])],
            reasons=["Matched unique approved emission factor."],
            diagnostics=safe_diagnostics,
        )

    if len(eligible) > 1:
        return FactorMatchDecision(
            outcome=FactorMatchOutcome.AMBIGUOUS_FACTOR,
            candidates=[serialize_factor_candidate(e["factor"]) for e in eligible],
            reasons=[
                f"Ambiguous match: {len(eligible)} approved factors match activity '{context['activity_type']}' "
                f"({context['geography']}, {context['reporting_year']}). Manual selection required."
            ],
            diagnostics=safe_diagnostics,
        )

    # 0 eligible factors -> return most specific diagnostic blocker
    # Only evaluate EXPIRED_FACTOR / UNAPPROVED_FACTOR / INCOMPATIBLE_UNIT on
    # factors that actually match geography, reporting year, and scope!
    contextual = [e for e in evals if e["geo_match"] and e["year_match"] and e["scope_match"]]

    safe_diagnostics = {k: v for k, v in context.items() if k != "reference_date"}

    for target_flag in (
        FactorMatchOutcome.EXPIRED_FACTOR,
        FactorMatchOutcome.UNAPPROVED_FACTOR,
        FactorMatchOutcome.INCOMPATIBLE_UNIT,
    ):
        flagged = [e for e in contextual if target_flag.value in e["status_flags"]]
        if flagged:
            reasons = []
            for e in flagged:
                reasons.extend(e["reasons"])
            return FactorMatchDecision(
                outcome=target_flag,
                candidates=[serialize_factor_candidate(e["factor"]) for e in flagged],
                reasons=list(dict.fromkeys(reasons)),
                diagnostics=safe_diagnostics,
            )

    all_reasons: List[str] = []
    for e in evals:
        all_reasons.extend(e["reasons"])
    return FactorMatchDecision(
        outcome=FactorMatchOutcome.MISSING_FACTOR,
        candidates=[serialize_factor_candidate(e["factor"]) for e in evals],
        reasons=list(dict.fromkeys(all_reasons)),
        diagnostics=safe_diagnostics,
    )

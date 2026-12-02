"""
CarbonLedger AI — Deterministic Scope 1 / 2 / 3 Classification Engine (Phase 9)
=================================================================================
Classifies activities strictly using multi-signal deterministic rules combining:
  - Activity type & category
  - Evidence type & provenance context
  - Ownership / operational / financial control context
  - Organization ReportingBoundarySetting
  - Linked EmissionFactor metadata & documented methodology
  - Analyst / Auditor review decisions

CRITICAL RULES:
  - NEVER classify using activity names alone.
  - NEVER let AI invent or silently assign a scope.
  - Return UNCLASSIFIED (NEEDS_REVIEW) whenever required signals are missing or conflicting.
  - Preserve historical classifications locked by FINALIZED worksheets.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple
from uuid import UUID

from sqlalchemy.orm import Session

from app.models.analytics import (
    ActivityScopeClassification,
    ReportingBoundarySetting,
    Scope3CategoryConfig,
    ScopeClassificationRule,
)
from app.models.audit import AuditEvent
from app.models.calculation import CalculationResult, WorksheetVersion
from app.models.enums import (
    ClassificationSource,
    ClassificationStatus,
    Scope3ApplicabilityStatus,
    ScopeLabel,
    WorksheetWorkflowStatus,
)
from app.models.evidence import ActivityRecord
from app.models.factor import EmissionFactor
from app.models.organization import ReportingBoundary, UserProfile
from app.models.reporting_period import ReportingPeriod

SCOPE_CLASSIFICATION_VERSION = "scope-cls-v1.0.0"
SCOPE3_TAXONOMY_VERSION = "ghg-scope3-v1.0"

GHG_SCOPE3_CATEGORIES: Dict[int, Dict[str, str]] = {
    1: {
        "name": "Purchased goods and services",
        "direction": "upstream",
        "description": "Extraction, production, and transportation of purchased goods/services.",
    },
    2: {
        "name": "Capital goods",
        "direction": "upstream",
        "description": "Final goods used to manufacture a product, provide a service, or store/sell merchandise.",
    },
    3: {
        "name": "Fuel- and energy-related activities (not in Scope 1 or 2)",
        "direction": "upstream",
        "description": "Upstream emissions of purchased fuels, purchased electricity, and T&D losses.",
    },
    4: {
        "name": "Upstream transportation and distribution",
        "direction": "upstream",
        "description": "Third-party transportation/distribution of purchased products and inbound logistics.",
    },
    5: {
        "name": "Waste generated in operations",
        "direction": "upstream",
        "description": "Third-party disposal and treatment of waste generated in owned/controlled operations.",
    },
    6: {
        "name": "Business travel",
        "direction": "upstream",
        "description": "Transportation of employees for business activities in non-owned vehicles (air, rail, taxi).",
    },
    7: {
        "name": "Employee commuting",
        "direction": "upstream",
        "description": "Transportation of employees between homes and worksites.",
    },
    8: {
        "name": "Upstream leased assets",
        "direction": "upstream",
        "description": "Operation of assets leased by the reporting company not included in Scope 1 or 2.",
    },
    9: {
        "name": "Downstream transportation and distribution",
        "direction": "downstream",
        "description": "Transportation and distribution of sold products in third-party vehicles.",
    },
    10: {
        "name": "Processing of sold products",
        "direction": "downstream",
        "description": "Processing of sold intermediate products by third parties.",
    },
    11: {
        "name": "Use of sold products",
        "direction": "downstream",
        "description": "End use of goods and services sold by the reporting company.",
    },
    12: {
        "name": "End-of-life treatment of sold products",
        "direction": "downstream",
        "description": "Waste disposal and treatment of products sold at the end of their life.",
    },
    13: {
        "name": "Downstream leased assets",
        "direction": "downstream",
        "description": "Operation of assets owned by the reporting company and leased to other entities.",
    },
    14: {
        "name": "Franchises",
        "direction": "downstream",
        "description": "Operation of franchises not included in Scope 1 or 2.",
    },
    15: {
        "name": "Investments",
        "direction": "downstream",
        "description": "Operation of investments (equity/debt/project finance) not included in Scope 1 or 2.",
    },
}

DIRECT_COMBUSTION_TYPES = {
    "diesel",
    "diesel_fuel",
    "stationary_combustion",
    "mobile_combustion",
    "natural_gas",
    "lpg",
    "petrol",
    "gasoline",
    "fuel_oil",
    "coal",
    "generator_fuel",
    "fleet_fuel",
    "refrigerant",
    "fugitive_emissions",
    "company_vehicle",
}

PURCHASED_ENERGY_TYPES = {
    "electricity",
    "grid_electricity",
    "purchased_electricity",
    "purchased_steam",
    "purchased_heating",
    "purchased_cooling",
    "steam",
    "district_heating",
    "district_cooling",
}

SCOPE3_ACTIVITY_CATEGORY_HINTS: Dict[str, int] = {
    "purchased_goods": 1,
    "purchased_services": 1,
    "supplier_declaration": 1,
    "capital_goods": 2,
    "machinery_purchase": 2,
    "fuel_energy_related": 3,
    "td_losses": 3,
    "well_to_tank": 3,
    "upstream_transport": 4,
    "freight_inbound": 4,
    "waste": 5,
    "waste_disposal": 5,
    "landfill": 5,
    "business_travel": 6,
    "air_travel": 6,
    "rail_travel": 6,
    "hotel_stay": 6,
    "employee_commuting": 7,
    "commuting": 7,
    "upstream_leased_assets": 8,
    "downstream_transport": 9,
    "freight_outbound": 9,
    "processing_sold_products": 10,
    "use_sold_products": 11,
    "eol_sold_products": 12,
    "downstream_leased_assets": 13,
    "franchises": 14,
    "investments": 15,
}

OWNED_CONTROL_VALUES = {
    "owned_controlled",
    "operational_control",
    "financial_control",
    "equity_share",
    "owned",
}
PURCHASED_ENERGY_CONTROL_VALUES = {
    "purchased_energy",
    "owned_controlled",
    "operational_control",
    "financial_control",
    "grid_purchased",
}
VALUE_CHAIN_CONTROL_VALUES = {
    "value_chain",
    "value_chain_upstream",
    "value_chain_downstream",
    "third_party",
    "leased_upstream",
    "leased_downstream",
    "franchise",
    "investment",
}


class ScopeClassificationError(Exception):
    """Base scope classification domain error."""


class ScopeClassificationLockError(ScopeClassificationError):
    """Raised when attempting to overwrite classifications locked by finalized reports (409)."""


class ScopeClassificationValidationError(ScopeClassificationError):
    """Raised on invalid scope/category payloads (422)."""


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def get_effective_boundary_setting(
    db: Session,
    org_id: UUID,
    period_id: Optional[UUID] = None,
) -> Optional[ReportingBoundarySetting]:
    """Return active period-specific boundary setting, falling back to org default."""
    if period_id is not None:
        period_setting = (
            db.query(ReportingBoundarySetting)
            .filter(
                ReportingBoundarySetting.org_id == org_id,
                ReportingBoundarySetting.reporting_period_id == period_id,
                ReportingBoundarySetting.is_active == True,  # noqa: E712
            )
            .order_by(ReportingBoundarySetting.updated_at.desc())
            .first()
        )
        if period_setting:
            return period_setting

    return (
        db.query(ReportingBoundarySetting)
        .filter(
            ReportingBoundarySetting.org_id == org_id,
            ReportingBoundarySetting.reporting_period_id.is_(None),
            ReportingBoundarySetting.is_active == True,  # noqa: E712
        )
        .order_by(ReportingBoundarySetting.updated_at.desc())
        .first()
    )


def _resolve_consolidation_approach(
    db: Session,
    org_id: UUID,
    period_id: Optional[UUID],
    boundary_setting: Optional[ReportingBoundarySetting],
) -> Optional[str]:
    if boundary_setting:
        return boundary_setting.consolidation_approach
    if period_id:
        period = db.get(ReportingPeriod, period_id)
        if period and period.boundary_id:
            rb = db.get(ReportingBoundary, period.boundary_id)
            if rb:
                return rb.consolidation_approach
    rb_default = (
        db.query(ReportingBoundary)
        .filter(ReportingBoundary.org_id == org_id)
        .order_by(ReportingBoundary.created_at.desc())
        .first()
    )
    return rb_default.consolidation_approach if rb_default else None


def _check_finalized_lock(
    db: Session,
    record: ActivityRecord,
) -> None:
    existing_locked = (
        db.query(ActivityScopeClassification)
        .filter(
            ActivityScopeClassification.org_id == record.org_id,
            ActivityScopeClassification.activity_record_id == record.id,
            ActivityScopeClassification.is_active == True,  # noqa: E712
            ActivityScopeClassification.is_locked == True,  # noqa: E712
        )
        .first()
    )
    if existing_locked:
        raise ScopeClassificationLockError(
            "Classification is locked by a finalized reporting period worksheet and cannot be overwritten."
        )

    if record.period_id:
        finalized_ws = (
            db.query(WorksheetVersion)
            .filter(
                WorksheetVersion.org_id == record.org_id,
                WorksheetVersion.period_id == record.period_id,
                WorksheetVersion.workflow_status == WorksheetWorkflowStatus.FINALIZED.value,
            )
            .first()
        )
        if finalized_ws:
            raise ScopeClassificationLockError(
                f"Reporting period is finalized in Worksheet v{finalized_ws.version_number}; "
                "historical scope classifications are immutable."
            )


def _resolve_linked_factor_and_result(
    db: Session,
    record: ActivityRecord,
    calculation_result_id: Optional[UUID] = None,
) -> Tuple[Optional[CalculationResult], Optional[EmissionFactor]]:
    calc_res: Optional[CalculationResult] = None
    if calculation_result_id:
        calc_res = (
            db.query(CalculationResult)
            .filter(
                CalculationResult.id == calculation_result_id,
                CalculationResult.org_id == record.org_id,
            )
            .first()
        )
    if calc_res is None:
        calc_res = (
            db.query(CalculationResult)
            .filter(
                CalculationResult.org_id == record.org_id,
                CalculationResult.activity_record_id == record.id,
            )
            .order_by(CalculationResult.created_at.desc())
            .first()
        )

    factor: Optional[EmissionFactor] = None
    factor_id = (
        calc_res.emission_factor_id
        if calc_res and calc_res.emission_factor_id
        else record.manual_factor_id
    )
    if factor_id:
        factor = db.get(EmissionFactor, factor_id)
    return calc_res, factor


def classify_activity_scope(
    db: Session,
    *,
    record: ActivityRecord,
    actor: Optional[UserProfile] = None,
    actor_role: Optional[str] = None,
    ownership_control: Optional[str] = None,
    activity_category: Optional[str] = None,
    methodology: Optional[str] = None,
    analyst_scope: Optional[str] = None,
    scope3_category_number: Optional[int] = None,
    calculation_result_id: Optional[UUID] = None,
    notes: Optional[str] = None,
    commit: bool = True,
) -> ActivityScopeClassification:
    """
    Deterministically classify an ActivityRecord into Scope 1, Scope 2, Scope 3 (+ Category 1-15),
    or UNCLASSIFIED if multi-signal proof is incomplete or conflicting.
    """
    _check_finalized_lock(db, record)

    boundary_setting = get_effective_boundary_setting(db, record.org_id, record.period_id)
    boundary_approach = _resolve_consolidation_approach(
        db, record.org_id, record.period_id, boundary_setting
    )
    calc_res, factor = _resolve_linked_factor_and_result(db, record, calculation_result_id)

    act_type = (activity_category or record.activity_type or "").strip().lower()
    ev_type = (record.evidence_type or "").strip().lower()
    own = (ownership_control or "").strip().lower() or None
    doc_method = (methodology or (factor.methodology if factor else None) or "").strip() or None
    factor_scope = (factor.scope if factor else None)
    existing_scope = (analyst_scope or record.scope or "").strip() or None

    if scope3_category_number is not None and scope3_category_number not in GHG_SCOPE3_CATEGORIES:
        raise ScopeClassificationValidationError(
            f"Invalid GHG Protocol Scope 3 category number {scope3_category_number}. Allowed: 1..15."
        )

    rationale_steps: List[str] = []
    missing_signals: List[str] = []

    resolved_scope: str = ScopeLabel.UNCLASSIFIED.value
    resolved_cat_num: Optional[int] = None
    resolved_cat_name: Optional[str] = None
    resolved_status: str = ClassificationStatus.UNCLASSIFIED.value
    resolved_source: str = ClassificationSource.DETERMINISTIC_RULE.value
    matched_rule_id: Optional[UUID] = None
    matched_rule_code: str = "UNCLASSIFIED"
    matched_version: str = SCOPE_CLASSIFICATION_VERSION

    # 1. Explicit custom organizational rules evaluated first (by priority)
    custom_rules = (
        db.query(ScopeClassificationRule)
        .filter(
            (ScopeClassificationRule.org_id == record.org_id)
            | (ScopeClassificationRule.org_id.is_(None)),
            ScopeClassificationRule.is_active == True,  # noqa: E712
        )
        .order_by(ScopeClassificationRule.priority.asc())
        .all()
    )

    rule_matched = False
    for rule in custom_rules:
        act_match = rule.activity_type_pattern == "*" or rule.activity_type_pattern.lower() == act_type
        ev_match = (
            not rule.evidence_type_pattern
            or rule.evidence_type_pattern.lower() == ev_type
        )
        own_match = (
            not rule.ownership_control
            or (own is not None and rule.ownership_control.lower() == own)
        )
        approach_match = (
            not rule.consolidation_approach
            or (boundary_approach and rule.consolidation_approach.lower() == boundary_approach.lower())
        )
        meth_match = (
            not rule.methodology_pattern
            or (doc_method and rule.methodology_pattern.lower() in doc_method.lower())
        )
        if act_match and ev_match and own_match and approach_match and meth_match:
            resolved_scope = rule.target_scope
            resolved_cat_num = rule.scope3_category_number
            if resolved_cat_num and resolved_cat_num in GHG_SCOPE3_CATEGORIES:
                resolved_cat_name = GHG_SCOPE3_CATEGORIES[resolved_cat_num]["name"]
            matched_rule_id = rule.id
            matched_rule_code = rule.rule_code
            matched_version = rule.rule_version
            resolved_status = ClassificationStatus.CLASSIFIED.value
            resolved_source = ClassificationSource.DETERMINISTIC_RULE.value
            rationale_steps.append(
                f"Matched configured rule '{rule.rule_code}' v{rule.rule_version}."
            )
            rule_matched = True
            break

    # 2. Multi-signal deterministic GHG Protocol engine (never activity name alone)
    if not rule_matched:
        if not act_type:
            missing_signals.append("activity_type / activity_category is missing.")

        if own is None:
            missing_signals.append(
                "ownership_control context is missing (e.g. owned_controlled, purchased_energy, value_chain)."
            )

        if not boundary_approach and not boundary_setting:
            missing_signals.append("organizational reporting_boundary setting is not configured.")

        if not doc_method and not factor:
            missing_signals.append("documented methodology or emission factor metadata is missing.")

        # Check analyst-explicit Scope override WITH ownership & boundary proof
        if analyst_scope in (ScopeLabel.SCOPE_1.value, ScopeLabel.SCOPE_2.value, ScopeLabel.SCOPE_3.value):
            if analyst_scope == ScopeLabel.SCOPE_3.value and scope3_category_number is None and act_type not in SCOPE3_ACTIVITY_CATEGORY_HINTS:
                missing_signals.append(
                    "Scope 3 requires a GHG Protocol category number (1..15) or recognized Scope 3 activity category."
                )
            elif own is not None or boundary_approach is not None or doc_method is not None:
                resolved_scope = analyst_scope
                resolved_source = ClassificationSource.ANALYST_MANUAL.value
                resolved_status = ClassificationStatus.CLASSIFIED.value
                matched_rule_code = f"ANALYST_{analyst_scope.upper()}"
                rationale_steps.append(
                    f"Analyst classification '{analyst_scope}' verified alongside context "
                    f"(ownership={own or 'boundary_only'}, boundary={boundary_approach or 'default'}, methodology={doc_method or 'documented'})."
                )
                if resolved_scope == ScopeLabel.SCOPE_3.value:
                    cat_num = scope3_category_number or SCOPE3_ACTIVITY_CATEGORY_HINTS.get(act_type)
                    if cat_num:
                        resolved_cat_num = cat_num
                        resolved_cat_name = GHG_SCOPE3_CATEGORIES[cat_num]["name"]

        # Otherwise run strict multi-signal rules when required signals exist
        elif act_type and own is not None and (boundary_approach or doc_method or factor):
            # Conflict detection: factor metadata scope vs ownership/control
            factor_conflict = False
            if factor_scope == ScopeLabel.SCOPE_3.value and own in OWNED_CONTROL_VALUES and act_type in DIRECT_COMBUSTION_TYPES:
                factor_conflict = True
                missing_signals.append(
                    f"Conflict: factor '{factor.factor_id}' is scope_3 while ownership_control='{own}' indicates Scope 1."
                )
            elif factor_scope == ScopeLabel.SCOPE_1.value and own in VALUE_CHAIN_CONTROL_VALUES:
                factor_conflict = True
                missing_signals.append(
                    f"Conflict: factor '{factor.factor_id}' is scope_1 while ownership_control='{own}' indicates Scope 3 value chain."
                )

            if not factor_conflict:
                # Scope 1: Direct owned/controlled sources within boundary
                if (
                    act_type in DIRECT_COMBUSTION_TYPES
                    and own in OWNED_CONTROL_VALUES
                    and (boundary_setting is None or boundary_setting.include_scope1)
                    and (factor_scope is None or factor_scope == ScopeLabel.SCOPE_1.value)
                ):
                    resolved_scope = ScopeLabel.SCOPE_1.value
                    resolved_status = ClassificationStatus.CLASSIFIED.value
                    resolved_source = (
                        ClassificationSource.FACTOR_METADATA.value
                        if factor_scope == ScopeLabel.SCOPE_1.value
                        else ClassificationSource.DETERMINISTIC_RULE.value
                    )
                    matched_rule_code = "RULE_SCOPE1_DIRECT_OWNED"
                    rationale_steps.append(
                        f"Classified as Scope 1: direct combustion/fugitive source '{act_type}', "
                        f"ownership_control='{own}', boundary='{boundary_approach or 'operational_control'}', "
                        f"methodology='{doc_method or 'GHG Protocol Direct'}'."
                    )

                # Scope 2: Purchased electricity/steam/heating/cooling consumed by org
                elif (
                    act_type in PURCHASED_ENERGY_TYPES
                    and own in PURCHASED_ENERGY_CONTROL_VALUES
                    and (boundary_setting is None or boundary_setting.include_scope2)
                    and (factor_scope is None or factor_scope == ScopeLabel.SCOPE_2.value)
                ):
                    resolved_scope = ScopeLabel.SCOPE_2.value
                    resolved_status = ClassificationStatus.CLASSIFIED.value
                    resolved_source = (
                        ClassificationSource.FACTOR_METADATA.value
                        if factor_scope == ScopeLabel.SCOPE_2.value
                        else ClassificationSource.DETERMINISTIC_RULE.value
                    )
                    matched_rule_code = "RULE_SCOPE2_PURCHASED_ENERGY"
                    rationale_steps.append(
                        f"Classified as Scope 2: purchased energy '{act_type}', "
                        f"ownership_control='{own}', boundary='{boundary_approach or 'operational_control'}', "
                        f"methodology='{doc_method or 'Location/Market-based'}'."
                    )

                # Scope 3: Value-chain / third-party / leased / Category 1-15
                elif (
                    own in VALUE_CHAIN_CONTROL_VALUES
                    or act_type in SCOPE3_ACTIVITY_CATEGORY_HINTS
                    or factor_scope == ScopeLabel.SCOPE_3.value
                ) and (boundary_setting is None or boundary_setting.include_scope3):
                    cat_num = scope3_category_number or SCOPE3_ACTIVITY_CATEGORY_HINTS.get(act_type)
                    if cat_num is None and own == "leased_upstream":
                        cat_num = 8
                    elif cat_num is None and own == "leased_downstream":
                        cat_num = 13
                    elif cat_num is None and own == "franchise":
                        cat_num = 14
                    elif cat_num is None and own == "investment":
                        cat_num = 15

                    if cat_num is None:
                        missing_signals.append(
                            "Scope 3 indirect activity requires explicit GHG Protocol category (1–15)."
                        )
                    else:
                        resolved_scope = ScopeLabel.SCOPE_3.value
                        resolved_cat_num = cat_num
                        resolved_cat_name = GHG_SCOPE3_CATEGORIES[cat_num]["name"]
                        resolved_status = ClassificationStatus.CLASSIFIED.value
                        resolved_source = (
                            ClassificationSource.FACTOR_METADATA.value
                            if factor_scope == ScopeLabel.SCOPE_3.value
                            else ClassificationSource.DETERMINISTIC_RULE.value
                        )
                        matched_rule_code = f"RULE_SCOPE3_CAT_{cat_num:02d}"
                        rationale_steps.append(
                            f"Classified as Scope 3 Category {cat_num} ({resolved_cat_name}) from "
                            f"activity='{act_type}', ownership_control='{own}', "
                            f"methodology='{doc_method or 'GHG Protocol Scope 3'}'."
                        )
                else:
                    missing_signals.append(
                        f"No deterministic rule aligned activity='{act_type}', ownership='{own}', "
                        f"factor_scope='{factor_scope}', and boundary settings."
                    )

        # Fallback: do NOT classify by activity name alone
        if resolved_scope == ScopeLabel.UNCLASSIFIED.value:
            resolved_status = ClassificationStatus.NEEDS_REVIEW.value if missing_signals else ClassificationStatus.UNCLASSIFIED.value
            matched_rule_code = "UNCLASSIFIED_NEEDS_REVIEW"
            rationale_steps.append(
                "Returned UNCLASSIFIED: deterministic classification requires multi-signal proof "
                "(activity context, ownership/control, reporting boundary, and methodology/factor) rather than activity name alone."
            )

    # Deactivate prior unlocked classifications for this activity
    prior_active = (
        db.query(ActivityScopeClassification)
        .filter(
            ActivityScopeClassification.org_id == record.org_id,
            ActivityScopeClassification.activity_record_id == record.id,
            ActivityScopeClassification.is_active == True,  # noqa: E712
        )
        .all()
    )
    for old in prior_active:
        old.is_active = False

    now = _utc_now()
    cls_row = ActivityScopeClassification(
        id=uuid.uuid4(),
        org_id=record.org_id,
        activity_record_id=record.id,
        calculation_result_id=calc_res.id if calc_res else calculation_result_id,
        reporting_period_id=record.period_id,
        scope=resolved_scope,
        scope3_category_number=resolved_cat_num,
        scope3_category_name=resolved_cat_name,
        rule_id=matched_rule_id,
        rule_code=matched_rule_code,
        classification_version=matched_version,
        classification_status=resolved_status,
        classification_source=resolved_source,
        ownership_control=own,
        boundary_approach=boundary_approach,
        rationale={
            "steps": rationale_steps,
            "missing_signals": missing_signals,
            "signals_evaluated": {
                "activity_type": act_type or None,
                "evidence_type": ev_type or None,
                "ownership_control": own,
                "boundary_approach": boundary_approach,
                "factor_scope": factor_scope,
                "methodology": doc_method,
                "existing_analyst_scope": existing_scope,
            },
            "notes": notes,
        },
        reviewer_id=actor.id if (actor and analyst_scope) else None,
        reviewed_at=now if (actor and analyst_scope) else None,
        review_comments=notes,
        is_active=True,
        is_locked=False,
        created_at=now,
        updated_at=now,
    )
    db.add(cls_row)

    # Sync ActivityRecord.scope only when deterministically classified (or set UNCLASSIFIED cleanly)
    record.scope = resolved_scope

    db.add(
        AuditEvent(
            id=uuid.uuid4(),
            org_id=record.org_id,
            user_id=actor.id if actor else None,
            action="activity.classify_scope",
            entity_type="activity_scope_classification",
            entity_id=str(cls_row.id),
            new_values={
                "activity_record_id": str(record.id),
                "scope": resolved_scope,
                "scope3_category_number": resolved_cat_num,
                "status": resolved_status,
                "rule_code": matched_rule_code,
                "actor_role": actor_role,
            },
        )
    )

    if commit:
        db.commit()
        db.refresh(cls_row)
    else:
        db.flush()

    return cls_row


def review_activity_scope_classification(
    db: Session,
    *,
    record: ActivityRecord,
    actor: UserProfile,
    actor_role: str,
    decision: str,
    review_comments: str,
    override_scope: Optional[str] = None,
    scope3_category_number: Optional[int] = None,
) -> ActivityScopeClassification:
    """Auditor/Admin review, approval, rejection, or override of an activity's scope classification."""
    _check_finalized_lock(db, record)

    comment = (review_comments or "").strip()
    if not comment:
        raise ScopeClassificationValidationError("review_comments are required for classification review.")

    if scope3_category_number is not None and scope3_category_number not in GHG_SCOPE3_CATEGORIES:
        raise ScopeClassificationValidationError(
            f"Invalid Scope 3 category number {scope3_category_number}. Allowed: 1..15."
        )

    active = (
        db.query(ActivityScopeClassification)
        .filter(
            ActivityScopeClassification.org_id == record.org_id,
            ActivityScopeClassification.activity_record_id == record.id,
            ActivityScopeClassification.is_active == True,  # noqa: E712
        )
        .order_by(ActivityScopeClassification.created_at.desc())
        .first()
    )
    if active is None:
        active = classify_activity_scope(db, record=record, actor=actor, actor_role=actor_role, commit=False)

    now = _utc_now()
    decision_upper = decision.strip().upper()
    if decision_upper not in ("APPROVE", "REJECT", "OVERRIDE"):
        raise ScopeClassificationValidationError("decision must be APPROVE, REJECT, or OVERRIDE.")

    prev_scope = active.scope
    prev_status = active.classification_status

    if decision_upper == "APPROVE":
        if active.scope == ScopeLabel.UNCLASSIFIED.value:
            raise ScopeClassificationValidationError(
                "Cannot approve an UNCLASSIFIED record without supplying an override_scope."
            )
        active.classification_status = ClassificationStatus.REVIEWED_APPROVED.value
    elif decision_upper == "REJECT":
        active.classification_status = ClassificationStatus.REJECTED.value
        active.scope = ScopeLabel.UNCLASSIFIED.value
        active.scope3_category_number = None
        active.scope3_category_name = None
        record.scope = ScopeLabel.UNCLASSIFIED.value
    else:
        if override_scope not in (ScopeLabel.SCOPE_1.value, ScopeLabel.SCOPE_2.value, ScopeLabel.SCOPE_3.value):
            raise ScopeClassificationValidationError(
                "override_scope must be scope_1, scope_2, or scope_3 when overriding."
            )
        if override_scope == ScopeLabel.SCOPE_3.value and not scope3_category_number:
            raise ScopeClassificationValidationError(
                "scope3_category_number (1..15) is required when overriding to scope_3."
            )
        active.scope = override_scope
        active.classification_source = ClassificationSource.AUDITOR_OVERRIDE.value
        active.classification_status = ClassificationStatus.REVIEWED_APPROVED.value
        active.rule_code = f"AUDITOR_OVERRIDE_{override_scope.upper()}"
        if override_scope == ScopeLabel.SCOPE_3.value and scope3_category_number:
            active.scope3_category_number = scope3_category_number
            active.scope3_category_name = GHG_SCOPE3_CATEGORIES[scope3_category_number]["name"]
        else:
            active.scope3_category_number = None
            active.scope3_category_name = None
        record.scope = override_scope

    active.reviewer_id = actor.id
    active.reviewed_at = now
    active.review_comments = comment
    active.updated_at = now

    db.add(
        AuditEvent(
            id=uuid.uuid4(),
            org_id=record.org_id,
            user_id=actor.id,
            action=f"activity.classification_{decision_upper.lower()}",
            entity_type="activity_scope_classification",
            entity_id=str(active.id),
            old_values={"scope": prev_scope, "status": prev_status},
            new_values={
                "scope": active.scope,
                "status": active.classification_status,
                "scope3_category_number": active.scope3_category_number,
                "review_comments": comment,
                "actor_role": actor_role,
            },
        )
    )
    db.commit()
    db.refresh(active)
    return active


def list_scope3_category_statuses(
    db: Session,
    *,
    org_id: UUID,
    reporting_period_id: Optional[UUID] = None,
) -> List[Dict[str, Any]]:
    """Return all 15 GHG Protocol Scope 3 categories merged with org/period applicability configs."""
    configs_query = db.query(Scope3CategoryConfig).filter(Scope3CategoryConfig.org_id == org_id)
    if reporting_period_id is not None:
        configs_query = configs_query.filter(
            (Scope3CategoryConfig.reporting_period_id == reporting_period_id)
            | (Scope3CategoryConfig.reporting_period_id.is_(None))
        )
    else:
        configs_query = configs_query.filter(Scope3CategoryConfig.reporting_period_id.is_(None))

    configs = configs_query.all()
    by_cat: Dict[int, Scope3CategoryConfig] = {}
    for cfg in configs:
        # Prefer period-specific config over org-wide default
        if cfg.category_number not in by_cat or cfg.reporting_period_id is not None:
            by_cat[cfg.category_number] = cfg

    out: List[Dict[str, Any]] = []
    for num in range(1, 16):
        meta = GHG_SCOPE3_CATEGORIES[num]
        cfg = by_cat.get(num)
        out.append(
            {
                "category_number": num,
                "category_name": meta["name"],
                "direction": meta["direction"],
                "description": meta["description"],
                "applicability_status": cfg.applicability_status if cfg else Scope3ApplicabilityStatus.NOT_ASSESSED.value,
                "justification": cfg.justification if cfg else None,
                "methodology": cfg.methodology if cfg else None,
                "classification_version": cfg.classification_version if cfg else SCOPE3_TAXONOMY_VERSION,
                "reporting_period_id": cfg.reporting_period_id if cfg else reporting_period_id,
                "updated_at": cfg.updated_at if cfg else None,
            }
        )
    return out


def upsert_scope3_category_status(
    db: Session,
    *,
    org_id: UUID,
    reporting_period_id: Optional[UUID],
    category_number: int,
    applicability_status: Scope3ApplicabilityStatus,
    justification: Optional[str],
    methodology: Optional[str],
    actor: UserProfile,
) -> Scope3CategoryConfig:
    if category_number not in GHG_SCOPE3_CATEGORIES:
        raise ScopeClassificationValidationError(f"Invalid Scope 3 category {category_number}. Allowed: 1..15.")
    if applicability_status == Scope3ApplicabilityStatus.NOT_APPLICABLE and not (justification or "").strip():
        raise ScopeClassificationValidationError(
            "Marking a Scope 3 category NOT_APPLICABLE requires a documented justification."
        )

    existing = (
        db.query(Scope3CategoryConfig)
        .filter(
            Scope3CategoryConfig.org_id == org_id,
            Scope3CategoryConfig.reporting_period_id == reporting_period_id,
            Scope3CategoryConfig.category_number == category_number,
        )
        .first()
    )
    now = _utc_now()
    if existing is None:
        existing = Scope3CategoryConfig(
            id=uuid.uuid4(),
            org_id=org_id,
            reporting_period_id=reporting_period_id,
            category_number=category_number,
            category_name=GHG_SCOPE3_CATEGORIES[category_number]["name"],
            applicability_status=applicability_status.value,
            justification=(justification or "").strip() or None,
            methodology=(methodology or "").strip() or None,
            classification_version=SCOPE3_TAXONOMY_VERSION,
            updated_by=actor.id,
            created_at=now,
            updated_at=now,
        )
        db.add(existing)
    else:
        existing.applicability_status = applicability_status.value
        existing.justification = (justification or "").strip() or None
        existing.methodology = (methodology or "").strip() or None
        existing.updated_by = actor.id
        existing.updated_at = now

    db.add(
        AuditEvent(
            id=uuid.uuid4(),
            org_id=org_id,
            user_id=actor.id,
            action="scope3.category_status_update",
            entity_type="scope3_category",
            entity_id=f"{category_number}",
            new_values={
                "category_number": category_number,
                "applicability_status": applicability_status.value,
                "justification": existing.justification,
                "methodology": existing.methodology,
            },
        )
    )
    db.commit()
    db.refresh(existing)
    return existing


def lock_classifications_for_finalized_period(
    db: Session,
    *,
    org_id: UUID,
    period_id: UUID,
) -> int:
    """Lock active scope classifications once a period worksheet is finalized."""
    rows = (
        db.query(ActivityScopeClassification)
        .filter(
            ActivityScopeClassification.org_id == org_id,
            ActivityScopeClassification.reporting_period_id == period_id,
            ActivityScopeClassification.is_active == True,  # noqa: E712
            ActivityScopeClassification.is_locked == False,  # noqa: E712
        )
        .all()
    )
    for row in rows:
        row.is_locked = True
    return len(rows)

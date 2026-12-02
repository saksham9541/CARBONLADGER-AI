"""
CarbonLedger AI — Phase 9 Scope Classification & Carbon Analytics Models
========================================================================
Deterministic Scope 1/2/3 classifications, GHG Protocol Scope 3 Category (1-15)
tracking, reporting boundary settings, verified emissions intensity denominators,
and immutable analytics snapshots.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Dict, List, Optional

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import JSON

from app.core.database import Base
from app.models.enums import (
    ClassificationSource,
    ClassificationStatus,
    ConsolidationApproach,
    Scope3ApplicabilityStatus,
    ScopeLabel,
)


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class ScopeClassificationRule(Base):
    """Versioned deterministic rule governing Scope 1 / 2 / 3 classification."""

    __tablename__ = "scope_classification_rules"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    org_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=True, index=True
    )
    rule_code: Mapped[str] = mapped_column(String(100), nullable=False)
    rule_version: Mapped[str] = mapped_column(String(40), default="1.0.0", nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    priority: Mapped[int] = mapped_column(Integer, default=100, nullable=False)
    activity_type_pattern: Mapped[str] = mapped_column(String(120), nullable=False)
    evidence_type_pattern: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    ownership_control: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    consolidation_approach: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    methodology_pattern: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    target_scope: Mapped[str] = mapped_column(String(30), nullable=False)
    scope3_category_number: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )

    __table_args__ = (
        UniqueConstraint("org_id", "rule_code", "rule_version", name="uq_scope_rule_org_code_ver"),
        Index("ix_scope_rules_lookup", "org_id", "is_active", "priority"),
    )


class ReportingBoundarySetting(Base):
    """Organization consolidation & scope boundary settings per period or org default."""

    __tablename__ = "reporting_boundary_settings"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    org_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    boundary_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("reporting_boundaries.id", ondelete="SET NULL"), nullable=True
    )
    reporting_period_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("reporting_periods.id", ondelete="CASCADE"), nullable=True, index=True
    )
    consolidation_approach: Mapped[str] = mapped_column(
        String(50), default=ConsolidationApproach.OPERATIONAL_CONTROL.value, nullable=False
    )
    include_scope1: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    include_scope2: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    include_scope3: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    equity_share_pct: Mapped[Decimal] = mapped_column(
        Numeric(6, 3), default=Decimal("100.000"), nullable=False
    )
    ownership_notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    version: Mapped[str] = mapped_column(String(40), default="1.0", nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    updated_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("user_profiles.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )

    __table_args__ = (
        Index("ix_boundary_settings_org_period", "org_id", "reporting_period_id", "is_active"),
    )


class Scope3CategoryConfig(Base):
    """Tracks applicability, justification, and methodology for GHG Protocol Scope 3 Categories 1–15."""

    __tablename__ = "scope3_categories"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    org_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    reporting_period_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("reporting_periods.id", ondelete="CASCADE"), nullable=True, index=True
    )
    category_number: Mapped[int] = mapped_column(Integer, nullable=False)
    category_name: Mapped[str] = mapped_column(String(255), nullable=False)
    applicability_status: Mapped[str] = mapped_column(
        String(40), default=Scope3ApplicabilityStatus.NOT_ASSESSED.value, nullable=False
    )
    justification: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    methodology: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    classification_version: Mapped[str] = mapped_column(String(40), default="ghg-scope3-v1.0", nullable=False)
    updated_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("user_profiles.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )

    __table_args__ = (
        UniqueConstraint("org_id", "reporting_period_id", "category_number", name="uq_scope3_org_period_cat"),
        Index("ix_scope3_cat_lookup", "org_id", "reporting_period_id", "category_number"),
    )


class ActivityScopeClassification(Base):
    """Auditable Scope 1/2/3 & Scope 3 category classification per activity & calculation result."""

    __tablename__ = "activity_scope_classifications"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    org_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    activity_record_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("activity_records.id", ondelete="CASCADE"), nullable=False, index=True
    )
    calculation_result_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("calculation_results.id", ondelete="SET NULL"), nullable=True, index=True
    )
    reporting_period_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("reporting_periods.id", ondelete="SET NULL"), nullable=True, index=True
    )
    scope: Mapped[str] = mapped_column(
        String(30), default=ScopeLabel.UNCLASSIFIED.value, nullable=False, index=True
    )
    scope3_category_number: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, index=True)
    scope3_category_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    rule_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("scope_classification_rules.id", ondelete="SET NULL"), nullable=True
    )
    rule_code: Mapped[str] = mapped_column(String(100), default="UNCLASSIFIED", nullable=False)
    classification_version: Mapped[str] = mapped_column(String(40), default="scope-cls-v1.0", nullable=False)
    classification_status: Mapped[str] = mapped_column(
        String(40), default=ClassificationStatus.UNCLASSIFIED.value, nullable=False, index=True
    )
    classification_source: Mapped[str] = mapped_column(
        String(50), default=ClassificationSource.DETERMINISTIC_RULE.value, nullable=False
    )
    ownership_control: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    boundary_approach: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    rationale: Mapped[Optional[Dict[str, Any]]] = mapped_column(
        JSONB().with_variant(JSON(), "sqlite"), nullable=True
    )
    reviewer_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("user_profiles.id", ondelete="SET NULL"), nullable=True
    )
    reviewed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    review_comments: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False, index=True)
    is_locked: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )

    __table_args__ = (
        Index("ix_act_scope_cls_active", "org_id", "activity_record_id", "is_active"),
        Index("ix_act_scope_cls_period", "org_id", "reporting_period_id", "scope"),
    )


class EmissionsIntensityMetric(Base):
    """Organization-supplied verified denominator metrics (production, units, revenue) for intensity KPIs."""

    __tablename__ = "emissions_intensity_metrics"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    org_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    reporting_period_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("reporting_periods.id", ondelete="CASCADE"), nullable=False, index=True
    )
    metric_name: Mapped[str] = mapped_column(String(255), nullable=False)
    numerator_scope: Mapped[str] = mapped_column(String(30), default="all", nullable=False)
    denominator_value: Mapped[Optional[Decimal]] = mapped_column(Numeric(24, 10), nullable=True)
    denominator_unit: Mapped[str] = mapped_column(String(80), nullable=False)
    source_evidence_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("evidence_files.id", ondelete="SET NULL"), nullable=True
    )
    source_reference: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    methodology: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    is_verified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    verified_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("user_profiles.id", ondelete="SET NULL"), nullable=True
    )
    verified_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("user_profiles.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )

    __table_args__ = (
        Index("ix_intensity_org_period", "org_id", "reporting_period_id"),
    )


class EmissionsAnalyticsSnapshot(Base):
    """Frozen analytics summary snapshot tied to a calculation run and optional worksheet version."""

    __tablename__ = "emissions_analytics_snapshots"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    org_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    reporting_period_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("reporting_periods.id", ondelete="CASCADE"), nullable=False, index=True
    )
    calculation_run_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("calculation_runs.id", ondelete="SET NULL"), nullable=True, index=True
    )
    worksheet_version_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("worksheet_versions.id", ondelete="SET NULL"), nullable=True, index=True
    )
    is_approved_baseline: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    classification_version: Mapped[str] = mapped_column(String(40), default="scope-cls-v1.0", nullable=False)
    total_emissions_kg_co2e: Mapped[Decimal] = mapped_column(Numeric(24, 10), default=Decimal("0"), nullable=False)
    total_emissions_t_co2e: Mapped[Decimal] = mapped_column(Numeric(24, 6), default=Decimal("0"), nullable=False)
    scope1_t_co2e: Mapped[Decimal] = mapped_column(Numeric(24, 6), default=Decimal("0"), nullable=False)
    scope2_t_co2e: Mapped[Decimal] = mapped_column(Numeric(24, 6), default=Decimal("0"), nullable=False)
    scope3_t_co2e: Mapped[Decimal] = mapped_column(Numeric(24, 6), default=Decimal("0"), nullable=False)
    unclassified_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    completeness_pct: Mapped[Decimal] = mapped_column(Numeric(6, 2), default=Decimal("0"), nullable=False)
    analytics_payload: Mapped[Optional[Dict[str, Any]]] = mapped_column(
        JSONB().with_variant(JSON(), "sqlite"), nullable=True
    )
    created_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("user_profiles.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )

    __table_args__ = (
        Index("ix_analytics_snap_org_period", "org_id", "reporting_period_id", "created_at"),
    )

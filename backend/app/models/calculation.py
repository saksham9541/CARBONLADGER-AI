"""
CarbonLedger AI — Calculations, Worksheets & Exceptions
=======================================================
Deterministic carbon calculation runs, calculation results, execution logs,
worksheet freeze snapshots, and evidence gap/conflict tracking.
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
    Uuid,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.types import JSON

from app.core.database import Base
from app.models.enums import (
    CalculationResultStatus,
    CalculationRunStatus,
    ExceptionFlagType,
    ExceptionStatus,
    WorksheetStatus,
    WorksheetWorkflowStatus,
)


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class Calculation(Base):
    """
    Legacy Phase 2 per-row calculation record preserved for continuity.
    Phase 6 writes structured executions to CalculationRun, CalculationResult, and CalculationLog.
    """
    __tablename__ = "calculations"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    org_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    period_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("reporting_periods.id", ondelete="CASCADE"), nullable=False, index=True
    )
    activity_record_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("activity_records.id", ondelete="CASCADE"), nullable=False, index=True
    )
    factor_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("emission_factors.id", ondelete="RESTRICT"), nullable=False, index=True
    )

    activity_value: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False)
    activity_unit: Mapped[str] = mapped_column(String(50), nullable=False)
    factor_value: Mapped[Decimal] = mapped_column(Numeric(18, 8), nullable=False)
    factor_unit: Mapped[str] = mapped_column(String(50), nullable=False)

    emissions_kg_co2e: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False)
    emissions_t_co2e: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False)
    scope: Mapped[str] = mapped_column(String(10), nullable=False)

    formula: Mapped[str] = mapped_column(String(255), nullable=False)
    calc_version: Mapped[str] = mapped_column(String(50), nullable=False)

    calculated_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("user_profiles.id", ondelete="SET NULL"), nullable=True
    )
    calculated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )

    __table_args__ = (
        Index("ix_calculations_period_scope", "org_id", "period_id", "scope"),
    )


class CalculationRun(Base):
    """
    Execution envelope for a deterministic carbon calculation run (`calculation_runs`).
    Historical runs and their results are immutable audit records (never deleted on factor updates).
    """
    __tablename__ = "calculation_runs"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    org_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    period_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("reporting_periods.id", ondelete="SET NULL"), nullable=True, index=True
    )
    factor_set_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("emission_factor_sets.id", ondelete="RESTRICT"), nullable=True, index=True
    )
    factor_set_version: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    status: Mapped[str] = mapped_column(
        String(50), default=CalculationRunStatus.RUNNING.value, nullable=False, index=True
    )
    calc_engine_version: Mapped[str] = mapped_column(String(50), default="calc-engine-v1.0.0", nullable=False)
    rounding_policy: Mapped[str] = mapped_column(
        String(120), default="ROUND_HALF_UP_6DP_DISPLAY_EXACT_INTERNAL", nullable=False
    )

    total_records_processed: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    matched_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    missing_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    ambiguous_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    error_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    total_emissions_kg_co2e: Mapped[Decimal] = mapped_column(
        Numeric(24, 10), default=Decimal("0"), nullable=False
    )
    total_emissions_t_co2e: Mapped[Decimal] = mapped_column(
        Numeric(24, 10), default=Decimal("0"), nullable=False
    )
    scope1_kg_co2e: Mapped[Decimal] = mapped_column(
        Numeric(24, 10), default=Decimal("0"), nullable=False
    )
    scope2_kg_co2e: Mapped[Decimal] = mapped_column(
        Numeric(24, 10), default=Decimal("0"), nullable=False
    )
    scope3_kg_co2e: Mapped[Decimal] = mapped_column(
        Numeric(24, 10), default=Decimal("0"), nullable=False
    )

    triggered_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("user_profiles.id", ondelete="SET NULL"), nullable=True
    )
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    error_summary: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )

    results: Mapped[List["CalculationResult"]] = relationship(
        "CalculationResult", back_populates="run", cascade="all, delete-orphan"
    )
    logs: Mapped[List["CalculationLog"]] = relationship(
        "CalculationLog", back_populates="run", cascade="all, delete-orphan"
    )

    __table_args__ = (
        Index("ix_calculation_runs_org_period", "org_id", "period_id", "created_at"),
    )


class CalculationResult(Base):
    """
    Auditable per-activity emission calculation result (`calculation_results`).
    Retains exact factor ID, factor version, operands, formula, unrounded & rounded outputs,
    and full provenance back to original evidence file and normalization rule.
    """
    __tablename__ = "calculation_results"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    org_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    period_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("reporting_periods.id", ondelete="SET NULL"), nullable=True, index=True
    )
    run_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("calculation_runs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    activity_record_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("activity_records.id", ondelete="CASCADE"), nullable=False, index=True
    )
    emission_factor_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("emission_factors.id", ondelete="RESTRICT"), nullable=True, index=True
    )
    factor_set_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("emission_factor_sets.id", ondelete="RESTRICT"), nullable=True
    )

    factor_version: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    factor_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    factor_source: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)

    activity_quantity: Mapped[Optional[Decimal]] = mapped_column(Numeric(24, 10), nullable=True)
    activity_unit: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    emission_factor_value: Mapped[Optional[Decimal]] = mapped_column(Numeric(24, 10), nullable=True)
    emission_factor_unit: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)

    formula: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    unrounded_emissions: Mapped[Optional[Decimal]] = mapped_column(Numeric(28, 12), nullable=True)
    rounded_emissions: Mapped[Optional[Decimal]] = mapped_column(Numeric(24, 6), nullable=True)
    emissions_t_co2e: Mapped[Optional[Decimal]] = mapped_column(Numeric(24, 6), nullable=True)
    result_unit: Mapped[str] = mapped_column(String(50), default="kg CO2e", nullable=False)
    scope: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)

    calculation_status: Mapped[str] = mapped_column(
        String(50), default=CalculationResultStatus.CALCULATED.value, nullable=False, index=True
    )
    match_outcome: Mapped[str] = mapped_column(String(50), nullable=False)
    candidate_factor_ids: Mapped[Optional[List[Dict[str, Any]]]] = mapped_column(
        JSONB().with_variant(JSON(), "sqlite"), nullable=True
    )
    warnings: Mapped[Optional[List[str]]] = mapped_column(
        JSONB().with_variant(JSON(), "sqlite"), nullable=True
    )
    gas_breakdown: Mapped[Optional[Dict[str, Any]]] = mapped_column(
        JSONB().with_variant(JSON(), "sqlite"), nullable=True
    )

    is_manual_factor_override: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    override_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    is_stale: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False, index=True)
    stale_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # Traceability anchors back to Phase 3-5
    evidence_file_id: Mapped[Optional[uuid.UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    source_locator: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    normalization_rule_id: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    calc_engine_version: Mapped[str] = mapped_column(String(50), default="calc-engine-v1.0.0", nullable=False)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )

    run: Mapped["CalculationRun"] = relationship("CalculationRun", back_populates="results")

    __table_args__ = (
        Index("ix_calc_results_org_activity", "org_id", "activity_record_id"),
    )


class CalculationLog(Base):
    """
    Granular calculation decision, factor matching diagnostic, and error log (`calculation_logs`).
    """
    __tablename__ = "calculation_logs"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    org_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    run_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("calculation_runs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    activity_record_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("activity_records.id", ondelete="SET NULL"), nullable=True, index=True
    )
    emission_factor_id: Mapped[Optional[uuid.UUID]] = mapped_column(Uuid(as_uuid=True), nullable=True)
    level: Mapped[str] = mapped_column(String(20), default="INFO", nullable=False)
    match_outcome: Mapped[str] = mapped_column(String(50), nullable=False)
    formula_version: Mapped[str] = mapped_column(String(50), default="calc-engine-v1.0.0", nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    details: Mapped[Optional[Dict[str, Any]]] = mapped_column(
        JSONB().with_variant(JSON(), "sqlite"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )

    run: Mapped["CalculationRun"] = relationship("CalculationRun", back_populates="logs")


class WorksheetVersion(Base):
    """
    Frozen snapshot of a complete accounting period worksheet for review & sign-off.
    """
    __tablename__ = "worksheet_versions"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    org_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    period_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("reporting_periods.id", ondelete="CASCADE"), nullable=False, index=True
    )
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    total_emissions_t_co2e: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False)
    scope1_t_co2e: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False)
    scope2_t_co2e: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False)
    scope3_t_co2e: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False)
    status: Mapped[str] = mapped_column(
        String(50), default=WorksheetStatus.DRAFT.value, nullable=False
    )
    workflow_status: Mapped[str] = mapped_column(
        String(50), default=WorksheetWorkflowStatus.DRAFT.value, nullable=False
    )
    calculation_run_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("calculation_runs.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    is_stale: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    stale_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    enforce_separation_of_duties: Mapped[bool] = mapped_column(
        Boolean, default=True, nullable=False
    )
    submitted_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("user_profiles.id", ondelete="SET NULL"), nullable=True
    )
    submitted_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    approved_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("user_profiles.id", ondelete="SET NULL"), nullable=True
    )
    approved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    finalized_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("user_profiles.id", ondelete="SET NULL"), nullable=True
    )
    finalized_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    snapshot_data: Mapped[Optional[Dict[str, Any]]] = mapped_column(
        JSONB().with_variant(JSON(), "sqlite"), nullable=True
    )
    created_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("user_profiles.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )

    __table_args__ = (
        Index("ix_worksheet_versions_period", "org_id", "period_id", "version_number"),
        Index("ix_worksheet_versions_workflow", "org_id", "period_id", "workflow_status"),
    )


class EvidenceException(Base):
    """
    Tracks data anomalies: missing months, duplicate bills, unit mismatches, or unapproved factors.
    Prevents silent fabrication or gap-filling.
    """
    __tablename__ = "evidence_exceptions"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    org_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    period_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("reporting_periods.id", ondelete="CASCADE"), nullable=False, index=True
    )
    flag_type: Mapped[str] = mapped_column(
        String(50), default=ExceptionFlagType.MISSING_EVIDENCE.value, nullable=False
    )
    description: Mapped[str] = mapped_column(Text, nullable=False)
    record_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("activity_records.id", ondelete="SET NULL"), nullable=True
    )
    file_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("evidence_files.id", ondelete="SET NULL"), nullable=True
    )
    status: Mapped[str] = mapped_column(
        String(50), default=ExceptionStatus.OPEN.value, nullable=False
    )
    resolution_notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    resolved_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("user_profiles.id", ondelete="SET NULL"), nullable=True
    )
    resolved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )

    __table_args__ = (
        Index("ix_evidence_exceptions_period_status", "org_id", "period_id", "status"),
    )

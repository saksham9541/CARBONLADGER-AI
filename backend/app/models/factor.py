"""
CarbonLedger AI — Emission Factor Registry Models
=================================================
Versioned emission factor sets, immutable approved factors, validation reports,
and formal approval/archival sign-offs.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any, Dict, List, Optional

from sqlalchemy import (
    Boolean,
    Date,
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
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.types import JSON

from app.core.database import Base
from app.models.enums import (
    ApprovalDecision,
    FactorOwnershipScope,
    FactorSetStatus,
    FactorVersionStatus,
)


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class FactorVersion(Base):
    """
    Legacy Phase 2 container preserved for schema continuity.
    Phase 6 uses EmissionFactorSet (`emission_factor_sets`) as the primary versioned container.
    """
    __tablename__ = "factor_versions"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    org_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    file_name: Mapped[str] = mapped_column(String(255), nullable=False)
    file_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    source: Mapped[str] = mapped_column(String(100), nullable=False)
    version: Mapped[str] = mapped_column(String(50), nullable=False)
    year: Mapped[int] = mapped_column(Integer, nullable=False)
    geography: Mapped[str] = mapped_column(String(100), nullable=False)
    status: Mapped[str] = mapped_column(
        String(50), default=FactorVersionStatus.PENDING.value, nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )

    factors: Mapped[List["EmissionFactor"]] = relationship(
        "EmissionFactor", back_populates="version_container"
    )
    approvals: Mapped[List["FactorApproval"]] = relationship(
        "FactorApproval", back_populates="version_container"
    )

    __table_args__ = (
        UniqueConstraint("org_id", "source", "version", "year", name="uq_org_factor_version"),
        Index("ix_factor_versions_status", "org_id", "status"),
    )


class EmissionFactorSet(Base):
    """
    Uploaded, versioned emission factor file container (`emission_factor_sets`).
    Lifecycle: draft -> validated -> approved -> archived.
    Approved factor sets are immutable; updates require creating a new version.
    """
    __tablename__ = "emission_factor_sets"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    org_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=True, index=True
    )
    ownership_scope: Mapped[str] = mapped_column(
        String(30), default=FactorOwnershipScope.ORGANIZATION.value, nullable=False, index=True
    )
    set_name: Mapped[str] = mapped_column(String(255), nullable=False)
    file_name: Mapped[str] = mapped_column(String(255), nullable=False)
    file_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    source_name: Mapped[str] = mapped_column(String(100), nullable=False)
    source_reference: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    version: Mapped[str] = mapped_column(String(50), nullable=False)
    applicable_year: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    geography: Mapped[str] = mapped_column(String(100), nullable=False)
    effective_from: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    effective_to: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    approval_status: Mapped[str] = mapped_column(
        String(50), default=FactorSetStatus.DRAFT.value, nullable=False, index=True
    )
    column_mapping: Mapped[Optional[Dict[str, Any]]] = mapped_column(
        JSONB().with_variant(JSON(), "sqlite"), nullable=True
    )
    validation_errors: Mapped[Optional[List[Dict[str, Any]]]] = mapped_column(
        JSONB().with_variant(JSON(), "sqlite"), nullable=True
    )
    parent_set_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("emission_factor_sets.id", ondelete="SET NULL"), nullable=True
    )
    created_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("user_profiles.id", ondelete="SET NULL"), nullable=True
    )
    approved_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("user_profiles.id", ondelete="SET NULL"), nullable=True
    )
    approved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    archived_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("user_profiles.id", ondelete="SET NULL"), nullable=True
    )
    archived_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )

    factors: Mapped[List["EmissionFactor"]] = relationship(
        "EmissionFactor", back_populates="factor_set", cascade="all, delete-orphan"
    )
    approvals: Mapped[List["FactorApproval"]] = relationship(
        "FactorApproval", back_populates="factor_set", cascade="all, delete-orphan"
    )

    __table_args__ = (
        UniqueConstraint(
            "org_id", "source_name", "version", "applicable_year", "geography",
            name="uq_org_factor_set_version",
        ),
        Index("ix_emission_factor_sets_org_status", "org_id", "approval_status"),
    )


class EmissionFactor(Base):
    """
    Individual activity-to-emission factor record (`emission_factors`).
    Deterministic arithmetic uses Python Decimal `value` (`Numeric(24, 10)`).
    """
    __tablename__ = "emission_factors"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    version_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("factor_versions.id", ondelete="SET NULL"), nullable=True, index=True
    )
    factor_set_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("emission_factor_sets.id", ondelete="CASCADE"), nullable=True, index=True
    )
    org_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=True, index=True
    )
    ownership_scope: Mapped[str] = mapped_column(
        String(30), default=FactorOwnershipScope.ORGANIZATION.value, nullable=False
    )
    factor_id: Mapped[str] = mapped_column(String(100), nullable=False)
    factor_name: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    activity: Mapped[str] = mapped_column(String(255), nullable=False)
    activity_type: Mapped[str] = mapped_column(String(100), default="", nullable=False, index=True)
    activity_unit: Mapped[str] = mapped_column(String(50), default="", nullable=False)
    value: Mapped[Decimal] = mapped_column(Numeric(24, 10), nullable=False)
    factor_unit: Mapped[str] = mapped_column(String(50), nullable=False)
    gas_type: Mapped[str] = mapped_column(String(50), default="CO2e", nullable=False)
    scope: Mapped[str] = mapped_column(String(10), nullable=False)
    geography: Mapped[str] = mapped_column(String(100), default="GLOBAL", nullable=False, index=True)
    applicable_year: Mapped[int] = mapped_column(Integer, default=2026, nullable=False, index=True)
    effective_from: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    effective_to: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    source_name: Mapped[str] = mapped_column(String(100), default="", nullable=False)
    source_ref: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    source_reference: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    methodology: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    version: Mapped[str] = mapped_column(String(50), default="1.0", nullable=False)
    approval_status: Mapped[str] = mapped_column(
        String(50), default=FactorSetStatus.DRAFT.value, nullable=False, index=True
    )
    gwp_methodology: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    gas_breakdown: Mapped[Optional[Dict[str, Any]]] = mapped_column(
        JSONB().with_variant(JSON(), "sqlite"), nullable=True
    )
    allows_negative: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("user_profiles.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )

    version_container: Mapped[Optional["FactorVersion"]] = relationship("FactorVersion", back_populates="factors")
    factor_set: Mapped[Optional["EmissionFactorSet"]] = relationship("EmissionFactorSet", back_populates="factors")

    __table_args__ = (
        UniqueConstraint("factor_set_id", "factor_id", name="uq_factor_set_factor_id"),
        Index("ix_factors_activity_scope", "org_id", "activity", "scope"),
        Index("ix_factors_match_lookup", "org_id", "activity_type", "geography", "applicable_year", "approval_status"),
    )

    @property
    def organization_id(self) -> Optional[uuid.UUID]:
        return self.org_id

    @property
    def factor_value(self) -> Decimal:
        return self.value


class FactorApproval(Base):
    """
    Formal sign-off and lifecycle audit log for emission factor sets (`factor_approvals`).
    """
    __tablename__ = "factor_approvals"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    version_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("factor_versions.id", ondelete="CASCADE"), nullable=True, index=True
    )
    factor_set_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("emission_factor_sets.id", ondelete="CASCADE"), nullable=True, index=True
    )
    org_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=True, index=True
    )
    approved_by: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("user_profiles.id", ondelete="RESTRICT"), nullable=False
    )
    decision: Mapped[str] = mapped_column(
        String(50), default=ApprovalDecision.APPROVED.value, nullable=False
    )
    action: Mapped[str] = mapped_column(
        String(50), default="approved", nullable=False
    )
    comments: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    approved_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )

    version_container: Mapped[Optional["FactorVersion"]] = relationship("FactorVersion", back_populates="approvals")
    factor_set: Mapped[Optional["EmissionFactorSet"]] = relationship("EmissionFactorSet", back_populates="approvals")

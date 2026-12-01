"""
CarbonLedger AI — ORM Models Registry
======================================
Exposes all models for Alembic migrations and database operations.
"""

from app.core.database import Base
from app.models.enums import (
    ActivityRecordStatus,
    ApprovalDecision,
    CalculationResultStatus,
    CalculationRunStatus,
    ConsolidationApproach,
    ConversionStatus,
    DuplicateReviewStatus,
    EvidenceFileType,
    ExceptionFlagType,
    ExceptionStatus,
    ExtractionJobStatus,
    ExtractionSourceStatus,
    FactorMatchOutcome,
    FactorOwnershipScope,
    FactorSetStatus,
    FactorVersionStatus,
    MembershipStatus,
    ReportingPeriodStatus,
    ReportStatus,
    ReportType,
    SourceLocatorStatus,
    UserRole,
    VerificationStatus,
    WorksheetStatus,
)
from app.models.organization import (
    Facility,
    Organization,
    OrganizationMembership,
    ReportingBoundary,
    UserProfile,
)
from app.models.reporting_period import ReportingPeriod
from app.models.evidence import (
    ActivityRecord,
    ActivityRevision,
    ConversionLog,
    EvidenceFile,
    ExtractionJob,
)
from app.models.factor import (
    EmissionFactor,
    EmissionFactorSet,
    FactorApproval,
    FactorVersion,
)
from app.models.calculation import (
    Calculation,
    CalculationLog,
    CalculationResult,
    CalculationRun,
    EvidenceException,
    WorksheetVersion,
)
from app.models.report import (
    Report,
    ReportApproval,
)
from app.models.audit import AuditEvent

__all__ = [
    "Base",
    # Enums
    "UserRole",
    "MembershipStatus",
    "ReportingPeriodStatus",
    "ConsolidationApproach",
    "EvidenceFileType",
    "ExtractionJobStatus",
    "ActivityRecordStatus",
    "VerificationStatus",
    "ExtractionSourceStatus",
    "SourceLocatorStatus",
    "DuplicateReviewStatus",
    "ConversionStatus",
    "FactorSetStatus",
    "FactorOwnershipScope",
    "FactorMatchOutcome",
    "CalculationRunStatus",
    "CalculationResultStatus",
    "FactorVersionStatus",
    "WorksheetStatus",
    "ExceptionFlagType",
    "ExceptionStatus",
    "ReportType",
    "ReportStatus",
    "ApprovalDecision",
    # Models
    "Organization",
    "UserProfile",
    "OrganizationMembership",
    "Facility",
    "ReportingBoundary",
    "ReportingPeriod",
    "EvidenceFile",
    "ExtractionJob",
    "ActivityRecord",
    "ActivityRevision",
    "ConversionLog",
    "FactorVersion",
    "EmissionFactorSet",
    "EmissionFactor",
    "FactorApproval",
    "Calculation",
    "CalculationRun",
    "CalculationResult",
    "CalculationLog",
    "WorksheetVersion",
    "EvidenceException",
    "Report",
    "ReportApproval",
    "AuditEvent",
]

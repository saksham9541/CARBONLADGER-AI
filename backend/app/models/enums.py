"""
CarbonLedger AI — Database & Domain Status Enums
=================================================
Type-safe enums for database columns and API schemas.
"""

from __future__ import annotations

import enum


class UserRole(str, enum.Enum):
    ADMIN = "admin"
    ANALYST = "analyst"
    AUDITOR = "auditor"


class MembershipStatus(str, enum.Enum):
    ACTIVE = "active"
    INVITED = "invited"
    SUSPENDED = "suspended"


class ReportingPeriodStatus(str, enum.Enum):
    DRAFT = "draft"
    IN_PROGRESS = "in_progress"
    UNDER_REVIEW = "under_review"
    APPROVED = "approved"
    LOCKED = "locked"


class ConsolidationApproach(str, enum.Enum):
    OPERATIONAL_CONTROL = "operational_control"
    FINANCIAL_CONTROL = "financial_control"
    EQUITY_SHARE = "equity_share"


class EvidenceFileType(str, enum.Enum):
    PDF = "pdf"
    IMAGE = "image"
    EXCEL = "excel"
    AUDIO = "audio"
    CSV = "csv"


class ExtractionJobStatus(str, enum.Enum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"


class ActivityRecordStatus(str, enum.Enum):
    PENDING = "pending"
    REVIEW = "review"
    APPROVED = "approved"
    REJECTED = "rejected"
    MISSING_EVIDENCE = "missing_evidence"


class FactorVersionStatus(str, enum.Enum):
    PENDING = "pending"
    APPROVED = "approved"
    SUPERSEDED = "superseded"


class WorksheetStatus(str, enum.Enum):
    DRAFT = "draft"
    SUBMITTED = "submitted"
    APPROVED = "approved"
    ARCHIVED = "archived"


class ExceptionFlagType(str, enum.Enum):
    MISSING_EVIDENCE = "missing_evidence"
    DUPLICATE = "duplicate"
    CONFLICT = "conflict"
    UNKNOWN_UNIT = "unknown_unit"
    MISSING_FACTOR = "missing_factor"
    LOW_CONFIDENCE = "low_confidence"
    UNSUPPORTED_DECLARATION = "unsupported_declaration"


class ExceptionStatus(str, enum.Enum):
    OPEN = "open"
    RESOLVED = "resolved"
    WAIVED = "waived"


class ReportType(str, enum.Enum):
    FULL_INVENTORY = "full_inventory"
    EXECUTIVE_SUMMARY = "executive_summary"
    AUDITOR_PACKAGE = "auditor_package"


class ReportStatus(str, enum.Enum):
    DRAFT = "draft"
    PENDING_APPROVAL = "pending_approval"
    APPROVED = "approved"
    PUBLISHED = "published"


class ApprovalDecision(str, enum.Enum):
    APPROVED = "approved"
    REJECTED = "rejected"


class VerificationStatus(str, enum.Enum):
    UNVERIFIED = "unverified"
    NEEDS_REVIEW = "needs_review"
    VERIFIED = "verified"
    REJECTED = "rejected"


class ExtractionSourceStatus(str, enum.Enum):
    EXTRACTED = "extracted"
    MANUAL = "manual"
    NEEDS_REVIEW = "needs_review"
    FAILED = "failed"
    UNAVAILABLE = "unavailable"


class SourceLocatorStatus(str, enum.Enum):
    PRESENT = "present"
    PARTIAL = "partial"
    MISSING = "missing"


class DuplicateReviewStatus(str, enum.Enum):
    NONE = "none"
    WARNING = "warning"
    CONFIRMED_NOT_DUPLICATE = "confirmed_not_duplicate"
    CONFIRMED_DUPLICATE = "confirmed_duplicate"


class ConversionStatus(str, enum.Enum):
    SUCCESS = "success"
    IDENTITY = "identity"
    REJECTED = "rejected"


class FactorSetStatus(str, enum.Enum):
    DRAFT = "draft"
    VALIDATED = "validated"
    APPROVED = "approved"
    ARCHIVED = "archived"


class FactorOwnershipScope(str, enum.Enum):
    ORGANIZATION = "organization"
    PUBLIC_SHARED = "public_shared"


class FactorMatchOutcome(str, enum.Enum):
    MATCHED = "MATCHED"
    MISSING_FACTOR = "MISSING_FACTOR"
    AMBIGUOUS_FACTOR = "AMBIGUOUS_FACTOR"
    INCOMPATIBLE_UNIT = "INCOMPATIBLE_UNIT"
    EXPIRED_FACTOR = "EXPIRED_FACTOR"
    UNAPPROVED_FACTOR = "UNAPPROVED_FACTOR"


class CalculationRunStatus(str, enum.Enum):
    RUNNING = "running"
    COMPLETED = "completed"
    COMPLETED_WITH_WARNINGS = "completed_with_warnings"
    FAILED = "failed"
    STALE = "stale"


class CalculationResultStatus(str, enum.Enum):
    CALCULATED = "CALCULATED"
    MISSING_FACTOR = "MISSING_FACTOR"
    AMBIGUOUS_FACTOR = "AMBIGUOUS_FACTOR"
    INCOMPATIBLE_UNIT = "INCOMPATIBLE_UNIT"
    EXPIRED_FACTOR = "EXPIRED_FACTOR"
    UNAPPROVED_FACTOR = "UNAPPROVED_FACTOR"
    UNVERIFIED_ACTIVITY = "UNVERIFIED_ACTIVITY"
    ERROR = "ERROR"


class GapIssueType(str, enum.Enum):
    MISSING_EVIDENCE = "MISSING_EVIDENCE"
    MISSING_ACTIVITY_RECORD = "MISSING_ACTIVITY_RECORD"
    MISSING_FACTOR = "MISSING_FACTOR"
    UNVERIFIED_ACTIVITY = "UNVERIFIED_ACTIVITY"
    DUPLICATE_EVIDENCE = "DUPLICATE_EVIDENCE"
    MISSING_PROVENANCE = "MISSING_PROVENANCE"
    INCOMPATIBLE_UNIT = "INCOMPATIBLE_UNIT"
    CALCULATION_FAILURE = "CALCULATION_FAILURE"
    PERIOD_MISMATCH = "PERIOD_MISMATCH"
    INCOMPLETE_PERIOD_COVERAGE = "INCOMPLETE_PERIOD_COVERAGE"
    UNAPPROVED_FACTOR = "UNAPPROVED_FACTOR"
    STALE_CALCULATION = "STALE_CALCULATION"


class GapSeverity(str, enum.Enum):
    CRITICAL = "CRITICAL"
    HIGH = "HIGH"
    WARNING = "WARNING"


class EvidenceGapStatus(str, enum.Enum):
    OPEN = "OPEN"
    RESOLVED = "RESOLVED"
    DOCUMENTED_EXCEPTION = "DOCUMENTED_EXCEPTION"
    REOPENED = "REOPENED"


class GapResolutionType(str, enum.Enum):
    FIXED_IN_LEDGER = "FIXED_IN_LEDGER"
    EVIDENCE_UPLOADED = "EVIDENCE_UPLOADED"
    DOCUMENTED_EXCEPTION = "DOCUMENTED_EXCEPTION"
    NOT_APPLICABLE = "NOT_APPLICABLE"
    FALSE_POSITIVE = "FALSE_POSITIVE"
    REOPENED = "REOPENED"


class WorksheetWorkflowStatus(str, enum.Enum):
    DRAFT = "DRAFT"
    GAP_REVIEW = "GAP_REVIEW"
    SUBMITTED = "SUBMITTED"
    UNDER_REVIEW = "UNDER_REVIEW"
    CHANGES_REQUESTED = "CHANGES_REQUESTED"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    FINALIZED = "FINALIZED"


class ApprovalActionType(str, enum.Enum):
    SUBMIT = "SUBMIT"
    ACCEPT_REVIEW = "ACCEPT_REVIEW"
    REQUEST_CHANGES = "REQUEST_CHANGES"
    APPROVE = "APPROVE"
    REJECT = "REJECT"
    FINALIZE = "FINALIZE"
    MARK_STALE = "MARK_STALE"


class ScopeLabel(str, enum.Enum):
    SCOPE_1 = "scope_1"
    SCOPE_2 = "scope_2"
    SCOPE_3 = "scope_3"
    UNCLASSIFIED = "UNCLASSIFIED"


class ClassificationStatus(str, enum.Enum):
    CLASSIFIED = "CLASSIFIED"
    UNCLASSIFIED = "UNCLASSIFIED"
    NEEDS_REVIEW = "NEEDS_REVIEW"
    REVIEWED_APPROVED = "REVIEWED_APPROVED"
    REJECTED = "REJECTED"


class ClassificationSource(str, enum.Enum):
    DETERMINISTIC_RULE = "DETERMINISTIC_RULE"
    ANALYST_MANUAL = "ANALYST_MANUAL"
    FACTOR_METADATA = "FACTOR_METADATA"
    AUDITOR_OVERRIDE = "AUDITOR_OVERRIDE"


class Scope3ApplicabilityStatus(str, enum.Enum):
    APPLICABLE = "APPLICABLE"
    NOT_APPLICABLE = "NOT_APPLICABLE"
    NOT_ASSESSED = "NOT_ASSESSED"


class IntensityStatus(str, enum.Enum):
    AVAILABLE = "AVAILABLE"
    UNAVAILABLE_MISSING_DENOMINATOR = "UNAVAILABLE_MISSING_DENOMINATOR"
    UNAVAILABLE_ZERO_DENOMINATOR = "UNAVAILABLE_ZERO_DENOMINATOR"
    UNAVAILABLE_UNVERIFIED_DENOMINATOR = "UNAVAILABLE_UNVERIFIED_DENOMINATOR"
    UNAVAILABLE_MISSING_EMISSIONS = "UNAVAILABLE_MISSING_EMISSIONS"


class ReportGenerationStatus(str, enum.Enum):
    GENERATING = "GENERATING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"


class ReportArtifactType(str, enum.Enum):
    PDF = "pdf"
    XLSX = "xlsx"


class NarrativeSourceType(str, enum.Enum):
    NEXUS_AI = "NEXUS_AI"
    MANUAL = "MANUAL"


class VoiceSummaryStatus(str, enum.Enum):
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    UNAVAILABLE = "UNAVAILABLE"

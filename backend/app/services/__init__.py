"""
CarbonLedger AI — Services Package
"""

from app.services.approval_workflow import (
    WorkflowError,
    WorkflowPermissionError,
    WorkflowStateError,
    WorkflowValidationError,
    accept_review,
    approve_worksheet,
    finalize_worksheet,
    mark_submitted_worksheets_stale,
    reject_worksheet,
    reopen_gap,
    request_changes,
    resolve_gap,
    submit_worksheet,
)
from app.services.calculation_engine import (
    CALC_ENGINE_VERSION,
    ROUNDING_POLICY,
    execute_calculation_run,
    mark_calculations_stale_for_activity,
)
from app.services.evidence_gap_detector import (
    compute_period_coverage,
    scan_reporting_period_gaps,
)
from app.services.duplicate_detector import (
    apply_duplicate_detection,
    detect_duplicates_for_record,
)
from app.services.factor_matcher import FactorMatchDecision, match_emission_factor
from app.services.factor_registry import (
    FactorValidationError,
    ParsedFactorUnit,
    approve_factor_set,
    archive_factor_set,
    create_factor_set_from_upload,
    parse_factor_unit,
    preview_factor_spreadsheet,
    validate_factor_set,
)
from app.services.file_validator import (
    FileValidationError,
    UnsupportedMediaTypeError,
    validate_file_upload,
)
from app.services.intake_service import run_intake_processing
from app.services.normalization import (
    ConversionRule,
    DensityContext,
    NormalizationResult,
    UnitConversionRegistry,
    UnitNormalizationEngine,
    get_normalization_engine,
)
from app.services.provenance import (
    LOCATOR_UNAVAILABLE,
    build_source_locator,
    parse_source_locator,
    verify_source_provenance,
)
from app.services.storage import LocalStorageBackend, StorageBackend, get_storage_service

__all__ = [
    "StorageBackend",
    "LocalStorageBackend",
    "get_storage_service",
    "validate_file_upload",
    "FileValidationError",
    "UnsupportedMediaTypeError",
    "run_intake_processing",
    "UnitConversionRegistry",
    "UnitNormalizationEngine",
    "ConversionRule",
    "DensityContext",
    "NormalizationResult",
    "get_normalization_engine",
    "build_source_locator",
    "parse_source_locator",
    "verify_source_provenance",
    "LOCATOR_UNAVAILABLE",
    "detect_duplicates_for_record",
    "apply_duplicate_detection",
    "scan_reporting_period_gaps",
    "compute_period_coverage",
    "resolve_gap",
    "reopen_gap",
    "submit_worksheet",
    "accept_review",
    "request_changes",
    "approve_worksheet",
    "reject_worksheet",
    "finalize_worksheet",
    "mark_submitted_worksheets_stale",
    "WorkflowError",
    "WorkflowPermissionError",
    "WorkflowStateError",
    "WorkflowValidationError",
]

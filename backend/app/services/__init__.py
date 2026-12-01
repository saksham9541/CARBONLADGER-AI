"""
CarbonLedger AI — Services Package
"""

from app.services.duplicate_detector import (
    apply_duplicate_detection,
    detect_duplicates_for_record,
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
]

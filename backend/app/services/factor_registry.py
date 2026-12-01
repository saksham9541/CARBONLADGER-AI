"""
CarbonLedger AI — Emission Factor Registry, Parser & Versioning Service
=======================================================================
Handles:
- CSV and XLSX factor spreadsheet preview and flexible column mapping.
- Strict Decimal parsing and multi-row validation (units, dates, scope, duplicates, negatives).
- Explicit factor-unit parsing (numerator mass/gas + denominator activity unit).
- Draft -> Validated -> Approved -> Archived lifecycle with strict immutability.
"""

from __future__ import annotations

import csv
import hashlib
import io
import re
import uuid
from dataclasses import dataclass
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Any, Dict, List, Optional, Set, Tuple
from uuid import UUID

import openpyxl
from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.exceptions import CarbonLedgerError, UnitConversionError
from app.core.logging import get_logger
from app.models.audit import AuditEvent
from app.models.enums import ApprovalDecision, FactorOwnershipScope, FactorSetStatus
from app.models.factor import EmissionFactor, EmissionFactorSet, FactorApproval
from app.services.normalization import UnitConversionRegistry, get_normalization_engine

logger = get_logger(__name__)

# Supported numerator units -> conversion factor to kg of gas
NUMERATOR_MASS_TO_KG: Dict[str, Tuple[str, Decimal]] = {
    "kg": ("kg", Decimal("1")),
    "g": ("g", Decimal("0.001")),
    "t": ("t", Decimal("1000")),
    "tonne": ("tonne", Decimal("1000")),
    "tonnes": ("tonnes", Decimal("1000")),
    "mt": ("MT", Decimal("1000")),
}

SUPPORTED_GASES: Dict[str, Tuple[str, bool]] = {
    "co2e": ("CO2e", True),
    "co2eq": ("CO2e", True),
    "co2-e": ("CO2e", True),
    "co2_e": ("CO2e", True),
    "co2": ("CO2", False),
    "ch4": ("CH4", False),
    "n2o": ("N2O", False),
}

DEFAULT_COLUMN_ALIASES: Dict[str, List[str]] = {
    "factor_id": ["factor_id", "factor id", "id", "code", "factor_code", "ef_id"],
    "factor_name": ["factor_name", "factor name", "name", "description", "title"],
    "activity_type": ["activity_type", "activity type", "activity", "category", "fuel_type"],
    "activity_unit": ["activity_unit", "activity unit", "denominator_unit", "unit_in"],
    "factor_value": ["factor_value", "factor value", "value", "ef", "emission_factor", "factor"],
    "factor_unit": ["factor_unit", "factor unit", "unit", "ef_unit", "units"],
    "geography": ["geography", "region", "country", "location", "grid"],
    "scope": ["scope", "ghg_scope", "ghg scope"],
    "applicable_year": ["applicable_year", "applicable year", "year", "reporting_year"],
    "effective_from": ["effective_from", "effective from", "valid_from", "start_date"],
    "effective_to": ["effective_to", "effective to", "valid_to", "end_date"],
    "source_name": ["source_name", "source name", "source", "publisher"],
    "source_reference": ["source_reference", "source reference", "source_ref", "reference", "table_ref"],
    "methodology": ["methodology", "method", "notes", "definition"],
    "allows_negative": ["allows_negative", "allow_negative"],
    "gwp_methodology": ["gwp_methodology", "gwp", "gwp_source"],
}


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


@dataclass(frozen=True)
class ParsedFactorUnit:
    raw: str
    numerator_mass_unit: str
    numerator_to_kg_factor: Decimal
    gas_type: str
    is_co2e: bool
    denominator_unit: str
    denominator_dimension: str


class FactorValidationError(CarbonLedgerError):
    """Raised when uploaded factor spreadsheet fails structural or semantic validation."""

    def __init__(self, message: str, errors: Optional[List[Dict[str, Any]]] = None):
        super().__init__(
            message=message,
            code="FACTOR_VALIDATION_ERROR",
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"errors": errors or []},
        )
        self.errors = errors or []


def parse_factor_unit(
    raw_factor_unit: str,
    registry: Optional[UnitConversionRegistry] = None,
) -> ParsedFactorUnit:
    """
    Parse explicit emission factor unit strings such as:
    - 'kg CO2e/kWh'
    - 'kg CO2/litre'
    - 'g CO2e / km'
    - 't CO2e per tonne'
    Validates numerator mass, gas type, and denominator compatibility with UnitConversionRegistry.
    """
    if not raw_factor_unit or not isinstance(raw_factor_unit, str) or not raw_factor_unit.strip():
        raise UnitConversionError(
            from_unit=str(raw_factor_unit),
            to_unit="parsed_factor_unit",
            reason="Factor unit cannot be empty.",
        )

    cleaned = raw_factor_unit.strip()
    # Split on '/' or ' per '
    if "/" in cleaned:
        parts = cleaned.split("/", 1)
    elif re.search(r"\s+per\s+", cleaned, re.IGNORECASE):
        parts = re.split(r"\s+per\s+", cleaned, maxsplit=1, flags=re.IGNORECASE)
    else:
        raise UnitConversionError(
            from_unit=cleaned,
            to_unit="numerator/denominator",
            reason=(
                f"Invalid factor unit '{cleaned}'. Must specify numerator and denominator "
                "(e.g. 'kg CO2e/kWh' or 'kg CO2e/litre')."
            ),
        )

    numerator_str = parts[0].strip()
    denominator_str = parts[1].strip()

    # Parse numerator tokens: "<mass> <gas>" (e.g. "kg CO2e" or "kgCO2e")
    num_match = re.match(r"^(kg|g|mt|tonnes|tonne|t)\s*([a-zA-Z0-9\-_]+)$", numerator_str, re.IGNORECASE)
    if not num_match:
        raise UnitConversionError(
            from_unit=cleaned,
            to_unit="kg CO2e/<unit>",
            reason=(
                f"Invalid factor numerator '{numerator_str}' in '{cleaned}'. "
                "Expected format like 'kg CO2e', 'kg CO2', 'g CO2e', or 't CO2e'."
            ),
        )

    mass_tok = num_match.group(1).lower()
    gas_tok = num_match.group(2).lower()

    if mass_tok not in NUMERATOR_MASS_TO_KG:
        raise UnitConversionError(
            from_unit=cleaned,
            to_unit="kg",
            reason=f"Unsupported emission mass unit '{mass_tok}' in '{cleaned}'.",
        )
    if gas_tok not in SUPPORTED_GASES:
        raise UnitConversionError(
            from_unit=cleaned,
            to_unit="CO2e/CO2/CH4/N2O",
            reason=(
                f"Unsupported or unspecified greenhouse gas '{num_match.group(2)}' in '{cleaned}'. "
                "Factor unit must explicitly state CO2e, CO2, CH4, or N2O."
            ),
        )

    norm_registry = registry or get_normalization_engine().registry
    denom_rule = norm_registry.resolve(denominator_str)

    mass_canonical, mass_to_kg = NUMERATOR_MASS_TO_KG[mass_tok]
    gas_canonical, is_co2e = SUPPORTED_GASES[gas_tok]

    return ParsedFactorUnit(
        raw=cleaned,
        numerator_mass_unit=mass_canonical,
        numerator_to_kg_factor=mass_to_kg,
        gas_type=gas_canonical,
        is_co2e=is_co2e,
        denominator_unit=denom_rule.canonical_unit,
        denominator_dimension=denom_rule.dimension,
    )


def normalize_scope_value(raw_scope: object) -> str:
    """Normalize scope values ('1', 'Scope 1', 'scope_2', etc.) into '1', '2', or '3'."""
    if raw_scope is None:
        raise ValueError("Missing scope classification.")
    token = str(raw_scope).strip().lower().replace("_", " ")
    token = re.sub(r"\s+", " ", token)
    if token in ("1", "scope 1", "scope1"):
        return "1"
    if token in ("2", "scope 2", "scope2"):
        return "2"
    if token in ("3", "scope 3", "scope3"):
        return "3"
    raise ValueError(f"Invalid scope classification '{raw_scope}'. Allowed: 1, 2, 3 (or Scope 1/2/3).")


def parse_optional_iso_date(raw_val: object, field_name: str) -> Optional[date]:
    if raw_val is None or str(raw_val).strip() == "":
        return None
    if isinstance(raw_val, datetime):
        return raw_val.date()
    if isinstance(raw_val, date):
        return raw_val
    text = str(raw_val).strip()
    try:
        return date.fromisoformat(text[:10])
    except ValueError as exc:
        raise ValueError(f"Invalid date format for '{field_name}': '{text}'. Expected YYYY-MM-DD.") from exc


def parse_factor_decimal(raw_val: object, allows_negative: bool, methodology: Optional[str]) -> Decimal:
    if raw_val is None or isinstance(raw_val, bool):
        raise ValueError("Factor value is missing or invalid.")
    if isinstance(raw_val, Decimal):
        dec = raw_val
    elif isinstance(raw_val, int):
        dec = Decimal(raw_val)
    elif isinstance(raw_val, float):
        dec = Decimal(str(raw_val))
    else:
        text = str(raw_val).strip().replace(",", "")
        if not text:
            raise ValueError("Factor value cannot be empty.")
        try:
            dec = Decimal(text)
        except InvalidOperation as exc:
            raise ValueError(f"Invalid numeric factor value '{raw_val}'.") from exc

    if not dec.is_finite():
        raise ValueError(f"Factor value must be finite (got '{raw_val}').")

    if dec < Decimal("0"):
        if not allows_negative or not (methodology and methodology.strip()):
            raise ValueError(
                f"Negative factor value '{dec}' is prohibited unless methodology explicitly permits negative values."
            )

    return dec


def _read_tabular_file(
    file_bytes: bytes,
    filename: str,
) -> Tuple[List[str], List[Dict[str, Any]]]:
    """Read CSV or XLSX bytes into (headers, list_of_row_dicts)."""
    ext = filename.lower().rsplit(".", 1)[-1] if "." in filename else ""
    if not file_bytes:
        raise FactorValidationError("Uploaded factor file is empty (0 bytes).")

    if ext == "xlsx" or file_bytes.startswith(b"PK\x03\x04"):
        try:
            wb = openpyxl.load_workbook(filename=io.BytesIO(file_bytes), data_only=True, read_only=True)
            ws = wb.active
            rows_iter = ws.iter_rows(values_only=True)
            raw_headers = next(rows_iter, None)
            if not raw_headers:
                raise FactorValidationError("XLSX file contains no header row.")
            headers = [str(h).strip() if h is not None else f"col_{idx+1}" for idx, h in enumerate(raw_headers)]
            rows: List[Dict[str, Any]] = []
            for row_vals in rows_iter:
                if not any(v is not None and str(v).strip() != "" for v in row_vals):
                    continue
                row_dict = {
                    headers[i]: (row_vals[i] if i < len(row_vals) else None)
                    for i in range(len(headers))
                }
                rows.append(row_dict)
            wb.close()
            return headers, rows
        except FactorValidationError:
            raise
        except Exception as exc:
            raise FactorValidationError(f"Failed to parse XLSX factor file: {str(exc)}") from exc

    if ext == "csv":
        try:
            text = file_bytes.decode("utf-8-sig")
        except UnicodeDecodeError:
            try:
                text = file_bytes.decode("latin-1")
            except Exception as exc:
                raise FactorValidationError("Unable to decode CSV file as UTF-8 or Latin-1.") from exc

        sample = text[:4096]
        delimiter = ","
        try:
            delimiter = csv.Sniffer().sniff(sample, delimiters=",\t;|").delimiter
        except Exception:
            delimiter = ","

        reader = csv.DictReader(io.StringIO(text), delimiter=delimiter)
        if not reader.fieldnames:
            raise FactorValidationError("CSV file contains no header row.")
        headers = [h.strip() for h in reader.fieldnames if h is not None]
        rows = []
        for raw_row in reader:
            cleaned = {k.strip(): v for k, v in raw_row.items() if k is not None}
            if any(v is not None and str(v).strip() != "" for v in cleaned.values()):
                rows.append(cleaned)
        return headers, rows

    raise FactorValidationError(
        f"Unsupported factor file format '.{ext}'. Upload CSV or XLSX spreadsheets."
    )


def suggest_column_mapping(headers: List[str]) -> Dict[str, Optional[str]]:
    """Auto-suggest canonical field -> spreadsheet header mapping."""
    lower_to_orig = {h.strip().lower().replace("-", "_"): h for h in headers}
    mapping: Dict[str, Optional[str]] = {}
    for canonical, aliases in DEFAULT_COLUMN_ALIASES.items():
        matched = None
        for alias in aliases:
            alias_norm = alias.lower().replace("-", "_")
            if alias_norm in lower_to_orig:
                matched = lower_to_orig[alias_norm]
                break
        mapping[canonical] = matched
    return mapping


def preview_factor_spreadsheet(
    file_bytes: bytes,
    filename: str,
) -> Dict[str, Any]:
    """Parse headers, sample rows, and auto-suggested column mapping without persisting."""
    headers, rows = _read_tabular_file(file_bytes, filename)
    suggested = suggest_column_mapping(headers)
    return {
        "file_name": filename,
        "file_hash": hashlib.sha256(file_bytes).hexdigest(),
        "headers": headers,
        "total_rows": len(rows),
        "sample_rows": rows[:15],
        "suggested_mapping": suggested,
    }


def validate_and_parse_factor_rows(
    file_bytes: bytes,
    filename: str,
    column_mapping: Optional[Dict[str, str]] = None,
    default_source_name: Optional[str] = None,
    default_version: Optional[str] = None,
    default_year: Optional[int] = None,
    default_geography: Optional[str] = None,
) -> Tuple[List[Dict[str, Any]], Dict[str, str], List[Dict[str, Any]]]:
    """
    Parse and strictly validate every row in a factor spreadsheet.
    Returns (validated_rows, resolved_mapping, errors).
    """
    headers, raw_rows = _read_tabular_file(file_bytes, filename)
    if not raw_rows:
        return [], {}, [{"row": 0, "field": "file", "message": "Factor spreadsheet contains no data rows."}]

    suggested = suggest_column_mapping(headers)
    resolved_mapping: Dict[str, str] = {}
    for k, v in suggested.items():
        if v:
            resolved_mapping[k] = v
    if column_mapping:
        for canonical_field, header_name in column_mapping.items():
            if header_name and header_name.strip():
                resolved_mapping[canonical_field] = header_name.strip()

    errors: List[Dict[str, Any]] = []

    # Check required mapped columns
    always_required = ["factor_id", "factor_name", "activity_type", "factor_value", "factor_unit", "scope"]
    for req in always_required:
        col_name = resolved_mapping.get(req)
        if not col_name or col_name not in headers:
            errors.append({
                "row": 1,
                "field": req,
                "message": f"Missing required column mapping for '{req}' (available headers: {', '.join(headers)}).",
            })

    if not default_source_name and (
        not resolved_mapping.get("source_name") or resolved_mapping["source_name"] not in headers
    ):
        errors.append({
            "row": 1,
            "field": "source_name",
            "message": "Missing required column 'source_name' (or supply source_name in upload metadata).",
        })
    if default_year is None and (
        not resolved_mapping.get("applicable_year") or resolved_mapping["applicable_year"] not in headers
    ):
        errors.append({
            "row": 1,
            "field": "applicable_year",
            "message": "Missing required column 'applicable_year' (or supply applicable_year in upload metadata).",
        })
    if not default_geography and (
        not resolved_mapping.get("geography") or resolved_mapping["geography"] not in headers
    ):
        errors.append({
            "row": 1,
            "field": "geography",
            "message": "Missing required column 'geography' (or supply geography in upload metadata).",
        })

    if errors:
        return [], resolved_mapping, errors

    registry = get_normalization_engine().registry
    validated_rows: List[Dict[str, Any]] = []
    seen_factor_ids: Set[str] = set()

    for idx, row in enumerate(raw_rows, start=2):  # Row 1 is headers
        def _val(field: str) -> Any:
            col = resolved_mapping.get(field)
            return row.get(col) if col else None

        f_id = str(_val("factor_id") or "").strip()
        if not f_id:
            errors.append({"row": idx, "field": "factor_id", "message": "Empty factor_id."})
            continue
        if f_id in seen_factor_ids:
            errors.append({
                "row": idx,
                "field": "factor_id",
                "message": f"Duplicate factor_id '{f_id}' within uploaded factor set.",
            })
            continue
        seen_factor_ids.add(f_id)

        f_name = str(_val("factor_name") or "").strip()
        act_type = str(_val("activity_type") or "").strip()
        if not f_name:
            errors.append({"row": idx, "field": "factor_name", "message": "Empty factor_name."})
        if not act_type:
            errors.append({"row": idx, "field": "activity_type", "message": "Empty activity_type."})

        methodology = str(_val("methodology") or "").strip() or None
        raw_neg = _val("allows_negative")
        allows_negative = str(raw_neg or "").strip().lower() in ("true", "1", "yes")

        # Validate factor value
        dec_val: Optional[Decimal] = None
        try:
            dec_val = parse_factor_decimal(_val("factor_value"), allows_negative, methodology)
        except ValueError as exc:
            errors.append({"row": idx, "field": "factor_value", "message": str(exc)})

        # Validate factor_unit and optional activity_unit
        raw_f_unit = str(_val("factor_unit") or "").strip()
        parsed_unit: Optional[ParsedFactorUnit] = None
        try:
            parsed_unit = parse_factor_unit(raw_f_unit, registry)
        except UnitConversionError as exc:
            errors.append({"row": idx, "field": "factor_unit", "message": exc.message})

        raw_act_unit = str(_val("activity_unit") or "").strip()
        resolved_act_unit = ""
        if parsed_unit:
            if raw_act_unit:
                try:
                    act_rule = registry.resolve(raw_act_unit)
                    if act_rule.dimension != parsed_unit.denominator_dimension:
                        errors.append({
                            "row": idx,
                            "field": "activity_unit",
                            "message": (
                                f"Activity unit '{raw_act_unit}' ({act_rule.dimension}) is incompatible "
                                f"with factor_unit denominator '{parsed_unit.denominator_unit}' ({parsed_unit.denominator_dimension})."
                            ),
                        })
                    resolved_act_unit = act_rule.canonical_unit
                except UnitConversionError as exc:
                    errors.append({"row": idx, "field": "activity_unit", "message": exc.message})
            else:
                resolved_act_unit = parsed_unit.denominator_unit

        # Validate scope
        scope_val = ""
        try:
            scope_val = normalize_scope_value(_val("scope"))
        except ValueError as exc:
            errors.append({"row": idx, "field": "scope", "message": str(exc)})

        # Validate year
        year_raw = _val("applicable_year")
        year_val: Optional[int] = default_year
        if year_raw is not None and str(year_raw).strip() != "":
            try:
                year_val = int(float(str(year_raw).strip()))
                if year_val < 1990 or year_val > 2100:
                    errors.append({
                        "row": idx,
                        "field": "applicable_year",
                        "message": f"Applicable year '{year_val}' out of valid range 1990-2100.",
                    })
            except ValueError:
                errors.append({
                    "row": idx,
                    "field": "applicable_year",
                    "message": f"Invalid integer applicable_year '{year_raw}'.",
                })

        # Validate dates
        eff_from: Optional[date] = None
        eff_to: Optional[date] = None
        try:
            eff_from = parse_optional_iso_date(_val("effective_from"), "effective_from")
        except ValueError as exc:
            errors.append({"row": idx, "field": "effective_from", "message": str(exc)})
        try:
            eff_to = parse_optional_iso_date(_val("effective_to"), "effective_to")
        except ValueError as exc:
            errors.append({"row": idx, "field": "effective_to", "message": str(exc)})
        if eff_from and eff_to and eff_to < eff_from:
            errors.append({
                "row": idx,
                "field": "effective_to",
                "message": f"effective_to ({eff_to}) cannot be earlier than effective_from ({eff_from}).",
            })

        geo_val = str(_val("geography") or default_geography or "").strip()
        if not geo_val:
            errors.append({"row": idx, "field": "geography", "message": "Missing geography."})

        src_name = str(_val("source_name") or default_source_name or "").strip()
        if not src_name:
            errors.append({"row": idx, "field": "source_name", "message": "Missing source_name."})

        src_ref = str(_val("source_reference") or "").strip() or None
        gwp_method = str(_val("gwp_methodology") or "").strip() or None

        if errors:
            continue

        validated_rows.append({
            "factor_id": f_id,
            "factor_name": f_name,
            "activity_type": act_type,
            "activity_unit": resolved_act_unit,
            "value": dec_val,
            "factor_unit": raw_f_unit,
            "gas_type": parsed_unit.gas_type if parsed_unit else "CO2e",
            "scope": scope_val,
            "geography": geo_val,
            "applicable_year": year_val,
            "effective_from": eff_from,
            "effective_to": eff_to,
            "source_name": src_name,
            "source_reference": src_ref,
            "methodology": methodology,
            "version": default_version or "1.0",
            "allows_negative": allows_negative,
            "gwp_methodology": gwp_method,
        })

    return validated_rows, resolved_mapping, errors


def create_factor_set_from_upload(
    db: Session,
    org_id: Optional[UUID],
    ownership_scope: str,
    user_id: UUID,
    file_bytes: bytes,
    filename: str,
    set_name: str,
    source_name: str,
    version: str,
    applicable_year: int,
    geography: str,
    effective_from: Optional[date] = None,
    effective_to: Optional[date] = None,
    source_reference: Optional[str] = None,
    column_mapping: Optional[Dict[str, str]] = None,
    parent_set_id: Optional[UUID] = None,
) -> EmissionFactorSet:
    """
    Validate spreadsheet rows and create a versioned draft EmissionFactorSet.
    Rejects duplicate versions and invalid spreadsheets clearly.
    """
    if effective_from and effective_to and effective_to < effective_from:
        raise FactorValidationError("Factor set effective_to cannot be earlier than effective_from.")

    # Check version collision (approved/existing versions cannot be overwritten)
    existing = db.execute(
        select(EmissionFactorSet).where(
            EmissionFactorSet.org_id == org_id,
            EmissionFactorSet.source_name == source_name.strip(),
            EmissionFactorSet.version == version.strip(),
            EmissionFactorSet.applicable_year == applicable_year,
            EmissionFactorSet.geography == geography.strip(),
        )
    ).scalar_one_or_none()
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Factor set version '{source_name} v{version} ({applicable_year}, {geography})' "
                "already exists. Create a new version rather than overwriting."
            ),
        )

    validated_rows, resolved_mapping, errors = validate_and_parse_factor_rows(
        file_bytes=file_bytes,
        filename=filename,
        column_mapping=column_mapping,
        default_source_name=source_name,
        default_version=version,
        default_year=applicable_year,
        default_geography=geography,
    )
    if errors:
        raise FactorValidationError(
            message=f"Factor spreadsheet validation failed with {len(errors)} error(s).",
            errors=errors,
        )

    file_hash = hashlib.sha256(file_bytes).hexdigest()
    factor_set = EmissionFactorSet(
        id=uuid.uuid4(),
        org_id=org_id,
        ownership_scope=ownership_scope,
        set_name=set_name.strip(),
        file_name=filename,
        file_hash=file_hash,
        source_name=source_name.strip(),
        source_reference=source_reference,
        version=version.strip(),
        applicable_year=applicable_year,
        geography=geography.strip(),
        effective_from=effective_from,
        effective_to=effective_to,
        approval_status=FactorSetStatus.DRAFT.value,
        column_mapping=resolved_mapping,
        validation_errors=[],
        parent_set_id=parent_set_id,
        created_by=user_id,
    )
    db.add(factor_set)
    db.flush()

    for row in validated_rows:
        eff_f = row["effective_from"] or effective_from
        eff_t = row["effective_to"] or effective_to
        factor = EmissionFactor(
            id=uuid.uuid4(),
            factor_set_id=factor_set.id,
            org_id=org_id,
            ownership_scope=ownership_scope,
            factor_id=row["factor_id"],
            factor_name=row["factor_name"],
            activity=row["factor_name"],
            activity_type=row["activity_type"],
            activity_unit=row["activity_unit"],
            value=row["value"],
            factor_unit=row["factor_unit"],
            gas_type=row["gas_type"],
            scope=row["scope"],
            geography=row["geography"],
            applicable_year=row["applicable_year"],
            effective_from=eff_f,
            effective_to=eff_t,
            source_name=row["source_name"],
            source_ref=row["source_reference"] or source_reference,
            source_reference=row["source_reference"] or source_reference,
            methodology=row["methodology"],
            version=version.strip(),
            approval_status=FactorSetStatus.DRAFT.value,
            gwp_methodology=row["gwp_methodology"],
            allows_negative=row["allows_negative"],
            is_active=True,
            created_by=user_id,
        )
        db.add(factor)

    if org_id is not None:
        db.add(
            AuditEvent(
                id=uuid.uuid4(),
                org_id=org_id,
                user_id=user_id,
                action="factor_set.upload",
                entity_type="emission_factor_set",
                entity_id=str(factor_set.id),
                new_values={
                    "set_name": factor_set.set_name,
                    "source_name": factor_set.source_name,
                    "version": factor_set.version,
                    "factors_count": len(validated_rows),
                    "file_hash": file_hash,
                },
            )
        )

    db.commit()
    db.refresh(factor_set)
    return factor_set


def validate_factor_set(
    db: Session,
    factor_set: EmissionFactorSet,
    user_id: UUID,
) -> EmissionFactorSet:
    """Validate draft factor set and transition status to 'validated'."""
    if factor_set.approval_status in (FactorSetStatus.APPROVED.value, FactorSetStatus.ARCHIVED.value):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Factor set is already '{factor_set.approval_status}' and immutable.",
        )

    factors = db.execute(
        select(EmissionFactor).where(EmissionFactor.factor_set_id == factor_set.id)
    ).scalars().all()
    if not factors:
        raise FactorValidationError("Factor set contains zero emission factors.")

    registry = get_normalization_engine().registry
    errors: List[Dict[str, Any]] = []
    seen_ids: Set[str] = set()

    for f in factors:
        if f.factor_id in seen_ids:
            errors.append({"factor_id": f.factor_id, "message": "Duplicate factor_id in set."})
        seen_ids.add(f.factor_id)
        try:
            parse_factor_unit(f.factor_unit, registry)
        except UnitConversionError as exc:
            errors.append({"factor_id": f.factor_id, "message": exc.message})
        if f.value < Decimal("0") and (not f.allows_negative or not f.methodology):
            errors.append({"factor_id": f.factor_id, "message": "Negative factor without methodology permission."})
        if f.effective_from and f.effective_to and f.effective_to < f.effective_from:
            errors.append({"factor_id": f.factor_id, "message": "Invalid effective date range."})

    factor_set.validation_errors = errors
    if errors:
        db.commit()
        raise FactorValidationError(
            message=f"Factor set validation failed with {len(errors)} error(s).",
            errors=errors,
        )

    factor_set.approval_status = FactorSetStatus.VALIDATED.value
    for f in factors:
        f.approval_status = FactorSetStatus.VALIDATED.value

    db.add(
        FactorApproval(
            id=uuid.uuid4(),
            factor_set_id=factor_set.id,
            org_id=factor_set.org_id,
            approved_by=user_id,
            decision=ApprovalDecision.APPROVED.value,
            action="validated",
            comments=f"Validated {len(factors)} factor(s)",
        )
    )
    if factor_set.org_id:
        db.add(
            AuditEvent(
                id=uuid.uuid4(),
                org_id=factor_set.org_id,
                user_id=user_id,
                action="factor_set.validate",
                entity_type="emission_factor_set",
                entity_id=str(factor_set.id),
                new_values={"approval_status": FactorSetStatus.VALIDATED.value},
            )
        )
    db.commit()
    db.refresh(factor_set)
    return factor_set


def approve_factor_set(
    db: Session,
    factor_set: EmissionFactorSet,
    user_id: UUID,
    comments: Optional[str] = None,
) -> EmissionFactorSet:
    """
    Approve a validated (or draft with passing validation) factor set.
    Once approved, the factor set and its factors become permanently immutable.
    """
    if factor_set.approval_status == FactorSetStatus.APPROVED.value:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Factor set is already approved and immutable.",
        )
    if factor_set.approval_status == FactorSetStatus.ARCHIVED.value:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Archived factor sets cannot be approved.",
        )

    if factor_set.approval_status == FactorSetStatus.DRAFT.value:
        factor_set = validate_factor_set(db, factor_set, user_id)

    now = utc_now()
    factor_set.approval_status = FactorSetStatus.APPROVED.value
    factor_set.approved_by = user_id
    factor_set.approved_at = now

    factors = db.execute(
        select(EmissionFactor).where(EmissionFactor.factor_set_id == factor_set.id)
    ).scalars().all()
    for f in factors:
        f.approval_status = FactorSetStatus.APPROVED.value

    db.add(
        FactorApproval(
            id=uuid.uuid4(),
            factor_set_id=factor_set.id,
            org_id=factor_set.org_id,
            approved_by=user_id,
            decision=ApprovalDecision.APPROVED.value,
            action="approved",
            comments=comments,
            approved_at=now,
        )
    )
    if factor_set.org_id:
        db.add(
            AuditEvent(
                id=uuid.uuid4(),
                org_id=factor_set.org_id,
                user_id=user_id,
                action="factor_set.approve",
                entity_type="emission_factor_set",
                entity_id=str(factor_set.id),
                new_values={
                    "approval_status": FactorSetStatus.APPROVED.value,
                    "version": factor_set.version,
                    "comments": comments,
                },
            )
        )
    db.commit()
    db.refresh(factor_set)
    return factor_set


def archive_factor_set(
    db: Session,
    factor_set: EmissionFactorSet,
    user_id: UUID,
    comments: Optional[str] = None,
) -> EmissionFactorSet:
    """
    Archive a factor set. Historical CalculationResult records remain intact.
    """
    if factor_set.approval_status == FactorSetStatus.ARCHIVED.value:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Factor set is already archived.",
        )

    now = utc_now()
    prev_status = factor_set.approval_status
    factor_set.approval_status = FactorSetStatus.ARCHIVED.value
    factor_set.archived_by = user_id
    factor_set.archived_at = now

    factors = db.execute(
        select(EmissionFactor).where(EmissionFactor.factor_set_id == factor_set.id)
    ).scalars().all()
    for f in factors:
        f.approval_status = FactorSetStatus.ARCHIVED.value
        f.is_active = False

    db.add(
        FactorApproval(
            id=uuid.uuid4(),
            factor_set_id=factor_set.id,
            org_id=factor_set.org_id,
            approved_by=user_id,
            decision=ApprovalDecision.APPROVED.value,
            action="archived",
            comments=comments,
            approved_at=now,
        )
    )
    if factor_set.org_id:
        db.add(
            AuditEvent(
                id=uuid.uuid4(),
                org_id=factor_set.org_id,
                user_id=user_id,
                action="factor_set.archive",
                entity_type="emission_factor_set",
                entity_id=str(factor_set.id),
                old_values={"approval_status": prev_status},
                new_values={"approval_status": FactorSetStatus.ARCHIVED.value, "comments": comments},
            )
        )
    db.commit()
    db.refresh(factor_set)
    return factor_set

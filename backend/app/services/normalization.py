"""
CarbonLedger AI — Deterministic Unit Normalization Engine
=========================================================
Registry-based unit conversion using Python Decimal exclusively.

ARCHITECTURAL RULES:
1. AI / LLMs NEVER perform unit conversions or carbon arithmetic.
2. Original quantity and original unit are ALWAYS preserved verbatim.
3. Normalized quantity and normalized unit are stored separately with the
   exact conversion formula, rule identifier, and rule version.
4. Unknown units and dimensionally incompatible conversions are rejected.
5. Mass <-> Volume conversion is strictly prohibited without a verified density
   (kg/L) and compatible material information.
6. Activity quantities are NEVER silently estimated or rounded.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Dict, List, Optional, Tuple

from app.core.exceptions import UnitConversionError

RULE_ENGINE_VERSION = "1.0.0"

# Known materials incompatible with liquid volume-mass fuel density conversion
NON_VOLUME_MASS_MATERIALS = {
    "electricity",
    "grid_electricity",
    "solar",
    "wind",
    "distance",
    "passenger_km",
    "tonne_km",
}


def format_decimal_exact(value: Decimal) -> str:
    """
    Format a Decimal cleanly without scientific notation and without
    altering mathematical value (strips redundant fractional zeros only).
    """
    text = format(value, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text or "0"


def apply_display_rounding(value: Decimal, decimal_places: int = 6) -> Decimal:
    """
    Explicit rounding helper ONLY for display or explicit DB column quantization.
    Never called silently during intermediate arithmetic.
    """
    quant = Decimal("1").scaleb(-decimal_places)
    return value.quantize(quant, rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class ConversionRule:
    """Immutable definition of a deterministic unit normalization rule."""

    rule_id: str
    version: str
    canonical_unit: str
    target_unit: str
    dimension: str  # "energy" | "volume" | "distance" | "mass"
    factor: Decimal
    aliases: Tuple[str, ...]
    description: str


@dataclass(frozen=True)
class DensityContext:
    """Verified material density context required for mass <-> volume conversion."""

    density_kg_per_litre: Decimal
    material_name: str
    verified: bool = False
    source_reference: Optional[str] = None


@dataclass(frozen=True)
class NormalizationResult:
    """Complete, auditable output from a deterministic unit normalization."""

    original_quantity: Decimal
    original_unit: str
    canonical_input_unit: str
    normalized_quantity: Decimal
    normalized_unit: str
    dimension: str
    conversion_factor: Decimal
    formula: str
    rule_id: str
    rule_version: str
    is_identity: bool


def _clean_unit_token(raw_unit: str) -> str:
    """Normalize whitespace, unicode superscripts, and case for alias lookup."""
    token = raw_unit.strip().lower()
    token = token.replace("³", "3").replace("^3", "3").replace("²", "2")
    token = re.sub(r"\s+", " ", token)
    return token


class UnitConversionRegistry:
    """
    Extensible registry of deterministic conversion rules.
    Additional rules can be registered via `register_rule()` without modifying
    the calculation engine.
    """

    def __init__(self) -> None:
        self._rules_by_alias: Dict[str, ConversionRule] = {}
        self._rules_by_id: Dict[str, ConversionRule] = {}
        self._canonical_targets: Dict[str, str] = {
            "energy": "kWh",
            "volume": "litres",
            "distance": "km",
            "mass": "kg",
        }
        self._register_default_rules()

    def register_rule(self, rule: ConversionRule) -> None:
        """Register a unit conversion rule and all of its aliases."""
        self._rules_by_id[rule.rule_id] = rule
        for alias in rule.aliases:
            cleaned = _clean_unit_token(alias)
            self._rules_by_alias[cleaned] = rule

    def _register_default_rules(self) -> None:
        # ── Energy -> kWh ────────────────────────────────────────
        self.register_rule(
            ConversionRule(
                rule_id="NORM_ENERGY_KWH_IDENTITY",
                version="1.0.0",
                canonical_unit="kWh",
                target_unit="kWh",
                dimension="energy",
                factor=Decimal("1"),
                aliases=(
                    "kwh",
                    "kw-h",
                    "kw h",
                    "kilowatt-hour",
                    "kilowatt-hours",
                    "kilowatt hour",
                    "kilowatt hours",
                ),
                description="Identity rule for kilowatt-hours (kWh)",
            )
        )
        self.register_rule(
            ConversionRule(
                rule_id="NORM_ENERGY_MWH_TO_KWH",
                version="1.0.0",
                canonical_unit="MWh",
                target_unit="kWh",
                dimension="energy",
                factor=Decimal("1000"),
                aliases=(
                    "mwh",
                    "mw-h",
                    "mw h",
                    "megawatt-hour",
                    "megawatt-hours",
                    "megawatt hour",
                    "megawatt hours",
                ),
                description="Convert megawatt-hours (MWh) to kilowatt-hours (kWh): multiply by 1000",
            )
        )
        self.register_rule(
            ConversionRule(
                rule_id="NORM_ENERGY_GWH_TO_KWH",
                version="1.0.0",
                canonical_unit="GWh",
                target_unit="kWh",
                dimension="energy",
                factor=Decimal("1000000"),
                aliases=(
                    "gwh",
                    "gw-h",
                    "gigawatt-hour",
                    "gigawatt-hours",
                    "gigawatt hour",
                    "gigawatt hours",
                ),
                description="Convert gigawatt-hours (GWh) to kilowatt-hours (kWh): multiply by 1000000",
            )
        )
        self.register_rule(
            ConversionRule(
                rule_id="NORM_ENERGY_WH_TO_KWH",
                version="1.0.0",
                canonical_unit="Wh",
                target_unit="kWh",
                dimension="energy",
                factor=Decimal("0.001"),
                aliases=("wh", "watt-hour", "watt-hours", "watt hour", "watt hours"),
                description="Convert watt-hours (Wh) to kilowatt-hours (kWh): multiply by 0.001",
            )
        )

        # ── Volume -> litres ─────────────────────────────────────
        self.register_rule(
            ConversionRule(
                rule_id="NORM_VOLUME_LITRES_IDENTITY",
                version="1.0.0",
                canonical_unit="litres",
                target_unit="litres",
                dimension="volume",
                factor=Decimal("1"),
                aliases=("l", "litre", "litres", "liter", "liters", "ltr", "ltrs"),
                description="Identity rule for litres",
            )
        )
        self.register_rule(
            ConversionRule(
                rule_id="NORM_VOLUME_KL_TO_LITRES",
                version="1.0.0",
                canonical_unit="kL",
                target_unit="litres",
                dimension="volume",
                factor=Decimal("1000"),
                aliases=("kl", "kilolitre", "kilolitres", "kiloliter", "kiloliters"),
                description="Convert kilolitres (kL) to litres: multiply by 1000",
            )
        )
        self.register_rule(
            ConversionRule(
                rule_id="NORM_VOLUME_M3_TO_LITRES",
                version="1.0.0",
                canonical_unit="m3",
                target_unit="litres",
                dimension="volume",
                factor=Decimal("1000"),
                aliases=(
                    "m3",
                    "cbm",
                    "cu m",
                    "cu.m",
                    "cubic metre",
                    "cubic metres",
                    "cubic meter",
                    "cubic meters",
                ),
                description="Convert cubic metres (m3) to litres: multiply by 1000",
            )
        )
        self.register_rule(
            ConversionRule(
                rule_id="NORM_VOLUME_ML_TO_LITRES",
                version="1.0.0",
                canonical_unit="mL",
                target_unit="litres",
                dimension="volume",
                factor=Decimal("0.001"),
                aliases=("ml", "millilitre", "millilitres", "milliliter", "milliliters"),
                description="Convert millilitres (mL) to litres: multiply by 0.001",
            )
        )

        # ── Distance -> km ───────────────────────────────────────
        self.register_rule(
            ConversionRule(
                rule_id="NORM_DISTANCE_KM_IDENTITY",
                version="1.0.0",
                canonical_unit="km",
                target_unit="km",
                dimension="distance",
                factor=Decimal("1"),
                aliases=(
                    "km",
                    "kms",
                    "kilometre",
                    "kilometres",
                    "kilometer",
                    "kilometers",
                ),
                description="Identity rule for kilometres (km)",
            )
        )
        self.register_rule(
            ConversionRule(
                rule_id="NORM_DISTANCE_MILES_TO_KM",
                version="1.0.0",
                canonical_unit="miles",
                target_unit="km",
                dimension="distance",
                factor=Decimal("1.609344"),
                aliases=("mi", "mile", "miles"),
                description="Convert miles to kilometres (km): multiply by 1.609344",
            )
        )
        self.register_rule(
            ConversionRule(
                rule_id="NORM_DISTANCE_M_TO_KM",
                version="1.0.0",
                canonical_unit="m",
                target_unit="km",
                dimension="distance",
                factor=Decimal("0.001"),
                aliases=("m", "metre", "metres", "meter", "meters"),
                description="Convert metres (m) to kilometres (km): multiply by 0.001",
            )
        )

        # ── Mass -> kg ───────────────────────────────────────────
        self.register_rule(
            ConversionRule(
                rule_id="NORM_MASS_KG_IDENTITY",
                version="1.0.0",
                canonical_unit="kg",
                target_unit="kg",
                dimension="mass",
                factor=Decimal("1"),
                aliases=("kg", "kgs", "kilogram", "kilograms", "kilogramme", "kilogrammes"),
                description="Identity rule for kilograms (kg)",
            )
        )
        self.register_rule(
            ConversionRule(
                rule_id="NORM_MASS_TONNES_TO_KG",
                version="1.0.0",
                canonical_unit="tonnes",
                target_unit="kg",
                dimension="mass",
                factor=Decimal("1000"),
                aliases=(
                    "t",
                    "mt",
                    "tonne",
                    "tonnes",
                    "metric ton",
                    "metric tons",
                    "metric tonne",
                    "metric tonnes",
                ),
                description="Convert metric tonnes to kilograms (kg): multiply by 1000",
            )
        )
        self.register_rule(
            ConversionRule(
                rule_id="NORM_MASS_G_TO_KG",
                version="1.0.0",
                canonical_unit="g",
                target_unit="kg",
                dimension="mass",
                factor=Decimal("0.001"),
                aliases=("g", "gram", "grams", "gramme", "grammes"),
                description="Convert grams (g) to kilograms (kg): multiply by 0.001",
            )
        )

    def resolve(self, raw_unit: str) -> ConversionRule:
        """Resolve an input unit string to its registered ConversionRule."""
        if not raw_unit or not isinstance(raw_unit, str) or not raw_unit.strip():
            raise UnitConversionError(
                from_unit=str(raw_unit),
                to_unit="canonical",
                reason="Unit cannot be empty.",
            )
        cleaned = _clean_unit_token(raw_unit)
        rule = self._rules_by_alias.get(cleaned)
        if not rule:
            raise UnitConversionError(
                from_unit=raw_unit,
                to_unit="canonical",
                reason=(
                    f"Unknown or ambiguous unit '{raw_unit}'. "
                    "Supported dimensions: energy (kWh, MWh, GWh, Wh), "
                    "volume (litres, kL, m3, mL), distance (km, miles, m), "
                    "mass (kg, tonnes, g)."
                ),
            )
        return rule

    def list_rules(self) -> List[ConversionRule]:
        """Return all registered conversion rules."""
        return list(self._rules_by_id.values())

    def get_canonical_unit_for_dimension(self, dimension: str) -> str:
        if dimension not in self._canonical_targets:
            raise UnitConversionError(
                from_unit=dimension,
                to_unit="canonical",
                reason=f"Unsupported unit dimension '{dimension}'.",
            )
        return self._canonical_targets[dimension]


def parse_strict_decimal(value: object) -> Decimal:
    """
    Parse quantity into a finite non-negative Python Decimal.
    Rejects booleans, NaN, Infinity, non-numeric strings, and negative values.
    """
    if isinstance(value, bool):
        raise UnitConversionError(
            from_unit="quantity",
            to_unit="Decimal",
            reason="Boolean values are not valid activity quantities.",
        )

    if isinstance(value, Decimal):
        dec = value
    elif isinstance(value, int):
        dec = Decimal(value)
    elif isinstance(value, float):
        # Convert via str() to avoid binary IEEE-754 representation drift
        dec = Decimal(str(value))
    elif isinstance(value, str):
        stripped = value.strip().replace(",", "")
        if not stripped:
            raise UnitConversionError(
                from_unit="quantity",
                to_unit="Decimal",
                reason="Activity quantity cannot be empty.",
            )
        try:
            dec = Decimal(stripped)
        except InvalidOperation as exc:
            raise UnitConversionError(
                from_unit=value,
                to_unit="Decimal",
                reason=f"Invalid numerical activity quantity: '{value}'.",
            ) from exc
    else:
        raise UnitConversionError(
            from_unit=str(value),
            to_unit="Decimal",
            reason=f"Unsupported quantity type: {type(value).__name__}.",
        )

    if not dec.is_finite():
        raise UnitConversionError(
            from_unit=str(value),
            to_unit="Decimal",
            reason="Activity quantity must be a finite number (NaN/Infinity prohibited).",
        )

    if dec < Decimal("0"):
        raise UnitConversionError(
            from_unit=str(value),
            to_unit="Decimal",
            reason=f"Activity quantity cannot be negative ({dec}).",
        )

    return dec


class UnitNormalizationEngine:
    """
    Deterministic Python Decimal unit normalization service.
    """

    def __init__(self, registry: Optional[UnitConversionRegistry] = None) -> None:
        self.registry = registry or UnitConversionRegistry()

    def normalize(
        self,
        quantity: object,
        unit: str,
        target_unit: Optional[str] = None,
        expected_dimension: Optional[str] = None,
        density: Optional[DensityContext] = None,
    ) -> NormalizationResult:
        """
        Deterministically normalize `quantity` in `unit` using registered rules.

        Args:
            quantity: Numerical value (Decimal, int, str, or finite non-negative float).
            unit: Source unit string (aliases and capitalization handled safely).
            target_unit: Optional explicit target unit; defaults to dimension's canonical unit.
            expected_dimension: Optional dimension guard (e.g. 'energy', 'volume').
            density: Required when converting between 'mass' and 'volume'.

        Raises:
            UnitConversionError: For invalid quantities, unknown units, dimension mismatches,
                                 or mass <-> volume conversion without verified density.
        """
        dec_qty = parse_strict_decimal(quantity)
        src_rule = self.registry.resolve(unit)

        if target_unit is not None:
            dst_rule = self.registry.resolve(target_unit)
        else:
            canonical_target = self.registry.get_canonical_unit_for_dimension(src_rule.dimension)
            dst_rule = self.registry.resolve(canonical_target)

        if expected_dimension and dst_rule.dimension != expected_dimension:
            raise UnitConversionError(
                from_unit=unit,
                to_unit=dst_rule.canonical_unit,
                reason=(
                    f"Dimensionally incompatible unit '{unit}' ({src_rule.dimension}) "
                    f"for expected dimension '{expected_dimension}'."
                ),
            )

        # Case 1: Same dimension
        if src_rule.dimension == dst_rule.dimension:
            # src_rule.factor converts src -> dimension canonical unit
            # dst_rule.factor converts dst -> dimension canonical unit
            if dst_rule.factor == Decimal("1"):
                effective_factor = src_rule.factor
                normalized_qty = dec_qty * effective_factor
                rule_id = src_rule.rule_id
                rule_version = src_rule.version
            else:
                effective_factor = src_rule.factor / dst_rule.factor
                normalized_qty = (dec_qty * src_rule.factor) / dst_rule.factor
                rule_id = f"{src_rule.rule_id}_TO_{dst_rule.canonical_unit.upper()}"
                rule_version = RULE_ENGINE_VERSION

            is_identity = (
                src_rule.canonical_unit == dst_rule.canonical_unit
                and effective_factor == Decimal("1")
            )

            formula = (
                f"{format_decimal_exact(dec_qty)} {src_rule.canonical_unit} "
                f"* {format_decimal_exact(effective_factor)} "
                f"= {format_decimal_exact(normalized_qty)} {dst_rule.canonical_unit}"
            )

            return NormalizationResult(
                original_quantity=dec_qty,
                original_unit=unit.strip(),
                canonical_input_unit=src_rule.canonical_unit,
                normalized_quantity=normalized_qty,
                normalized_unit=dst_rule.canonical_unit,
                dimension=dst_rule.dimension,
                conversion_factor=effective_factor,
                formula=formula,
                rule_id=rule_id,
                rule_version=rule_version,
                is_identity=is_identity,
            )

        # Case 2: Cross-dimension Mass <-> Volume
        if {src_rule.dimension, dst_rule.dimension} == {"mass", "volume"}:
            if density is None or not density.verified:
                raise UnitConversionError(
                    from_unit=unit,
                    to_unit=dst_rule.canonical_unit,
                    reason=(
                        f"Cannot convert {src_rule.dimension} ('{unit}') to "
                        f"{dst_rule.dimension} ('{dst_rule.canonical_unit}') without a "
                        "verified density (kg/L) and compatible material information."
                    ),
                )

            material_clean = (density.material_name or "").strip().lower()
            if not material_clean or material_clean in NON_VOLUME_MASS_MATERIALS:
                raise UnitConversionError(
                    from_unit=unit,
                    to_unit=dst_rule.canonical_unit,
                    reason=(
                        f"Compatible material information is required for density conversion "
                        f"(got '{density.material_name}')."
                    ),
                )

            density_val = parse_strict_decimal(density.density_kg_per_litre)
            if density_val <= Decimal("0"):
                raise UnitConversionError(
                    from_unit=unit,
                    to_unit=dst_rule.canonical_unit,
                    reason="Verified density (kg/L) must be strictly greater than zero.",
                )

            if src_rule.dimension == "mass" and dst_rule.dimension == "volume":
                # kg = qty * src_to_kg; litres = kg / density; target = litres / dst_to_litres
                kg_val = dec_qty * src_rule.factor
                litres_val = kg_val / density_val
                normalized_qty = litres_val / dst_rule.factor
                effective_factor = (src_rule.factor / density_val) / dst_rule.factor
                formula = (
                    f"({format_decimal_exact(dec_qty)} {src_rule.canonical_unit} * "
                    f"{format_decimal_exact(src_rule.factor)} kg/{src_rule.canonical_unit}) / "
                    f"{format_decimal_exact(density_val)} kg/L ({density.material_name}) = "
                    f"{format_decimal_exact(normalized_qty)} {dst_rule.canonical_unit}"
                )
                rule_id = "NORM_DENSITY_MASS_TO_VOLUME"
            else:
                # litres = qty * src_to_litres; kg = litres * density; target = kg / dst_to_kg
                litres_val = dec_qty * src_rule.factor
                kg_val = litres_val * density_val
                normalized_qty = kg_val / dst_rule.factor
                effective_factor = (src_rule.factor * density_val) / dst_rule.factor
                formula = (
                    f"({format_decimal_exact(dec_qty)} {src_rule.canonical_unit} * "
                    f"{format_decimal_exact(src_rule.factor)} L/{src_rule.canonical_unit}) * "
                    f"{format_decimal_exact(density_val)} kg/L ({density.material_name}) = "
                    f"{format_decimal_exact(normalized_qty)} {dst_rule.canonical_unit}"
                )
                rule_id = "NORM_DENSITY_VOLUME_TO_MASS"

            return NormalizationResult(
                original_quantity=dec_qty,
                original_unit=unit.strip(),
                canonical_input_unit=src_rule.canonical_unit,
                normalized_quantity=normalized_qty,
                normalized_unit=dst_rule.canonical_unit,
                dimension=dst_rule.dimension,
                conversion_factor=effective_factor,
                formula=formula,
                rule_id=rule_id,
                rule_version=RULE_ENGINE_VERSION,
                is_identity=False,
            )

        # Case 3: Dimensionally incompatible
        raise UnitConversionError(
            from_unit=unit,
            to_unit=dst_rule.canonical_unit,
            reason=(
                f"Dimensionally incompatible conversion: '{unit}' ({src_rule.dimension}) "
                f"cannot be converted to '{dst_rule.canonical_unit}' ({dst_rule.dimension})."
            ),
        )


# Module-level singleton instance for standard application use
_default_engine = UnitNormalizationEngine()


def get_normalization_engine() -> UnitNormalizationEngine:
    """Return the shared deterministic UnitNormalizationEngine instance."""
    return _default_engine

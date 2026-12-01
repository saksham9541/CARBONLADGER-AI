"""
CarbonLedger AI — Calculation Engine & Worksheet Schemas
========================================================
Pydantic v2 request and response schemas for calculation runs,
granular calculation results, matching diagnostics, and execution logs.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any, Dict, List, Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class CalculationRunRequest(BaseModel):
    organization_id: UUID
    reporting_period_id: Optional[UUID] = None
    factor_set_id: Optional[UUID] = None
    activity_ids: Optional[List[UUID]] = None
    manual_factor_selections: Optional[Dict[UUID, UUID]] = None
    allow_unverified_override: bool = False
    override_reason: Optional[str] = Field(None, max_length=1000)


class CalculationRunResponse(BaseModel):
    id: UUID
    organization_id: UUID
    reporting_period_id: Optional[UUID] = None
    factor_set_id: Optional[UUID] = None
    factor_set_version: Optional[str] = None
    status: str
    calc_engine_version: str
    rounding_policy: str
    total_records_processed: int
    matched_count: int
    missing_count: int
    ambiguous_count: int
    error_count: int
    total_emissions_kg_co2e: Decimal
    total_emissions_t_co2e: Decimal
    scope1_kg_co2e: Decimal
    scope2_kg_co2e: Decimal
    scope3_kg_co2e: Decimal
    triggered_by: Optional[UUID] = None
    started_at: datetime
    completed_at: Optional[datetime] = None
    error_summary: Optional[str] = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True, protected_namespaces=())


class CalculationResultResponse(BaseModel):
    id: UUID
    organization_id: UUID
    reporting_period_id: Optional[UUID] = None
    run_id: UUID
    activity_record_id: UUID
    activity_type: Optional[str] = None
    activity_description: Optional[str] = None
    original_quantity: Optional[Decimal] = None
    original_unit: Optional[str] = None
    emission_factor_id: Optional[UUID] = None
    factor_set_id: Optional[UUID] = None
    factor_version: Optional[str] = None
    factor_name: Optional[str] = None
    factor_source: Optional[str] = None
    activity_quantity: Optional[Decimal] = None
    activity_unit: Optional[str] = None
    emission_factor_value: Optional[Decimal] = None
    emission_factor_unit: Optional[str] = None
    formula: Optional[str] = None
    unrounded_emissions: Optional[Decimal] = None
    rounded_emissions: Optional[Decimal] = None
    emissions_t_co2e: Optional[Decimal] = None
    result_unit: str
    scope: Optional[str] = None
    calculation_status: str
    match_outcome: str
    candidate_factor_ids: Optional[List[Dict[str, Any]]] = None
    warnings: Optional[List[str]] = None
    gas_breakdown: Optional[Dict[str, Any]] = None
    is_manual_factor_override: bool
    override_reason: Optional[str] = None
    is_stale: bool
    stale_reason: Optional[str] = None
    evidence_file_id: Optional[UUID] = None
    source_locator: Optional[str] = None
    normalization_rule_id: Optional[str] = None
    calc_engine_version: str
    created_at: datetime

    model_config = ConfigDict(from_attributes=True, protected_namespaces=())


class CalculationLogResponse(BaseModel):
    id: UUID
    organization_id: UUID
    run_id: UUID
    activity_record_id: Optional[UUID] = None
    emission_factor_id: Optional[UUID] = None
    level: str
    match_outcome: str
    formula_version: str
    message: str
    details: Optional[Dict[str, Any]] = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True, protected_namespaces=())


class PaginatedCalculationRunResponse(BaseModel):
    items: List[CalculationRunResponse]
    total: int
    page: int
    size: int
    pages: int


class PaginatedCalculationResultResponse(BaseModel):
    items: List[CalculationResultResponse]
    total: int
    page: int
    size: int
    pages: int


class ActivityFactorMatchesResponse(BaseModel):
    activity_record_id: UUID
    outcome: str
    matched_factor: Optional[Dict[str, Any]] = None
    candidates: List[Dict[str, Any]] = Field(default_factory=list)
    reasons: List[str] = Field(default_factory=list)
    diagnostics: Dict[str, Any] = Field(default_factory=dict)


class SelectManualFactorRequest(BaseModel):
    emission_factor_id: UUID
    reason: str = Field(..., min_length=3, max_length=1000)

"""
CarbonLedger AI — Emission Factor Registry Schemas
==================================================
Pydantic v2 request and response schemas for CSV/XLSX preview,
versioned factor set uploads, validation, approvals, and queries.
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any, Dict, List, Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class FactorPreviewResponse(BaseModel):
    file_name: str
    file_hash: str
    headers: List[str]
    total_rows: int
    sample_rows: List[Dict[str, Any]]
    suggested_mapping: Dict[str, Optional[str]]


class FactorApprovalRecordResponse(BaseModel):
    id: UUID
    factor_set_id: Optional[UUID] = None
    org_id: Optional[UUID] = None
    approved_by: UUID
    approved_by_email: Optional[str] = None
    decision: str
    action: str
    comments: Optional[str] = None
    approved_at: datetime

    model_config = ConfigDict(from_attributes=True, protected_namespaces=())


class EmissionFactorResponse(BaseModel):
    id: UUID
    organization_id: Optional[UUID] = None
    factor_set_id: Optional[UUID] = None
    ownership_scope: str
    factor_id: str
    factor_name: str
    activity_type: str
    activity_unit: str
    factor_value: Decimal
    factor_unit: str
    gas_type: str
    scope: str
    geography: str
    applicable_year: int
    effective_from: Optional[date] = None
    effective_to: Optional[date] = None
    source_name: str
    source_reference: Optional[str] = None
    methodology: Optional[str] = None
    version: str
    approval_status: str
    gwp_methodology: Optional[str] = None
    allows_negative: bool
    is_active: bool
    created_by: Optional[UUID] = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True, protected_namespaces=())


class EmissionFactorSetResponse(BaseModel):
    id: UUID
    organization_id: Optional[UUID] = None
    ownership_scope: str
    set_name: str
    file_name: str
    file_hash: str
    source_name: str
    source_reference: Optional[str] = None
    version: str
    applicable_year: int
    geography: str
    effective_from: Optional[date] = None
    effective_to: Optional[date] = None
    approval_status: str
    column_mapping: Optional[Dict[str, Any]] = None
    validation_errors: Optional[List[Dict[str, Any]]] = None
    parent_set_id: Optional[UUID] = None
    created_by: Optional[UUID] = None
    approved_by: Optional[UUID] = None
    approved_at: Optional[datetime] = None
    archived_by: Optional[UUID] = None
    archived_at: Optional[datetime] = None
    factor_count: int = 0
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True, protected_namespaces=())


class EmissionFactorSetDetailResponse(BaseModel):
    factor_set: EmissionFactorSetResponse
    factors: List[EmissionFactorResponse]
    approvals: List[FactorApprovalRecordResponse]


class PaginatedEmissionFactorResponse(BaseModel):
    items: List[EmissionFactorResponse]
    total: int
    page: int
    size: int
    pages: int


class PaginatedEmissionFactorSetResponse(BaseModel):
    items: List[EmissionFactorSetResponse]
    total: int
    page: int
    size: int
    pages: int


class FactorSetDecisionRequest(BaseModel):
    comments: Optional[str] = Field(None, max_length=1000)

"""
CarbonLedger AI — Emission Factor Registry Router
==================================================
Authenticated, tenant-isolated endpoints for previewing, uploading,
validating, approving, archiving, and querying versioned emission factors.
"""

from __future__ import annotations

import json
import math
from datetime import date
from typing import Dict, List, Optional
from uuid import UUID

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    UploadFile,
    status,
)
from sqlalchemy import desc, func, or_, select
from sqlalchemy.orm import Session

from app.api.routers.activities import _get_accessible_org_ids, _require_org_membership
from app.core.auth import get_current_user
from app.core.database import get_db
from app.core.logging import get_logger
from app.models.enums import FactorOwnershipScope, UserRole
from app.models.factor import EmissionFactor, EmissionFactorSet, FactorApproval
from app.models.organization import UserProfile
from app.schemas.factors import (
    EmissionFactorResponse,
    EmissionFactorSetDetailResponse,
    EmissionFactorSetResponse,
    FactorApprovalRecordResponse,
    FactorPreviewResponse,
    FactorSetDecisionRequest,
    PaginatedEmissionFactorResponse,
    PaginatedEmissionFactorSetResponse,
)
from app.services.approval_workflow import mark_submitted_worksheets_stale
from app.services.factor_registry import (
    approve_factor_set,
    archive_factor_set,
    create_factor_set_from_upload,
    preview_factor_spreadsheet,
    validate_factor_set,
)

router = APIRouter(tags=["Emission Factors"])
logger = get_logger(__name__)

ALL_ROLES = [UserRole.ADMIN.value, UserRole.ANALYST.value, UserRole.AUDITOR.value]
WRITE_ROLES = [UserRole.ADMIN.value, UserRole.ANALYST.value]
APPROVE_ROLES = [UserRole.ADMIN.value]


def _to_factor_set_response(fs: EmissionFactorSet, factor_count: int) -> EmissionFactorSetResponse:
    return EmissionFactorSetResponse(
        id=fs.id,
        organization_id=fs.org_id,
        ownership_scope=fs.ownership_scope,
        set_name=fs.set_name,
        file_name=fs.file_name,
        file_hash=fs.file_hash,
        source_name=fs.source_name,
        source_reference=fs.source_reference,
        version=fs.version,
        applicable_year=fs.applicable_year,
        geography=fs.geography,
        effective_from=fs.effective_from,
        effective_to=fs.effective_to,
        approval_status=fs.approval_status,
        column_mapping=fs.column_mapping,
        validation_errors=fs.validation_errors,
        parent_set_id=fs.parent_set_id,
        created_by=fs.created_by,
        approved_by=fs.approved_by,
        approved_at=fs.approved_at,
        archived_by=fs.archived_by,
        archived_at=fs.archived_at,
        factor_count=factor_count,
        created_at=fs.created_at,
        updated_at=fs.updated_at,
    )


def _to_factor_response(f: EmissionFactor) -> EmissionFactorResponse:
    return EmissionFactorResponse(
        id=f.id,
        organization_id=f.org_id,
        factor_set_id=f.factor_set_id,
        ownership_scope=f.ownership_scope,
        factor_id=f.factor_id,
        factor_name=f.factor_name or f.activity,
        activity_type=f.activity_type or f.activity,
        activity_unit=f.activity_unit,
        factor_value=f.value,
        factor_unit=f.factor_unit,
        gas_type=f.gas_type,
        scope=f.scope,
        geography=f.geography,
        applicable_year=f.applicable_year,
        effective_from=f.effective_from,
        effective_to=f.effective_to,
        source_name=f.source_name,
        source_reference=f.source_reference or f.source_ref,
        methodology=f.methodology,
        version=f.version,
        approval_status=f.approval_status,
        gwp_methodology=f.gwp_methodology,
        allows_negative=f.allows_negative,
        is_active=f.is_active,
        created_by=f.created_by,
        created_at=f.created_at,
    )


def _get_factor_set_with_rbac(
    db: Session,
    set_id: UUID,
    current_user: UserProfile,
    allowed_roles: List[str],
    allow_public_read: bool = True,
) -> EmissionFactorSet:
    fs = db.execute(select(EmissionFactorSet).where(EmissionFactorSet.id == set_id)).scalar_one_or_none()
    if not fs:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Emission factor set '{set_id}' not found",
        )

    if fs.ownership_scope == FactorOwnershipScope.PUBLIC_SHARED.value and fs.org_id is None:
        if allow_public_read and allowed_roles == ALL_ROLES:
            return fs
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Shared public factor sets cannot be mutated by tenant members directly",
        )

    if fs.org_id is None:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")

    _require_org_membership(db, current_user, fs.org_id, allowed_roles)
    return fs


@router.post(
    "/emission-factors/preview",
    response_model=FactorPreviewResponse,
    summary="Preview CSV/XLSX factor spreadsheet and auto-suggest column mapping",
)
async def preview_factor_file(
    file: UploadFile = File(...),
    _current_user: UserProfile = Depends(get_current_user),
) -> FactorPreviewResponse:
    content = await file.read()
    preview = preview_factor_spreadsheet(content, file.filename or "factors.csv")
    return FactorPreviewResponse(**preview)


@router.post(
    "/emission-factors/upload",
    response_model=EmissionFactorSetDetailResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Upload and validate versioned CSV/XLSX emission factor set",
    description="Creates a draft EmissionFactorSet with validated Decimal factors. Requires Analyst or Admin role.",
)
async def upload_factor_set(
    file: UploadFile = File(...),
    organization_id: UUID = Form(...),
    set_name: str = Form(...),
    source_name: str = Form(...),
    version: str = Form(...),
    applicable_year: int = Form(...),
    geography: str = Form(...),
    ownership_scope: str = Form(FactorOwnershipScope.ORGANIZATION.value),
    effective_from: Optional[date] = Form(None),
    effective_to: Optional[date] = Form(None),
    source_reference: Optional[str] = Form(None),
    column_mapping_json: Optional[str] = Form(None),
    parent_set_id: Optional[UUID] = Form(None),
    current_user: UserProfile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> EmissionFactorSetDetailResponse:
    if ownership_scope not in (
        FactorOwnershipScope.ORGANIZATION.value,
        FactorOwnershipScope.PUBLIC_SHARED.value,
    ):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="ownership_scope must be 'organization' or 'public_shared'",
        )

    # Require Admin for public_shared, Analyst or Admin for organization-owned
    req_roles = APPROVE_ROLES if ownership_scope == FactorOwnershipScope.PUBLIC_SHARED.value else WRITE_ROLES
    _require_org_membership(db, current_user, organization_id, req_roles)

    parsed_mapping: Optional[Dict[str, str]] = None
    if column_mapping_json and column_mapping_json.strip():
        try:
            raw_map = json.loads(column_mapping_json)
            if not isinstance(raw_map, dict):
                raise ValueError("column_mapping_json must be a JSON object")
            parsed_mapping = {str(k): str(v) for k, v in raw_map.items() if v}
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"Invalid column_mapping_json: {str(exc)}",
            )

    content = await file.read()
    effective_org_id = (
        None if ownership_scope == FactorOwnershipScope.PUBLIC_SHARED.value else organization_id
    )

    factor_set = create_factor_set_from_upload(
        db=db,
        org_id=effective_org_id,
        ownership_scope=ownership_scope,
        user_id=current_user.id,
        file_bytes=content,
        filename=file.filename or "factors.csv",
        set_name=set_name,
        source_name=source_name,
        version=version,
        applicable_year=applicable_year,
        geography=geography,
        effective_from=effective_from,
        effective_to=effective_to,
        source_reference=source_reference,
        column_mapping=parsed_mapping,
        parent_set_id=parent_set_id,
    )

    factors = db.execute(
        select(EmissionFactor).where(EmissionFactor.factor_set_id == factor_set.id)
    ).scalars().all()

    return EmissionFactorSetDetailResponse(
        factor_set=_to_factor_set_response(factor_set, len(factors)),
        factors=[_to_factor_response(f) for f in factors],
        approvals=[],
    )


@router.get(
    "/emission-factors",
    response_model=PaginatedEmissionFactorResponse,
    summary="List emission factors with pagination, search, and filtering",
)
def list_emission_factors(
    organization_id: Optional[UUID] = Query(None),
    factor_set_id: Optional[UUID] = Query(None),
    activity_type: Optional[str] = Query(None),
    scope: Optional[str] = Query(None),
    geography: Optional[str] = Query(None),
    applicable_year: Optional[int] = Query(None),
    approval_status: Optional[str] = Query(None),
    include_public_shared: bool = Query(True),
    search: Optional[str] = Query(None),
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
    current_user: UserProfile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> PaginatedEmissionFactorResponse:
    if organization_id is not None:
        _require_org_membership(db, current_user, organization_id, ALL_ROLES)
        scoped_org_ids = [organization_id]
    else:
        scoped_org_ids = _get_accessible_org_ids(db, current_user.id)

    if not scoped_org_ids and not include_public_shared:
        return PaginatedEmissionFactorResponse(items=[], total=0, page=page, size=size, pages=0)

    if include_public_shared:
        ownership_cond = or_(
            EmissionFactor.org_id.in_(scoped_org_ids) if scoped_org_ids else False,
            EmissionFactor.ownership_scope == FactorOwnershipScope.PUBLIC_SHARED.value,
        )
    else:
        ownership_cond = EmissionFactor.org_id.in_(scoped_org_ids)

    stmt = select(EmissionFactor).where(ownership_cond)

    if factor_set_id is not None:
        stmt = stmt.where(EmissionFactor.factor_set_id == factor_set_id)
    if activity_type:
        stmt = stmt.where(EmissionFactor.activity_type.ilike(activity_type.strip()))
    if scope:
        stmt = stmt.where(EmissionFactor.scope == scope.strip())
    if geography:
        stmt = stmt.where(EmissionFactor.geography.ilike(geography.strip()))
    if applicable_year is not None:
        stmt = stmt.where(EmissionFactor.applicable_year == applicable_year)
    if approval_status:
        stmt = stmt.where(EmissionFactor.approval_status == approval_status.strip())
    if search and search.strip():
        pat = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                EmissionFactor.factor_id.ilike(pat),
                EmissionFactor.factor_name.ilike(pat),
                EmissionFactor.activity_type.ilike(pat),
                EmissionFactor.source_name.ilike(pat),
                EmissionFactor.geography.ilike(pat),
                EmissionFactor.factor_unit.ilike(pat),
            )
        )

    total = db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    rows = db.execute(
        stmt.order_by(desc(EmissionFactor.created_at), EmissionFactor.factor_id)
        .offset((page - 1) * size)
        .limit(size)
    ).scalars().all()
    pages = math.ceil(total / size) if total > 0 else 0

    return PaginatedEmissionFactorResponse(
        items=[_to_factor_response(f) for f in rows],
        total=total,
        page=page,
        size=size,
        pages=pages,
    )


@router.get(
    "/emission-factors/{factor_uuid}",
    response_model=EmissionFactorResponse,
    summary="Get single emission factor details",
)
def get_emission_factor(
    factor_uuid: UUID,
    current_user: UserProfile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> EmissionFactorResponse:
    factor = db.execute(
        select(EmissionFactor).where(EmissionFactor.id == factor_uuid)
    ).scalar_one_or_none()
    if not factor:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Emission factor '{factor_uuid}' not found",
        )

    if factor.ownership_scope != FactorOwnershipScope.PUBLIC_SHARED.value:
        if factor.org_id is None:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")
        _require_org_membership(db, current_user, factor.org_id, ALL_ROLES)

    return _to_factor_response(factor)


@router.get(
    "/emission-factor-sets",
    response_model=PaginatedEmissionFactorSetResponse,
    summary="List uploaded emission factor sets",
)
def list_factor_sets(
    organization_id: Optional[UUID] = Query(None),
    approval_status: Optional[str] = Query(None),
    applicable_year: Optional[int] = Query(None),
    include_public_shared: bool = Query(True),
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
    current_user: UserProfile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> PaginatedEmissionFactorSetResponse:
    if organization_id is not None:
        _require_org_membership(db, current_user, organization_id, ALL_ROLES)
        scoped_org_ids = [organization_id]
    else:
        scoped_org_ids = _get_accessible_org_ids(db, current_user.id)

    if not scoped_org_ids and not include_public_shared:
        return PaginatedEmissionFactorSetResponse(items=[], total=0, page=page, size=size, pages=0)

    if include_public_shared:
        cond = or_(
            EmissionFactorSet.org_id.in_(scoped_org_ids) if scoped_org_ids else False,
            EmissionFactorSet.ownership_scope == FactorOwnershipScope.PUBLIC_SHARED.value,
        )
    else:
        cond = EmissionFactorSet.org_id.in_(scoped_org_ids)

    stmt = select(EmissionFactorSet).where(cond)
    if approval_status:
        stmt = stmt.where(EmissionFactorSet.approval_status == approval_status)
    if applicable_year is not None:
        stmt = stmt.where(EmissionFactorSet.applicable_year == applicable_year)

    total = db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    sets = db.execute(
        stmt.order_by(desc(EmissionFactorSet.created_at))
        .offset((page - 1) * size)
        .limit(size)
    ).scalars().all()

    items: List[EmissionFactorSetResponse] = []
    for fs in sets:
        cnt = db.execute(
            select(func.count()).where(EmissionFactor.factor_set_id == fs.id)
        ).scalar_one()
        items.append(_to_factor_set_response(fs, cnt))

    pages = math.ceil(total / size) if total > 0 else 0
    return PaginatedEmissionFactorSetResponse(
        items=items,
        total=total,
        page=page,
        size=size,
        pages=pages,
    )


@router.get(
    "/emission-factor-sets/{set_id}",
    response_model=EmissionFactorSetDetailResponse,
    summary="Get emission factor set details, factors, and approval audit history",
)
def get_factor_set(
    set_id: UUID,
    current_user: UserProfile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> EmissionFactorSetDetailResponse:
    fs = _get_factor_set_with_rbac(db, set_id, current_user, ALL_ROLES)

    factors = db.execute(
        select(EmissionFactor)
        .where(EmissionFactor.factor_set_id == fs.id)
        .order_by(EmissionFactor.factor_id)
    ).scalars().all()

    approvals_raw = db.execute(
        select(FactorApproval, UserProfile.email)
        .outerjoin(UserProfile, UserProfile.id == FactorApproval.approved_by)
        .where(FactorApproval.factor_set_id == fs.id)
        .order_by(desc(FactorApproval.approved_at))
    ).all()

    approvals: List[FactorApprovalRecordResponse] = []
    for app_rec, email in approvals_raw:
        item = FactorApprovalRecordResponse.model_validate(app_rec)
        item.approved_by_email = email
        approvals.append(item)

    return EmissionFactorSetDetailResponse(
        factor_set=_to_factor_set_response(fs, len(factors)),
        factors=[_to_factor_response(f) for f in factors],
        approvals=approvals,
    )


@router.post(
    "/emission-factor-sets/{set_id}/validate",
    response_model=EmissionFactorSetResponse,
    summary="Validate a draft emission factor set",
    description="Requires Analyst or Admin role.",
)
def validate_factor_set_endpoint(
    set_id: UUID,
    current_user: UserProfile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> EmissionFactorSetResponse:
    fs = _get_factor_set_with_rbac(db, set_id, current_user, WRITE_ROLES, allow_public_read=False)
    updated = validate_factor_set(db, fs, current_user.id)
    cnt = db.execute(select(func.count()).where(EmissionFactor.factor_set_id == updated.id)).scalar_one()
    return _to_factor_set_response(updated, cnt)


@router.post(
    "/emission-factor-sets/{set_id}/approve",
    response_model=EmissionFactorSetResponse,
    summary="Approve an emission factor set (Admin only)",
    description="Approves validated factor set and locks it permanently as immutable. Requires Admin role.",
)
def approve_factor_set_endpoint(
    set_id: UUID,
    payload: Optional[FactorSetDecisionRequest] = None,
    current_user: UserProfile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> EmissionFactorSetResponse:
    fs = _get_factor_set_with_rbac(db, set_id, current_user, APPROVE_ROLES, allow_public_read=False)
    updated = approve_factor_set(db, fs, current_user.id, comments=payload.comments if payload else None)
    if updated.org_id is not None:
        mark_submitted_worksheets_stale(
            db,
            org_id=updated.org_id,
            period_id=None,
            reason=f"Emission factor set '{updated.set_name}' ({updated.version}) approved.",
            actor_id=current_user.id,
            commit=True,
        )
    cnt = db.execute(select(func.count()).where(EmissionFactor.factor_set_id == updated.id)).scalar_one()
    return _to_factor_set_response(updated, cnt)


@router.post(
    "/emission-factor-sets/{set_id}/archive",
    response_model=EmissionFactorSetResponse,
    summary="Archive an emission factor set (Admin only)",
    description="Archives factor set while preserving historical calculation results. Requires Admin role.",
)
def archive_factor_set_endpoint(
    set_id: UUID,
    payload: Optional[FactorSetDecisionRequest] = None,
    current_user: UserProfile = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> EmissionFactorSetResponse:
    fs = _get_factor_set_with_rbac(db, set_id, current_user, APPROVE_ROLES, allow_public_read=False)
    updated = archive_factor_set(db, fs, current_user.id, comments=payload.comments if payload else None)
    if updated.org_id is not None:
        mark_submitted_worksheets_stale(
            db,
            org_id=updated.org_id,
            period_id=None,
            reason=f"Emission factor set '{updated.set_name}' ({updated.version}) archived.",
            actor_id=current_user.id,
            commit=True,
        )
    cnt = db.execute(select(func.count()).where(EmissionFactor.factor_set_id == updated.id)).scalar_one()
    return _to_factor_set_response(updated, cnt)

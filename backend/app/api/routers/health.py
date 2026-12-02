"""
CarbonLedger AI — Health Check Router
======================================
GET /api/health — public endpoint that returns the operational
status of the API and its dependent services.

This is intentionally lightweight: no authentication required,
no database writes, minimal latency.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Dict

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_db
from app.core.logging import get_logger
from app.schemas.health import HealthResponse, ServiceStatus

router = APIRouter()
logger = get_logger(__name__)
settings = get_settings()


def _check_database(db: Session) -> ServiceStatus:
    """Ping the database with a cheap query."""
    try:
        db.execute(text("SELECT 1"))
        return ServiceStatus.OK
    except Exception as exc:
        logger.warning("Database health check failed", exc=str(exc))
        return ServiceStatus.ERROR


@router.get(
    "/health",
    response_model=HealthResponse,
    summary="API health check",
    description=(
        "Returns the operational status of the CarbonLedger AI backend. "
        "Safe to call without authentication."
    ),
    tags=["System"],
)
def health_check(db: Session = Depends(get_db)) -> HealthResponse:
    """
    Public health endpoint.

    Returns:
    - **status**: Overall API health (ok | degraded | error)
    - **version**: Application version
    - **timestamp**: UTC ISO-8601 timestamp
    - **environment**: Runtime environment name
    - **services**: Individual service statuses
    """
    db_status = _check_database(db)

    services: Dict[str, ServiceStatus] = {
        "database": db_status,
        "storage": (
            ServiceStatus.OK
            if settings.storage_backend.lower() == "local" or bool(settings.supabase_url)
            else ServiceStatus.UNCONFIGURED
        ),
        "nexus": ServiceStatus.OK if settings.nexus_api_key else ServiceStatus.UNCONFIGURED,
        "gemini": ServiceStatus.UNCONFIGURED if not settings.gemini_api_key else ServiceStatus.OK,
    }

    # Overall status is the worst of all individual statuses
    all_statuses = list(services.values())
    if ServiceStatus.ERROR in all_statuses:
        overall = ServiceStatus.DEGRADED
    else:
        overall = ServiceStatus.OK

    logger.info("Health check", status=overall, services={k: v for k, v in services.items()})

    return HealthResponse(
        status=overall,
        version=settings.app_version,
        timestamp=datetime.now(timezone.utc).isoformat(),
        environment=settings.environment,
        services=services,
    )


@router.get(
    "/health/ready",
    response_model=HealthResponse,
    summary="API readiness check",
    description="Verifies database reachability; returns HTTP 503 if database is unreachable.",
    tags=["System"],
)
def readiness_check(db: Session = Depends(get_db)) -> HealthResponse:
    """Readiness probe for container orchestrators and reverse proxies."""
    response = health_check(db=db)
    if response.services.get("database") != ServiceStatus.OK:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database is not ready.",
        )
    return response

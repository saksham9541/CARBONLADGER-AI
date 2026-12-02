r"""
CarbonLedger AI — Safe Demo Reset Script
========================================
Deletes ONLY the isolated synthetic demo organization (`slug == "greengrid-synthetic-demo"`)
and its stored demo files while leaving all production organizations, schema migrations,
and shared configuration untouched.

SAFETY CONTROLS:
1. Requires explicit `--confirm-demo-reset` CLI flag.
2. Requires interactive typed phrase `RESET DEMO` (unless `--force-phrase "RESET DEMO"` is passed).
3. Verifies target `Organization.slug == "greengrid-synthetic-demo"` AND "[SYNTHETIC DEMO]"
   marker before deleting any row or file.
4. Never runs `DROP TABLE`, `TRUNCATE`, or broad unfiltered deletes.

Run from `backend/`:
    .\.venv\Scripts\python ..\scripts\demo_reset.py --confirm-demo-reset
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
BACKEND_DIR = ROOT_DIR / "backend"
TARGET_DEMO_SLUG = "greengrid-synthetic-demo"
REQUIRED_PHRASE = "RESET DEMO"


def reset_demo_organization() -> None:
    if str(BACKEND_DIR) not in sys.path:
        sys.path.insert(0, str(BACKEND_DIR))

    from app.core.database import get_session_factory
    from app.models.analytics import (
        ActivityScopeClassification,
        EmissionsAnalyticsSnapshot,
        EmissionsIntensityMetric,
        ReportingBoundarySetting,
        Scope3CategoryConfig,
        ScopeClassificationRule,
    )
    from app.models.audit import AuditEvent
    from app.models.calculation import (
        Calculation,
        CalculationLog,
        CalculationResult,
        CalculationRun,
        EvidenceException,
        WorksheetVersion,
    )
    from app.models.evidence import (
        ActivityRecord,
        ActivityRevision,
        ConversionLog,
        EvidenceFile,
        ExtractionJob,
    )
    from app.models.factor import EmissionFactor, EmissionFactorSet, FactorApproval, FactorVersion
    from app.models.organization import Facility, Organization, OrganizationMembership, ReportingBoundary
    from app.models.report import (
        Report,
        ReportApproval,
        ReportArtifact,
        ReportNarrative,
        ReportSnapshot,
        ReportVoiceSummary,
    )
    from app.models.reporting_period import ReportingPeriod
    from app.models.workflow import (
        ApprovalDecisionRecord,
        ApprovalRequest,
        EvidenceGap,
        GapResolution,
        WorkflowEvent,
    )
    from app.services.storage import get_storage_service

    SessionLocal = get_session_factory()
    storage = get_storage_service()
    db = SessionLocal()
    try:
        demo_org = db.query(Organization).filter(Organization.slug == TARGET_DEMO_SLUG).first()
        if demo_org is None:
            print(f"No demo organization found for slug '{TARGET_DEMO_SLUG}'. Nothing to reset.")
            return

        if "[SYNTHETIC DEMO]" not in demo_org.name:
            raise RuntimeError(
                f"Refusing reset: organization '{demo_org.name}' is missing the '[SYNTHETIC DEMO]' guard marker."
            )

        org_id = demo_org.id

        # Collect storage paths scoped strictly to this demo organization before deleting DB rows
        storage_paths: list[str] = []
        for (path,) in db.query(EvidenceFile.storage_path).filter(EvidenceFile.org_id == org_id).all():
            if path:
                storage_paths.append(path)
        for (path,) in db.query(ReportArtifact.storage_path).filter(ReportArtifact.org_id == org_id).all():
            if path:
                storage_paths.append(path)
        for (path,) in db.query(ReportVoiceSummary.audio_storage_path).filter(ReportVoiceSummary.org_id == org_id).all():
            if path:
                storage_paths.append(path)

        # Delete dependent org-scoped tables in strict child -> parent FK order
        for model in (
            ReportVoiceSummary,
            ReportNarrative,
            ReportArtifact,
            ReportApproval,
            Report,
            ReportSnapshot,
            EmissionsAnalyticsSnapshot,
            EmissionsIntensityMetric,
            ActivityScopeClassification,
            Scope3CategoryConfig,
            ReportingBoundarySetting,
            ScopeClassificationRule,
            WorkflowEvent,
            ApprovalDecisionRecord,
            ApprovalRequest,
            GapResolution,
            EvidenceGap,
            EvidenceException,
            WorksheetVersion,
            CalculationLog,
            CalculationResult,
            CalculationRun,
            Calculation,
            ConversionLog,
            ActivityRevision,
            ActivityRecord,
            ExtractionJob,
            EvidenceFile,
            FactorApproval,
            EmissionFactor,
            EmissionFactorSet,
            FactorVersion,
            ReportingPeriod,
            AuditEvent,
            ReportingBoundary,
            Facility,
            OrganizationMembership,
        ):
            db.query(model).filter(model.org_id == org_id).delete(synchronize_session=False)

        db.delete(demo_org)
        db.commit()

        deleted_files = 0
        for sp in storage_paths:
            if storage.delete(sp):
                deleted_files += 1

        print(
            f"Safely removed demo organization '{demo_org.name}' (slug={TARGET_DEMO_SLUG}, id={org_id}) "
            f"and {deleted_files} stored demo files."
        )
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Safely delete ONLY the synthetic demo organization.")
    parser.add_argument(
        "--confirm-demo-reset",
        action="store_true",
        help="Required confirmation flag acknowledging deletion of the demo organization.",
    )
    parser.add_argument(
        "--force-phrase",
        default="",
        help="Optional non-interactive confirmation phrase (must equal 'RESET DEMO').",
    )
    args = parser.parse_args()

    if not args.confirm_demo_reset:
        print("Aborted: pass --confirm-demo-reset to confirm resetting the synthetic demo organization.")
        sys.exit(1)

    entered = args.force_phrase or input(f"Type '{REQUIRED_PHRASE}' to remove ONLY '{TARGET_DEMO_SLUG}': ").strip()
    if entered != REQUIRED_PHRASE:
        print("Aborted: confirmation phrase did not match 'RESET DEMO'. No records deleted.")
        sys.exit(1)

    reset_demo_organization()


if __name__ == "__main__":
    main()

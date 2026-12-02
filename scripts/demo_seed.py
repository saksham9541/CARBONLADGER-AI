r"""
CarbonLedger AI — Safe Synthetic Demo Dataset Generator & Seeder
==============================================================
1. Generates clean synthetic PDF and JPG demo files in `datasets/demo/`.
2. Optionally seeds an isolated synthetic demo organization (`greengrid-synthetic-demo`)
   with:
   - Synthetic electricity bill (12.5 MWh -> 12500.000000 kWh, Scope 2)
   - Synthetic diesel invoice (420 L, Scope 1)
   - Synthetic supplier declaration (2.4 tonnes -> 2400.000000 kg, Scope 3)
   - User-provided test emission factor set (`TEST_FIXTURE_ONLY`)
   - One complete approved & finalized Q1 reporting period + PDF/Excel report
   - One incomplete Q2 reporting period with a documented missing-period evidence gap

SAFETY GUARANTEES:
- Never modifies or deletes non-demo organizations.
- Idempotent: exits safely if the demo organization already exists unless reset first.
- All values and emission factors are clearly tagged as synthetic test fixtures.

Run from `backend/`:
    .\.venv\Scripts\python ..\scripts\demo_seed.py
    .\.venv\Scripts\python ..\scripts\demo_seed.py --files-only
"""

from __future__ import annotations

import argparse
import hashlib
import os
import sys
import uuid
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path

import fitz  # PyMuPDF
from PIL import Image, ImageDraw

ROOT_DIR = Path(__file__).resolve().parent.parent
BACKEND_DIR = ROOT_DIR / "backend"
DEMO_DIR = ROOT_DIR / "datasets" / "demo"

DEMO_ORG_SLUG = "greengrid-synthetic-demo"
DEMO_ORG_NAME = "GreenGrid Textiles [SYNTHETIC DEMO]"
DEMO_ADMIN_EMAIL = "demo-admin@synthetic.carbonledger.local"
DEMO_ANALYST_EMAIL = "demo-analyst@synthetic.carbonledger.local"
DEMO_AUDITOR_EMAIL = "demo-auditor@synthetic.carbonledger.local"


def create_synthetic_demo_files() -> dict[str, Path]:
    """Create deterministic synthetic electricity PDF and diesel JPG in datasets/demo/."""
    DEMO_DIR.mkdir(parents=True, exist_ok=True)

    # 1. Synthetic Electricity Bill PDF (12.5 MWh)
    pdf_path = DEMO_DIR / "synthetic_electricity_bill_jan2026.pdf"
    doc = fitz.open()
    page = doc.new_page(width=595, height=842)
    page.insert_text(
        fitz.Point(48, 64),
        "SYNTHETIC DEMO UTILITY INVOICE — NOT A REAL BILL\n"
        "==================================================\n"
        "Utility Provider: GridNova Synthetic Utilities Ltd.\n"
        "Customer: GreenGrid Textiles [SYNTHETIC DEMO]\n"
        "Facility: Chennai Manufacturing Unit\n"
        "Invoice Number: DEMO-ELEC-2026-01\n"
        "Billing Period: 2026-01-01 to 2026-01-31\n\n"
        "METERED CONSUMPTION SUMMARY\n"
        "Meter ID: MTR-SYN-8841\n"
        "Total Electricity Purchased: 12.5 MWh\n"
        "Tariff Category: HT Industrial Grid Supply (IN)\n"
        "Notice: 100% synthetic hackathon demonstration document.\n",
        fontsize=12,
    )
    pdf_path.write_bytes(doc.tobytes())
    doc.close()

    # 2. Synthetic Diesel Invoice JPG (420 litres)
    jpg_path = DEMO_DIR / "synthetic_diesel_invoice_feb2026.jpg"
    img = Image.new("RGB", (900, 560), color=(248, 250, 252))
    draw = ImageDraw.Draw(img)
    draw.rectangle([(24, 24), (876, 536)], outline=(15, 23, 42), width=3)
    lines = [
        "SYNTHETIC DEMO FUEL RECEIPT — NOT A REAL INVOICE",
        "Supplier: MetroFuel Synthetic Depot",
        "Buyer: GreenGrid Textiles [SYNTHETIC DEMO]",
        "Invoice Ref: DEMO-DSL-2026-02",
        "Delivery Date: 2026-02-14",
        "Fuel Grade: Stationary Generator Diesel (Scope 1)",
        "Delivered Volume: 420.00 litres",
        "Geography: IN",
        "Notice: Synthetic hackathon test evidence only.",
    ]
    y = 56
    for line in lines:
        draw.text((48, y), line, fill=(15, 23, 42))
        y += 48
    img.save(jpg_path, format="JPEG", quality=90)

    return {
        "electricity_pdf": pdf_path,
        "diesel_jpg": jpg_path,
        "supplier_csv": DEMO_DIR / "synthetic_supplier_declaration_mar2026.csv",
        "factors_csv": DEMO_DIR / "test_emission_factors_demo.csv",
    }


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def seed_demo_database() -> None:
    """Seed the isolated synthetic demo organization into the configured database."""
    if str(BACKEND_DIR) not in sys.path:
        sys.path.insert(0, str(BACKEND_DIR))

    os.environ.setdefault("ENVIRONMENT", "development")

    from app.core.database import get_session_factory
    from app.models.enums import (
        ActivityRecordStatus,
        EvidenceFileType,
        EvidenceGapStatus,
        ExtractionSourceStatus,
        FactorOwnershipScope,
        FactorSetStatus,
        GapIssueType,
        GapSeverity,
        MembershipStatus,
        ReportingPeriodStatus,
        SourceLocatorStatus,
        UserRole,
        VerificationStatus,
    )
    from app.models.evidence import ActivityRecord, EvidenceFile
    from app.models.factor import EmissionFactor, EmissionFactorSet
    from app.models.organization import Facility, Organization, OrganizationMembership, UserProfile
    from app.models.reporting_period import ReportingPeriod
    from app.models.workflow import EvidenceGap
    from app.services.approval_workflow import (
        accept_review,
        approve_worksheet,
        finalize_worksheet,
        get_or_create_latest_worksheet,
        submit_worksheet,
    )
    from app.services.calculation_engine import execute_calculation_run
    from app.services.normalization import UnitNormalizationEngine
    from app.services.report_generator import generate_audit_report
    from app.services.scope_classifier import classify_activity_scope
    from app.services.storage import get_storage_service

    files = create_synthetic_demo_files()
    SessionLocal = get_session_factory()
    storage = get_storage_service()
    norm = UnitNormalizationEngine()

    db = SessionLocal()
    try:
        existing = db.query(Organization).filter(Organization.slug == DEMO_ORG_SLUG).first()
        if existing is not None:
            print(
                f"Demo organization '{DEMO_ORG_SLUG}' already exists (id={existing.id}). "
                "Run scripts/demo_reset.py --confirm-demo-reset before re-seeding."
            )
            return

        org = Organization(
            id=uuid.uuid4(),
            name=DEMO_ORG_NAME,
            slug=DEMO_ORG_SLUG,
            country="IN",
        )
        db.add(org)

        users: dict[str, UserProfile] = {}
        for key, email, full_name in [
            ("admin", DEMO_ADMIN_EMAIL, "Demo Admin [Synthetic]"),
            ("analyst", DEMO_ANALYST_EMAIL, "Demo Analyst [Synthetic]"),
            ("auditor", DEMO_AUDITOR_EMAIL, "Demo Auditor [Synthetic]"),
        ]:
            user = db.query(UserProfile).filter(UserProfile.email == email).first()
            if user is None:
                user = UserProfile(id=uuid.uuid4(), email=email, full_name=full_name, is_active=True)
                db.add(user)
                db.flush()
            users[key] = user

        for key, role in [
            ("admin", UserRole.ADMIN.value),
            ("analyst", UserRole.ANALYST.value),
            ("auditor", UserRole.AUDITOR.value),
        ]:
            db.add(
                OrganizationMembership(
                    id=uuid.uuid4(),
                    org_id=org.id,
                    user_id=users[key].id,
                    role=role,
                    status=MembershipStatus.ACTIVE.value,
                )
            )

        facility = Facility(
            id=uuid.uuid4(),
            org_id=org.id,
            name="Chennai Plant [SYNTHETIC DEMO]",
            code="CHN-DEMO-01",
            location="Chennai, TN",
            country="IN",
            is_active=True,
        )
        db.add(facility)

        q1 = ReportingPeriod(
            id=uuid.uuid4(),
            org_id=org.id,
            name="FY 2026 Q1 [SYNTHETIC DEMO]",
            start_date=date(2026, 1, 1),
            end_date=date(2026, 3, 31),
            status=ReportingPeriodStatus.IN_PROGRESS.value,
        )
        q2_missing = ReportingPeriod(
            id=uuid.uuid4(),
            org_id=org.id,
            name="FY 2026 Q2 [MISSING PERIOD DEMO]",
            start_date=date(2026, 4, 1),
            end_date=date(2026, 6, 30),
            status=ReportingPeriodStatus.DRAFT.value,
        )
        db.add_all([q1, q2_missing])
        db.flush()

        factor_bytes = files["factors_csv"].read_bytes()
        factor_set = EmissionFactorSet(
            id=uuid.uuid4(),
            org_id=org.id,
            ownership_scope=FactorOwnershipScope.ORGANIZATION.value,
            set_name="TEST_FIXTURE_ONLY Demo Emission Factors 2026",
            file_name="test_emission_factors_demo.csv",
            file_hash=_sha256(factor_bytes),
            source_name="TEST_FIXTURE_ONLY (Synthetic Demo Set)",
            version="DEMO-2026.1",
            applicable_year=2026,
            geography="IN",
            approval_status=FactorSetStatus.APPROVED.value,
            approved_by=users["auditor"].id,
            approved_at=datetime.now(timezone.utc),
            created_by=users["admin"].id,
        )
        db.add(factor_set)
        db.flush()

        for fid, fname, atype, aunit, val, funit, scope_str in [
            ("DEMO-EF-ELEC-001", "Test Fixture Grid Electricity (IN) - TEST_FIXTURE_ONLY", "grid_electricity", "kWh", Decimal("0.750000"), "kg CO2e/kWh", "2"),
            ("DEMO-EF-DIESEL-001", "Test Fixture Stationary Diesel (IN) - TEST_FIXTURE_ONLY", "diesel_fuel", "litres", Decimal("2.680000"), "kg CO2e/litre", "1"),
            ("DEMO-EF-STEEL-001", "Test Fixture Purchased Steel Logistics (IN) - TEST_FIXTURE_ONLY", "purchased_goods_steel", "kg", Decimal("1.850000"), "kg CO2e/kg", "3"),
        ]:
            db.add(
                EmissionFactor(
                    id=uuid.uuid4(),
                    org_id=org.id,
                    factor_set_id=factor_set.id,
                    factor_id=fid,
                    factor_name=fname,
                    activity=atype,
                    activity_type=atype,
                    activity_unit=aunit,
                    value=val,
                    factor_unit=funit,
                    geography="IN",
                    scope=scope_str,
                    applicable_year=2026,
                    source_name="TEST_FIXTURE_ONLY (Synthetic Demo Set)",
                    source_reference=f"{fid}-REF",
                    version="DEMO-2026.1",
                    approval_status=FactorSetStatus.APPROVED.value,
                    is_active=True,
                    created_by=users["admin"].id,
                )
            )

        evidence_specs = [
            (
                files["electricity_pdf"],
                EvidenceFileType.PDF.value,
                "application/pdf",
                "electricity",
                "grid_electricity",
                Decimal("12.5"),
                "MWh",
                date(2026, 1, 1),
                date(2026, 1, 31),
                "page:1 | Total Electricity Purchased: 12.5 MWh",
                "DEMO-ELEC-2026-01",
            ),
            (
                files["diesel_jpg"],
                EvidenceFileType.IMAGE.value,
                "image/jpeg",
                "diesel",
                "diesel_fuel",
                Decimal("420"),
                "litres",
                date(2026, 2, 1),
                date(2026, 2, 28),
                "image_region:line_7 | Delivered Volume: 420.00 litres",
                "DEMO-DSL-2026-02",
            ),
            (
                files["supplier_csv"],
                EvidenceFileType.CSV.value,
                "text/csv",
                "supplier_declaration",
                "purchased_goods_steel",
                Decimal("2.4"),
                "tonnes",
                date(2026, 3, 1),
                date(2026, 3, 31),
                "row:2 | quantity=2.4 tonnes",
                "SUP-DEMO-2026-03",
            ),
        ]

        for fpath, ftype, mime, ev_type, act_type, raw_qty, raw_unit, d_start, d_end, locator, inv_num in evidence_specs:
            raw_bytes = fpath.read_bytes()
            file_id = uuid.uuid4()
            stored_rel = storage.save(org.id, file_id, fpath.name, raw_bytes)
            ev = EvidenceFile(
                id=file_id,
                org_id=org.id,
                period_id=q1.id,
                facility_id=facility.id,
                original_name=fpath.name,
                storage_path=stored_rel,
                file_hash=_sha256(raw_bytes),
                file_type=ftype,
                mime_type=mime,
                size_bytes=len(raw_bytes),
                uploaded_by=users["analyst"].id,
            )
            db.add(ev)
            db.flush()

            norm_res = norm.normalize(raw_qty, raw_unit)
            act = ActivityRecord(
                id=uuid.uuid4(),
                org_id=org.id,
                period_id=q1.id,
                facility_id=facility.id,
                file_id=ev.id,
                evidence_reference=locator,
                evidence_type=ev_type,
                activity_type=act_type,
                geography="IN",
                invoice_number=inv_num,
                source_locator=locator,
                source_locator_status=SourceLocatorStatus.PRESENT.value,
                raw_value=raw_qty,
                raw_unit=raw_unit,
                raw_date_start=d_start,
                raw_date_end=d_end,
                confidence=Decimal("0.98"),
                normalised_value=norm_res.normalized_quantity,
                normalised_unit=norm_res.normalized_unit,
                extraction_status=ExtractionSourceStatus.EXTRACTED.value,
                status=ActivityRecordStatus.APPROVED.value,
                verification_status=VerificationStatus.VERIFIED.value,
                verified_by=users["analyst"].id,
                verified_at=datetime.now(timezone.utc),
                verification_notes="Verified synthetic demo evidence.",
            )
            db.add(act)
            db.flush()

            scope_cls = classify_activity_scope(
                db,
                record=act,
                actor=users["analyst"],
                actor_role="analyst",
            )
            act.scope = scope_cls.scope

        db.commit()

        execute_calculation_run(
            db=db,
            org_id=org.id,
            period_id=q1.id,
            factor_set_id=factor_set.id,
            triggered_by=users["analyst"].id,
        )
        ws = get_or_create_latest_worksheet(db, org_id=org.id, period=q1, actor_id=users["analyst"].id)
        ws, _ = submit_worksheet(db, worksheet=ws, period=q1, actor=users["analyst"], actor_role="analyst")
        ws = accept_review(db, worksheet=ws, period=q1, actor=users["auditor"], actor_role="auditor")
        ws = approve_worksheet(db, worksheet=ws, period=q1, actor=users["auditor"], actor_role="auditor", comment="Synthetic Q1 demo approved.")
        ws = finalize_worksheet(db, worksheet=ws, period=q1, actor=users["auditor"], actor_role="auditor", comment="Finalized for hackathon demo.")

        generate_audit_report(
            db,
            org_id=org.id,
            period_id=q1.id,
            actor=users["auditor"],
            actor_role="auditor",
            title="FY 2026 Q1 Synthetic Demo Audit Report",
        )

        db.add(
            EvidenceGap(
                id=uuid.uuid4(),
                org_id=org.id,
                reporting_period_id=q2_missing.id,
                issue_type=GapIssueType.INCOMPLETE_PERIOD_COVERAGE.value,
                severity=GapSeverity.HIGH.value,
                status=EvidenceGapStatus.OPEN.value,
                title="Missing FY 2026 Q2 Evidence Coverage [DEMO GAP]",
                description=(
                    "No uploaded utility bills or activity records exist for FY 2026 Q2 (2026-04-01 to 2026-06-30). "
                    "CarbonLedger AI blocks report finalization rather than estimating missing data."
                ),
                recommended_action="Upload verified utility invoices or supplier declarations covering 2026-04-01 to 2026-06-30.",
            )
        )
        db.commit()
        print(f"Seeded synthetic demo organization '{DEMO_ORG_NAME}' (slug={DEMO_ORG_SLUG}, id={org.id}).")
    finally:
        db.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate synthetic demo evidence and optionally seed demo org.")
    parser.add_argument("--files-only", action="store_true", help="Only generate synthetic files in datasets/demo/.")
    args = parser.parse_args()

    created = create_synthetic_demo_files()
    print(f"Generated synthetic demo files in {DEMO_DIR}:")
    for k, p in created.items():
        print(f"  - {k}: {p.name}")

    if not args.files_only:
        seed_demo_database()


if __name__ == "__main__":
    main()

"""
CarbonLedger AI — Auditable Excel Workbook Generator (Phase 10)
=================================================================
Builds a multi-sheet openpyxl audit workbook directly from an immutable
ReportSnapshot. Numeric cells remain true Excel numeric values, Excel formulas
sit alongside authoritative backend-calculated outputs, and every sheet carries
frozen header rows, filters, auto-sized columns, and a clear legend.
"""

from __future__ import annotations

import hashlib
import io
from decimal import Decimal, InvalidOperation
from typing import Any, Dict, List, Optional, Tuple

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter


NAVY_FILL = PatternFill(start_color="0F2E22", end_color="0F2E22", fill_type="solid")
SUBHEADER_FILL = PatternFill(start_color="E6F4EE", end_color="E6F4EE", fill_type="solid")
ALT_ROW_FILL = PatternFill(start_color="F8FAF9", end_color="F8FAF9", fill_type="solid")
WARN_FILL = PatternFill(start_color="FEF3C7", end_color="FEF3C7", fill_type="solid")
AUTHORITATIVE_FILL = PatternFill(start_color="ECFDF5", end_color="ECFDF5", fill_type="solid")
FORMULA_FILL = PatternFill(start_color="EFF6FF", end_color="EFF6FF", fill_type="solid")

HEADER_FONT = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
TITLE_FONT = Font(name="Calibri", size=15, bold=True, color="0F2E22")
SECTION_FONT = Font(name="Calibri", size=11, bold=True, color="0F2E22")
BODY_FONT = Font(name="Calibri", size=10, color="111827")
BOLD_FONT = Font(name="Calibri", size=10, bold=True, color="111827")
WARN_FONT = Font(name="Calibri", size=10, bold=True, color="92400E")

THIN_BORDER = Border(
    left=Side(style="thin", color="D1D5DB"),
    right=Side(style="thin", color="D1D5DB"),
    top=Side(style="thin", color="D1D5DB"),
    bottom=Side(style="thin", color="D1D5DB"),
)


def _to_num(value: Any) -> Optional[float]:
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)):
        return float(value)
    try:
        return float(Decimal(str(value)))
    except (InvalidOperation, ValueError, TypeError):
        return None


def _style_table_header(ws, row_idx: int, headers: List[str]) -> None:
    for col_idx, text in enumerate(headers, start=1):
        cell = ws.cell(row=row_idx, column=col_idx, value=text)
        cell.font = HEADER_FONT
        cell.fill = NAVY_FILL
        cell.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
        cell.border = THIN_BORDER
    ws.row_dimensions[row_idx].height = 24


def _auto_fit_columns(ws, min_width: int = 12, max_width: int = 44) -> None:
    for col_cells in ws.columns:
        col_letter = get_column_letter(col_cells[0].column)
        max_len = 0
        for cell in col_cells:
            val_str = str(cell.value or "")
            if val_str.startswith("="):
                val_len = 16
            else:
                val_len = max((len(line) for line in val_str.splitlines()), default=0)
            if val_len > max_len:
                max_len = val_len
        ws.column_dimensions[col_letter].width = max(min_width, min(max_len + 4, max_width))


def _style_data_cell(cell, *, num_format: Optional[str] = None, row_idx: int = 0, highlight_fill=None) -> None:
    cell.font = BODY_FONT
    cell.border = THIN_BORDER
    if highlight_fill is not None:
        cell.fill = highlight_fill
    elif row_idx % 2 == 1:
        cell.fill = ALT_ROW_FILL
    if num_format:
        cell.number_format = num_format
        cell.alignment = Alignment(horizontal="right", vertical="top")
    else:
        cell.alignment = Alignment(horizontal="left", vertical="top", wrap_text=True)


def generate_workbook_bytes(
    snapshot_data: Dict[str, Any],
    report_meta: Dict[str, Any],
) -> Tuple[bytes, str]:
    """
    Generate the 8-sheet Excel audit workbook from an immutable ReportSnapshot.
    Returns (xlsx_bytes, sha256_hex).
    """
    wb = Workbook()
    # Rename default sheet to Sheet 1: Executive Summary
    ws_exec = wb.active
    ws_exec.title = "Executive Summary"
    ws_ledger = wb.create_sheet("Activity Ledger")
    ws_factors = wb.create_sheet("Emission Factors")
    ws_calcs = wb.create_sheet("Calculations")
    ws_evidence = wb.create_sheet("Evidence Register")
    ws_gaps = wb.create_sheet("Evidence Gaps")
    ws_method = wb.create_sheet("Methodology")
    ws_approval = wb.create_sheet("Approval History")

    org = snapshot_data.get("organization", {})
    period = snapshot_data.get("reporting_period", {})
    ws_ver = snapshot_data.get("worksheet_version", {}) or {}
    overview = snapshot_data.get("analytics_overview", {}) or {}
    coverage = snapshot_data.get("evidence_coverage", {}) or {}
    boundary = snapshot_data.get("reporting_boundary", {}) or {}

    is_draft_label = bool(report_meta.get("is_draft_label", True))
    is_stale = bool(report_meta.get("is_stale", False))
    draft_banner = (
        "DRAFT REPORT — GENERATED FROM UNAPPROVED OR STALE DATA (NOT FINAL AUDIT SIGN-OFF)"
        if is_draft_label or is_stale
        else f"APPROVED AUDIT WORKBOOK — WORKSHEET v{ws_ver.get('version_number', '1')} ({ws_ver.get('workflow_status', 'APPROVED')})"
    )

    # ── Sheet 1: Executive Summary ───────────────────────────────────────────
    ws_exec["A1"] = "CARBONLEDGER AI — AUDIT EMISSIONS WORKBOOK"
    ws_exec["A1"].font = TITLE_FONT
    ws_exec["A2"] = draft_banner
    ws_exec["A2"].font = WARN_FONT if (is_draft_label or is_stale) else BOLD_FONT
    if is_draft_label or is_stale:
        for c in range(1, 6):
            ws_exec.cell(row=2, column=c).fill = WARN_FILL

    meta_rows = [
        ("Organization", org.get("name", "")),
        ("Country", org.get("country", "")),
        ("Reporting Period", f"{period.get('name', '')} ({period.get('start_date', '')} to {period.get('end_date', '')})"),
        ("Consolidation Approach", boundary.get("consolidation_approach", "")),
        ("Report Version", f"v{report_meta.get('report_version', 1)}"),
        ("Report ID", str(report_meta.get("report_id", ""))),
        ("Snapshot ID", str(report_meta.get("snapshot_id", ""))),
        ("Snapshot SHA-256", str(report_meta.get("snapshot_hash", ""))),
        ("Generated Timestamp (UTC)", str(report_meta.get("generated_at", ""))),
        ("Approval Status", str(report_meta.get("workflow_status", "DRAFT"))),
        ("Data Quality Completeness (%)", _to_num(overview.get("completeness_pct"))),
        ("Open Critical Gaps", int(overview.get("open_critical_gaps", 0) or 0)),
        ("Evidence Coverage (%)", _to_num(coverage.get("coverage_pct"))),
    ]

    _style_table_header(ws_exec, 4, ["Metadata Field", "Value", "Notes", "Backend Status"])
    for idx, (label, val) in enumerate(meta_rows, start=5):
        c1 = ws_exec.cell(row=idx, column=1, value=label)
        c1.font = BOLD_FONT
        c1.border = THIN_BORDER
        c2 = ws_exec.cell(row=idx, column=2, value=val)
        _style_data_cell(
            c2,
            num_format="0.00" if isinstance(val, float) else ("#,##0" if isinstance(val, int) else None),
            row_idx=idx,
        )
        c3 = ws_exec.cell(
            row=idx,
            column=3,
            value="Authoritative snapshot record" if not (is_draft_label or is_stale) else "Subject to final auditor approval",
        )
        _style_data_cell(c3, row_idx=idx)
        c4 = ws_exec.cell(row=idx, column=4, value="STALE" if is_stale else ("DRAFT" if is_draft_label else "VERIFIED"))
        _style_data_cell(c4, row_idx=idx)

    kpi_start = len(meta_rows) + 7
    ws_exec.cell(row=kpi_start - 1, column=1, value="Authoritative GHG Inventory Totals").font = SECTION_FONT
    _style_table_header(ws_exec, kpi_start, ["Scope", "Backend Emissions (kg CO2e)", "Backend Emissions (t CO2e)", "Share of Total (%)"])

    scope_rows = [
        ("Scope 1 (Direct)", _to_num(overview.get("scope1_t_co2e")) or 0.0, _to_num(overview.get("scope1_pct")) or 0.0),
        ("Scope 2 (Purchased Energy)", _to_num(overview.get("scope2_t_co2e")) or 0.0, _to_num(overview.get("scope2_pct")) or 0.0),
        ("Scope 3 (Value Chain)", _to_num(overview.get("scope3_t_co2e")) or 0.0, _to_num(overview.get("scope3_pct")) or 0.0),
        ("Unclassified (Pending Review)", _to_num(overview.get("unclassified_t_co2e")) or 0.0, 0.0),
    ]
    for offset, (s_name, t_val, pct_val) in enumerate(scope_rows, start=1):
        r = kpi_start + offset
        c1 = ws_exec.cell(row=r, column=1, value=s_name)
        _style_data_cell(c1, row_idx=r)
        c2 = ws_exec.cell(row=r, column=2, value=round(t_val * 1000.0, 6))
        _style_data_cell(c2, num_format="#,##0.0000", row_idx=r, highlight_fill=AUTHORITATIVE_FILL)
        c3 = ws_exec.cell(row=r, column=3, value=t_val)
        _style_data_cell(c3, num_format="#,##0.0000", row_idx=r, highlight_fill=AUTHORITATIVE_FILL)
        c4 = ws_exec.cell(row=r, column=4, value=pct_val / 100.0)
        _style_data_cell(c4, num_format="0.00%", row_idx=r)

    tot_r = kpi_start + len(scope_rows) + 1
    ws_exec.cell(row=tot_r, column=1, value="TOTAL (Backend Authoritative + Formula Check)").font = BOLD_FONT
    c_kg = ws_exec.cell(row=tot_r, column=2, value=f"=SUM(B{kpi_start+1}:B{tot_r-1})")
    _style_data_cell(c_kg, num_format="#,##0.0000", row_idx=tot_r, highlight_fill=FORMULA_FILL)
    c_t = ws_exec.cell(row=tot_r, column=3, value=_to_num(overview.get("total_emissions_t_co2e")) or 0.0)
    _style_data_cell(c_t, num_format="#,##0.0000", row_idx=tot_r, highlight_fill=AUTHORITATIVE_FILL)
    c_pct = ws_exec.cell(row=tot_r, column=4, value=f"=SUM(D{kpi_start+1}:D{tot_r-1})")
    _style_data_cell(c_pct, num_format="0.00%", row_idx=tot_r, highlight_fill=FORMULA_FILL)

    # Clear Legend on Executive Summary
    leg_r = tot_r + 2
    ws_exec.cell(row=leg_r, column=1, value="Workbook Legend & Audit Governance").font = SECTION_FONT
    legend_entries = [
        ("Green Shaded Cells", AUTHORITATIVE_FILL, "Authoritative backend Python Decimal calculation result (immutable audit baseline)."),
        ("Blue Shaded Cells", FORMULA_FILL, "Excel informational cross-check formula; workbook never overrides backend calculations."),
        ("Amber Banner", WARN_FILL, "Indicates Draft, Unapproved, or Stale underlying data status."),
    ]
    for idx, (tag, fill, desc) in enumerate(legend_entries, start=leg_r + 1):
        c_tag = ws_exec.cell(row=idx, column=1, value=tag)
        c_tag.font = BOLD_FONT
        c_tag.fill = fill
        c_tag.border = THIN_BORDER
        c_desc = ws_exec.cell(row=idx, column=2, value=desc)
        ws_exec.merge_cells(start_row=idx, start_column=2, end_row=idx, end_column=4)
        _style_data_cell(c_desc, row_idx=idx)

    ws_exec.freeze_panes = "A5"
    _auto_fit_columns(ws_exec)

    # ── Sheet 2: Activity Ledger ─────────────────────────────────────────────
    ledger_headers = [
        "Activity Record ID",
        "Reporting Period",
        "Activity Type",
        "Scope Classification",
        "Scope 3 Category",
        "Supplier",
        "Invoice Number",
        "Original Quantity",
        "Original Unit",
        "Normalized Quantity",
        "Normalized Unit",
        "Verification Status",
        "Evidence File ID",
        "Source Locator",
        "Notes / Provenance",
    ]
    _style_table_header(ws_ledger, 1, ledger_headers)
    activities = snapshot_data.get("activity_records", [])
    cls_map = {str(c.get("activity_record_id")): c for c in snapshot_data.get("scope_classifications", [])}

    for idx, act in enumerate(activities, start=2):
        aid = str(act.get("id", ""))
        cls_info = cls_map.get(aid, {})
        orig_qty = _to_num(act.get("effective_original_quantity"))
        norm_qty = _to_num(act.get("normalised_value"))
        row_vals = [
            aid,
            period.get("name", ""),
            act.get("activity_type", ""),
            cls_info.get("scope", act.get("scope", "UNCLASSIFIED")),
            cls_info.get("scope3_category_name") or (f"Cat {cls_info['scope3_category_number']}" if cls_info.get("scope3_category_number") else ""),
            act.get("supplier_name", ""),
            act.get("invoice_number", ""),
            orig_qty,
            act.get("effective_original_unit", ""),
            norm_qty,
            act.get("normalised_unit", ""),
            act.get("verification_status", ""),
            str(act.get("file_id", "") or ""),
            act.get("source_locator", ""),
            act.get("notes", ""),
        ]
        for col_idx, val in enumerate(row_vals, start=1):
            c = ws_ledger.cell(row=idx, column=col_idx, value=val)
            fmt = "#,##0.0000" if col_idx in (8, 10) and val is not None else None
            _style_data_cell(c, num_format=fmt, row_idx=idx)

    ws_ledger.freeze_panes = "A2"
    ws_ledger.auto_filter.ref = f"A1:{get_column_letter(len(ledger_headers))}{max(2, len(activities) + 1)}"
    _auto_fit_columns(ws_ledger)

    # ── Sheet 3: Emission Factors ────────────────────────────────────────────
    ef_headers = [
        "Emission Factor ID",
        "Factor Name",
        "Activity Type",
        "Scope",
        "Factor Value",
        "Factor Unit",
        "Activity Unit",
        "Geography",
        "Applicable Year",
        "Source Name",
        "Source Reference",
        "Methodology",
        "Version",
        "Approval Status",
    ]
    _style_table_header(ws_factors, 1, ef_headers)
    factors = snapshot_data.get("emission_factors", [])
    for idx, ef in enumerate(factors, start=2):
        ef_val = _to_num(ef.get("value"))
        row_vals = [
            str(ef.get("id", "")),
            ef.get("factor_name", ""),
            ef.get("activity_type", ""),
            ef.get("scope", ""),
            ef_val,
            ef.get("factor_unit", ""),
            ef.get("activity_unit", ""),
            ef.get("geography", ""),
            ef.get("applicable_year"),
            ef.get("source_name", ""),
            ef.get("source_reference", ""),
            ef.get("methodology", ""),
            ef.get("version", ""),
            ef.get("approval_status", ""),
        ]
        for col_idx, val in enumerate(row_vals, start=1):
            c = ws_factors.cell(row=idx, column=col_idx, value=val)
            fmt = "#,##0.000000" if col_idx == 5 and val is not None else ("0" if col_idx == 9 and val is not None else None)
            _style_data_cell(c, num_format=fmt, row_idx=idx)

    ws_factors.freeze_panes = "A2"
    ws_factors.auto_filter.ref = f"A1:{get_column_letter(len(ef_headers))}{max(2, len(factors) + 1)}"
    _auto_fit_columns(ws_factors)

    # ── Sheet 4: Calculations ────────────────────────────────────────────────
    calc_headers = [
        "Calculation Result ID",
        "Activity Record ID",
        "Activity Type",
        "Scope",
        "Normalized Activity Qty",
        "Activity Unit",
        "Emission Factor Value",
        "Factor Unit",
        "Factor Version",
        "Calculation Formula",
        "Excel Check (kg CO2e)",
        "Backend Authoritative (kg CO2e)",
        "Backend Authoritative (t CO2e)",
        "Status",
        "Evidence File ID",
        "Source Locator",
        "Warnings / Override",
    ]
    _style_table_header(ws_calcs, 1, calc_headers)
    calcs = snapshot_data.get("calculations", [])
    for idx, cr in enumerate(calcs, start=2):
        act_qty = _to_num(cr.get("activity_quantity"))
        ef_val = _to_num(cr.get("emission_factor_value"))
        kg_val = _to_num(cr.get("unrounded_emissions") or cr.get("rounded_emissions"))
        t_val = _to_num(cr.get("emissions_t_co2e"))
        formula_check = f"=E{idx}*G{idx}" if (act_qty is not None and ef_val is not None) else None
        warn_text = "; ".join(cr.get("warnings") or [])
        if cr.get("is_manual_factor_override"):
            warn_text = f"Manual Override ({cr.get('override_reason', '')}); {warn_text}".strip("; ")
        if cr.get("is_stale"):
            warn_text = f"STALE: {cr.get('stale_reason', 'Modified')}; {warn_text}".strip("; ")

        row_vals = [
            str(cr.get("id", "")),
            str(cr.get("activity_record_id", "")),
            cr.get("activity_type", ""),
            cr.get("scope", ""),
            act_qty,
            cr.get("activity_unit", ""),
            ef_val,
            cr.get("emission_factor_unit", ""),
            cr.get("factor_version", ""),
            cr.get("formula", ""),
            formula_check,
            kg_val,
            t_val,
            cr.get("calculation_status", ""),
            str(cr.get("evidence_file_id", "") or ""),
            cr.get("source_locator", ""),
            warn_text,
        ]
        for col_idx, val in enumerate(row_vals, start=1):
            c = ws_calcs.cell(row=idx, column=col_idx, value=val)
            fmt = None
            hfill = None
            if col_idx in (5, 11, 12, 13):
                fmt = "#,##0.0000"
            elif col_idx == 7:
                fmt = "#,##0.000000"
            if col_idx == 11 and val is not None:
                hfill = FORMULA_FILL
            elif col_idx in (12, 13):
                hfill = AUTHORITATIVE_FILL
            _style_data_cell(c, num_format=fmt, row_idx=idx, highlight_fill=hfill)

    if calcs:
        tot_calc_row = len(calcs) + 2
        ws_calcs.cell(row=tot_calc_row, column=1, value="TOTAL").font = BOLD_FONT
        for col_idx in (11, 12, 13):
            col_l = get_column_letter(col_idx)
            c_sum = ws_calcs.cell(row=tot_calc_row, column=col_idx, value=f"=SUM({col_l}2:{col_l}{tot_calc_row-1})")
            _style_data_cell(
                c_sum,
                num_format="#,##0.0000",
                row_idx=tot_calc_row,
                highlight_fill=FORMULA_FILL if col_idx == 11 else AUTHORITATIVE_FILL,
            )

    ws_calcs.freeze_panes = "A2"
    ws_calcs.auto_filter.ref = f"A1:{get_column_letter(len(calc_headers))}{max(2, len(calcs) + 1)}"
    _auto_fit_columns(ws_calcs)

    # ── Sheet 5: Evidence Register ───────────────────────────────────────────
    ev_headers = [
        "Evidence File ID",
        "Original Filename",
        "File Type",
        "MIME Type",
        "SHA-256 Hash",
        "Uploaded At",
        "Linked Activity Count",
        "Source Locators",
    ]
    _style_table_header(ws_evidence, 1, ev_headers)
    evidences = snapshot_data.get("evidence_files", [])
    for idx, ev in enumerate(evidences, start=2):
        row_vals = [
            str(ev.get("id", "")),
            ev.get("original_name", ""),
            ev.get("file_type", ""),
            ev.get("mime_type", ""),
            ev.get("file_hash", ""),
            ev.get("uploaded_at", ""),
            int(ev.get("linked_activity_count", 0) or 0),
            "; ".join(ev.get("source_locators") or []),
        ]
        for col_idx, val in enumerate(row_vals, start=1):
            c = ws_evidence.cell(row=idx, column=col_idx, value=val)
            _style_data_cell(c, num_format="#,##0" if col_idx == 7 else None, row_idx=idx)

    ws_evidence.freeze_panes = "A2"
    ws_evidence.auto_filter.ref = f"A1:{get_column_letter(len(ev_headers))}{max(2, len(evidences) + 1)}"
    _auto_fit_columns(ws_evidence)

    # ── Sheet 6: Evidence Gaps ───────────────────────────────────────────────
    gap_headers = [
        "Gap ID",
        "Issue Type",
        "Severity",
        "Status",
        "Title",
        "Description",
        "Affected Activity ID",
        "Resolution Note / Documented Exception",
        "Resolved At",
    ]
    _style_table_header(ws_gaps, 1, gap_headers)
    gaps = snapshot_data.get("evidence_gaps", [])
    for idx, g in enumerate(gaps, start=2):
        row_vals = [
            str(g.get("id", "")),
            g.get("issue_type", ""),
            g.get("severity", ""),
            g.get("status", ""),
            g.get("title", ""),
            g.get("description", ""),
            str(g.get("affected_activity_id", "") or ""),
            g.get("resolution_note", "") or "",
            g.get("resolved_at", "") or "",
        ]
        for col_idx, val in enumerate(row_vals, start=1):
            c = ws_gaps.cell(row=idx, column=col_idx, value=val)
            hfill = WARN_FILL if g.get("status") == "OPEN" and g.get("severity") in ("CRITICAL", "HIGH") else None
            _style_data_cell(c, row_idx=idx, highlight_fill=hfill)

    ws_gaps.freeze_panes = "A2"
    ws_gaps.auto_filter.ref = f"A1:{get_column_letter(len(gap_headers))}{max(2, len(gaps) + 1)}"
    _auto_fit_columns(ws_gaps)

    # ── Sheet 7: Methodology ─────────────────────────────────────────────────
    meth_headers = ["Domain", "Policy / Version", "Deterministic Governance Rule"]
    _style_table_header(ws_method, 1, meth_headers)
    methodology = snapshot_data.get("methodology", {}) or {}
    method_rows = [
        ("Reporting Standard", str(methodology.get("protocol", "GHG Protocol Corporate Standard")), "Scope 1 Direct, Scope 2 Purchased Energy, Scope 3 Categories 1–15."),
        ("Methodology Version", str(methodology.get("methodology_version", "")), "Pinned inside immutable ReportSnapshot."),
        ("Calculation Engine", str(methodology.get("calc_engine_version", "")), "Python Decimal arithmetic only; no floating-point totals or Excel dependency."),
        ("Rounding Policy", str(methodology.get("rounding_policy", "ROUND_HALF_UP")), "Full precision retained internally; display/output rounded deterministically."),
        ("Scope Classification", str(methodology.get("scope_classification_version", "")), "Multi-signal deterministic rule engine; AI never assigns scopes or emissions."),
        ("Consolidation Boundary", str(boundary.get("consolidation_approach", "")), f"Include Scope1={boundary.get('include_scope1', True)}, Scope2={boundary.get('include_scope2', True)}, Scope3={boundary.get('include_scope3', True)}."),
        ("Deduplication Rule", "By activity_record_id (Single CalculationRun)", "Historical runs are never summed together; duplicate records flagged and excluded."),
    ]
    for idx, (dom, ver, desc) in enumerate(method_rows, start=2):
        for col_idx, val in enumerate((dom, ver, desc), start=1):
            c = ws_method.cell(row=idx, column=col_idx, value=val)
            _style_data_cell(c, row_idx=idx)
    ws_method.freeze_panes = "A2"
    ws_method.auto_filter.ref = f"A1:C{len(method_rows) + 1}"
    _auto_fit_columns(ws_method)

    # ── Sheet 8: Approval History ────────────────────────────────────────────
    app_headers = [
        "Decision / Event ID",
        "Action",
        "From Status",
        "To Status",
        "Actor Name",
        "Actor Role",
        "Comment / Reason",
        "Timestamp (UTC)",
    ]
    _style_table_header(ws_approval, 1, app_headers)
    decisions = snapshot_data.get("approval_decisions", [])
    for idx, d in enumerate(decisions, start=2):
        row_vals = [
            str(d.get("id", "")),
            d.get("action", ""),
            d.get("from_status", ""),
            d.get("to_status", ""),
            d.get("actor_name", d.get("actor_id", "")),
            d.get("actor_role", ""),
            d.get("comment") or d.get("reason") or "",
            d.get("created_at", ""),
        ]
        for col_idx, val in enumerate(row_vals, start=1):
            c = ws_approval.cell(row=idx, column=col_idx, value=val)
            _style_data_cell(c, row_idx=idx)

    ws_approval.freeze_panes = "A2"
    ws_approval.auto_filter.ref = f"A1:{get_column_letter(len(app_headers))}{max(2, len(decisions) + 1)}"
    _auto_fit_columns(ws_approval)

    buf = io.BytesIO()
    wb.save(buf)
    xlsx_bytes = buf.getvalue()
    checksum = hashlib.sha256(xlsx_bytes).hexdigest()
    return xlsx_bytes, checksum

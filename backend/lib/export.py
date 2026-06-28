"""Export a linked three-statement model to an Excel workbook.

The workbook intentionally mixes hardcoded historical source values with live
formulas for derived rows and QC checks. That gives analysts editable inputs
while preserving transparent linkages.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter


_SHEET_SPECS: dict[str, list[tuple[str, str]]] = {
    "Income Statement": [
        ("Revenue", "revenue"),
        ("Cost of Goods Sold", "cogs"),
        ("Gross Profit", "gross_profit"),
        ("Gross Margin", "gross_margin"),
        ("Operating Expenses", "opex"),
        ("R&D", "rd"),
        ("SG&A", "sga"),
        ("Operating Income", "operating_income"),
        ("Operating Margin", "operating_margin"),
        ("Interest Expense", "interest_expense"),
        ("EBT", "ebt"),
        ("Tax", "tax"),
        ("Tax Rate", "tax_rate"),
        ("Net Income", "net_income"),
        ("Net Margin", "net_margin"),
    ],
    "Balance Sheet": [
        ("Cash", "cash"),
        ("Receivables", "receivables"),
        ("Inventory", "inventory"),
        ("Current Assets", "current_assets"),
        ("PPE, Net", "ppe_net"),
        ("Total Assets", "total_assets"),
        ("Payables", "payables"),
        ("Current Liabilities", "current_liab"),
        ("Long-Term Debt", "long_term_debt"),
        ("Total Liabilities", "total_liab"),
        ("Equity", "equity"),
        ("Check", "check"),
    ],
    "Cash Flow": [
        ("Beginning Cash", "beginning_cash"),
        ("Operating Cash Flow", "ocf"),
        ("Capital Expenditures", "capex"),
        ("Free Cash Flow", "free_cash_flow"),
        ("Investing Cash Flow", "icf"),
        ("Financing Cash Flow", "fcf_financing"),
        ("FX / Other Cash Effect", "fx_effect"),
        ("Change in Cash", "change_in_cash"),
        ("Ending Cash", "ending_cash"),
        ("Cash Reconciliation", "cash_reconciliation"),
    ],
    "Assumptions": [
        ("Revenue Growth", "revenue_growth"),
        ("Gross Margin", "gross_margin"),
        ("OpEx % of Revenue", "opex_pct"),
        ("R&D % of Revenue", "rd_pct"),
        ("SG&A % of Revenue", "sga_pct"),
        ("Operating Margin", "operating_margin"),
        ("Net Margin", "net_margin"),
        ("Tax Rate", "tax_rate"),
        ("OCF Margin", "ocf_margin"),
        ("CapEx % of Revenue", "capex_pct"),
        ("FCF Margin", "fcf_margin"),
    ],
}

_RATIO_KEYS = {
    "gross_margin",
    "operating_margin",
    "tax_rate",
    "net_margin",
    "revenue_growth",
    "opex_pct",
    "rd_pct",
    "sga_pct",
    "ocf_margin",
    "capex_pct",
    "fcf_margin",
}

_SECTION_KEY = {
    "Income Statement": "income_statement",
    "Balance Sheet": "balance_sheet",
    "Cash Flow": "cash_flow",
    "Assumptions": "assumptions",
}


def _formula(sheet_name: str, key: str, col_letter: str, col_idx: int) -> str | None:
    prev_col = get_column_letter(col_idx - 1) if col_idx > 2 else None

    if sheet_name == "Income Statement":
        formulas = {
            "gross_profit": f"={col_letter}2-{col_letter}3",
            "gross_margin": f"=IFERROR({col_letter}4/{col_letter}2,0)",
            "operating_income": f"={col_letter}4-{col_letter}6",
            "operating_margin": f"=IFERROR({col_letter}9/{col_letter}2,0)",
            "ebt": f"={col_letter}9-{col_letter}11",
            "tax_rate": f"=IFERROR({col_letter}13/{col_letter}12,0)",
            "net_income": f"={col_letter}12-{col_letter}13",
            "net_margin": f"=IFERROR({col_letter}15/{col_letter}2,0)",
        }
        return formulas.get(key)

    if sheet_name == "Balance Sheet" and key == "check":
        return f"={col_letter}7-{col_letter}11-{col_letter}12"

    if sheet_name == "Cash Flow":
        formulas = {
            "free_cash_flow": f"={col_letter}3+{col_letter}4",
            "change_in_cash": f"={col_letter}3+{col_letter}5+{col_letter}6+{col_letter}7",
            "cash_reconciliation": f"={col_letter}9-{col_letter}2-{col_letter}8",
        }
        return formulas.get(key)

    if sheet_name == "Assumptions":
        if key == "revenue_growth":
            return None if prev_col is None else f"=IFERROR(('Income Statement'!{col_letter}2-'Income Statement'!{prev_col}2)/'Income Statement'!{prev_col}2,0)"
        formulas = {
            "gross_margin": f"='Income Statement'!{col_letter}5",
            "opex_pct": f"=IFERROR('Income Statement'!{col_letter}6/'Income Statement'!{col_letter}2,0)",
            "rd_pct": f"=IFERROR('Income Statement'!{col_letter}7/'Income Statement'!{col_letter}2,0)",
            "sga_pct": f"=IFERROR('Income Statement'!{col_letter}8/'Income Statement'!{col_letter}2,0)",
            "operating_margin": f"='Income Statement'!{col_letter}10",
            "net_margin": f"='Income Statement'!{col_letter}16",
            "tax_rate": f"='Income Statement'!{col_letter}14",
            "ocf_margin": f"=IFERROR('Cash Flow'!{col_letter}3/'Income Statement'!{col_letter}2,0)",
            "capex_pct": f"=IFERROR(ABS('Cash Flow'!{col_letter}4)/'Income Statement'!{col_letter}2,0)",
            "fcf_margin": f"=IFERROR('Cash Flow'!{col_letter}5/'Income Statement'!{col_letter}2,0)",
        }
        return formulas.get(key)

    return None


def export_model(model: dict[str, Any], output_path: Path) -> None:
    """Write model.xlsx with statement tabs, live formulas, and a QC report."""
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    wb = Workbook()
    wb.remove(wb.active)

    years = [str(y) for y in model.get("fiscal_years", [])]
    header_font = Font(bold=True, color="FFFFFF")
    header_fill = PatternFill(start_color="1F4E78", end_color="1F4E78", fill_type="solid")
    check_fill = PatternFill(start_color="FFF2CC", end_color="FFF2CC", fill_type="solid")
    input_fill = PatternFill(start_color="D9EAF7", end_color="D9EAF7", fill_type="solid")
    formula_font = Font(color="000000")
    input_font = Font(color="1F4E78")

    _add_cover(wb, model, years, header_font, header_fill)

    for sheet_name, rows in _SHEET_SPECS.items():
        ws = wb.create_sheet(title=sheet_name)
        ws.cell(row=1, column=1, value="Line Item")
        ws.cell(row=1, column=1).font = header_font
        ws.cell(row=1, column=1).fill = header_fill
        for col_idx, year in enumerate(years, start=2):
            cell = ws.cell(row=1, column=col_idx, value=int(year))
            cell.font = header_font
            cell.fill = header_fill
            cell.alignment = Alignment(horizontal="center")

        section = model.get(_SECTION_KEY[sheet_name], {})
        for row_idx, (label, key) in enumerate(rows, start=2):
            ws.cell(row=row_idx, column=1, value=label)
            is_check_row = key in ("check", "cash_reconciliation")
            for col_idx, year in enumerate(years, start=2):
                col_letter = get_column_letter(col_idx)
                formula = _formula(sheet_name, key, col_letter, col_idx)
                value = formula if formula else section.get(year, {}).get(key)
                cell = ws.cell(row=row_idx, column=col_idx, value="" if value is None else value)

                if key in _RATIO_KEYS:
                    cell.number_format = "0.0%"
                elif isinstance(value, (int, float)) or (isinstance(value, str) and value.startswith("=")):
                    cell.number_format = "#,##0"

                if formula:
                    cell.font = formula_font
                else:
                    cell.fill = input_fill
                    cell.font = input_font
                if is_check_row:
                    cell.fill = check_fill

        ws.freeze_panes = "B2"
        ws.column_dimensions["A"].width = 28
        for col_idx in range(2, len(years) + 2):
            ws.column_dimensions[get_column_letter(col_idx)].width = 18

    _add_qc_report(wb, model, years, header_font, header_fill)
    _add_issue_log(wb, model, header_font, header_fill)
    _add_reconciliation_bridge(wb, model, years, header_font, header_fill)
    _add_source_gaps(wb, model, header_font, header_fill)
    _add_model_checks(wb, model, header_font, header_fill)
    _add_forecast(wb, model, header_font, header_fill)
    _add_sources(wb, model, header_font, header_fill)
    wb.save(output_path)


def _write_header(ws: Any, row: int, labels: list[str], header_font: Font, header_fill: PatternFill) -> None:
    for col_idx, label in enumerate(labels, start=1):
        cell = ws.cell(row=row, column=col_idx, value=label)
        cell.font = header_font
        cell.fill = header_fill


def _add_cover(wb: Workbook, model: dict[str, Any], years: list[str], header_font: Font, header_fill: PatternFill) -> None:
    ws = wb.create_sheet(title="Cover", index=0)
    source_basis = model.get("source_basis", {}) if isinstance(model.get("source_basis"), dict) else {}
    quality = model.get("quality", {}) if isinstance(model.get("quality"), dict) else {}
    warnings = model.get("warnings", []) if isinstance(model.get("warnings"), list) else []

    ws.cell(row=1, column=1, value="Three-Statement Model Summary")
    ws.cell(row=1, column=1).font = Font(bold=True, size=16, color="1F4E78")

    largest = quality.get("largest_unreconciled_difference") if isinstance(quality.get("largest_unreconciled_difference"), dict) else {}
    largest_label = "n/a"
    if largest.get("absolute_value") is not None:
        largest_label = f"{largest.get('check')} | {largest.get('year')} | {largest.get('value')}"

    rows = [
        ("Company", model.get("company") or "Unknown"),
        ("Ticker", model.get("ticker") or "Unknown"),
        ("CIK", model.get("cik") or "n/a"),
        ("Fiscal Years", ", ".join(years)),
        ("Source", source_basis.get("source") or "SEC EDGAR companyfacts (XBRL us-gaap)"),
        ("Units", source_basis.get("units") or "USD (actual dollars, not thousands)"),
        ("Generated At", source_basis.get("generated_at") or "n/a"),
        ("Model Basis", source_basis.get("status") or "historical_screen_only"),
        ("Model Status", quality.get("model_status") or "completed"),
        ("Calculation Integrity", quality.get("calculation_integrity") or "unknown"),
        ("Decision Readiness", quality.get("decision_readiness") or "screen-grade"),
        ("Use Case", quality.get("use_case") or "Screen-grade historical model"),
        ("Critical Issues", quality.get("critical_issue_count", 0)),
        ("Largest Unreconciled Difference", largest_label),
        ("Market Data", source_basis.get("market_data_status") or "not_connected"),
        ("Consensus", source_basis.get("consensus_status") or "not_connected"),
    ]

    for idx, (label, value) in enumerate(rows, start=3):
        ws.cell(row=idx, column=1, value=label).font = Font(bold=True)
        ws.cell(row=idx, column=2, value=value)

    warning_start = len(rows) + 5
    _write_header(ws, warning_start, ["Warnings / Evidence Gaps"], header_font, header_fill)
    if warnings:
        for idx, warning in enumerate(warnings, start=warning_start + 1):
            ws.cell(row=idx, column=1, value=warning)
    else:
        ws.cell(row=warning_start + 1, column=1, value="No warnings recorded.")

    map_start = warning_start + max(len(warnings), 1) + 3
    _write_header(ws, map_start, ["Workbook Map", "Purpose"], header_font, header_fill)
    map_rows = [
        ("Income Statement", "Historical IS lines and formulas"),
        ("Balance Sheet", "Historical BS lines and identity check"),
        ("Cash Flow", "Cash flow statement and cash reconciliation"),
        ("Assumptions", "Historical margins and operating ratios"),
        ("QC Report", "Calculation integrity and readiness checks"),
        ("Issue Log", "Risk-ranked model issues and remediation"),
        ("Reconciliation Bridge", "Balance sheet and cash bridge by year"),
        ("Source Gaps", "Missing required sources and taxonomy gaps"),
        ("Model Checks", "Reader-facing diagnostic status summary"),
        ("Forecast", "User-adjusted forecast from assumption panel"),
        ("Sources", "Source labels, availability, and workbook citation references"),
    ]
    for idx, (sheet, purpose) in enumerate(map_rows, start=map_start + 1):
        ws.cell(row=idx, column=1, value=sheet)
        ws.cell(row=idx, column=2, value=purpose)

    ws.column_dimensions["A"].width = 30
    ws.column_dimensions["B"].width = 90
    ws.freeze_panes = "A3"


def _add_sources(wb: Workbook, model: dict[str, Any], header_font: Font, header_fill: PatternFill) -> None:
    ws = wb.create_sheet(title="Sources")
    source_basis = model.get("source_basis", {}) if isinstance(model.get("source_basis"), dict) else {}
    availability = model.get("data_availability", {}) if isinstance(model.get("data_availability"), dict) else {}
    citations = model.get("model_citations", []) if isinstance(model.get("model_citations"), list) else []

    _write_header(ws, 1, ["Line Item", "Status", "Source Label", "Present Years", "Missing Years"], header_font, header_fill)
    row = 2
    for line_item, entry in availability.items():
        if not isinstance(entry, dict):
            continue
        ws.cell(row=row, column=1, value=line_item)
        ws.cell(row=row, column=2, value=entry.get("status"))
        ws.cell(row=row, column=3, value=entry.get("source_label"))
        ws.cell(row=row, column=4, value=", ".join(str(y) for y in entry.get("present_years", [])))
        ws.cell(row=row, column=5, value=", ".join(str(y) for y in entry.get("missing_years", [])))
        row += 1

    row += 2
    _write_header(ws, row, ["Citation ID", "Source Label", "Description", "Workbook Sheet", "Workbook Range"], header_font, header_fill)
    row += 1
    for citation in citations:
        if not isinstance(citation, dict):
            continue
        ws.cell(row=row, column=1, value=citation.get("id"))
        ws.cell(row=row, column=2, value=citation.get("source_label"))
        ws.cell(row=row, column=3, value=citation.get("description"))
        ws.cell(row=row, column=4, value=citation.get("workbook_sheet"))
        ws.cell(row=row, column=5, value=citation.get("workbook_range"))
        row += 1

    row += 2
    _write_header(ws, row, ["Source Basis", "Value"], header_font, header_fill)
    row += 1
    for key, value in source_basis.items():
        ws.cell(row=row, column=1, value=key)
        ws.cell(row=row, column=2, value=str(value))
        row += 1

    widths = {"A": 28, "B": 20, "C": 22, "D": 30, "E": 30}
    for col, width in widths.items():
        ws.column_dimensions[col].width = width


def _add_qc_report(wb: Workbook, model: dict[str, Any], years: list[str], header_font: Font, header_fill: PatternFill) -> None:
    ws = wb.create_sheet(title="QC Report")
    checks = model.get("checks", {}) if isinstance(model.get("checks"), dict) else {}
    quality = model.get("quality", {}) if isinstance(model.get("quality"), dict) else {}
    quality_checks = quality.get("checks") or checks.get("quality_checks") or []
    critical_count = quality.get("critical_issue_count") or len(quality.get("critical_issues") or [])
    verdict = "PASS" if checks.get("balance_sheet_check_pass") and checks.get("cash_reconciliation_pass") else "CRITICAL ISSUES"

    rows = [
        ("Mechanical Verdict", verdict),
        ("Critical Issues", critical_count),
        ("Calculation Integrity", quality.get("calculation_integrity") or checks.get("calculation_integrity") or "unknown"),
        ("Decision Readiness", quality.get("decision_readiness") or checks.get("decision_readiness") or "screen-grade"),
        ("Company", model.get("company")),
        ("Ticker", model.get("ticker")),
        ("Balance Sheet Check", str(checks.get("balance_sheet_check_pass", False))),
        ("Cash Reconciliation Check", str(checks.get("cash_reconciliation_pass", False))),
        ("Formula Audit", "Workbook contains linked formulas for derived IS, BS, CFS, Assumptions, and checks."),
    ]

    _write_header(ws, 1, ["QC Item", "Result"], header_font, header_fill)
    for idx, (label, value) in enumerate(rows, start=2):
        ws.cell(row=idx, column=1, value=label)
        ws.cell(row=idx, column=2, value=value)

    start_row = len(rows) + 4
    _write_header(ws, start_row, ["Year", "BS Error", "Cash Error"], header_font, header_fill)
    for idx, year in enumerate(years, start=start_row + 1):
        ws.cell(row=idx, column=1, value=int(year))
        ws.cell(row=idx, column=2, value=checks.get("balance_sheet", {}).get(year))
        ws.cell(row=idx, column=3, value=checks.get("cash_reconciliation", {}).get(year))

    checks_start = start_row + len(years) + 3
    _write_header(
        ws,
        checks_start,
        ["Check ID", "Label", "Status", "Severity", "Materiality", "Detail", "Remediation"],
        header_font,
        header_fill,
    )
    row = checks_start + 1
    for item in quality_checks:
        if not isinstance(item, dict):
            continue
        ws.cell(row=row, column=1, value=item.get("id"))
        ws.cell(row=row, column=2, value=item.get("label"))
        ws.cell(row=row, column=3, value=item.get("status"))
        ws.cell(row=row, column=4, value=item.get("severity"))
        ws.cell(row=row, column=5, value=item.get("materiality"))
        ws.cell(row=row, column=6, value=item.get("detail"))
        ws.cell(row=row, column=7, value=item.get("remediation"))
        row += 1

    widths = {"A": 28, "B": 34, "C": 20, "D": 16, "E": 34, "F": 70, "G": 70}
    for col, width in widths.items():
        ws.column_dimensions[col].width = width


def _quality_checks(model: dict[str, Any]) -> list[dict[str, Any]]:
    checks = model.get("checks", {}) if isinstance(model.get("checks"), dict) else {}
    quality = model.get("quality", {}) if isinstance(model.get("quality"), dict) else {}
    items = quality.get("checks") or checks.get("quality_checks") or []
    return [item for item in items if isinstance(item, dict)]


def _add_issue_log(wb: Workbook, model: dict[str, Any], header_font: Font, header_fill: PatternFill) -> None:
    ws = wb.create_sheet(title="Issue Log")
    _write_header(ws, 1, ["Severity", "Check", "Status", "Decision Impact", "Detail", "Recommended Fix"], header_font, header_fill)
    row = 2
    for item in _quality_checks(model):
        if item.get("status") == "pass":
            continue
        decision_impact = "Blocks decision use" if item.get("severity") == "critical" else "Evidence gap to review"
        ws.cell(row=row, column=1, value=item.get("severity"))
        ws.cell(row=row, column=2, value=item.get("label") or item.get("id"))
        ws.cell(row=row, column=3, value=item.get("status"))
        ws.cell(row=row, column=4, value=decision_impact)
        ws.cell(row=row, column=5, value=item.get("detail"))
        ws.cell(row=row, column=6, value=item.get("remediation"))
        row += 1
    if row == 2:
        ws.cell(row=row, column=1, value="No non-pass checks recorded.")
    for col, width in {"A": 16, "B": 30, "C": 18, "D": 28, "E": 72, "F": 72}.items():
        ws.column_dimensions[col].width = width


def _add_reconciliation_bridge(wb: Workbook, model: dict[str, Any], years: list[str], header_font: Font, header_fill: PatternFill) -> None:
    ws = wb.create_sheet(title="Reconciliation Bridge")
    bridges = model.get("reconciliation_bridge", {}) if isinstance(model.get("reconciliation_bridge"), dict) else {}
    bs = bridges.get("balance_sheet_identity", {}) if isinstance(bridges.get("balance_sheet_identity"), dict) else {}
    cash = bridges.get("cash_reconciliation", {}) if isinstance(bridges.get("cash_reconciliation"), dict) else {}

    _write_header(ws, 1, ["Balance Sheet Identity", *years], header_font, header_fill)
    bs_rows = [
        ("Total Assets", "total_assets"),
        ("Total Liabilities", "total_liabilities"),
        ("Equity", "equity"),
        ("Assets - Liabilities - Equity", "assets_less_liabilities_and_equity"),
    ]
    for row_idx, (label, key) in enumerate(bs_rows, start=2):
        ws.cell(row=row_idx, column=1, value=label)
        for col_idx, year in enumerate(years, start=2):
            ws.cell(row=row_idx, column=col_idx, value=(bs.get(year) or {}).get(key))

    start = len(bs_rows) + 5
    _write_header(ws, start, ["Cash Reconciliation", *years], header_font, header_fill)
    cash_rows = [
        ("Beginning Cash", "beginning_cash"),
        ("Operating Cash Flow", "operating_cash_flow"),
        ("Investing Cash Flow", "investing_cash_flow"),
        ("Financing Cash Flow", "financing_cash_flow"),
        ("FX / Other", "fx_or_other"),
        ("Reported Change in Cash", "reported_change_in_cash"),
        ("Expected Ending Cash", "expected_ending_cash"),
        ("Ending Cash", "ending_cash"),
        ("Cash Reconciliation Error", "cash_reconciliation_error"),
    ]
    for row_idx, (label, key) in enumerate(cash_rows, start=start + 1):
        ws.cell(row=row_idx, column=1, value=label)
        for col_idx, year in enumerate(years, start=2):
            ws.cell(row=row_idx, column=col_idx, value=(cash.get(year) or {}).get(key))

    ws.column_dimensions["A"].width = 34
    for col_idx in range(2, len(years) + 2):
        ws.column_dimensions[get_column_letter(col_idx)].width = 18


def _add_source_gaps(wb: Workbook, model: dict[str, Any], header_font: Font, header_fill: PatternFill) -> None:
    ws = wb.create_sheet(title="Source Gaps")
    gaps = model.get("source_gaps") if isinstance(model.get("source_gaps"), list) else []
    _write_header(ws, 1, ["Line Item", "Reason", "Evidence Label", "Present Years", "Missing Years", "Note"], header_font, header_fill)
    row = 2
    for gap in gaps:
        if not isinstance(gap, dict):
            continue
        ws.cell(row=row, column=1, value=gap.get("line_item"))
        ws.cell(row=row, column=2, value=gap.get("reason"))
        ws.cell(row=row, column=3, value=gap.get("evidence_label"))
        ws.cell(row=row, column=4, value=", ".join(str(y) for y in gap.get("present_years", [])))
        ws.cell(row=row, column=5, value=", ".join(str(y) for y in gap.get("missing_years", [])))
        ws.cell(row=row, column=6, value=gap.get("note"))
        row += 1
    if row == 2:
        ws.cell(row=row, column=1, value="No required source gaps recorded.")
    for col, width in {"A": 28, "B": 36, "C": 24, "D": 28, "E": 28, "F": 72}.items():
        ws.column_dimensions[col].width = width


def _add_model_checks(wb: Workbook, model: dict[str, Any], header_font: Font, header_fill: PatternFill) -> None:
    ws = wb.create_sheet(title="Model Checks")
    quality = model.get("quality", {}) if isinstance(model.get("quality"), dict) else {}
    largest = quality.get("largest_unreconciled_difference") if isinstance(quality.get("largest_unreconciled_difference"), dict) else {}
    summary_rows = [
        ("Calculation Integrity", quality.get("calculation_integrity") or "unknown"),
        ("Decision Readiness", quality.get("decision_readiness") or "screen-grade"),
        ("Critical Issues", quality.get("critical_issue_count", 0)),
        ("Largest Unreconciled Difference", f"{largest.get('check')} | {largest.get('year')} | {largest.get('value')}" if largest.get("absolute_value") is not None else "n/a"),
        ("Use Case", quality.get("use_case") or "Screen-grade historical model"),
    ]
    _write_header(ws, 1, ["Summary", "Result"], header_font, header_fill)
    for row_idx, (label, value) in enumerate(summary_rows, start=2):
        ws.cell(row=row_idx, column=1, value=label)
        ws.cell(row=row_idx, column=2, value=value)

    start = len(summary_rows) + 4
    _write_header(ws, start, ["Check", "Status", "Severity", "Detail", "Remediation"], header_font, header_fill)
    row = start + 1
    for item in _quality_checks(model):
        ws.cell(row=row, column=1, value=item.get("label") or item.get("id"))
        ws.cell(row=row, column=2, value=item.get("status"))
        ws.cell(row=row, column=3, value=item.get("severity"))
        ws.cell(row=row, column=4, value=item.get("detail"))
        ws.cell(row=row, column=5, value=item.get("remediation"))
        row += 1
    for col, width in {"A": 32, "B": 24, "C": 18, "D": 72, "E": 72}.items():
        ws.column_dimensions[col].width = width


def _add_forecast(wb: Workbook, model: dict[str, Any], header_font: Font, header_fill: PatternFill) -> None:
    forecast = model.get("forecast") if isinstance(model.get("forecast"), dict) else None
    if not forecast:
        return
    ws = wb.create_sheet(title="Forecast")
    _write_header(ws, 1, ["Forecast Item", "Value"], header_font, header_fill)
    rows = [
        ("Forecast Year", forecast.get("year")),
        ("Revenue", forecast.get("revenue")),
        ("Gross Profit", forecast.get("gross_profit")),
        ("Operating Income", forecast.get("operating_income")),
        ("Tax", forecast.get("tax")),
        ("Net Income", forecast.get("net_income")),
        ("Operating Cash Flow", forecast.get("operating_cash_flow")),
        ("Capital Expenditures", forecast.get("capex")),
        ("Free Cash Flow", forecast.get("free_cash_flow")),
        ("Ending Cash", forecast.get("ending_cash")),
        ("Ending Debt", forecast.get("ending_debt")),
        ("Historical Actuals Locked", str(forecast.get("historical_actuals_locked", True))),
    ]
    for idx, (label, value) in enumerate(rows, start=2):
        ws.cell(row=idx, column=1, value=label)
        ws.cell(row=idx, column=2, value=value)
        if isinstance(value, (int, float)):
            ws.cell(row=idx, column=2).number_format = "#,##0"

    assumptions = model.get("assumption_overrides") if isinstance(model.get("assumption_overrides"), dict) else {}
    start = len(rows) + 4
    _write_header(ws, start, ["Assumption", "Value"], header_font, header_fill)
    for idx, (key, value) in enumerate(assumptions.items(), start=start + 1):
        ws.cell(row=idx, column=1, value=key.replace("_", " ").title())
        ws.cell(row=idx, column=2, value=value)
        if key.endswith(("margin", "rate", "pct", "growth")):
            ws.cell(row=idx, column=2).number_format = "0.0%"
    ws.column_dimensions["A"].width = 32
    ws.column_dimensions["B"].width = 22

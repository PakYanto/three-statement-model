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
    wb.save(output_path)


def _add_qc_report(wb: Workbook, model: dict[str, Any], years: list[str], header_font: Font, header_fill: PatternFill) -> None:
    ws = wb.create_sheet(title="QC Report")
    checks = model.get("checks", {})
    verdict = "PASS" if checks.get("balance_sheet_check_pass") and checks.get("cash_reconciliation_pass") else "REVISE"

    rows = [
        ("Verdict", verdict),
        ("Company", model.get("company")),
        ("Ticker", model.get("ticker")),
        ("Balance Sheet Check", str(checks.get("balance_sheet_check_pass", False))),
        ("Cash Reconciliation Check", str(checks.get("cash_reconciliation_pass", False))),
        ("Formula Audit", "Workbook contains linked formulas for derived IS, BS, CFS, Assumptions, and checks."),
    ]

    ws.cell(row=1, column=1, value="QC Item")
    ws.cell(row=1, column=2, value="Result")
    for cell in ws[1]:
        cell.font = header_font
        cell.fill = header_fill

    for idx, (label, value) in enumerate(rows, start=2):
        ws.cell(row=idx, column=1, value=label)
        ws.cell(row=idx, column=2, value=value)

    start_row = len(rows) + 4
    ws.cell(row=start_row, column=1, value="Year")
    ws.cell(row=start_row, column=2, value="BS Error")
    ws.cell(row=start_row, column=3, value="Cash Error")
    for cell in ws[start_row]:
        cell.font = header_font
        cell.fill = header_fill

    for idx, year in enumerate(years, start=start_row + 1):
        ws.cell(row=idx, column=1, value=int(year))
        ws.cell(row=idx, column=2, value=checks.get("balance_sheet", {}).get(year))
        ws.cell(row=idx, column=3, value=checks.get("cash_reconciliation", {}).get(year))

    ws.column_dimensions["A"].width = 28
    ws.column_dimensions["B"].width = 42
    ws.column_dimensions["C"].width = 18

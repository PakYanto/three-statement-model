"""Linked three-statement model builder from normalized historical financials.

Given a normalized historicals dict (years + line_items), produces a linked
Income Statement, Balance Sheet, Cash Flow, and Assumptions summary, plus
balance-sheet and cash-reconciliation checks.
"""
from __future__ import annotations

import asyncio
import json
import math
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd

from backend.lib.edgar import Company, fetch


SafeNum = float | int | None

CORE_LINE_ITEMS = [
    "revenue",
    "cogs",
    "gross_profit",
    "operating_income",
    "net_income",
    "cash",
    "current_assets",
    "ppe_net",
    "total_assets",
    "current_liab",
    "long_term_debt",
    "total_liab",
    "equity",
    "retained_earnings",
    "oci",
    "treasury_stock",
    "minority_interest",
    "ocf",
    "capex",
    "icf",
    "fcf_financing",
    "fx_effect",
    "net_change_cash",
]



def _safe_float(v: SafeNum) -> float | None:
    if v is None:
        return None
    if isinstance(v, float) and math.isnan(v):
        return None
    return float(v)


def _safe_div(numerator: float | None, denominator: float | None) -> float | None:
    if numerator is None or denominator is None:
        return None
    if denominator == 0:
        return None
    return numerator / denominator


def _check_item(
    check_id: str,
    label: str,
    status: str,
    detail: str,
    *,
    severity: str = "info",
    materiality: str = "absolute error < 1.0 USD",
    remediation: str = "",
) -> dict[str, Any]:
    return {
        "id": check_id,
        "label": label,
        "status": status,
        "severity": severity,
        "materiality": materiality,
        "detail": detail,
        "remediation": remediation,
    }


def _max_abs(values: dict[str, float | None]) -> float | None:
    nums = [abs(v) for v in values.values() if v is not None]
    return max(nums) if nums else None


def _max_abs_with_year(values: dict[str, float | None]) -> dict[str, Any]:
    candidates = [(year, value) for year, value in values.items() if value is not None]
    if not candidates:
        return {"year": None, "value": None, "absolute_value": None}
    year, value = max(candidates, key=lambda item: abs(item[1]))
    return {"year": year, "value": value, "absolute_value": abs(value)}


def _source_gap_detail(item: str, present_years: list[str], missing_years: list[str]) -> dict[str, Any]:
    if not present_years:
        reason = "filing_not_available_or_alias_not_mapped"
        note = "No usable annual SEC companyfacts value was found for this normalized line item."
    elif missing_years:
        reason = "partial_filing_coverage"
        note = "Some fiscal years have a mapped value and others do not."
    else:
        reason = "available"
        note = "Line item is source-reported for every selected fiscal year."
    return {
        "line_item": item,
        "reason": reason,
        "evidence_label": "missing_required_source" if missing_years else "fact_source_reported",
        "present_years": present_years,
        "missing_years": missing_years,
        "note": note,
    }


def _availability(line_items: dict[str, dict[str, float | None]], years: list[str]) -> dict[str, Any]:
    matrix: dict[str, Any] = {}
    for item in CORE_LINE_ITEMS:
        values = line_items.get(item, {})
        present_years = [year for year in years if _safe_float(values.get(year)) is not None]
        missing_years = [year for year in years if year not in present_years]
        fully_reported = len(present_years) == len(years)
        matrix[item] = {
            "status": "source_reported" if fully_reported else "missing_required_source",
            "present_years": present_years,
            "missing_years": missing_years,
            "source_label": "public_filing" if present_years else "not_available",
            "source_gap_detail": _source_gap_detail(item, present_years, missing_years),
        }
    return matrix


def _coverage_status(data_availability: dict[str, Any]) -> tuple[str, list[str]]:
    missing = [
        item
        for item, entry in data_availability.items()
        if entry.get("status") != "source_reported"
    ]
    if not missing:
        return "pass", []
    if len(missing) <= 4:
        return "needs_review", missing
    return "fail", missing


def historicals_from_dataframe(df: pd.DataFrame, company: Company) -> dict[str, Any]:
    """Convert an EdgarClient DataFrame + Company into the historicals JSON schema."""
    years = [str(c) for c in df.columns]
    line_items: dict[str, dict[str, float | None]] = {}
    for line_item in df.index:
        line_items[line_item] = {}
        for year in years:
            val = df.loc[line_item, year]
            line_items[line_item][year] = _safe_float(val)
    return {
        "ticker": company.ticker,
        "company": company.name,
        "cik": company.cik,
        "fiscal_years": years,
        "source": "SEC EDGAR companyfacts (XBRL us-gaap)",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "units": "USD (actual dollars, not thousands)",
        "line_items": line_items,
    }


def load_historicals(path: Path) -> dict[str, Any]:
    return json.loads(Path(path).read_text())


class _LineItemAccessor:
    """Convenience accessor for historicals line items by year."""

    def __init__(self, line_items: dict[str, dict[str, float | None]]) -> None:
        self._items = line_items

    def get(self, item: str, year: str, default: float | None = None) -> float | None:
        val = self._items.get(item, {}).get(year)
        val = _safe_float(val)
        return default if val is None else val


def build_model(historicals: dict[str, Any], ticker: str | None = None) -> dict[str, Any]:
    """Build a linked three-statement model from normalized historicals."""
    years = list(historicals.get("fiscal_years", []))
    if not years:
        raise ValueError("historicals must contain fiscal_years")

    items = historicals.get("line_items", {})
    li = _LineItemAccessor(items)

    income_statement: dict[str, dict[str, Any]] = {}
    balance_sheet: dict[str, dict[str, Any]] = {}
    cash_flow: dict[str, dict[str, Any]] = {}
    assumptions: dict[str, dict[str, Any]] = {}

    for i, year in enumerate(years):
        revenue = li.get("revenue", year, 0.0) or 0.0
        cogs = li.get("cogs", year, 0.0) or 0.0
        gross_profit = li.get("gross_profit", year, revenue - cogs) or 0.0
        opex = li.get("opex", year, 0.0) or 0.0
        rd = li.get("rd", year, 0.0) or 0.0
        sga = li.get("sga", year, 0.0) or 0.0
        operating_income = li.get("operating_income", year, gross_profit - opex) or 0.0
        interest_expense = li.get("interest_expense", year, 0.0) or 0.0
        tax = li.get("tax", year, 0.0) or 0.0
        ebt = operating_income - interest_expense
        net_income = li.get("net_income", year, ebt - tax) or 0.0

        income_statement[year] = {
            "revenue": revenue,
            "cogs": cogs,
            "gross_profit": gross_profit,
            "gross_margin": _safe_div(gross_profit, revenue),
            "opex": opex,
            "rd": rd,
            "sga": sga,
            "operating_income": operating_income,
            "operating_margin": _safe_div(operating_income, revenue),
            "interest_expense": interest_expense,
            "ebt": ebt,
            "tax": tax,
            "tax_rate": _safe_div(tax, ebt),
            "net_income": net_income,
            "net_margin": _safe_div(net_income, revenue),
        }

        cash = li.get("cash", year, 0.0) or 0.0
        receivables = li.get("receivables", year, 0.0) or 0.0
        inventory = li.get("inventory", year, 0.0) or 0.0
        current_assets = li.get("current_assets", year, cash + receivables + inventory) or 0.0
        ppe_net = li.get("ppe_net", year, 0.0) or 0.0
        total_assets = li.get("total_assets", year, current_assets + ppe_net) or 0.0
        payables = li.get("payables", year, 0.0) or 0.0
        current_liab = li.get("current_liab", year, 0.0) or 0.0
        long_term_debt = li.get("long_term_debt", year, 0.0) or 0.0
        total_liab = li.get("total_liab", year, current_liab + long_term_debt) or 0.0
        equity = li.get("equity", year, 0.0) or 0.0

        balance_sheet[year] = {
            "cash": cash,
            "receivables": receivables,
            "inventory": inventory,
            "current_assets": current_assets,
            "ppe_net": ppe_net,
            "total_assets": total_assets,
            "payables": payables,
            "current_liab": current_liab,
            "long_term_debt": long_term_debt,
            "total_liab": total_liab,
            "equity": equity,
            "check": total_assets - total_liab - equity,
        }

        ocf = li.get("ocf", year, 0.0) or 0.0
        capex = li.get("capex", year, 0.0) or 0.0
        icf = li.get("icf", year, 0.0) or 0.0
        fcf_financing = li.get("fcf_financing", year, 0.0) or 0.0
        reported_net_change_cash = li.get("net_change_cash", year)
        calculated_change_before_fx = ocf + icf + fcf_financing
        reported_fx_effect = li.get("fx_effect", year)
        fx_effect = (
            reported_fx_effect
            if reported_fx_effect is not None
            else reported_net_change_cash - calculated_change_before_fx
            if reported_net_change_cash is not None
            else 0.0
        )
        change_in_cash = (
            reported_net_change_cash
            if reported_net_change_cash is not None
            else calculated_change_before_fx + fx_effect
        )
        ending_cash = cash
        beginning_cash = li.get("cash", years[i - 1]) if i > 0 else None
        cash_reconciliation = (
            ending_cash - ((beginning_cash or 0.0) + change_in_cash)
            if beginning_cash is not None
            else None
        )

        cash_flow[year] = {
            "beginning_cash": beginning_cash,
            "ocf": ocf,
            "capex": capex,
            "free_cash_flow": ocf + capex,
            "icf": icf,
            "fcf_financing": fcf_financing,
            "fx_effect": fx_effect,
            "change_in_cash": change_in_cash,
            "ending_cash": ending_cash,
            "cash_reconciliation": cash_reconciliation,
        }

        prev_revenue = li.get("revenue", years[i - 1]) if i > 0 else None
        revenue_growth = _safe_div(revenue - (prev_revenue or 0.0), prev_revenue) if prev_revenue else None

        assumptions[year] = {
            "revenue_growth": revenue_growth,
            "gross_margin": _safe_div(gross_profit, revenue),
            "opex_pct": _safe_div(opex, revenue),
            "rd_pct": _safe_div(rd, revenue),
            "sga_pct": _safe_div(sga, revenue),
            "operating_margin": _safe_div(operating_income, revenue),
            "net_margin": _safe_div(net_income, revenue),
            "tax_rate": _safe_div(tax, ebt),
            "ocf_margin": _safe_div(ocf, revenue),
            "capex_pct": _safe_div(abs(capex) if capex else 0.0, revenue),
            "fcf_margin": _safe_div(ocf + capex, revenue),
        }

    balance_errors = {y: balance_sheet[y]["check"] for y in years}
    cash_errors = {y: cash_flow[y]["cash_reconciliation"] for y in years}
    balance_sheet_bridge = {
        y: {
            "total_assets": balance_sheet[y].get("total_assets"),
            "total_liabilities": balance_sheet[y].get("total_liab"),
            "equity": balance_sheet[y].get("equity"),
            "assets_less_liabilities_and_equity": balance_sheet[y].get("check"),
        }
        for y in years
    }
    cash_reconciliation_bridge = {
        y: {
            "beginning_cash": cash_flow[y].get("beginning_cash"),
            "operating_cash_flow": cash_flow[y].get("ocf"),
            "investing_cash_flow": cash_flow[y].get("icf"),
            "financing_cash_flow": cash_flow[y].get("fcf_financing"),
            "fx_or_other": cash_flow[y].get("fx_effect"),
            "reported_change_in_cash": cash_flow[y].get("change_in_cash"),
            "expected_ending_cash": (
                (cash_flow[y].get("beginning_cash") or 0.0) + (cash_flow[y].get("change_in_cash") or 0.0)
                if cash_flow[y].get("beginning_cash") is not None
                else None
            ),
            "ending_cash": cash_flow[y].get("ending_cash"),
            "cash_reconciliation_error": cash_flow[y].get("cash_reconciliation"),
        }
        for y in years
    }
    balance_sheet_check_pass = all(abs(balance_errors[y]) < 1.0 for y in years)
    cash_reconciliation_pass = all(
        cash_errors[y] is None or abs(cash_errors[y]) < 1.0 for y in years
    )

    data_availability = _availability(items, years)
    coverage_status, missing_lines = _coverage_status(data_availability)
    max_bs_error = _max_abs(balance_errors)
    max_cash_error = _max_abs(cash_errors)

    tax_outliers = []
    for year in years:
        tax_rate = assumptions[year].get("tax_rate")
        ebt = income_statement[year].get("ebt")
        if tax_rate is not None and ebt and ebt > 0 and not (0.0 <= tax_rate <= 0.6):
            tax_outliers.append(year)

    quality_checks = [
        _check_item(
            "balance_sheet_identity",
            "Balance sheet identity",
            "pass" if balance_sheet_check_pass else "fail",
            f"Max absolute error: {max_bs_error if max_bs_error is not None else 'n/a'}",
            severity="critical",
            remediation="Review total assets, total liabilities, and equity mappings.",
        ),
        _check_item(
            "cash_reconciliation",
            "Cash reconciliation",
            "pass" if cash_reconciliation_pass else "fail",
            f"Max absolute error: {max_cash_error if max_cash_error is not None else 'n/a'}",
            severity="critical",
            remediation="Review cash, net change in cash, financing, investing, and FX mappings.",
        ),
        _check_item(
            "source_coverage",
            "Core source coverage",
            coverage_status,
            "All core line items are source-reported." if not missing_lines else f"Missing or partial line items: {', '.join(missing_lines)}",
            severity="medium",
            materiality="core line-item coverage across selected fiscal years",
            remediation="Add line-item aliases or mark unavailable items before relying on decision output.",
        ),
        _check_item(
            "retained_earnings_rollforward",
            "Retained earnings roll-forward",
            "not_available",
            "Retained earnings, dividends, buybacks, OCI, and share-based equity movements are not normalized yet.",
            severity="medium",
            materiality="required for senior-review-ready equity linkage",
            remediation="Normalize retained earnings and shareholder distribution concepts from filings.",
        ),
        _check_item(
            "working_capital_rollforward",
            "Working capital roll-forward",
            "not_available",
            "Detailed working-capital changes are not normalized to cash-flow movements yet.",
            severity="medium",
            materiality="required for full operating model forecast readiness",
            remediation="Normalize AR, inventory, AP, accrued liabilities, and cash-flow working-capital changes.",
        ),
        _check_item(
            "ppe_rollforward",
            "PP&E roll-forward",
            "not_available",
            "D&A and gross PP&E movements are not normalized yet.",
            severity="medium",
            materiality="required for capex/D&A linkage",
            remediation="Normalize depreciation, capex, acquisitions/disposals, and gross/net PP&E concepts.",
        ),
        _check_item(
            "debt_rollforward",
            "Debt roll-forward",
            "not_available",
            "Debt issuance, repayment, current debt, and lease debt schedules are not normalized yet.",
            severity="medium",
            materiality="required for liquidity and leverage readiness",
            remediation="Normalize debt schedule concepts and financing cash-flow components.",
        ),
        _check_item(
            "tax_reasonableness",
            "Tax reasonableness",
            "pass" if not tax_outliers else "needs_review",
            "No positive-EBT tax rates outside 0%-60%." if not tax_outliers else f"Outlier years: {', '.join(tax_outliers)}",
            severity="medium",
            materiality="tax rate range on positive EBT years",
            remediation="Review tax expense and pretax income mappings for outlier years.",
        ),
        _check_item(
            "formula_export_readiness",
            "Formula export readiness",
            "pass",
            "Required statement sections are present for XLSX export.",
            severity="low",
            materiality="statement section availability",
            remediation="Run workbook inspection after export for formula-level validation.",
        ),
    ]

    critical_issues = [
        item
        for item in quality_checks
        if item.get("severity") == "critical" and item.get("status") == "fail"
    ]
    has_critical_failure = bool(critical_issues)
    calculation_integrity = "fail" if has_critical_failure else "pass"
    decision_readiness = "not ready" if has_critical_failure else "screen-grade"
    model_status = "completed_with_critical_issues" if has_critical_failure else "completed"

    largest_bs = _max_abs_with_year(balance_errors)
    largest_cash = _max_abs_with_year(cash_errors)
    largest_candidates = [
        {"check": "balance_sheet_identity", **largest_bs},
        {"check": "cash_reconciliation", **largest_cash},
    ]
    largest_unreconciled_difference = max(
        (item for item in largest_candidates if item.get("absolute_value") is not None),
        key=lambda item: item["absolute_value"],
        default={"check": None, "year": None, "value": None, "absolute_value": None},
    )
    source_gaps = [
        entry.get("source_gap_detail")
        for entry in data_availability.values()
        if isinstance(entry, dict) and entry.get("status") != "source_reported"
    ]
    warnings = [
        "Historical EDGAR model only; forecast drivers, scenarios, market data, and consensus are not connected.",
        "Decision readiness is capped at screen-grade until source coverage, citations, and forecast assumptions are complete.",
    ]
    if missing_lines:
        warnings.append(f"Core line-item coverage gaps: {', '.join(missing_lines)}.")
    if has_critical_failure:
        warnings.insert(0, "Model generated, but not ready for decision until critical reconciliation checks are fixed.")

    investor_metrics = {}
    for year in years:
        revenue = income_statement[year].get("revenue")
        net_income = income_statement[year].get("net_income")
        free_cash_flow = cash_flow[year].get("free_cash_flow")
        cash = balance_sheet[year].get("cash")
        debt = balance_sheet[year].get("long_term_debt")
        investor_metrics[year] = {
            "revenue_growth": assumptions[year].get("revenue_growth"),
            "gross_margin": assumptions[year].get("gross_margin"),
            "operating_margin": assumptions[year].get("operating_margin"),
            "net_margin": assumptions[year].get("net_margin"),
            "ocf_margin": assumptions[year].get("ocf_margin"),
            "fcf_margin": assumptions[year].get("fcf_margin"),
            "cash_conversion": _safe_div(free_cash_flow, net_income),
            "net_cash": (cash or 0.0) - (debt or 0.0),
            "roic": None,
        }

    checks = {
        "balance_sheet": balance_errors,
        "cash_reconciliation": cash_errors,
        "balance_sheet_check_pass": balance_sheet_check_pass,
        "cash_reconciliation_pass": cash_reconciliation_pass,
        "quality_checks": quality_checks,
        "calculation_integrity": calculation_integrity,
        "decision_readiness": decision_readiness,
        "model_status": model_status,
        "critical_issues": critical_issues,
        "critical_issue_count": len(critical_issues),
        "largest_unreconciled_difference": largest_unreconciled_difference,
        "reconciliation_bridge": {
            "balance_sheet_identity": balance_sheet_bridge,
            "cash_reconciliation": cash_reconciliation_bridge,
        },
        "source_gaps": source_gaps,
    }

    model_citations = [
        {
            "id": "source-edgar-companyfacts",
            "source_label": "public_filing",
            "description": "SEC EDGAR companyfacts XBRL normalized into model output.",
            "workbook_sheet": "Sources",
            "workbook_range": "A1:F50",
        },
        {
            "id": "qc-quality-checks",
            "source_label": "model_output",
            "description": "Automated model quality checks and readiness labels.",
            "workbook_sheet": "QC Report",
            "workbook_range": "A1:F50",
        },
    ]

    source_basis = {
        "source": historicals.get("source", "SEC EDGAR companyfacts (XBRL us-gaap)"),
        "source_label": "public_filing",
        "units": historicals.get("units", "USD (actual dollars, not thousands)"),
        "generated_at": historicals.get("generated_at") or datetime.now(timezone.utc).isoformat(),
        "fiscal_years": years,
        "status": "historical_screen_only",
        "market_data_status": "not_connected",
        "consensus_status": "not_connected",
    }

    return {
        "ticker": historicals.get("ticker", ticker),
        "company": historicals.get("company"),
        "cik": historicals.get("cik"),
        "fiscal_years": years,
        "source_basis": source_basis,
        "data_availability": data_availability,
        "source_gaps": source_gaps,
        "source_gap_detail": source_gaps,
        "reconciliation_bridge": {
            "balance_sheet_identity": balance_sheet_bridge,
            "cash_reconciliation": cash_reconciliation_bridge,
        },
        "income_statement": income_statement,
        "balance_sheet": balance_sheet,
        "cash_flow": cash_flow,
        "assumptions": assumptions,
        "investor_metrics": investor_metrics,
        "checks": checks,
        "quality": {
            "calculation_integrity": calculation_integrity,
            "decision_readiness": decision_readiness,
            "status_label": decision_readiness,
            "model_status": model_status,
            "use_case": "Diagnostic only" if has_critical_failure else "Screen-grade historical model",
            "critical_issues": critical_issues,
            "critical_issue_count": len(critical_issues),
            "largest_unreconciled_difference": largest_unreconciled_difference,
            "warnings": warnings,
            "checks": quality_checks,
        },
        "warnings": warnings,
        "model_citations": model_citations,
    }


async def build_model_for_ticker(ticker: str, years: int = 5) -> dict[str, Any]:
    """Fetch historicals from EDGAR and build a linked model."""
    df, company = await fetch(ticker, years=years)
    historicals = historicals_from_dataframe(df, company)
    available = historicals["fiscal_years"]
    if years < len(available):
        selected = available[-years:]
        historicals["fiscal_years"] = selected
        historicals["line_items"] = {
            k: {y: v[y] for y in selected if y in v} for k, v in historicals["line_items"].items()
        }
    return build_model(historicals, ticker=ticker)


if __name__ == "__main__":
    import sys

    t = sys.argv[1] if len(sys.argv) > 1 else "AAPL"
    model = asyncio.run(build_model_for_ticker(t, years=5))
    print(json.dumps(model["checks"], indent=2))
    print("years:", model["fiscal_years"])

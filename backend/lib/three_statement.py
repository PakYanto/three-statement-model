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
        fx_effect = (
            reported_net_change_cash - calculated_change_before_fx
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

    checks = {
        "balance_sheet": {y: balance_sheet[y]["check"] for y in years},
        "cash_reconciliation": {y: cash_flow[y]["cash_reconciliation"] for y in years},
        "balance_sheet_check_pass": all(
            abs(balance_sheet[y]["check"]) < 1.0 for y in years
        ),
        "cash_reconciliation_pass": all(
            cash_flow[y]["cash_reconciliation"] is None
            or abs(cash_flow[y]["cash_reconciliation"]) < 1.0
            for y in years
        ),
    }

    return {
        "ticker": historicals.get("ticker", ticker),
        "company": historicals.get("company"),
        "cik": historicals.get("cik"),
        "fiscal_years": years,
        "income_statement": income_statement,
        "balance_sheet": balance_sheet,
        "cash_flow": cash_flow,
        "assumptions": assumptions,
        "checks": checks,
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

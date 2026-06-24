"""Generate small synthetic EDGAR fixtures for offline tests.

Mirrors the real companyfacts / company_tickers JSON shape but with tiny
deterministic values, so tests exercise edgar.py logic without network access.

Run:  python backend/tests/fixtures/build_fixtures.py
Writes: tickers_sample.json, facts_sample.json next to this file.
"""
from __future__ import annotations

import json
from pathlib import Path

OUT = Path(__file__).parent


def build_tickers() -> dict:
    return {
        "0": {"cik_str": 320193, "ticker": "AAPL", "title": "Apple Inc."},
        "1": {"cik_str": 789019, "ticker": "MSFT", "title": "Microsoft Corporation"},
    }


def dur(start: str, end: str, val: int, form: str = "10-K", filed: str = "2021-10-29") -> dict:
    """A duration concept row (income statement / cash flow)."""
    return {"start": start, "end": end, "val": val, "form": form, "filed": filed, "fy": int(end[:4])}


def inst(end: str, val: int, form: str = "10-K", filed: str = "2021-10-29") -> dict:
    """An instant concept row (balance sheet) — no `start`."""
    return {"end": end, "val": val, "form": form, "filed": filed, "fy": int(end[:4])}


def concept(units_rows: list) -> dict:
    return {"label": "synthetic", "description": "synthetic fixture", "units": {"USD": units_rows}}


def build_facts() -> dict:
    # Apple-style fiscal year ends in late September.
    fy_end = {  # year -> fiscal year end date
        2021: "2021-09-25",
        2022: "2022-09-24",
        2023: "2023-09-30",
        2024: "2024-09-28",
        2025: "2025-09-27",
    }
    fy_start = {  # prior fiscal year end + 1 day (full-year duration start)
        2021: "2020-09-27",
        2022: "2021-09-26",
        2023: "2022-09-25",
        2024: "2023-10-01",
        2025: "2024-09-29",
    }
    filed = {  # 10-K filing dates (Apple files late Oct/early Nov)
        2021: "2021-10-29",
        2022: "2022-10-27",
        2023: "2023-11-03",
        2024: "2024-11-01",
        2025: "2025-10-31",
    }

    us_gaap: dict = {}

    # --- Revenue: coalesce across two tags ---
    # Revenues: ABSENT (tests that missing first-priority tag is skipped).
    # RevenueFromContractWithCustomerExcludingAssessedTax: 2023-2025 (priority #2).
    # SalesRevenueNet: 2021, 2022, and a 2023 "wrong" overlap value (priority #3,
    #   must LOSE to the higher-priority tag for 2023).
    rcc = [
        dur(fy_start[y], fy_end[y], v, filed=filed[y])
        for y, v in ((2023, 120_000), (2024, 130_000), (2025, 140_000))
    ]
    srn = [
        dur(fy_start[y], fy_end[y], v, filed=filed[y])
        for y, v in ((2021, 100_000), (2022, 110_000), (2023, 999_999))  # 2023 overlap, must lose
    ]
    us_gaap["RevenueFromContractWithCustomerExcludingAssessedTax"] = concept(rcc)
    us_gaap["SalesRevenueNet"] = concept(srn)

    # --- Net income: annual 10-K + noise that must be filtered out ---
    ni_annual = [
        dur(fy_start[y], fy_end[y], v, filed=filed[y])
        for y, v in ((2021, 10_000), (2022, 20_000), (2023, 30_000), (2024, 40_000), (2025, 50_000))
    ]
    # Q1 2025 quarterly duration (~91 days) — must be skipped by the <350d filter.
    ni_quarter = dur("2024-09-29", "2024-12-28", 12_000, form="10-K", filed="2025-02-01")
    # 10-Q row for 2025 — must be skipped by the form filter.
    ni_10q = dur(fy_start[2025], fy_end[2025], 7_777, form="10-Q", filed="2025-08-01")
    us_gaap["NetIncomeLoss"] = concept(ni_annual + [ni_quarter, ni_10q])

    # --- Cash (instant, balance sheet): all 5 years, no `start` ---
    cash = [inst(fy_end[y], v, filed=filed[y]) for y, v in (
        (2021, 5_000), (2022, 6_000), (2023, 7_000), (2024, 8_000), (2025, 9_000))]
    us_gaap["CashAndCashEquivalentsAtCarryingValue"] = concept(cash)

    # --- Total assets (instant): 2025 has two 10-K filings; latest `filed` wins ---
    ta = [inst(fy_end[y], v, filed=filed[y]) for y, v in (
        (2021, 100_000), (2022, 110_000), (2023, 120_000), (2024, 130_000))]
    ta.append(inst(fy_end[2025], 1_000, form="10-K", filed="2025-10-31"))   # original
    ta.append(inst(fy_end[2025], 1_100, form="10-K/A", filed="2026-01-15"))  # amendment, must win
    us_gaap["Assets"] = concept(ta)

    return {
        "cik": 320193,
        "entityName": "Apple Inc.",
        "facts": {"dei": {}, "us-gaap": us_gaap},
    }


def main() -> None:
    (OUT / "tickers_sample.json").write_text(json.dumps(build_tickers(), indent=2))
    (OUT / "facts_sample.json").write_text(json.dumps(build_facts(), indent=2))
    print("wrote:", sorted(p.name for p in OUT.glob("*.json")))


if __name__ == "__main__":
    main()

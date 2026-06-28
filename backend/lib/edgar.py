"""SEC EDGAR client — pulls companyfacts XBRL JSON and normalizes to a DataFrame.

EDGAR rate limit: 10 req/sec, must send a real User-Agent with contact info.
Docs: https://www.sec.gov/edgar/sec-api-documentation
"""
from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx
import pandas as pd

# SEC requires a descriptive UA with contact info; replace email when deploying.
USER_AGENT = "3statement-auto research@example.com"
BASE = "https://data.sec.gov"
TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"

# XBRL tag aliases: we look up the first tag that exists. Companies use slightly
# different tags (e.g. Revenues vs RevenueFromContractWithCustomerExcludingAssessedTax).
TAG_MAP: dict[str, list[str]] = {
    # Income Statement
    "revenue": [
        "Revenues",
        "RevenueFromContractWithCustomerExcludingAssessedTax",
        "SalesRevenueNet",
    ],
    "cogs": ["CostOfGoodsAndServicesSold", "CostOfRevenue", "CostOfGoodsSold"],
    "gross_profit": ["GrossProfit"],
    "opex": ["OperatingExpenses"],
    "rd": ["ResearchAndDevelopmentExpense"],
    "sga": ["SellingGeneralAndAdministrativeExpense"],
    "operating_income": ["OperatingIncomeLoss"],
    "interest_expense": ["InterestExpense"],
    "tax": ["IncomeTaxExpenseBenefit"],
    "net_income": ["NetIncomeLoss"],
    # Balance Sheet
    "cash": [
        "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents",
        "CashAndCashEquivalentsAtCarryingValue",
        "CashAndDueFromBanks",
        "Cash",
    ],
    "receivables": ["AccountsReceivableNetCurrent"],
    "inventory": ["InventoryNet"],
    "current_assets": ["AssetsCurrent"],
    "ppe_net": [
        "PropertyPlantAndEquipmentNet",
        "PropertyPlantAndEquipmentAndFinanceLeaseRightOfUseAssetAfterAccumulatedDepreciationAndAmortization",
        "PropertyPlantAndEquipmentGross",
        "PropertyPlantAndEquipmentAndFinanceLeaseRightOfUseAssetBeforeAccumulatedDepreciationAndAmortization",
    ],
    "total_assets": ["Assets"],
    "payables": ["AccountsPayableCurrent"],
    "current_liab": ["LiabilitiesCurrent"],
    "long_term_debt": [
        "LongTermDebtNoncurrent",
        "LongTermDebt",
        "LongTermDebtAndFinanceLeaseObligationsNoncurrent",
    ],
    "total_liab": ["Liabilities", "LiabilitiesAndStockholdersEquityLessStockholdersEquity"],
    "equity": [
        "StockholdersEquity",
        "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest",
        "PartnersCapital",
        "MemberEquity",
    ],
    "retained_earnings": ["RetainedEarningsAccumulatedDeficit"],
    "oci": ["AccumulatedOtherComprehensiveIncomeLossNetOfTax"],
    "treasury_stock": ["TreasuryStockValue"],
    "minority_interest": ["MinorityInterest", "NoncontrollingInterestInConsolidatedEntity"],
    # Cash Flow
    "depreciation": ["DepreciationDepletionAndAmortization", "Depreciation"],
    "ocf": ["NetCashProvidedByUsedInOperatingActivities"],
    "capex": ["PaymentsToAcquirePropertyPlantAndEquipment"],
    "icf": ["NetCashProvidedByUsedInInvestingActivities"],
    "fcf_financing": ["NetCashProvidedByUsedInFinancingActivities"],
    "fx_effect": [
        "EffectOfExchangeRateOnCashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents",
        "EffectOfExchangeRateOnCashAndCashEquivalents",
    ],
    "net_change_cash": [
        "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalentsPeriodIncreaseDecreaseIncludingExchangeRateEffect",
        "CashAndCashEquivalentsPeriodIncreaseDecrease",
        "CashAndCashEquivalentsPeriodIncreaseDecreaseExcludingExchangeRateEffect",
    ],
}


@dataclass
class Company:
    cik: str
    ticker: str
    name: str


class EdgarClient:
    def __init__(self, cache_dir: Path | None = None) -> None:
        self._client = httpx.AsyncClient(
            headers={"User-Agent": USER_AGENT, "Accept-Encoding": "gzip, deflate"},
            timeout=30.0,
        )
        self._tickers: dict[str, Company] | None = None
        self.cache_dir = cache_dir or Path.home() / ".cache" / "3statement-auto"
        self.cache_dir.mkdir(parents=True, exist_ok=True)

    async def close(self) -> None:
        await self._client.aclose()

    async def _load_tickers(self) -> dict[str, Company]:
        if self._tickers is not None:
            return self._tickers
        cache = self.cache_dir / "tickers.json"
        if cache.exists():
            data = json.loads(cache.read_text())
        else:
            resp = await self._client.get(TICKERS_URL)
            resp.raise_for_status()
            data = resp.json()
            cache.write_text(json.dumps(data))
        out: dict[str, Company] = {}
        for row in data.values():
            ticker = row["ticker"].upper()
            out[ticker] = Company(
                cik=str(row["cik_str"]).zfill(10),
                ticker=ticker,
                name=row["title"],
            )
        self._tickers = out
        return out

    async def resolve_ticker(self, ticker: str) -> Company:
        tickers = await self._load_tickers()
        t = ticker.upper().strip()
        if t not in tickers:
            raise ValueError(f"Ticker not found in SEC EDGAR: {ticker}")
        return tickers[t]

    async def companyfacts(self, cik: str) -> dict[str, Any]:
        cache = self.cache_dir / f"facts_{cik}.json"
        if cache.exists():
            return json.loads(cache.read_text())
        url = f"{BASE}/api/xbrl/companyfacts/CIK{cik}.json"
        resp = await self._client.get(url)
        resp.raise_for_status()
        data = resp.json()
        cache.write_text(json.dumps(data))
        return data

    @staticmethod
    def _extract_annual_series(facts: dict, tags: list[str]) -> dict[int, float]:
        """For each fiscal year, pick the full-year value of the best matching tag.

        EDGAR has two row shapes per concept:
          - Instant (balance-sheet): only `end` date, no `start`. One value per period-end.
          - Duration (IS/CFS): `start` + `end`. Duration ~365 days = full year; shorter = quarter.

        The `fy` field denotes the filing's fiscal year, not the data's period.
        We always derive the fiscal year from `end`.

        Strategy: coalesce across all tag aliases. For each fiscal year, the tag
        listed first wins UNLESS it has no data for that year. This handles
        companies that switched XBRL tags mid-history (e.g. `SalesRevenueNet` →
        `RevenueFromContractWithCustomerExcludingAssessedTax`).
        """
        from datetime import date

        us_gaap = facts.get("facts", {}).get("us-gaap", {})
        merged: dict[int, float] = {}
        # Iterate in priority order; only fill years not yet seen by a higher-priority tag
        for tag in tags:
            entry = us_gaap.get(tag)
            if not entry:
                continue
            units = entry.get("units", {})
            usd_series = units.get("USD") or units.get("USD/shares") or []
            by_fy: dict[int, tuple[str, float]] = {}
            for row in usd_series:
                if row.get("form") not in {"10-K", "10-K/A"}:
                    continue
                end_str = row.get("end")
                if not end_str:
                    continue
                end_d = date.fromisoformat(end_str)
                start_str = row.get("start")
                if start_str:
                    start_d = date.fromisoformat(start_str)
                    if (end_d - start_d).days < 350:
                        continue
                fy = end_d.year
                filed = row.get("filed", "")
                if fy not in by_fy or filed > by_fy[fy][0]:
                    by_fy[fy] = (filed, float(row.get("val", 0)))
            for fy, (_, val) in by_fy.items():
                merged.setdefault(fy, val)
        return merged

    async def get_historicals(self, ticker: str, years: int = 5) -> pd.DataFrame:
        """Return a DataFrame indexed by fiscal year with normalized line items."""
        company = await self.resolve_ticker(ticker)
        facts = await self.companyfacts(company.cik)
        rows: dict[str, dict[int, float]] = {}
        for key, tags in TAG_MAP.items():
            rows[key] = self._extract_annual_series(facts, tags)
        # Build dataframe: rows = line items, cols = fiscal years
        all_years = sorted({y for series in rows.values() for y in series})
        recent = all_years[-years:] if len(all_years) > years else all_years
        df = pd.DataFrame(
            {key: [rows[key].get(y) for y in recent] for key in rows.keys()},
            index=recent,
        ).T
        df.columns = [str(y) for y in recent]
        df.index.name = "line_item"
        return df, company


async def fetch(ticker: str, years: int = 5):
    client = EdgarClient()
    try:
        return await client.get_historicals(ticker, years=years)
    finally:
        await client.close()


if __name__ == "__main__":
    import sys

    t = sys.argv[1] if len(sys.argv) > 1 else "AAPL"
    df, company = asyncio.run(fetch(t, years=5))
    print(f"\n{company.name} (CIK {company.cik})\n")
    print(df.to_string())

"""Tests for backend/lib/edgar.py.

Covers:
  - ticker resolution (hit, case-insensitive, unknown raises)
  - revenue coalesce across two XBRL tags (priority + missing first tag)
  - quarterly duration filtering (<350d skipped)
  - 10-Q form filtering
  - instant (balance-sheet) concepts with no `start`
  - latest-filed-wins for multiple 10-K / 10-K/A filings same year

All tests run offline against the synthetic fixtures in tests/fixtures/.
An optional integration test uses the real cached AAPL facts if present.
"""
from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

import pytest

# Make backend/lib importable when running `pytest backend/tests`.
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend" / "lib"))

from edgar import EdgarClient  # noqa: E402

FIXTURES = Path(__file__).parent / "fixtures"
REAL_CACHE = Path.home() / ".cache" / "3statement-auto"


def _seed_cache(tmp_path: Path) -> Path:
    cache = tmp_path / "cache"
    cache.mkdir()
    (cache / "tickers.json").write_text((FIXTURES / "tickers_sample.json").read_text())
    (cache / "facts_0000320193.json").write_text((FIXTURES / "facts_sample.json").read_text())
    return cache


def run(coro_fn, cache_dir: Path):
    """Run an async fn(client) in a fresh loop; client created+closed in-loop."""

    async def _inner():
        client = EdgarClient(cache_dir=cache_dir)
        try:
            return await coro_fn(client)
        finally:
            await client.close()

    return asyncio.run(_inner())


# --- ticker resolution ---

def test_resolve_ticker_aapl(tmp_path):
    cache = _seed_cache(tmp_path)
    company = run(lambda c: c.resolve_ticker("AAPL"), cache)
    assert company.cik == "0000320193"
    assert company.ticker == "AAPL"
    assert company.name == "Apple Inc."


def test_resolve_ticker_case_insensitive(tmp_path):
    cache = _seed_cache(tmp_path)
    company = run(lambda c: c.resolve_ticker("aapl"), cache)
    assert company.ticker == "AAPL"


def test_resolve_ticker_unknown_raises(tmp_path):
    cache = _seed_cache(tmp_path)
    with pytest.raises(ValueError, match="not found"):
        run(lambda c: c.resolve_ticker("NOPE"), cache)


# --- historical normalization ---

def test_historicals_five_years_columns(tmp_path):
    cache = _seed_cache(tmp_path)
    df, company = run(lambda c: c.get_historicals("AAPL", years=5), cache)
    assert company.ticker == "AAPL"
    assert list(df.columns) == ["2021", "2022", "2023", "2024", "2025"]


def test_revenue_coalesce_across_tags(tmp_path):
    """SalesRevenueNet covers 2021-2022; RevenueFromContract covers 2023-2025;
    Revenues (top priority) is absent. All five years must be non-null."""
    cache = _seed_cache(tmp_path)
    df, _ = run(lambda c: c.get_historicals("AAPL", years=5), cache)
    rev = df.loc["revenue"]
    assert rev.notna().all(), rev.to_dict()
    assert rev["2021"] == 100_000
    assert rev["2022"] == 110_000
    assert rev["2023"] == 120_000
    assert rev["2024"] == 130_000
    assert rev["2025"] == 140_000


def test_revenue_priority_when_tags_overlap(tmp_path):
    """Both tags have 2023; the higher-priority tag
    (RevenueFromContract..., listed before SalesRevenueNet) must win."""
    cache = _seed_cache(tmp_path)
    df, _ = run(lambda c: c.get_historicals("AAPL", years=5), cache)
    assert df.loc["revenue", "2023"] == 120_000  # not 999_999


def test_quarterly_duration_filtered(tmp_path):
    """A ~91-day Q1 duration in NetIncomeLoss must be skipped."""
    cache = _seed_cache(tmp_path)
    df, _ = run(lambda c: c.get_historicals("AAPL", years=5), cache)
    assert df.loc["net_income", "2025"] == 50_000  # annual, not 12_000


def test_10q_form_filtered(tmp_path):
    """A 10-Q row for NetIncomeLoss must be skipped."""
    cache = _seed_cache(tmp_path)
    df, _ = run(lambda c: c.get_historicals("AAPL", years=5), cache)
    assert df.loc["net_income", "2025"] == 50_000  # not 7_777


def test_instant_balance_sheet_concepts(tmp_path):
    """Cash is an instant concept (no `start`); present for all years."""
    cache = _seed_cache(tmp_path)
    df, _ = run(lambda c: c.get_historicals("AAPL", years=5), cache)
    cash = df.loc["cash"]
    assert cash.notna().all()
    assert cash["2025"] == 9_000


def test_latest_filed_wins_for_same_year(tmp_path):
    """Two 10-K/10-K/A total-assets rows for 2025; the later `filed` must win."""
    cache = _seed_cache(tmp_path)
    df, _ = run(lambda c: c.get_historicals("AAPL", years=5), cache)
    assert df.loc["total_assets", "2025"] == 1_100  # amendment, not 1_000


# --- optional integration test against real cached AAPL facts ---

@pytest.mark.skipif(
    not (REAL_CACHE / "facts_0000320193.json").exists(),
    reason="real AAPL facts cache not present (run `python backend/lib/edgar.py AAPL` first)",
)
def test_real_aapl_revenue_2021_2025_nonnull():
    """Integration: real cached AAPL facts → revenue non-null for 2021-2025."""
    df, company = run(lambda c: c.get_historicals("AAPL", years=5), REAL_CACHE)
    assert company.cik == "0000320193"
    assert list(df.columns) == ["2021", "2022", "2023", "2024", "2025"]
    rev = df.loc["revenue"]
    assert rev.notna().all(), rev.to_dict()
    # sanity: Apple FY2021 revenue was ~$365.8B (real EDGAR reports in dollars)
    assert 3.5e11 < rev["2021"] < 3.8e11

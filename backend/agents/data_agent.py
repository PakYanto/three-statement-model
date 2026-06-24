"""Data Agent — fetches SEC EDGAR XBRL company facts."""
from __future__ import annotations

import logging
import time
from typing import Any

from backend.agents.base import Agent, AgentContext

logger = logging.getLogger(__name__)


class DataAgent(Agent):
    name = "data"
    role = "Fetches EDGAR XBRL company facts and resolves CIK + fiscal years."
    model_label = "MiniMax-M3 (B AI)"
    system_prompt = (
        "You are the Data Agent for a three-statement financial modeling "
        "pipeline. Your job is to validate that the SEC EDGAR XBRL company "
        "facts are complete enough to build IS/BS/CFS for the requested "
        "horizon. Be terse, factual, and call out any missing concepts."
    )

    async def run(self) -> dict[str, Any]:
        ctx = self.ctx
        self.emit("data_agent.reasoning_started", {"role": "pre-fetch review"})
        pre = await self.reason(
            f"Ticker: {ctx.ticker}. Horizon: {ctx.years}y. "
            "What XBRL concepts should I expect for revenue, COGS, opex, "
            "current assets/liabilities, equity, and CFO/CFI/CFF? Reply in <=80 words."
        )
        self.emit(
            "data_agent.reasoning_completed",
            {"phase": "pre-fetch", "model": pre.model, "mock": pre.mock, "summary": pre.text[:600]},
        )

        self.emit("data_worker.started", {"source": "SEC EDGAR companyfacts", "ticker": ctx.ticker})
        started = time.monotonic()
        try:
            model = await ctx.build_model(ctx.ticker, years=ctx.years)
        except Exception as exc:  # noqa: BLE001
            self.emit("data_worker.failed", {"error": str(exc)})
            raise
        elapsed_ms = int((time.monotonic() - started) * 1000)

        company = model.get("company") if isinstance(model, dict) else None
        cik = model.get("cik") if isinstance(model, dict) else None
        fiscal_years = model.get("fiscal_years", []) if isinstance(model, dict) else []

        self.emit(
            "data_worker.completed",
            {
                "company": company,
                "cik": cik,
                "fiscal_years": fiscal_years,
                "elapsed_ms": elapsed_ms,
            },
        )

        self.emit("data_agent.reasoning_started", {"phase": "post-fetch review"})
        post = await self.reason(
            f"Company: {company} (CIK {cik}). "
            f"Fiscal years: {fiscal_years}. Horizon: {ctx.years}y. "
            "Are there any obvious XBRL gaps or sector-specific lines to flag? "
            "Reply in <=60 words."
        )
        self.emit(
            "data_agent.reasoning_completed",
            {"phase": "post-fetch", "model": post.model, "mock": post.mock, "summary": post.text[:600]},
        )

        return {
            "company": company,
            "cik": cik,
            "fiscal_years": fiscal_years,
            "elapsed_ms": elapsed_ms,
            "model": model,
        }

"""Modeling Agent — builds the linked three-statement model and exports xlsx."""
from __future__ import annotations

import json
import logging
import time
from typing import Any

from backend.agents.base import Agent, AgentContext
from backend.lib.export import export_model

logger = logging.getLogger(__name__)


class ModelingAgent(Agent):
    name = "modeling"
    role = "Builds linked IS / BS / CFS from historical facts with formulas."
    model_label = "MiniMax-M3 (B AI)"
    system_prompt = (
        "You are the Modeling Agent for a three-statement financial modeling "
        "pipeline. You receive validated EDGAR facts and must explain the "
        "modeling strategy in plain English. Call out sector-specific lines "
        "(e.g. financial firms, leases) you had to handle differently."
    )

    async def run(self, data: dict[str, Any]) -> dict[str, Any]:
        ctx = self.ctx
        model = data.get("model")
        if not isinstance(model, dict):
            raise RuntimeError("ModelingAgent received no model from DataAgent")

        self.emit("modeling_agent.reasoning_started", {"role": "strategy explanation"})
        strat = await self.reason(
            f"Company: {model.get('company')} (CIK {model.get('cik')}). "
            f"Fiscal years: {model.get('fiscal_years')}. "
            "Summarize the modeling strategy in <=80 words: line ordering, "
            "any derived rows (gross profit, EBT), and which cash-flow tie-outs "
            "matter most."
        )
        self.emit(
            "modeling_agent.reasoning_completed",
            {"phase": "strategy", "model": strat.model, "mock": strat.mock, "summary": strat.text[:600]},
        )

        self.emit("modeling_worker.started", {"message": "Building linked three-statement model"})
        started = time.monotonic()
        json_path = ctx.job_dir / "model.json"
        xlsx_path = ctx.job_dir / "model.xlsx"
        json_path.write_text(json.dumps(model, indent=2, default=str))
        export_model(model, xlsx_path)
        elapsed_ms = int((time.monotonic() - started) * 1000)
        self.emit(
            "modeling_worker.completed",
            {
                "model_json": str(json_path),
                "model_xlsx": str(xlsx_path),
                "elapsed_ms": elapsed_ms,
            },
        )

        self.emit("modeling_agent.reasoning_started", {"phase": "post-build sanity"})
        sanity = await self.reason(
            "Given a clean balance_sheet_check_pass and cash_reconciliation_pass, "
            "what is the residual risk the model is wrong? Reply in <=50 words."
        )
        self.emit(
            "modeling_agent.reasoning_completed",
            {"phase": "post-build", "model": sanity.model, "mock": sanity.mock, "summary": sanity.text[:600]},
        )

        return {
            "model": model,
            "model_json": str(json_path),
            "model_xlsx": str(xlsx_path),
            "elapsed_ms": elapsed_ms,
        }

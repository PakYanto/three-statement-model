"""QC Agent — runs balance sheet, cash reconciliation, and integrity gates."""
from __future__ import annotations

import logging
from typing import Any

from backend.agents.base import Agent, AgentContext

logger = logging.getLogger(__name__)


def _extract_checks(model: dict[str, Any]) -> dict[str, Any]:
    checks = model.get("checks", {})
    return {
        "balance_sheet_check_pass": checks.get("balance_sheet_check_pass", False),
        "cash_reconciliation_pass": checks.get("cash_reconciliation_pass", False),
        "balance_sheet": checks.get("balance_sheet", {}),
        "cash_reconciliation": checks.get("cash_reconciliation", {}),
    }


class QCAgent(Agent):
    name = "qc"
    role = "Runs balance, cash reconciliation, and integrity gates."
    model_label = "MiniMax-M3 (B AI)"
    system_prompt = (
        "You are the QC Agent for a three-statement financial modeling "
        "pipeline. You receive the assembled model and must produce a short, "
        "evidence-grounded verdict. Flag the root cause of any failure and "
        "suggest a concrete next step."
    )

    async def run(self, data: dict[str, Any], modeling: dict[str, Any]) -> dict[str, Any]:
        ctx = self.ctx
        model = modeling.get("model") if isinstance(modeling, dict) else None
        if not isinstance(model, dict):
            raise RuntimeError("QCAgent received no model from ModelingAgent")

        checks = _extract_checks(model)
        bs_pass = checks["balance_sheet_check_pass"]
        cash_pass = checks["cash_reconciliation_pass"]
        verdict = "PASS" if bs_pass and cash_pass else "REVISE"

        self.emit("qc_agent.reasoning_started", {"verdict": verdict})
        rationale = await self.reason(
            f"Verdict: {verdict}. "
            f"BS check: {bs_pass}. Cash recon: {cash_pass}. "
            f"Balance detail: {checks.get('balance_sheet')}. "
            f"Cash detail: {checks.get('cash_reconciliation')}. "
            "In <=80 words, summarize why this passed/failed and what to "
            "investigate next if REVISE."
        )
        self.emit(
            "qc_agent.reasoning_completed",
            {
                "model": rationale.model,
                "mock": rationale.mock,
                "summary": rationale.text[:600],
            },
        )

        self.emit(
            "qc.completed",
            {
                "verdict": verdict,
                "checks": checks,
                "rationale": rationale.text[:600],
                "rationale_model": rationale.model,
                "rationale_mock": rationale.mock,
            },
        )

        return {
            "verdict": verdict,
            "checks": checks,
            "rationale": rationale.text[:600],
        }

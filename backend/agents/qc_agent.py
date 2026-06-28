"""QC Agent - runs balance sheet, cash reconciliation, and integrity gates."""
from __future__ import annotations

import logging
from typing import Any

from backend.agents.base import Agent, AgentContext

logger = logging.getLogger(__name__)


def _extract_checks(model: dict[str, Any]) -> dict[str, Any]:
    checks = model.get("checks", {}) if isinstance(model.get("checks"), dict) else {}
    quality = model.get("quality", {}) if isinstance(model.get("quality"), dict) else {}
    return {
        "balance_sheet_check_pass": checks.get("balance_sheet_check_pass", False),
        "cash_reconciliation_pass": checks.get("cash_reconciliation_pass", False),
        "balance_sheet": checks.get("balance_sheet", {}),
        "cash_reconciliation": checks.get("cash_reconciliation", {}),
        "calculation_integrity": quality.get("calculation_integrity") or checks.get("calculation_integrity", "unknown"),
        "decision_readiness": quality.get("decision_readiness") or checks.get("decision_readiness", "screen-grade"),
        "quality_checks": quality.get("checks") or checks.get("quality_checks", []),
        "warnings": quality.get("warnings") or model.get("warnings", []),
        "model_status": quality.get("model_status") or checks.get("model_status"),
        "critical_issues": quality.get("critical_issues") or checks.get("critical_issues", []),
        "critical_issue_count": quality.get("critical_issue_count") or checks.get("critical_issue_count", 0),
        "largest_unreconciled_difference": quality.get("largest_unreconciled_difference") or checks.get("largest_unreconciled_difference"),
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
        calculation_integrity = checks.get("calculation_integrity", "unknown")
        decision_readiness = checks.get("decision_readiness", "screen-grade")
        critical_issue_count = int(checks.get("critical_issue_count") or 0)
        verdict = "PASS" if bs_pass and cash_pass and calculation_integrity != "fail" else "CRITICAL_ISSUES"
        model_status = "completed" if verdict == "PASS" else "completed_with_critical_issues"

        self.emit("qc_agent.reasoning_started", {"verdict": verdict})
        rationale = await self.reason(
            f"Verdict: {verdict}. "
            f"Model status: {model_status}. Critical issues: {critical_issue_count}. "
            f"Calculation integrity: {calculation_integrity}. Decision readiness: {decision_readiness}. "
            f"BS check: {bs_pass}. Cash recon: {cash_pass}. "
            f"Quality checks: {checks.get('quality_checks')}. "
            "In <=80 words, summarize why this passed/failed and what to "
            "investigate next if critical issues are present."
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
                "calculation_integrity": calculation_integrity,
                "decision_readiness": decision_readiness,
                "model_status": model_status,
                "critical_issue_count": critical_issue_count,
                "largest_unreconciled_difference": checks.get("largest_unreconciled_difference"),
                "rationale": rationale.text[:600],
                "rationale_model": rationale.model,
                "rationale_mock": rationale.mock,
            },
        )

        return {
            "verdict": verdict,
            "checks": checks,
            "calculation_integrity": calculation_integrity,
            "decision_readiness": decision_readiness,
            "model_status": model_status,
            "critical_issue_count": critical_issue_count,
            "largest_unreconciled_difference": checks.get("largest_unreconciled_difference"),
            "rationale": rationale.text[:600],
        }


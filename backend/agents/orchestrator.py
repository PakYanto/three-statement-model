"""Orchestrator — spawns and joins the agent graph."""
from __future__ import annotations

import asyncio
import json
import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Callable

from backend.agents.base import Agent, AgentContext
from backend.agents.data_agent import DataAgent
from backend.agents.modeling_agent import ModelingAgent
from backend.agents.qc_agent import QCAgent
from backend.jobs import JobStore

logger = logging.getLogger(__name__)


class Orchestrator(Agent):
    """Spawns Data → Modeling → QC on dedicated threads and aggregates the
    final verdict + per-agent reasoning into the orchestrator.completed event.
    """

    name = "orchestrator"
    role = "Dispatches the pipeline, watches for crashes, surfaces verdicts."
    model_label = "MiniMax-M3 (B AI)"
    system_prompt = (
        "You are the Orchestrator of a multi-agent financial modeling "
        "pipeline. Your job is to summarize the run in <=60 words for an "
        "investment-banking analyst."
    )

    def __init__(self, ctx: AgentContext) -> None:
        super().__init__(ctx)
        self._executor = ThreadPoolExecutor(
            max_workers=3,
            thread_name_prefix=f"agent-{ctx.job_id[:8]}",
        )

    def _run_agent(self, agent: Agent, *args: Any) -> dict[str, Any]:
        """Submit an agent's async work to a fresh event loop in its own thread."""
        try:
            return agent.run_sync(*args)
        except Exception as exc:  # noqa: BLE001
            self.emit(f"{agent.name}_agent.crashed", {"error": str(exc)})
            raise

    async def run(self) -> dict[str, Any]:
        ctx = self.ctx
        self.emit(
            "orchestrator.started",
            {
                "message": "Spawning multi-agent pipeline (data → modeling → qc).",
                "ticker": ctx.ticker,
                "years": ctx.years,
                "agents": ["data", "modeling", "qc"],
                "model": "MiniMax-M3 (B AI)",
            },
        )

        started = time.monotonic()
        # Step 1 — Data Agent (no deps).
        data_agent = DataAgent(ctx)
        data_future = self._executor.submit(self._run_agent, data_agent)
        try:
            data_result = await asyncio.wrap_future(data_future)
        except Exception as exc:
            self.emit("orchestrator.failed", {"error": f"data_agent failed: {exc}"})
            raise

        # Step 2 — Modeling Agent (depends on data).
        modeling_agent = ModelingAgent(ctx)
        modeling_future = self._executor.submit(self._run_agent, modeling_agent, data_result)
        try:
            modeling_result = await asyncio.wrap_future(modeling_future)
        except Exception as exc:
            self.emit("orchestrator.failed", {"error": f"modeling_agent failed: {exc}"})
            raise

        # Step 3 — QC Agent (depends on modeling).
        qc_agent = QCAgent(ctx)
        qc_future = self._executor.submit(self._run_agent, qc_agent, data_result, modeling_result)
        try:
            qc_result = await asyncio.wrap_future(qc_future)
        except Exception as exc:
            self.emit("orchestrator.failed", {"error": f"qc_agent failed: {exc}"})
            raise

        elapsed_ms = int((time.monotonic() - started) * 1000)

        # Aggregate the verdict and per-agent reasoning for the UI.
        verdict = qc_result.get("verdict", "CRITICAL_ISSUES")
        model_status = qc_result.get("model_status") or ("completed" if verdict == "PASS" else "completed_with_critical_issues")
        summary = await self.reason(
            f"Ticker {ctx.ticker}. Verdict {verdict}. "
            f"QC rationale: {qc_result.get('rationale', '')}. "
            "Write a one-sentence executive summary."
        )
        self.emit(
            "orchestrator.reasoning_completed",
            {
                "model": summary.model,
                "mock": summary.mock,
                "summary": summary.text[:400],
                "elapsed_ms": elapsed_ms,
            },
        )

        self.emit(
            "orchestrator.completed",
            {
                "status": model_status,
                "verdict": verdict,
                "critical_issue_count": qc_result.get("critical_issue_count", 0),
                "elapsed_ms": elapsed_ms,
                "agents": ["data", "modeling", "qc"],
            },
        )

        return {
            "verdict": verdict,
            "status": model_status,
            "checks": qc_result.get("checks", {}),
            "model_json": modeling_result.get("model_json"),
            "model_xlsx": modeling_result.get("model_xlsx"),
            "elapsed_ms": elapsed_ms,
        }


def run_orchestrator(
    *,
    job_id: str,
    ticker: str,
    years: int,
    job_dir: Path,
    job_store: JobStore,
    build_model: Callable[..., Any],
) -> dict[str, Any]:
    """Synchronous entry point used by main.py to drive the agent graph."""
    job_dir.mkdir(parents=True, exist_ok=True)
    ctx = AgentContext(
        job_id=job_id,
        ticker=ticker,
        years=years,
        job_dir=job_dir,
        job_store=job_store,
        build_model=build_model,
    )
    orchestrator = Orchestrator(ctx)
    try:
        return orchestrator.run_sync()
    finally:
        orchestrator._executor.shutdown(wait=True, cancel_futures=True)

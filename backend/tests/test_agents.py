"""Tests for the multi-agent runtime.

These tests exercise the DataAgent, ModelingAgent, QCAgent, and Orchestrator
in isolation. The LLM is forced into mock mode (no BACKEND_LLM_API_KEY in the
test env), so reasoning events land deterministically.
"""
from __future__ import annotations

import asyncio
import json
import threading
from pathlib import Path
from typing import Any

import pytest

from backend.agents import (
    DataAgent,
    ModelingAgent,
    Orchestrator,
    QCAgent,
    run_orchestrator,
)
from backend.agents.base import AgentContext
from backend.jobs import JobStore


@pytest.fixture()
def fresh_store(tmp_path: Path) -> JobStore:
    db = tmp_path / "jobs.sqlite3"
    store = JobStore(db)
    store.create(ticker="AAPL", years=5, scenario="base")
    return store


def _build_model_for_ticker(ticker: str, years: int = 5) -> dict[str, Any]:
    """Synchronous fake used by the agents when the real async build isn't wanted."""
    return {
        "company": "Test Co",
        "cik": "0000320193",
        "fiscal_years": list(range(2021, 2021 + years)),
        "checks": {
            "balance_sheet_check_pass": True,
            "cash_reconciliation_pass": True,
            "balance_sheet": {"diff": 0.0},
            "cash_reconciliation": {"diff": 0.0},
        },
        "income_statement": {"revenue": [100.0] * years},
    }


async def _build_model_async(ticker: str, years: int = 5) -> dict[str, Any]:
    """Async wrapper — matches the real ``build_model_for_ticker`` signature."""
    return _build_model_for_ticker(ticker, years)


def test_data_agent_emits_full_lifecycle(fresh_store: JobStore, tmp_path: Path) -> None:
    job = fresh_store.list_recent(1)[0]
    ctx = AgentContext(
        job_id=job.job_id,
        ticker="AAPL",
        years=5,
        job_dir=tmp_path / job.job_id,
        job_store=fresh_store,
        build_model=_build_model_async,
    )
    agent = DataAgent(ctx)
    result = agent.run_sync()
    assert result["company"] == "Test Co"
    assert result["cik"] == "0000320193"

    events = [e["event"] for e in fresh_store.events(job.job_id)]
    assert "data_agent.reasoning_started" in events
    assert "data_worker.started" in events
    assert "data_worker.completed" in events
    assert events.count("data_agent.reasoning_completed") == 2


def test_modeling_agent_writes_json_and_xlsx(fresh_store: JobStore, tmp_path: Path) -> None:
    job = fresh_store.list_recent(1)[0]
    job_dir = tmp_path / job.job_id
    job_dir.mkdir(parents=True, exist_ok=True)
    ctx = AgentContext(
        job_id=job.job_id,
        ticker="AAPL",
        years=5,
        job_dir=job_dir,
        job_store=fresh_store,
        build_model=_build_model_async,
    )
    agent = ModelingAgent(ctx)
    result = agent.run_sync({"model": _build_model_for_ticker("AAPL", 5)})
    assert Path(result["model_json"]).exists()
    assert Path(result["model_xlsx"]).exists()


def test_qc_agent_emits_verdict(fresh_store: JobStore, tmp_path: Path) -> None:
    job = fresh_store.list_recent(1)[0]
    job_dir = tmp_path / job.job_id
    job_dir.mkdir(parents=True, exist_ok=True)
    ctx = AgentContext(
        job_id=job.job_id,
        ticker="AAPL",
        years=5,
        job_dir=job_dir,
        job_store=fresh_store,
        build_model=_build_model_async,
    )
    agent = QCAgent(ctx)
    model = _build_model_for_ticker("AAPL", 5)
    result = agent.run_sync({"company": "X", "cik": "0"}, {"model": model})
    assert result["verdict"] == "PASS"
    assert "checks" in result


def test_orchestrator_runs_full_graph(fresh_store: JobStore, tmp_path: Path) -> None:
    job = fresh_store.list_recent(1)[0]
    job_dir = tmp_path / job.job_id
    result = run_orchestrator(
        job_id=job.job_id,
        ticker="AAPL",
        years=5,
        job_dir=job_dir,
        job_store=fresh_store,
        build_model=_build_model_async,
    )
    assert result["verdict"] == "PASS"
    assert Path(result["model_json"]).exists()
    assert Path(result["model_xlsx"]).exists()

    events = [e["event"] for e in fresh_store.events(job.job_id)]
    # Every agent must have produced at least one lifecycle event.
    assert "data_worker.completed" in events
    assert "modeling_worker.completed" in events
    assert "qc.completed" in events
    assert "orchestrator.completed" in events


def test_orchestrator_emits_three_agent_threads_conceptually(tmp_path: Path) -> None:
    """Each agent's reasoning events must show up at least once each."""
    db = tmp_path / "jobs.sqlite3"
    store = JobStore(db)
    job = store.create(ticker="AAPL", years=5, scenario="base")
    job_dir = tmp_path / job.job_id
    run_orchestrator(
        job_id=job.job_id,
        ticker="AAPL",
        years=5,
        job_dir=job_dir,
        job_store=store,
        build_model=_build_model_async,
    )
    events = [e["event"] for e in store.events(job.job_id)]
    # Every agent publishes at least one reasoning_completed.
    assert any(e.startswith("data_agent.reasoning_completed") for e in events)
    assert any(e.startswith("modeling_agent.reasoning_completed") for e in events)
    assert any(e.startswith("qc_agent.reasoning_completed") for e in events)
    assert any(e.startswith("orchestrator.reasoning_completed") for e in events)

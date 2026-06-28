"""Tests for async job dispatch and long-poll SSE stream.

Phase 5 surface:
- POST /jobs returns 202 with job_id immediately and runs build in background
- The /jobs/{id}/stream long-poll generator replays past events and yields new
  ones as they appear in job_events, terminating when the job reaches a terminal
  status (or the client disconnects).
"""
from __future__ import annotations

import asyncio
import json
import sys
import threading
import time
from pathlib import Path

import anyio
import pytest
from starlette.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import backend.main as main
from backend.jobs import JobStore
from backend.main import _stream_events, app


def _wait_for_terminal(store: JobStore, job_id: str, timeout: float = 30.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        job = store.get(job_id)
        if job is None or job.status in {"completed", "completed_with_critical_issues", "needs_review", "failed"}:
            return job
        time.sleep(0.1)
    return store.get(job_id)


def test_post_jobs_returns_202_and_runs_in_background(monkeypatch, tmp_path):
    artifacts = tmp_path / "artifacts"
    monkeypatch.setattr(main, "ARTIFACTS", artifacts)
    store = JobStore(artifacts / "jobs.sqlite3")
    monkeypatch.setattr(main, "JOB_STORE", store)

    # Slow build to confirm POST returns before build finishes. Run EDGAR
    # through a real run_in_executor to mirror production, but use a tiny
    # synthetic model so we don't depend on network for this test.
    def slow_build(ticker, years):
        time.sleep(0.4)
        return {
            "company": "Apple Inc.",
            "cik": "0000320193",
            "ticker": ticker,
            "fiscal_years": [2021, 2022, 2023, 2024, 2025][:years],
            "income_statement": {},
            "balance_sheet": {},
            "cash_flow": {},
            "checks": {
                "balance_sheet_check_pass": True,
                "cash_reconciliation_pass": True,
                "balance_sheet": {},
                "cash_reconciliation": {},
            },
        }

    async def fake_async_build(ticker, years):
        loop = asyncio.get_event_loop()
        return await loop.run_in_executor(None, slow_build, ticker, years)

    monkeypatch.setattr(main, "build_model_for_ticker", fake_async_build)

    client = TestClient(app)
    start = time.monotonic()
    response = client.post("/jobs", json={"ticker": "AAPL", "years": 5, "scenario": "base"})
    elapsed = time.monotonic() - start

    assert response.status_code == 202
    payload = response.json()
    assert payload["status"] == "queued"
    assert payload["ticker"] == "AAPL"
    assert payload["job_id"]
    assert payload["stream_url"] == f"/jobs/{payload['job_id']}/stream"
    # POST must return well before the slow build (0.4s) completes.
    assert elapsed < 0.25, f"POST took {elapsed:.3f}s — not async"

    # Poll the job record until the background task lands it in completed state.
    final = _wait_for_terminal(store, payload["job_id"], timeout=10.0)
    assert final is not None, "background build never completed"
    assert final.status in {"completed", "completed_with_critical_issues", "needs_review"}
    assert final.model_xlsx and Path(final.model_xlsx).exists()


def test_legacy_build_endpoint_blocks_until_terminal(monkeypatch, tmp_path):
    artifacts = tmp_path / "artifacts"
    monkeypatch.setattr(main, "ARTIFACTS", artifacts)
    store = JobStore(artifacts / "jobs.sqlite3")
    monkeypatch.setattr(main, "JOB_STORE", store)

    client = TestClient(app)
    response = client.post("/api/models/build", json={"ticker": "AAPL", "years": 5, "scenario": "base"})
    assert response.status_code == 200
    body = response.json()
    assert body["status"] in {"completed", "completed_with_critical_issues", "needs_review"}
    assert body["qc_report"]["verdict"] in {"PASS", "CRITICAL_ISSUES"}


def _parse_sse_chunks(text: str) -> list[dict]:
    """Parse a concatenated SSE text blob into individual data payloads.

    Each SSE frame is `id: N\\nevent: NAME\\ndata: JSON\\n\\n`. Multiple frames
    may be concatenated in a single chunk (e.g. during a long-poll flush).
    """
    out: list[dict] = []
    for frame in text.split("\n\n"):
        data_line = None
        for line in frame.splitlines():
            if line.startswith("data:"):
                data_line = line.split(":", 1)[1].strip()
                break
        if not data_line:
            continue
        try:
            out.append(json.loads(data_line))
        except json.JSONDecodeError:
            pass
    return out


def test_stream_long_poll_generator_yields_new_events_live(monkeypatch, tmp_path):
    artifacts = tmp_path / "artifacts"
    monkeypatch.setattr(main, "ARTIFACTS", artifacts)
    store = JobStore(artifacts / "jobs.sqlite3")
    monkeypatch.setattr(main, "JOB_STORE", store)

    job = store.create(ticker="AAPL", years=5, scenario="base")
    store.update(job.job_id, status="running")

    class FakeRequest:
        async def is_disconnected(self) -> bool:
            return False

    captured: list[dict] = []

    async def drive_consumer(stop_event: asyncio.Event) -> None:
        gen = _stream_events(job.job_id, FakeRequest())  # type: ignore[arg-type]
        try:
            async for chunk in gen:
                print(f"[consumer] got: {chunk[:80]!r}")
                captured.extend(_parse_sse_chunks(chunk))
                print(f"[consumer] captured so far: {[i.get('event') for i in captured]}")
                if any(item.get("event") == "orchestrator.completed" for item in captured):
                    return
                if any(item.get("event") == "orchestrator.failed" for item in captured):
                    return
                if stop_event.is_set():
                    return
        finally:
            await gen.aclose()

    async def run_all() -> None:
        stop_event = asyncio.Event()
        consumer_task = asyncio.create_task(drive_consumer(stop_event))
        # Yield control so the consumer subscribes + receives the initial replay.
        await asyncio.sleep(0.1)
        assert "queued" in [item.get("event") for item in captured], (
            f"initial replay not received; captured={captured}"
        )

        # Produce events from the same loop while the long-poll is watching.
        store.add_event(job.job_id, "data_worker.started", {"source": "test"})
        await asyncio.sleep(0.4)
        store.add_event(job.job_id, "data_worker.completed", {"fiscal_years": [2024, 2025]})
        await asyncio.sleep(0.4)
        store.add_event(job.job_id, "modeling_worker.started", {})
        await asyncio.sleep(0.4)
        store.add_event(job.job_id, "qc.completed", {"verdict": "PASS"})
        await asyncio.sleep(0.4)
        store.add_event(job.job_id, "orchestrator.completed", {"status": "completed"})
        store.update(job.job_id, status="completed")

        # Wait for consumer to observe the terminal event.
        await asyncio.wait_for(consumer_task, timeout=3.0)

    asyncio.run(run_all())

    event_names = [item.get("event") for item in captured]
    assert "data_worker.started" in event_names, f"missing data_worker.started in {event_names}"
    assert "data_worker.completed" in event_names, f"missing data_worker.completed in {event_names}"
    assert "modeling_worker.started" in event_names, f"missing modeling_worker.started in {event_names}"
    assert "qc.completed" in event_names, f"missing qc.completed in {event_names}"
    assert "orchestrator.completed" in event_names, f"missing orchestrator.completed in {event_names}"


def test_stream_endpoint_returns_sse_headers(monkeypatch, tmp_path):
    artifacts = tmp_path / "artifacts"
    monkeypatch.setattr(main, "ARTIFACTS", artifacts)
    store = JobStore(artifacts / "jobs.sqlite3")
    monkeypatch.setattr(main, "JOB_STORE", store)
    job = store.create(ticker="AAPL", years=5, scenario="base")
    store.update(job.job_id, status="completed")
    store.add_event(job.job_id, "orchestrator.completed", {"status": "completed"})

    client = TestClient(app)
    response = client.get(f"/jobs/{job.job_id}/stream")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    body = response.text
    assert "event: queued" in body
    assert "event: orchestrator.completed" in body

"""Tests for ThreeStatement Auto job lifecycle endpoints."""
from __future__ import annotations

import sys
import time
from pathlib import Path

from starlette.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import backend.main as main
from backend.jobs import JobStore
from backend.main import app, TERMINAL_STATUSES


def _wait_for_terminal(store: JobStore, job_id: str, timeout: float = 30.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        job = store.get(job_id)
        if job is None or job.status in TERMINAL_STATUSES:
            return job
        time.sleep(0.1)
    return store.get(job_id)


def test_jobs_endpoint_persists_status_and_sse(monkeypatch, tmp_path):
    monkeypatch.setattr(main, "ARTIFACTS", tmp_path / "artifacts")
    store = JobStore(tmp_path / "jobs.sqlite3")
    monkeypatch.setattr(main, "JOB_STORE", store)

    client = TestClient(app)
    response = client.post("/jobs", json={"ticker": "AAPL", "years": 5, "scenario": "base"})
    assert response.status_code == 202
    payload = response.json()
    assert payload["ticker"] == "AAPL"
    assert payload["status"] == "queued"
    assert payload["stream_url"] == f"/jobs/{payload['job_id']}/stream"

    job_id = payload["job_id"]
    final = _wait_for_terminal(store, job_id)
    assert final is not None
    assert final.status in {"completed", "completed_with_critical_issues", "needs_review"}
    assert final.checks["balance_sheet_check_pass"] is True
    assert final.checks["cash_reconciliation_pass"] is True

    job_response = client.get(f"/jobs/{job_id}")
    assert job_response.status_code == 200
    job = job_response.json()
    assert job["job_id"] == job_id
    assert job["status"] == final.status
    assert len(job["events"]) >= 6
    assert [event["event"] for event in job["events"]][:2] == ["queued", "orchestrator.started"]

    list_response = client.get("/jobs")
    assert list_response.status_code == 200
    assert list_response.json()["jobs"][0]["job_id"] == job_id

    stream_response = client.get(f"/jobs/{job_id}/stream")
    assert stream_response.status_code == 200
    assert stream_response.headers["content-type"].startswith("text/event-stream")
    body = stream_response.text
    assert "event: qc.completed" in body
    assert "event: orchestrator.completed" in body

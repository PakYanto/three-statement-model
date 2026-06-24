"""FastAPI service for ThreeStatement Auto.

Implements the Notion MVP architecture:
- POST /jobs creates a build job, spawns the multi-agent runtime
  (orchestrator + data/modeling/qc agents on dedicated threads), and
  returns 202 immediately.
- GET /jobs/{id} returns SQLite-backed job state.
- GET /jobs/{id}/stream replays job lifecycle events as Server-Sent Events.
- Legacy /api/models/* routes are kept for the existing frontend.
"""
from __future__ import annotations

import asyncio
import json
import logging
import sys
import threading
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

from fastapi import BackgroundTasks, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from pydantic import BaseModel, Field

# Ensure project root is on sys.path so `backend.lib.*` imports work when
# running this script directly or via uvicorn from any cwd.
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.agents import run_orchestrator
from backend.jobs import JobStore, sse_format
from backend.lib.export import export_model
from backend.lib.three_statement import build_model_for_ticker
from backend.llm import is_enabled as llm_enabled, load_config as llm_load_config

app = FastAPI(title="ThreeStatement Auto", version="1.1.0")
DEV_CORS_ORIGINS = [
    "http://127.0.0.1:3000",
    "http://localhost:3000",
    "http://127.0.0.1:3001",
    "http://localhost:3001",
    "http://127.0.0.1:3002",
    "http://localhost:3002",
    "http://127.0.0.1:3003",
    "http://localhost:3003",
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=DEV_CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

ARTIFACTS = Path(__file__).resolve().parent / "artifacts"
JOB_STORE = JobStore(ARTIFACTS / "jobs.sqlite3")


class BuildRequest(BaseModel):
    ticker: str = Field(..., min_length=1, max_length=10)
    years: int = Field(default=5, ge=1, le=10)
    scenario: str = Field(default="base", pattern="^(base|bull|bear)$")


def _extract_checks(model: dict[str, Any]) -> dict[str, Any]:
    checks = model.get("checks", {})
    return {
        "balance_sheet_check_pass": checks.get("balance_sheet_check_pass", False),
        "cash_reconciliation_pass": checks.get("cash_reconciliation_pass", False),
        "balance_sheet": checks.get("balance_sheet", {}),
        "cash_reconciliation": checks.get("cash_reconciliation", {}),
    }


def _run_agent_graph(req: BuildRequest, job: Any) -> dict[str, Any]:
    """Drive the multi-agent orchestrator end-to-end inside a worker thread.

    Each agent emits its own lifecycle events to the JobStore, so the SSE
    long-poll endpoint sees data → modeling → qc events streaming through
    in real time.
    """
    ticker = req.ticker.upper().strip()
    job_dir = ARTIFACTS / job.job_id
    job_dir.mkdir(parents=True, exist_ok=True)
    JOB_STORE.update(job.job_id, status="running", artifact_dir=str(job_dir))

    try:
        result = run_orchestrator(
            job_id=job.job_id,
            ticker=ticker,
            years=req.years,
            job_dir=job_dir,
            job_store=JOB_STORE,
            build_model=build_model_for_ticker,
        )
    except ValueError as exc:
        JOB_STORE.update(job.job_id, status="failed", error=str(exc))
        JOB_STORE.add_event(job.job_id, "orchestrator.failed", {"error": str(exc)})
        raise
    except Exception as exc:  # noqa: BLE001
        JOB_STORE.update(job.job_id, status="failed", error=str(exc))
        JOB_STORE.add_event(job.job_id, "orchestrator.crashed", {"error": str(exc)})
        raise

    checks = result.get("checks", {})
    verdict = result.get("verdict", "REVISE")
    JOB_STORE.update(
        job.job_id,
        status="completed" if verdict == "PASS" else "needs_review",
        model_json=result.get("model_json"),
        model_xlsx=result.get("model_xlsx"),
        checks=checks,
    )
    return {
        "job_id": job.job_id,
        "ticker": ticker,
        "years": req.years,
        "scenario": req.scenario,
        "status": "completed" if verdict == "PASS" else "needs_review",
        "artifact_dir": str(job_dir),
        "model_json": result.get("model_json"),
        "model_xlsx": result.get("model_xlsx"),
        "checks": checks,
        "qc_report": {"verdict": verdict, "evidence": checks},
        "elapsed_ms": result.get("elapsed_ms"),
    }


TERMINAL_STATUSES = {"completed", "needs_review", "failed"}


async def _run_job_async(req: BuildRequest) -> dict[str, Any]:
    """Dispatch a build: persist the queued job, kick off the multi-agent pipeline,
    return immediately so the HTTP response is sub-second.
    """
    ticker = req.ticker.upper().strip()
    job = JOB_STORE.create(ticker=ticker, years=req.years, scenario=req.scenario)
    job_dir = ARTIFACTS / job.job_id
    job_dir.mkdir(parents=True, exist_ok=True)
    JOB_STORE.update(job.job_id, status="queued", artifact_dir=str(job_dir))

    def runner() -> None:
        try:
            _run_agent_graph(req, job)
        except Exception as exc:  # noqa: BLE001
            # The agent graph itself logs orchestrator.crashed; this is the
            # belt-and-braces guard in case a future exception escapes the graph.
            try:
                JOB_STORE.add_event(job.job_id, "orchestrator.crashed", {"error": str(exc)})
                JOB_STORE.update(job.job_id, status="failed", error=str(exc))
            except Exception:  # noqa: BLE001
                logger.exception("failed to record crash for %s", job.job_id)

    # Run the multi-agent graph on its own thread so the request-handling
    # loop stays free to serve the SSE long-poll without contention.
    threading.Thread(target=runner, daemon=True, name=f"build-{job.job_id}").start()

    return {
        "job_id": job.job_id,
        "ticker": job.ticker,
        "years": job.years,
        "scenario": job.scenario,
        "status": job.status,
        "stream_url": f"/jobs/{job.job_id}/stream",
        "detail_url": f"/jobs/{job.job_id}",
    }


async def _stream_events(job_id: str, request: Request) -> Any:
    """Long-poll SSE generator: replays past events, then yields new ones until
    the job reaches a terminal status or the client disconnects.
    """
    initial = JOB_STORE.events(job_id)
    cursor = 0
    for item in initial:
        cursor = max(cursor, item["id"])
        yield sse_format([item])

    last_heartbeat = asyncio.get_event_loop().time()
    while True:
        if await request.is_disconnected():
            return
        job = JOB_STORE.get(job_id)
        if job is None:
            return
        new_events = JOB_STORE.events_after(job_id, cursor)
        if new_events:
            for item in new_events:
                cursor = max(cursor, item["id"])
            yield sse_format(new_events)
            if job.status in TERMINAL_STATUSES:
                return
        else:
            now = asyncio.get_event_loop().time()
            if now - last_heartbeat >= 15.0:
                yield ": heartbeat\n\n"
                last_heartbeat = now
            await asyncio.sleep(0.25)
        if job.status in TERMINAL_STATUSES:
            # Drain anything that landed between the previous fetch and now.
            tail = JOB_STORE.events_after(job_id, cursor)
            if tail:
                yield sse_format(tail)
            return


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok", "service": "three-statement-auto"}


@app.post("/jobs")
async def create_job(req: BuildRequest) -> JSONResponse:
    payload = await _run_job_async(req)
    return JSONResponse(content=payload, status_code=202)


@app.get("/jobs")
async def list_jobs(limit: int = 25) -> dict[str, Any]:
    capped = max(1, min(100, limit))
    return {"jobs": [job.as_dict() for job in JOB_STORE.list_recent(capped)]}


@app.get("/jobs/{job_id}")
async def get_job(job_id: str) -> dict[str, Any]:
    job = JOB_STORE.get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="job not found")
    return job.as_dict() | {"events": JOB_STORE.events(job_id)}


@app.get("/jobs/{job_id}/stream")
async def stream_job(job_id: str, request: Request) -> StreamingResponse:
    job = JOB_STORE.get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="job not found")
    return StreamingResponse(
        _stream_events(job_id, request),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


# Backward-compatible routes used by current frontend.
@app.post("/api/models/build")
async def build(req: BuildRequest) -> dict[str, Any]:
    """Legacy sync endpoint — kept so the existing UI keeps working unchanged.

    Internally it still kicks off the same async pipeline, but blocks until the
    build finishes so the response shape stays identical to the MVP behavior.
    """
    payload = await _run_job_async(req)
    # Wait for the background task to land a terminal status before returning.
    loop = asyncio.get_event_loop()
    deadline = loop.time() + 120.0
    while loop.time() < deadline:
        job = JOB_STORE.get(payload["job_id"])
        if job is None or job.status in TERMINAL_STATUSES:
            break
        await asyncio.sleep(0.1)
    final = JOB_STORE.get(payload["job_id"])
    if final is None or final.status not in TERMINAL_STATUSES:
        raise HTTPException(status_code=504, detail="build timed out")
    artifact_dir = ARTIFACTS / final.job_id
    checks = _extract_checks(json.loads((artifact_dir / "model.json").read_text()))
    verdict = "PASS" if checks["balance_sheet_check_pass"] and checks["cash_reconciliation_pass"] else "REVISE"
    return {
        "job_id": final.job_id,
        "ticker": final.ticker,
        "years": final.years,
        "scenario": final.scenario,
        "status": final.status,
        "artifact_dir": str(artifact_dir),
        "model_json": str(artifact_dir / "model.json"),
        "model_xlsx": str(artifact_dir / "model.xlsx"),
        "checks": checks,
        "qc_report": {"verdict": verdict, "evidence": checks},
    }


@app.get("/api/models/{job_id}")
async def get_model(job_id: str) -> JSONResponse:
    job_dir = ARTIFACTS / job_id
    json_path = job_dir / "model.json"
    if not json_path.exists():
        raise HTTPException(status_code=404, detail="model not found")
    return JSONResponse(content=json.loads(json_path.read_text()))


@app.get("/api/models/{job_id}/download")
async def download_model(job_id: str) -> FileResponse:
    job_dir = ARTIFACTS / job_id
    xlsx_path = job_dir / "model.xlsx"
    if not xlsx_path.exists():
        raise HTTPException(status_code=404, detail="xlsx not found")
    return FileResponse(
        xlsx_path,
        filename=f"model_{job_id}.xlsx",
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )

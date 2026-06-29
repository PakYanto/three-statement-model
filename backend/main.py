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

import os

import httpx

logger = logging.getLogger(__name__)

from fastapi import BackgroundTasks, FastAPI, HTTPException, Query, Request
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

# Read production URL from environment variable
FRONTEND_URL = os.getenv("FRONTEND_URL")
if FRONTEND_URL:
    origins = [url.strip() for url in FRONTEND_URL.split(",") if url.strip()]
    DEV_CORS_ORIGINS.extend(origins)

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


class AssumptionRequest(BaseModel):
    revenue_growth: float = Field(default=0.05, ge=-0.95, le=2.0)
    gross_margin: float = Field(default=0.35, ge=-1.0, le=1.0)
    operating_margin: float = Field(default=0.20, ge=-1.0, le=1.0)
    tax_rate: float = Field(default=0.21, ge=0.0, le=0.8)
    ocf_margin: float = Field(default=0.20, ge=-1.0, le=1.0)
    capex_pct: float = Field(default=0.05, ge=0.0, le=1.0)
    cash_adjustment: float = Field(default=0.0)
    debt_adjustment: float = Field(default=0.0)


BUILD_FAILURE_DEFAULTS: dict[str, dict[str, Any]] = {
    "service_unavailable": {
        "status_code": 503,
        "user_message": "The build service is temporarily unavailable. Please try again in a moment.",
        "retryable": True,
        "source": "backend",
    },
    "network_error": {
        "status_code": 502,
        "user_message": "We could not reach the filing source right now. Please try again shortly.",
        "retryable": True,
        "source": "public_filing",
    },
    "ticker_not_found": {
        "status_code": 404,
        "user_message": "We could not find that ticker in the public filing source. Check the symbol and try again.",
        "retryable": False,
        "source": "public_filing",
    },
    "source_timeout": {
        "status_code": 504,
        "user_message": "The filing source took too long to respond. Please try the build again.",
        "retryable": True,
        "source": "public_filing",
    },
    "unknown_failure": {
        "status_code": 500,
        "user_message": "The build failed unexpectedly. Please retry the build.",
        "retryable": True,
        "source": "backend",
    },
}


def _build_failure_payload(
    error_code: str,
    *,
    error: str | None = None,
    user_message: str | None = None,
    retryable: bool | None = None,
    source: str | None = None,
) -> dict[str, Any]:
    template = BUILD_FAILURE_DEFAULTS.get(error_code, BUILD_FAILURE_DEFAULTS["unknown_failure"])
    payload = {
        "error_code": error_code if error_code in BUILD_FAILURE_DEFAULTS else "unknown_failure",
        "user_message": user_message or template["user_message"],
        "retryable": template["retryable"] if retryable is None else retryable,
        "source": source or template["source"],
    }
    if error:
        payload["error"] = error
    return payload


def _build_failure_response(error_code: str, **kwargs: Any) -> JSONResponse:
    payload = _build_failure_payload(error_code, **kwargs)
    status_code = BUILD_FAILURE_DEFAULTS.get(payload["error_code"], BUILD_FAILURE_DEFAULTS["unknown_failure"])["status_code"]
    return JSONResponse(content=payload, status_code=status_code)


def _failure_from_message(message: str | None) -> dict[str, Any]:
    text = (message or "").strip()
    lowered = text.lower()
    if "ticker not found" in lowered:
        return _build_failure_payload("ticker_not_found", error=text)
    if "timed out" in lowered or "timeout" in lowered:
        return _build_failure_payload("source_timeout", error=text)
    if any(token in lowered for token in ("network", "connect", "connection", "dns", "name or service not known")):
        return _build_failure_payload("network_error", error=text)
    if "503" in lowered or "service unavailable" in lowered:
        return _build_failure_payload("service_unavailable", error=text, source="public_filing")
    return _build_failure_payload("unknown_failure", error=text or "build failed")


def _failure_from_exception(exc: Exception) -> dict[str, Any]:
    if isinstance(exc, httpx.TimeoutException):
        return _build_failure_payload("source_timeout", error=str(exc), source="public_filing")
    if isinstance(exc, httpx.HTTPStatusError):
        status_code = exc.response.status_code if exc.response is not None else None
        if status_code in {500, 502, 503, 504}:
            return _build_failure_payload("service_unavailable", error=str(exc), source="public_filing")
        return _failure_from_message(str(exc))
    if isinstance(exc, httpx.RequestError):
        return _build_failure_payload("network_error", error=str(exc), source="public_filing")
    if isinstance(exc, ValueError):
        return _failure_from_message(str(exc))
    return _build_failure_payload("unknown_failure", error=str(exc))


def _normalize_failure_payload(payload: dict[str, Any] | None) -> dict[str, Any]:
    payload = payload or {}
    if {"error_code", "user_message", "retryable", "source"} <= set(payload):
        return payload
    if payload.get("error"):
        inferred = _failure_from_message(str(payload.get("error")))
        return inferred | payload
    return _build_failure_payload("unknown_failure")


def _normalize_job_event(item: dict[str, Any]) -> dict[str, Any]:
    if item.get("event") not in {"orchestrator.failed", "orchestrator.crashed"}:
        return item
    payload = item.get("payload")
    normalized = _normalize_failure_payload(payload if isinstance(payload, dict) else {})
    return item | {"payload": normalized}


def _job_failure_payload(job_id: str, fallback_error: str | None = None) -> dict[str, Any]:
    for item in reversed(JOB_STORE.events(job_id)):
        if item.get("event") in {"orchestrator.failed", "orchestrator.crashed"}:
            return _normalize_job_event(item)["payload"]
    if fallback_error:
        return _failure_from_message(fallback_error)
    return _build_failure_payload("unknown_failure")


def _record_job_failure(job_id: str, event_name: str, exc: Exception) -> dict[str, Any]:
    failure = _failure_from_exception(exc)
    JOB_STORE.update(job_id, status="failed", error=str(exc))
    JOB_STORE.add_event(job_id, event_name, failure)
    return failure


def _extract_checks(model: dict[str, Any]) -> dict[str, Any]:
    checks = model.get("checks", {})
    return {
        "balance_sheet_check_pass": checks.get("balance_sheet_check_pass", False),
        "cash_reconciliation_pass": checks.get("cash_reconciliation_pass", False),
        "balance_sheet": checks.get("balance_sheet", {}),
        "cash_reconciliation": checks.get("cash_reconciliation", {}),
        "quality_checks": checks.get("quality_checks", []),
        "calculation_integrity": checks.get("calculation_integrity"),
        "decision_readiness": checks.get("decision_readiness"),
        "model_status": checks.get("model_status"),
        "critical_issues": checks.get("critical_issues", []),
        "critical_issue_count": checks.get("critical_issue_count", 0),
        "largest_unreconciled_difference": checks.get("largest_unreconciled_difference"),
        "reconciliation_bridge": checks.get("reconciliation_bridge", {}),
        "source_gaps": checks.get("source_gaps", []),
    }


def _last_year(model: dict[str, Any]) -> str | None:
    years = [str(y) for y in model.get("fiscal_years", [])]
    return years[-1] if years else None


def _num(value: Any, default: float | None = None) -> float | None:
    return value if isinstance(value, (int, float)) else default


def _default_assumptions(model: dict[str, Any]) -> dict[str, Any]:
    year = _last_year(model)
    assumptions = model.get("assumptions", {}) if isinstance(model.get("assumptions"), dict) else {}
    latest = assumptions.get(year, {}) if year and isinstance(assumptions.get(year), dict) else {}
    return {
        "revenue_growth": _num(latest.get("revenue_growth"), 0.05) or 0.05,
        "gross_margin": _num(latest.get("gross_margin"), 0.35) or 0.35,
        "operating_margin": _num(latest.get("operating_margin"), 0.20) or 0.20,
        "tax_rate": min(max(_num(latest.get("tax_rate"), 0.21) or 0.21, 0.0), 0.8),
        "ocf_margin": _num(latest.get("ocf_margin"), 0.20) or 0.20,
        "capex_pct": abs(_num(latest.get("capex_pct"), 0.05) or 0.05),
        "cash_adjustment": 0.0,
        "debt_adjustment": 0.0,
    }


def _public_status(model: dict[str, Any]) -> str:
    quality = model.get("quality", {}) if isinstance(model.get("quality"), dict) else {}
    checks = model.get("checks", {}) if isinstance(model.get("checks"), dict) else {}
    if quality.get("model_status") == "completed_with_critical_issues" or checks.get("calculation_integrity") == "fail":
        return "Diagnostic only"
    if checks.get("balance_sheet_check_pass") and checks.get("cash_reconciliation_pass"):
        return "Ready for screen"
    return "Needs source review"


def _top_issues(model: dict[str, Any], limit: int = 3) -> list[dict[str, Any]]:
    quality = model.get("quality", {}) if isinstance(model.get("quality"), dict) else {}
    checks = quality.get("checks") or (model.get("checks", {}) or {}).get("quality_checks") or []
    issues = [item for item in checks if isinstance(item, dict) and item.get("status") != "pass"]
    return issues[:limit]


def _model_summary(model: dict[str, Any], *, version_label: str = "base_model", assumptions: dict[str, Any] | None = None) -> dict[str, Any]:
    year = _last_year(model)
    income = model.get("income_statement", {}) if isinstance(model.get("income_statement"), dict) else {}
    balance = model.get("balance_sheet", {}) if isinstance(model.get("balance_sheet"), dict) else {}
    cash_flow = model.get("cash_flow", {}) if isinstance(model.get("cash_flow"), dict) else {}
    quality = model.get("quality", {}) if isinstance(model.get("quality"), dict) else {}
    latest_is = income.get(year, {}) if year and isinstance(income.get(year), dict) else {}
    latest_bs = balance.get(year, {}) if year and isinstance(balance.get(year), dict) else {}
    latest_cf = cash_flow.get(year, {}) if year and isinstance(cash_flow.get(year), dict) else {}
    forecast = model.get("forecast", {}) if isinstance(model.get("forecast"), dict) else {}
    forecast_year = str(forecast.get("year")) if forecast.get("year") is not None else None
    return {
        "ticker": model.get("ticker"),
        "company": model.get("company"),
        "cik": model.get("cik"),
        "version_label": version_label,
        "status": _public_status(model),
        "calculation_integrity": quality.get("calculation_integrity") or (model.get("checks", {}) or {}).get("calculation_integrity"),
        "decision_readiness": quality.get("decision_readiness") or (model.get("checks", {}) or {}).get("decision_readiness"),
        "latest_year": year,
        "forecast_year": forecast_year,
        "key_metrics": {
            "revenue": latest_is.get("revenue"),
            "net_income": latest_is.get("net_income"),
            "cash": latest_bs.get("cash"),
            "debt": latest_bs.get("long_term_debt"),
            "free_cash_flow": latest_cf.get("free_cash_flow"),
        },
        "forecast": forecast,
        "top_issues": _top_issues(model),
        "assumptions": assumptions or model.get("assumption_overrides") or _default_assumptions(model),
        "source_gap_count": len(model.get("source_gaps", []) if isinstance(model.get("source_gaps"), list) else []),
    }


def _apply_assumptions(model: dict[str, Any], assumptions: dict[str, Any]) -> dict[str, Any]:
    adjusted = json.loads(json.dumps(model, default=str))
    year = _last_year(adjusted)
    if year is None:
        raise HTTPException(status_code=400, detail="model has no fiscal years")
    income = adjusted.get("income_statement", {}).get(year, {})
    balance = adjusted.get("balance_sheet", {}).get(year, {})
    revenue = _num(income.get("revenue"), 0.0) or 0.0
    cash = _num(balance.get("cash"), 0.0) or 0.0
    debt = _num(balance.get("long_term_debt"), 0.0) or 0.0
    forecast_year = str(int(year) + 1) if year.isdigit() else f"{year}+1"
    next_revenue = revenue * (1.0 + assumptions["revenue_growth"])
    gross_profit = next_revenue * assumptions["gross_margin"]
    operating_income = next_revenue * assumptions["operating_margin"]
    tax = max(operating_income, 0.0) * assumptions["tax_rate"]
    net_income = operating_income - tax
    ocf = next_revenue * assumptions["ocf_margin"]
    capex = -abs(next_revenue * assumptions["capex_pct"])
    free_cash_flow = ocf + capex
    ending_cash = cash + free_cash_flow + assumptions.get("cash_adjustment", 0.0)
    ending_debt = debt + assumptions.get("debt_adjustment", 0.0)
    adjusted["assumption_overrides"] = assumptions
    adjusted["forecast"] = {
        "year": forecast_year,
        "revenue": next_revenue,
        "gross_profit": gross_profit,
        "operating_income": operating_income,
        "tax": tax,
        "net_income": net_income,
        "operating_cash_flow": ocf,
        "capex": capex,
        "free_cash_flow": free_cash_flow,
        "ending_cash": ending_cash,
        "ending_debt": ending_debt,
        "historical_actuals_locked": True,
    }
    return adjusted


def _model_for_job(job_id: str, version: str | None = None) -> tuple[dict[str, Any], str, dict[str, Any], str | None]:
    record = JOB_STORE.get_model_version(job_id, version) if version else JOB_STORE.latest_model_version(job_id)
    if record is not None:
        return record.model, record.version_label, record.assumptions, record.xlsx_path
    job_dir = ARTIFACTS / job_id
    json_path = job_dir / "model.json"
    if not json_path.exists():
        raise HTTPException(status_code=404, detail="model not found")
    model = json.loads(json_path.read_text())
    return model, "base_model", _default_assumptions(model), str(job_dir / "model.xlsx")


def _persist_base_version(job_id: str, model_json_path: str | None, model_xlsx_path: str | None) -> None:
    if not model_json_path:
        return
    path = Path(model_json_path)
    if not path.exists():
        return
    model = json.loads(path.read_text())
    assumptions = _default_assumptions(model)
    summary = _model_summary(model, version_label="base_model", assumptions=assumptions)
    JOB_STORE.save_model_version(
        job_id,
        version_label="base_model",
        model=model,
        assumptions=assumptions,
        summary=summary,
        xlsx_path=model_xlsx_path,
    )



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
        _record_job_failure(job.job_id, "orchestrator.failed", exc)
        raise
    except Exception as exc:  # noqa: BLE001
        _record_job_failure(job.job_id, "orchestrator.crashed", exc)
        raise

    checks = result.get("checks", {})
    verdict = result.get("verdict", "CRITICAL_ISSUES")
    job_status = result.get("status") or ("completed" if verdict == "PASS" else "completed_with_critical_issues")
    JOB_STORE.update(
        job.job_id,
        status=job_status,
        model_json=result.get("model_json"),
        model_xlsx=result.get("model_xlsx"),
        checks=checks,
    )
    _persist_base_version(job.job_id, result.get("model_json"), result.get("model_xlsx"))
    return {
        "job_id": job.job_id,
        "ticker": ticker,
        "years": req.years,
        "scenario": req.scenario,
        "status": job_status,
        "artifact_dir": str(job_dir),
        "model_json": result.get("model_json"),
        "model_xlsx": result.get("model_xlsx"),
        "checks": checks,
        "qc_report": {"verdict": verdict, "evidence": checks},
        "elapsed_ms": result.get("elapsed_ms"),
    }


TERMINAL_STATUSES = {"completed", "completed_with_critical_issues", "needs_review", "failed"}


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
                current = JOB_STORE.get(job.job_id)
                if current is None or current.status != "failed":
                    _record_job_failure(job.job_id, "orchestrator.crashed", exc)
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
        item = _normalize_job_event(item)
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
            new_events = [_normalize_job_event(item) for item in new_events]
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
                tail = [_normalize_job_event(item) for item in tail]
                yield sse_format(tail)
            return


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok", "service": "three-statement-auto"}


@app.post("/jobs")
async def create_job(req: BuildRequest) -> JSONResponse:
    try:
        payload = await _run_job_async(req)
    except Exception as exc:  # noqa: BLE001
        return _build_failure_response("unknown_failure", error=str(exc))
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
    payload = job.as_dict()
    if job.status == "failed":
        payload["failure"] = _job_failure_payload(job_id, job.error)
    return payload | {"events": [_normalize_job_event(item) for item in JOB_STORE.events(job_id)]}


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


@app.get("/models/{job_id}/summary")
async def model_summary(job_id: str, version: str | None = Query(default=None)) -> dict[str, Any]:
    model, version_label, assumptions, _ = _model_for_job(job_id, version)
    return _model_summary(model, version_label=version_label, assumptions=assumptions)


@app.get("/models/{job_id}/assumptions")
async def get_assumptions(job_id: str, version: str | None = Query(default=None)) -> dict[str, Any]:
    model, version_label, assumptions, _ = _model_for_job(job_id, version)
    return {"job_id": job_id, "version_label": version_label, "assumptions": assumptions, "defaults": _default_assumptions(model)}


@app.post("/models/{job_id}/assumptions")
async def save_assumptions(job_id: str, req: AssumptionRequest) -> dict[str, Any]:
    model, version_label, _, _ = _model_for_job(job_id)
    assumptions = req.model_dump()
    summary = _model_summary(model, version_label=version_label, assumptions=assumptions)
    JOB_STORE.save_model_version(
        job_id,
        version_label=version_label,
        model=model,
        assumptions=assumptions,
        summary=summary,
        xlsx_path=(JOB_STORE.latest_model_version(job_id).xlsx_path if JOB_STORE.latest_model_version(job_id) else None),
    )
    return {"job_id": job_id, "version_label": version_label, "assumptions": assumptions, "summary": summary}


@app.post("/models/{job_id}/recalculate")
async def recalculate_model(job_id: str, req: AssumptionRequest) -> dict[str, Any]:
    base = JOB_STORE.get_model_version(job_id, "base_model")
    if base is None:
        model, _, _, _ = _model_for_job(job_id, "base_model")
    else:
        model = base.model
    assumptions = req.model_dump()
    adjusted = _apply_assumptions(model, assumptions)
    version_label = JOB_STORE.next_user_version_label(job_id)
    job_dir = ARTIFACTS / job_id
    job_dir.mkdir(parents=True, exist_ok=True)
    json_path = job_dir / f"model_{version_label}.json"
    xlsx_path = job_dir / f"model_{version_label}.xlsx"
    json_path.write_text(json.dumps(adjusted, indent=2, default=str))
    export_model(adjusted, xlsx_path)
    summary = _model_summary(adjusted, version_label=version_label, assumptions=assumptions)
    JOB_STORE.save_model_version(
        job_id,
        version_label=version_label,
        model=adjusted,
        assumptions=assumptions,
        summary=summary,
        xlsx_path=str(xlsx_path),
    )
    return {"job_id": job_id, "version_label": version_label, "summary": summary, "model": adjusted}


@app.get("/models/{job_id}/versions")
async def model_versions(job_id: str) -> dict[str, Any]:
    versions = JOB_STORE.list_model_versions(job_id)
    if not versions:
        _model_for_job(job_id)
        versions = JOB_STORE.list_model_versions(job_id)
    return {"job_id": job_id, "versions": [version.as_dict() for version in versions]}


# Backward-compatible routes used by current frontend.
@app.post("/api/models/build")
async def build(req: BuildRequest) -> Any:
    """Legacy sync endpoint — kept so the existing UI keeps working unchanged.

    Internally it still kicks off the same async pipeline, but blocks until the
    build finishes so the response shape stays identical to the MVP behavior.
    """
    try:
        payload = await _run_job_async(req)
    except Exception as exc:  # noqa: BLE001
        return _build_failure_response("unknown_failure", error=str(exc))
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
        return _build_failure_response("source_timeout", error="build timed out", source="backend")
    if final.status == "failed":
        return _build_failure_response(**_job_failure_payload(final.job_id, final.error))
    artifact_dir = ARTIFACTS / final.job_id
    checks = _extract_checks(json.loads((artifact_dir / "model.json").read_text()))
    verdict = "PASS" if checks["balance_sheet_check_pass"] and checks["cash_reconciliation_pass"] else "CRITICAL_ISSUES"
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
async def get_model(job_id: str, version: str | None = Query(default=None)) -> JSONResponse:
    model, _, _, _ = _model_for_job(job_id, version)
    return JSONResponse(content=model)


@app.get("/api/models/{job_id}/download")
async def download_model(job_id: str, version: str | None = Query(default=None)) -> FileResponse:
    _, version_label, _, xlsx = _model_for_job(job_id, version)
    xlsx_path = Path(xlsx) if xlsx else ARTIFACTS / job_id / "model.xlsx"
    if not xlsx_path.exists():
        raise HTTPException(status_code=404, detail="xlsx not found")
    return FileResponse(
        xlsx_path,
        filename=f"model_{job_id}_{version_label}.xlsx",
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )

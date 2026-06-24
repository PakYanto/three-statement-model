"""SQLite-backed job lifecycle and SSE event log for ThreeStatement Auto.

The MVP executes jobs synchronously inside the request, but persists every step so
frontend dashboards can fetch status and replay events via Server-Sent Events.
This keeps Phase 1 deterministic while matching the Notion architecture's
POST /jobs -> GET /jobs/:id -> SSE /jobs/:id/stream shape.
"""
from __future__ import annotations

import json
import sqlite3
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DB_PATH = ROOT / "backend" / "artifacts" / "jobs.sqlite3"


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def new_job_id() -> str:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
    return f"{stamp}_{uuid.uuid4().hex[:8]}"


@dataclass(frozen=True)
class JobRecord:
    job_id: str
    ticker: str
    years: int
    scenario: str
    status: str
    created_at: str
    updated_at: str
    artifact_dir: str | None = None
    model_json: str | None = None
    model_xlsx: str | None = None
    error: str | None = None
    checks: dict[str, Any] | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "job_id": self.job_id,
            "ticker": self.ticker,
            "years": self.years,
            "scenario": self.scenario,
            "status": self.status,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "artifact_dir": self.artifact_dir,
            "model_json": self.model_json,
            "model_xlsx": self.model_xlsx,
            "error": self.error,
            "checks": self.checks or {},
        }


class JobStore:
    def __init__(self, db_path: Path = DEFAULT_DB_PATH) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS jobs (
                    job_id TEXT PRIMARY KEY,
                    ticker TEXT NOT NULL,
                    years INTEGER NOT NULL,
                    scenario TEXT NOT NULL,
                    status TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    artifact_dir TEXT,
                    model_json TEXT,
                    model_xlsx TEXT,
                    error TEXT,
                    checks_json TEXT NOT NULL DEFAULT '{}'
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS job_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    job_id TEXT NOT NULL,
                    event TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY(job_id) REFERENCES jobs(job_id)
                )
                """
            )

    def create(self, *, ticker: str, years: int, scenario: str = "base") -> JobRecord:
        now = utc_now()
        record = JobRecord(
            job_id=new_job_id(),
            ticker=ticker.upper().strip(),
            years=years,
            scenario=scenario,
            status="queued",
            created_at=now,
            updated_at=now,
        )
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO jobs (job_id, ticker, years, scenario, status, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (record.job_id, record.ticker, record.years, record.scenario, record.status, record.created_at, record.updated_at),
            )
        self.add_event(record.job_id, "queued", {"ticker": record.ticker, "years": years, "scenario": scenario})
        return record

    def update(self, job_id: str, **fields: Any) -> JobRecord:
        if not fields:
            record = self.get(job_id)
            if record is None:
                raise KeyError(job_id)
            return record

        allowed = {"status", "artifact_dir", "model_json", "model_xlsx", "error", "checks"}
        unknown = set(fields) - allowed
        if unknown:
            raise ValueError(f"unknown job fields: {sorted(unknown)}")

        values: dict[str, Any] = {"updated_at": utc_now()}
        for key, value in fields.items():
            if key == "checks":
                values["checks_json"] = json.dumps(value or {})
            else:
                values[key] = value

        assignments = ", ".join(f"{key} = ?" for key in values)
        with self._connect() as conn:
            cur = conn.execute(f"UPDATE jobs SET {assignments} WHERE job_id = ?", (*values.values(), job_id))
            if cur.rowcount == 0:
                raise KeyError(job_id)
        record = self.get(job_id)
        if record is None:
            raise KeyError(job_id)
        return record

    def add_event(self, job_id: str, event: str, payload: dict[str, Any]) -> None:
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO job_events (job_id, event, payload_json, created_at) VALUES (?, ?, ?, ?)",
                (job_id, event, json.dumps(payload, default=str), utc_now()),
            )

    def get(self, job_id: str) -> JobRecord | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM jobs WHERE job_id = ?", (job_id,)).fetchone()
        return self._row_to_record(row) if row else None

    def list_recent(self, limit: int = 25) -> list[JobRecord]:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM jobs ORDER BY created_at DESC LIMIT ?", (limit,)).fetchall()
        return [self._row_to_record(row) for row in rows]

    def events(self, job_id: str) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT id, event, payload_json, created_at FROM job_events WHERE job_id = ? ORDER BY id ASC",
                (job_id,),
            ).fetchall()
        return [self._row_to_event(row) for row in rows]

    def events_after(self, job_id: str, after_id: int, limit: int = 200) -> list[dict[str, Any]]:
        """Return events with id > after_id, ordered by id ASC. Used by long-poll SSE."""
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT id, event, payload_json, created_at FROM job_events "
                "WHERE job_id = ? AND id > ? ORDER BY id ASC LIMIT ?",
                (job_id, after_id, limit),
            ).fetchall()
        return [self._row_to_event(row) for row in rows]

    @staticmethod
    def _row_to_event(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": row["id"],
            "event": row["event"],
            "payload": json.loads(row["payload_json"]),
            "created_at": row["created_at"],
        }

    @staticmethod
    def _row_to_record(row: sqlite3.Row) -> JobRecord:
        return JobRecord(
            job_id=row["job_id"],
            ticker=row["ticker"],
            years=int(row["years"]),
            scenario=row["scenario"],
            status=row["status"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
            artifact_dir=row["artifact_dir"],
            model_json=row["model_json"],
            model_xlsx=row["model_xlsx"],
            error=row["error"],
            checks=json.loads(row["checks_json"] or "{}"),
        )


def sse_format(events: Iterable[dict[str, Any]]) -> str:
    """Format stored events as SSE frames."""
    chunks: list[str] = []
    for item in events:
        chunks.append(f"id: {item['id']}\n")
        chunks.append(f"event: {item['event']}\n")
        chunks.append(f"data: {json.dumps(item, default=str)}\n\n")
    return "".join(chunks)

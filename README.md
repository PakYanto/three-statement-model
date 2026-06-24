# ThreeStatement Auto

> Auto-build linked 3-statement financial models from SEC EDGAR — built for IB / M&A workflows.

Drop in a US-equities ticker, and ThreeStatement Auto pulls raw XBRL facts from
SEC EDGAR, normalises them into a chart of accounts, and produces a fully-linked
**Income Statement / Balance Sheet / Cash Flow Statement** workbook with **live
formulas** (every cell is editable in Excel, not pasted). The build is driven by
a four-agent pipeline (Orchestrator → Data → Modeling → QC) and the lifecycle
streams in real time over Server-Sent Events.

**Status: MVP working end-to-end for AAPL (FY2021–FY2025).** BS balance, cash
tie-out, and the golden test export all pass.

---

## Features

- **One-call build** — `POST /jobs {"ticker": "AAPL", "years": 5}` returns a job id.
- **Multi-agent pipeline** — Data (EDGAR pull) → Modeling (3-statement linking) → QC (balance & cash tie-out), each on its own thread.
- **Live SSE stream** — watch each agent's progress on `GET /jobs/{id}/stream`.
- **Excel export with live formulas** — every number in the workbook is a formula, not a paste. Edit Assumptions and the rest of the model recalculates.
- **QC validation** — verifies `Assets = Liabilities + Equity` and `ΔCash(CFS) = ΔCash(BS)` at every period.
- **Multi-tab workbook** — `Assumptions`, `Income Statement`, `Balance Sheet`, `Cash Flow`, `Supporting Schedules`.
- **Frontend dashboard** — Next.js 16 + React 19 + Tailwind v4. Submit a ticker, watch the agents work, download the workbook.

---

## Architecture

```
┌──────────┐   POST /jobs     ┌────────────────────────────────────┐
│ Frontend │ ───────────────► │ FastAPI main.py (orchestrator)     │
│ Next.js  │                  │                                    │
└────┬─────┘                  │  ┌────────┐  ┌────────┐  ┌──────┐ │
     │  GET /jobs/{id}/stream │  │  Data  │─►│Modeling│─►│  QC  │ │
     │◄───────────────────── │  │ Agent  │  │ Agent  │  │ Agent│ │
     │   (SSE agent events)   │  └───┬────┘  └───┬────┘  └──┬───┘ │
     │                        │      ▼           ▼          ▼     │
     │                        │     SQLite  jobs.sqlite3          │
     │                        │  artifacts/<job_id>/model.{xlsx,json}
     │                        └────────────────────────────────────┘
                                         │
                                         ▼
                              ┌──────────────────────┐
                              │  SEC EDGAR           │
                              │  companyfacts (XBRL) │
                              └──────────────────────┘
```

---

## Tech Stack

**Backend**
- Python 3.11+ · FastAPI · Uvicorn
- pandas / numpy (3-statement engine) · openpyxl (Excel export with live formulas)
- SEC EDGAR `companyfacts` (XBRL)
- SQLite (job store, zero-setup) — migrates to Postgres for multi-user
- Server-Sent Events for real-time progress

**Frontend**
- Next.js 16.2.9 · React 19 · TypeScript 5
- Tailwind CSS v4
- Calls FastAPI at `http://127.0.0.1:8000` (override via `NEXT_PUBLIC_API_BASE_URL`)

**Agents**
- Orchestrator + Data + Modeling + QC. Math is **deterministic** (pandas / openpyxl); LLM (MiniMax-M3 via B AI) is used only for narrative explanations in agent reports, never for accounting math.

---

## Project Structure

```
3statement-auto/
├── backend/
│   ├── main.py              # FastAPI entry (POST /jobs, GET /jobs/{id}, GET /jobs/{id}/stream)
│   ├── jobs.py              # JobStore (SQLite-backed)
│   ├── agents/
│   │   ├── orchestrator.py  # Data → Modeling → QC pipeline
│   │   ├── data_agent.py    # SEC EDGAR pull + normalise
│   │   ├── modeling_agent.py# Build linked IS / BS / CFS, export xlsx
│   │   ├── qc_agent.py      # BS balance check, cash tie-out
│   │   └── base.py          # Agent base class
│   ├── lib/                 # 3-statement engine, XBRL normalisation, export
│   ├── tests/               # pytest suite (34 tests) + conftest.py
│   └── artifacts/           # Build outputs (gitignored)
├── frontend/
│   ├── app/                 # Next.js 16 app router
│   │   ├── page.tsx         # Ticker input + build dashboard
│   │   ├── model.tsx        # 3-statement viewer
│   │   ├── actions.ts       # Server actions
│   │   └── components/      # JobTimeline, AgentCard, …
│   ├── package.json
│   ├── next.config.ts
│   └── …
└── README.md
```

---

## Quick Start

### 1. Clone & install

```bash
git clone <your-repo-url> 3statement-auto
cd 3statement-auto

# Backend — single virtualenv at repo root, shared by backend + frontend test client
python3 -m venv .venv
source .venv/bin/activate
pip install fastapi uvicorn pandas numpy openpyxl httpx pydantic

# Frontend test client (used by some integration tests)
pip install httpx2

# Frontend
cd frontend
npm install
```

### 2. Run the backend

```bash
cd ..  # back to repo root
source .venv/bin/activate
uvicorn backend.main:app --host 127.0.0.1 --port 8000 --reload
```

### 3. Run the frontend

```bash
cd frontend
export NEXT_PUBLIC_API_BASE_URL=http://127.0.0.1:8000
npm run dev
```
Open http://localhost:3000.

### 4. Build a model

```bash
# Submit a build job
curl -X POST http://127.0.0.1:8000/jobs \
  -H "Content-Type: application/json" \
  -d '{"ticker": "AAPL", "years": 5}'

# Stream progress (SSE)
curl -N http://127.0.0.1:8000/jobs/<job_id>/stream
```
The finished workbook lands at `backend/artifacts/<job_id>/model.xlsx`.

---

## Configuration

| Setting | Where | Default | Notes |
|---|---|---|---|
| API base URL (frontend) | env `NEXT_PUBLIC_API_BASE_URL` | `http://127.0.0.1:8000` | Set in `frontend/.env.local` for prod |
| Job store | `backend/jobs.sqlite3` | SQLite, single-user | Swap to Postgres for multi-user |
| Build artifacts | `backend/artifacts/<job_id>/` | local disk | Swap to S3 for multi-user |
| EDGAR User-Agent | `backend/agents/data_agent.py` | required by SEC | Provide an identifying email |

---

## Tests

```bash
cd backend
source ../.venv/bin/activate
python -m pytest tests/ -v
```

The suite covers EDGAR parsing, the modeling engine, the orchestrator, SSE
streaming, and the job lifecycle. `backend/tests/conftest.py` adds the repo
root to `sys.path` so all tests use the canonical `from backend.x import y`
form regardless of which directory pytest is invoked from.

Current status: **34 passing, 0 failing.**

---

## Roadmap

**Done (MVP)**
- [x] EDGAR ingestion for one ticker
- [x] 3-statement engine (IS / BS / CFS) with full linking
- [x] QC: BS balance + cash tie-out
- [x] Excel export with live formulas
- [x] Next.js dashboard with SSE progress
- [x] Golden test: AAPL FY2021–FY2025, all checks pass

**Next**
- [ ] Multi-ticker support (MSFT, GOOG, …) for engine validation
- [ ] 3–5 year forecasting from driver assumptions
- [ ] DCF / LBO / merger model templates
- [ ] Private-company ingest (PDF parsing + LLM-assisted XBRL mapping)
- [ ] Postgres + S3 storage for multi-user
- [ ] Auth + per-user job history

---

## License

TBD. Drop a `LICENSE` file at the repo root before pushing if you want a specific
license (MIT / Apache-2.0 / proprietary). Until then, default copyright applies.

---

## Author

M. Raihan Azzaky — IB / M&A tooling.

---
title: ThreeStatement Auto
emoji: 📊
colorFrom: blue
colorTo: indigo
sdk: docker
app_port: 7860
short_description: Filing-backed three-statement model builder for banker workflows.
---
# ThreeStatement Auto

> Auto-build linked 3-statement financial models from SEC EDGAR Ã¢â‚¬â€ built for IB / M&A workflows.

Drop in a US-equities ticker, and ThreeStatement Auto pulls raw XBRL facts from
SEC EDGAR, normalises them into a chart of accounts, and produces a fully-linked
**Income Statement / Balance Sheet / Cash Flow Statement** workbook with **live
formulas** (every cell is editable in Excel, not pasted). The build is driven by
a four-agent pipeline (Orchestrator Ã¢â€ â€™ Data Ã¢â€ â€™ Modeling Ã¢â€ â€™ QC) and the lifecycle
streams in real time over Server-Sent Events.

**Status: MVP working end-to-end for AAPL (FY2021Ã¢â‚¬â€œFY2025).** BS balance, cash
tie-out, and the golden test export all pass.

---

## Features

- **One-call build** Ã¢â‚¬â€ `POST /jobs {"ticker": "AAPL", "years": 5}` returns a job id.
- **Multi-agent pipeline** Ã¢â‚¬â€ Data (EDGAR pull) Ã¢â€ â€™ Modeling (3-statement linking) Ã¢â€ â€™ QC (balance & cash tie-out), each on its own thread.
- **Live SSE stream** Ã¢â‚¬â€ watch each agent's progress on `GET /jobs/{id}/stream`.
- **Excel export with live formulas** Ã¢â‚¬â€ every number in the workbook is a formula, not a paste. Edit Assumptions and the rest of the model recalculates.
- **QC validation** Ã¢â‚¬â€ verifies `Assets = Liabilities + Equity` and `ÃŽâ€Cash(CFS) = ÃŽâ€Cash(BS)` at every period.
- **Multi-tab workbook** Ã¢â‚¬â€ `Assumptions`, `Income Statement`, `Balance Sheet`, `Cash Flow`, `Supporting Schedules`.
- **Frontend dashboard** Ã¢â‚¬â€ Next.js 16 + React 19 + Tailwind v4. Submit a ticker, watch the agents work, download the workbook.

---

## Architecture

```
Ã¢â€Å’Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€Â   POST /jobs     Ã¢â€Å’Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€Â
Ã¢â€â€š Frontend Ã¢â€â€š Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€“Âº Ã¢â€â€š FastAPI main.py (orchestrator)     Ã¢â€â€š
Ã¢â€â€š Next.js  Ã¢â€â€š                  Ã¢â€â€š                                    Ã¢â€â€š
Ã¢â€â€Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€Â¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€Ëœ                  Ã¢â€â€š  Ã¢â€Å’Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€Â  Ã¢â€Å’Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€Â  Ã¢â€Å’Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€Â Ã¢â€â€š
     Ã¢â€â€š  GET /jobs/{id}/stream Ã¢â€â€š  Ã¢â€â€š  Data  Ã¢â€â€šÃ¢â€â‚¬Ã¢â€“ÂºÃ¢â€â€šModelingÃ¢â€â€šÃ¢â€â‚¬Ã¢â€“ÂºÃ¢â€â€š  QC  Ã¢â€â€š Ã¢â€â€š
     Ã¢â€â€šÃ¢â€”â€žÃ¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬ Ã¢â€â€š  Ã¢â€â€š Agent  Ã¢â€â€š  Ã¢â€â€š Agent  Ã¢â€â€š  Ã¢â€â€š AgentÃ¢â€â€š Ã¢â€â€š
     Ã¢â€â€š   (SSE agent events)   Ã¢â€â€š  Ã¢â€â€Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€Â¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€Ëœ  Ã¢â€â€Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€Â¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€Ëœ  Ã¢â€â€Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€Â¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€Ëœ Ã¢â€â€š
     Ã¢â€â€š                        Ã¢â€â€š      Ã¢â€“Â¼           Ã¢â€“Â¼          Ã¢â€“Â¼     Ã¢â€â€š
     Ã¢â€â€š                        Ã¢â€â€š     SQLite  jobs.sqlite3          Ã¢â€â€š
     Ã¢â€â€š                        Ã¢â€â€š  artifacts/<job_id>/model.{xlsx,json}
     Ã¢â€â€š                        Ã¢â€â€Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€Ëœ
                                         Ã¢â€â€š
                                         Ã¢â€“Â¼
                              Ã¢â€Å’Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€Â
                              Ã¢â€â€š  SEC EDGAR           Ã¢â€â€š
                              Ã¢â€â€š  companyfacts (XBRL) Ã¢â€â€š
                              Ã¢â€â€Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€â‚¬Ã¢â€Ëœ
```

---

## Tech Stack

**Backend**
- Python 3.11+ Ã‚Â· FastAPI Ã‚Â· Uvicorn
- pandas / numpy (3-statement engine) Ã‚Â· openpyxl (Excel export with live formulas)
- SEC EDGAR `companyfacts` (XBRL)
- SQLite (job store, zero-setup) Ã¢â‚¬â€ migrates to Postgres for multi-user
- Server-Sent Events for real-time progress

**Frontend**
- Next.js 16.2.9 Ã‚Â· React 19 Ã‚Â· TypeScript 5
- Tailwind CSS v4
- Calls FastAPI at `http://127.0.0.1:8000` (override via `NEXT_PUBLIC_API_BASE_URL`)

**Agents**
- Orchestrator + Data + Modeling + QC. Math is **deterministic** (pandas / openpyxl); LLM (MiniMax-M3 via B AI) is used only for narrative explanations in agent reports, never for accounting math.

---

## Project Structure

```
3statement-auto/
Ã¢â€Å“Ã¢â€â‚¬Ã¢â€â‚¬ backend/
Ã¢â€â€š   Ã¢â€Å“Ã¢â€â‚¬Ã¢â€â‚¬ main.py              # FastAPI entry (POST /jobs, GET /jobs/{id}, GET /jobs/{id}/stream)
Ã¢â€â€š   Ã¢â€Å“Ã¢â€â‚¬Ã¢â€â‚¬ jobs.py              # JobStore (SQLite-backed)
Ã¢â€â€š   Ã¢â€Å“Ã¢â€â‚¬Ã¢â€â‚¬ agents/
Ã¢â€â€š   Ã¢â€â€š   Ã¢â€Å“Ã¢â€â‚¬Ã¢â€â‚¬ orchestrator.py  # Data Ã¢â€ â€™ Modeling Ã¢â€ â€™ QC pipeline
Ã¢â€â€š   Ã¢â€â€š   Ã¢â€Å“Ã¢â€â‚¬Ã¢â€â‚¬ data_agent.py    # SEC EDGAR pull + normalise
Ã¢â€â€š   Ã¢â€â€š   Ã¢â€Å“Ã¢â€â‚¬Ã¢â€â‚¬ modeling_agent.py# Build linked IS / BS / CFS, export xlsx
Ã¢â€â€š   Ã¢â€â€š   Ã¢â€Å“Ã¢â€â‚¬Ã¢â€â‚¬ qc_agent.py      # BS balance check, cash tie-out
Ã¢â€â€š   Ã¢â€â€š   Ã¢â€â€Ã¢â€â‚¬Ã¢â€â‚¬ base.py          # Agent base class
Ã¢â€â€š   Ã¢â€Å“Ã¢â€â‚¬Ã¢â€â‚¬ lib/                 # 3-statement engine, XBRL normalisation, export
Ã¢â€â€š   Ã¢â€Å“Ã¢â€â‚¬Ã¢â€â‚¬ tests/               # pytest suite (34 tests) + conftest.py
Ã¢â€â€š   Ã¢â€â€Ã¢â€â‚¬Ã¢â€â‚¬ artifacts/           # Build outputs (gitignored)
Ã¢â€Å“Ã¢â€â‚¬Ã¢â€â‚¬ frontend/
Ã¢â€â€š   Ã¢â€Å“Ã¢â€â‚¬Ã¢â€â‚¬ app/                 # Next.js 16 app router
Ã¢â€â€š   Ã¢â€â€š   Ã¢â€Å“Ã¢â€â‚¬Ã¢â€â‚¬ page.tsx         # Ticker input + build dashboard
Ã¢â€â€š   Ã¢â€â€š   Ã¢â€Å“Ã¢â€â‚¬Ã¢â€â‚¬ model.tsx        # 3-statement viewer
Ã¢â€â€š   Ã¢â€â€š   Ã¢â€Å“Ã¢â€â‚¬Ã¢â€â‚¬ actions.ts       # Server actions
Ã¢â€â€š   Ã¢â€â€š   Ã¢â€â€Ã¢â€â‚¬Ã¢â€â‚¬ components/      # JobTimeline, AgentCard, Ã¢â‚¬Â¦
Ã¢â€â€š   Ã¢â€Å“Ã¢â€â‚¬Ã¢â€â‚¬ package.json
Ã¢â€â€š   Ã¢â€Å“Ã¢â€â‚¬Ã¢â€â‚¬ next.config.ts
Ã¢â€â€š   Ã¢â€â€Ã¢â€â‚¬Ã¢â€â‚¬ Ã¢â‚¬Â¦
Ã¢â€â€Ã¢â€â‚¬Ã¢â€â‚¬ README.md
```

---

## Quick Start

### 1. Clone & install

```bash
git clone <your-repo-url> 3statement-auto
cd 3statement-auto

# Backend Ã¢â‚¬â€ single virtualenv at repo root, shared by backend + frontend test client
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
- [x] Golden test: AAPL FY2021Ã¢â‚¬â€œFY2025, all checks pass

**Next**
- [ ] Multi-ticker support (MSFT, GOOG, Ã¢â‚¬Â¦) for engine validation
- [ ] 3Ã¢â‚¬â€œ5 year forecasting from driver assumptions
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

M. Raihan Azzaky Ã¢â‚¬â€ IB / M&A tooling.

# Three-Statement Auto Frontend

Minimal Next.js dashboard for building and reviewing three-statement models from the FastAPI backend.

## Requirements

- Node.js 20.9+
- npm
- Python virtualenv at `../.venv`
- Backend test client dependency `httpx2` installed in that virtualenv (`../.venv/bin/pip install httpx2`)
- Backend running at `http://127.0.0.1:8000` by default

Set a custom backend base URL when needed:

```bash
export NEXT_PUBLIC_API_BASE_URL=http://127.0.0.1:8000
```

## Install

```bash
cd frontend
npm install
```

## Run locally

Terminal 1:

```bash
cd backend
../.venv/bin/python -m uvicorn main:app --reload --host 127.0.0.1 --port 8000
```

Terminal 2:

```bash
cd frontend
npm run dev
```

Open `http://127.0.0.1:3000`, enter a ticker such as `AAPL`, then build the model. The UI will show statement tabs, QC flags, and an XLSX download link once the backend returns a result.

## Verification

```bash
cd frontend
npm run build
npm run lint
```

Current verification note: `npm run lint` passes cleanly with no warnings.

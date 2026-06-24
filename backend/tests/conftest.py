"""Pytest configuration for backend/tests.

Adds the repository root to ``sys.path`` so test files can use
``from backend.agents import ...`` regardless of where pytest is invoked
(e.g. ``python -m pytest backend/tests`` from the repo root, or
``python -m pytest tests`` from inside ``backend/``).

Some test files also set this up locally as a defensive measure; this
conftest is the canonical, project-wide path.
"""
from __future__ import annotations

import sys
from pathlib import Path

# backend/tests/conftest.py -> parents[1] = backend/, parents[2] = repo root
_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

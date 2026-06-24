"""Multi-agent runtime for ThreeStatement Auto.

Each agent runs on its own thread with its own asyncio event loop so they can
run in parallel where the dependency graph allows. The orchestrator is the
root of the graph; it spawns the three workers and waits for them all to
finish before reporting the final verdict.

Dependency graph::

      orchestrator
          │
      ┌───┼───┐
      ▼   │   ▼
    data  │ modeling
      └──►│◄──┘
          ▼
          qc
          │
          ▼
      orchestrator.completed

So data → modeling → qc run sequentially in real wall-clock terms, but each
stage executes in its own thread/loop so the SSE stream of one stage does
not block the work of the next, and any per-stage LLM reasoning call is
isolated from the rest of the pipeline.

Every agent emits its lifecycle events through the shared JobStore so the
existing /jobs/{id}/stream long-poll stays the single source of truth.
"""
from __future__ import annotations

import asyncio
import json
import logging
import threading
from concurrent.futures import Future
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from backend.jobs import JobStore
from backend.llm import LLMResponse, chat

logger = logging.getLogger(__name__)


@dataclass
class AgentContext:
    """Shared inputs handed to every agent."""
    job_id: str
    ticker: str
    years: int
    job_dir: Path
    job_store: JobStore
    build_model: Callable[..., Any]


class Agent:
    """Base class for a worker agent. Subclasses override :meth:`run`."""

    name: str = "agent"
    role: str = "Generic agent."
    model_label: str = "MiniMax-M3 (B AI)"
    system_prompt: str = "You are a deterministic helper. Be concise."

    def __init__(self, ctx: AgentContext) -> None:
        self.ctx = ctx

    # -- helpers ---------------------------------------------------------
    def emit(self, event: str, payload: dict[str, Any]) -> None:
        self.ctx.job_store.add_event(self.ctx.job_id, event, payload)

    async def reason(self, prompt: str) -> LLMResponse:
        """Call the LLM (or mock) with this agent's role as the system prompt."""
        return await chat(prompt, self.system_prompt)

    def run_sync(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
        """Bridge async ``run`` to a synchronous call from a worker thread."""
        return asyncio.run(self.run(*args, **kwargs))

    async def run(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
        raise NotImplementedError

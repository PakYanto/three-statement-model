"""LLM client for ThreeStatement Auto agents.

Thin async wrapper around an OpenAI-compatible chat completions endpoint.
Reads configuration from environment variables so deployments can swap
providers (B AI, Tokenrouter, Zenmux, etc.) without code changes.

Environment variables:
  BACKEND_LLM_BASE_URL   — endpoint root, e.g. ``https://api.b.ai/v1``
  BACKEND_LLM_MODEL      — model id, e.g. ``minimax-m3``
  BACKEND_LLM_API_KEY    — bearer token
  BACKEND_LLM_TIMEOUT_S  — request timeout in seconds (default 30)
  BACKEND_LLM_DISABLED   — set to "1" to force mock mode even when key is set

If ``BACKEND_LLM_API_KEY`` is missing or ``BACKEND_LLM_DISABLED=1``, the
client returns a deterministic mock response so the pipeline never blocks on
network availability. This makes local dev, CI, and offline smoke tests
deterministic while preserving the same call signature for real production
calls.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import time
from dataclasses import dataclass
from typing import Any

logger = logging.getLogger(__name__)


def _read_env(name: str, default: str | None = None) -> str | None:
    value = os.environ.get(name)
    return value if value not in (None, "") else default


@dataclass
class LLMConfig:
    base_url: str
    model: str
    api_key: str | None
    timeout_s: float
    enabled: bool


def load_config() -> LLMConfig:
    """Load LLM config from env. Returns config with ``enabled=False`` if no key."""
    base_url = _read_env("BACKEND_LLM_BASE_URL", "https://api.b.ai/v1") or "https://api.b.ai/v1"
    model = _read_env("BACKEND_LLM_MODEL", "minimax-m3") or "minimax-m3"
    api_key = _read_env("BACKEND_LLM_API_KEY")
    timeout_raw = _read_env("BACKEND_LLM_TIMEOUT_S", "30") or "30"
    disabled = (_read_env("BACKEND_LLM_DISABLED", "") or "").strip() in {"1", "true", "yes"}

    enabled = bool(api_key) and not disabled
    return LLMConfig(
        base_url=base_url.rstrip("/"),
        model=model,
        api_key=api_key,
        timeout_s=float(timeout_raw),
        enabled=enabled,
    )


def is_enabled() -> bool:
    """Public predicate used by agent modules to branch between real and mock."""
    return load_config().enabled


@dataclass
class LLMResponse:
    text: str
    mock: bool
    elapsed_ms: int
    model: str


_MOCK_MARKER = "[mock]"


def mock_response(prompt: str, system: str | None = None) -> LLMResponse:
    """Return a canned response that looks like real reasoning output.

    Used when the LLM is disabled. The marker is included so callers can
    surface it in the UI (so users know reasoning is local-only).
    """
    parts = [_MOCK_MARKER, "Reasoning engine offline — deterministic fallback."]
    if system:
        first_line = system.strip().splitlines()[0][:160]
        parts.append(f"Role: {first_line}")
    if prompt:
        snippet = prompt.strip().splitlines()[0][:160]
        parts.append(f"Input: {snippet}")
    parts.append("Output: heuristics applied (no network call).")
    return LLMResponse(
        text=" | ".join(parts),
        mock=True,
        elapsed_ms=0,
        model="mock",
    )


def _extract_content(payload: dict[str, Any]) -> str:
    """Pull a text message out of an OpenAI-compatible chat completions response."""
    choices = payload.get("choices")
    if not isinstance(choices, list) or not choices:
        return ""
    first = choices[0]
    if not isinstance(first, dict):
        return ""
    message = first.get("message")
    if isinstance(message, dict):
        content = message.get("content")
        if isinstance(content, str):
            return content
    return str(first.get("text", ""))[:8000]


async def chat(
    prompt: str,
    system: str | None = None,
    *,
    config: LLMConfig | None = None,
) -> LLMResponse:
    """Issue a chat completion request, falling back to mock when disabled.

    Args:
        prompt: user message (the question or task).
        system: optional system prompt describing the agent role.
        config: optional pre-loaded config; useful for tests that swap providers.
    """
    cfg = config or load_config()
    if not cfg.enabled:
        return mock_response(prompt, system)

    # Lazy import so unit tests without httpx installed still work.
    import httpx  # type: ignore[import-not-found]

    messages: list[dict[str, str]] = []
    if system:
        messages.append({"role": "system", "content": system})
    messages.append({"role": "user", "content": prompt})

    url = f"{cfg.base_url}/chat/completions"
    headers = {
        "content-type": "application/json",
        "authorization": f"Bearer {cfg.api_key or ''}",
    }
    body = {
        "model": cfg.model,
        "messages": messages,
        "temperature": 0.2,
        "max_tokens": 512,
    }
    started = time.monotonic()
    try:
        async with httpx.AsyncClient(timeout=cfg.timeout_s) as client:
            response = await client.post(url, headers=headers, json=body)
            response.raise_for_status()
            payload = response.json()
    except Exception as exc:  # noqa: BLE001 — fall back to mock on any network error
        logger.warning("LLM call failed (%s); falling back to mock response", exc)
        return LLMResponse(
            text=f"{_MOCK_MARKER} LLM unreachable ({type(exc).__name__}); using deterministic fallback.",
            mock=True,
            elapsed_ms=int((time.monotonic() - started) * 1000),
            model=cfg.model,
        )
    text = _extract_content(payload)
    return LLMResponse(
        text=text or f"{_MOCK_MARKER} empty response from upstream",
        mock=False,
        elapsed_ms=int((time.monotonic() - started) * 1000),
        model=cfg.model,
    )


def chat_sync(prompt: str, system: str | None = None) -> LLMResponse:
    """Convenience wrapper for non-async call sites (tests, scripts)."""
    return asyncio.run(chat(prompt, system))

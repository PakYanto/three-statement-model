"""Unit tests for the LLM client wrapper.

These run entirely offline: we never set BACKEND_LLM_API_KEY, so the client
must always fall back to a deterministic mock response.
"""
from __future__ import annotations

import asyncio
import os

import pytest

from backend.llm import (
    LLMConfig,
    chat,
    chat_sync,
    is_enabled,
    load_config,
    mock_response,
)


def test_load_config_defaults_to_mock_when_no_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("BACKEND_LLM_API_KEY", raising=False)
    monkeypatch.delenv("BACKEND_LLM_DISABLED", raising=False)
    cfg = load_config()
    assert cfg.enabled is False
    assert cfg.model == "minimax-m3"
    assert cfg.base_url == "https://api.b.ai/v1"
    assert cfg.api_key is None
    assert is_enabled() is False


def test_load_config_respects_explicit_base_and_model(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BACKEND_LLM_API_KEY", "sk-test")
    monkeypatch.setenv("BACKEND_LLM_BASE_URL", "https://example.com/v1")
    monkeypatch.setenv("BACKEND_LLM_MODEL", "custom-model-7")
    cfg = load_config()
    assert cfg.enabled is True
    assert cfg.base_url == "https://example.com/v1"
    assert cfg.model == "custom-model-7"
    assert cfg.api_key == "sk-test"


def test_load_config_disable_flag_forces_mock(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BACKEND_LLM_API_KEY", "sk-test")
    monkeypatch.setenv("BACKEND_LLM_DISABLED", "1")
    cfg = load_config()
    assert cfg.enabled is False


def test_mock_response_is_marker_and_role_aware() -> None:
    r = mock_response("Any prompt here.", system="You are a QC agent.")
    assert r.mock is True
    assert r.text.startswith("[mock]")
    assert "QC agent" in r.text
    assert r.model == "mock"


def test_chat_returns_mock_when_disabled() -> None:
    cfg = LLMConfig(
        base_url="https://api.b.ai/v1",
        model="minimax-m3",
        api_key=None,
        timeout_s=5.0,
        enabled=False,
    )
    response = asyncio.run(chat("Any prompt.", "Any system.", config=cfg))
    assert response.mock is True
    assert response.model == "mock"


def test_chat_sync_wrapper() -> None:
    response = chat_sync("hello", "system")
    assert response.mock is True

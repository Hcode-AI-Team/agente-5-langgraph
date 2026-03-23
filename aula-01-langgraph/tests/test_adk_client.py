"""Testes do cliente ADK: mock, fallback em chave inválida."""

from __future__ import annotations

import os

import pytest

from src.adk_client import (
    _fallback_mock_on_invalid_api_key,
    _is_invalid_google_api_key_error,
    run_adk_llm,
)
from src.llm_config import reset_llm_backend_cache


@pytest.mark.asyncio
async def test_run_adk_llm_uses_mock_when_backend_mock(clean_llm_env: None) -> None:
    os.environ["GEMINI_BACKEND"] = "mock"
    reset_llm_backend_cache()
    out = await run_adk_llm(
        user_prompt="Regime de volatilidade: normal\nMétricas calculadas (proxy): {}",
        instruction="ignored",
        agent_name="decisao_comite",
    )
    assert "ACTION:" in out
    assert "[MOCK" in out or "MOCK" in out


@pytest.mark.asyncio
async def test_run_adk_llm_fallback_on_invalid_api_key(
    clean_llm_env: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    os.environ["GEMINI_BACKEND"] = "ai_studio"
    os.environ["GOOGLE_API_KEY"] = "X" * 25
    os.environ["GEMINI_FALLBACK_MOCK_ON_INVALID_API_KEY"] = "true"
    reset_llm_backend_cache()

    async def boom(**_kwargs):
        raise RuntimeError(
            "400 INVALID_ARGUMENT ... API_KEY_INVALID ... API key not valid"
        )

    monkeypatch.setattr("src.adk_client._run_adk_llm_real", boom)

    out = await run_adk_llm(
        user_prompt="Regime de volatilidade: baixa\nMétricas calculadas (proxy): {'breach_reasons': []}",
        instruction="x",
        agent_name="decisao_comite",
    )
    assert "ACTION: manter" in out


@pytest.mark.asyncio
async def test_run_adk_llm_propagates_error_when_fallback_disabled(
    clean_llm_env: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    os.environ["GEMINI_BACKEND"] = "ai_studio"
    os.environ["GOOGLE_API_KEY"] = "Y" * 25
    os.environ["GEMINI_FALLBACK_MOCK_ON_INVALID_API_KEY"] = "false"
    reset_llm_backend_cache()

    async def boom(**_kwargs):
        raise RuntimeError("API_KEY_INVALID")

    monkeypatch.setattr("src.adk_client._run_adk_llm_real", boom)

    with pytest.raises(RuntimeError, match="API_KEY_INVALID"):
        await run_adk_llm(
            user_prompt="x",
            instruction="y",
            agent_name="decisao_comite",
        )


def test_is_invalid_google_api_key_error() -> None:
    assert _is_invalid_google_api_key_error(
        Exception("API_KEY_INVALID")
    )
    assert _is_invalid_google_api_key_error(
        Exception("API key not valid")
    )
    assert not _is_invalid_google_api_key_error(Exception("quota"))


def test_fallback_mock_on_invalid_api_key_default() -> None:
    prev = os.environ.get("GEMINI_FALLBACK_MOCK_ON_INVALID_API_KEY")
    try:
        os.environ.pop("GEMINI_FALLBACK_MOCK_ON_INVALID_API_KEY", None)
        assert _fallback_mock_on_invalid_api_key() is True
        os.environ["GEMINI_FALLBACK_MOCK_ON_INVALID_API_KEY"] = "false"
        assert _fallback_mock_on_invalid_api_key() is False
    finally:
        if prev is None:
            os.environ.pop("GEMINI_FALLBACK_MOCK_ON_INVALID_API_KEY", None)
        else:
            os.environ["GEMINI_FALLBACK_MOCK_ON_INVALID_API_KEY"] = prev

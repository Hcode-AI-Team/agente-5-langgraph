"""Testes de seleção de backend, sanitização de chave e respostas mock."""

from __future__ import annotations

import os

import pytest

from src.llm_config import (
    ai_studio_is_configured,
    google_env_for_backend,
    mock_llm_response,
    reset_llm_backend_cache,
    resolve_llm_backend,
    sanitize_google_api_key_in_env,
    vertex_is_configured,
)


def test_vertex_not_configured_placeholder_project(clean_llm_env: None) -> None:
    os.environ["GOOGLE_CLOUD_PROJECT"] = "your-gcp-project-id"
    os.environ["GOOGLE_CLOUD_LOCATION"] = "us-central1"
    os.environ["GOOGLE_GENAI_USE_VERTEXAI"] = "true"
    assert vertex_is_configured() is False


def test_vertex_configured(clean_llm_env: None) -> None:
    os.environ["GOOGLE_CLOUD_PROJECT"] = "real-project-123"
    os.environ["GOOGLE_CLOUD_LOCATION"] = "us-central1"
    os.environ["GOOGLE_GENAI_USE_VERTEXAI"] = "TRUE"
    assert vertex_is_configured() is True


def test_vertex_missing_location(clean_llm_env: None) -> None:
    os.environ["GOOGLE_CLOUD_PROJECT"] = "real-project-123"
    os.environ.pop("GOOGLE_CLOUD_LOCATION", None)
    os.environ["GOOGLE_GENAI_USE_VERTEXAI"] = "true"
    assert vertex_is_configured() is False


def test_ai_studio_key_length(clean_llm_env: None) -> None:
    os.environ["GOOGLE_API_KEY"] = "x" * 19
    assert ai_studio_is_configured() is False
    os.environ["GOOGLE_API_KEY"] = "x" * 20
    assert ai_studio_is_configured() is True


def test_sanitize_google_api_key_strips_quotes(clean_llm_env: None) -> None:
    os.environ["GOOGLE_API_KEY"] = '"AIza' + "0" * 30 + '"'
    sanitize_google_api_key_in_env()
    assert os.environ["GOOGLE_API_KEY"].startswith("AIza")
    assert not os.environ["GOOGLE_API_KEY"].startswith('"')


def test_resolve_auto_mock(clean_llm_env: None) -> None:
    assert resolve_llm_backend() == "mock"


def test_resolve_auto_vertex_priority(clean_llm_env: None) -> None:
    os.environ["GOOGLE_CLOUD_PROJECT"] = "prod-xyz"
    os.environ["GOOGLE_CLOUD_LOCATION"] = "europe-west1"
    os.environ["GOOGLE_GENAI_USE_VERTEXAI"] = "1"
    os.environ["GOOGLE_API_KEY"] = "A" * 25
    reset_llm_backend_cache()
    assert resolve_llm_backend() == "vertex"


def test_resolve_auto_ai_studio_when_no_vertex(clean_llm_env: None) -> None:
    os.environ["GOOGLE_CLOUD_PROJECT"] = "your-gcp-project-id"
    os.environ["GOOGLE_API_KEY"] = "B" * 22
    reset_llm_backend_cache()
    assert resolve_llm_backend() == "ai_studio"


def test_resolve_force_mock(clean_llm_env: None) -> None:
    os.environ["GEMINI_BACKEND"] = "mock"
    os.environ["GOOGLE_API_KEY"] = "C" * 22
    reset_llm_backend_cache()
    assert resolve_llm_backend() == "mock"


def test_resolve_force_vertex_raises_if_invalid(clean_llm_env: None) -> None:
    os.environ["GEMINI_BACKEND"] = "vertex"
    reset_llm_backend_cache()
    with pytest.raises(RuntimeError, match="Vertex não está configurado"):
        resolve_llm_backend()


def test_resolve_force_ai_studio_raises_if_no_key(clean_llm_env: None) -> None:
    os.environ["GEMINI_BACKEND"] = "ai_studio"
    reset_llm_backend_cache()
    with pytest.raises(RuntimeError, match="GOOGLE_API_KEY"):
        resolve_llm_backend()


def test_google_env_for_backend_restores_vertex_flag(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("GOOGLE_GENAI_USE_VERTEXAI", "maybe")
    with google_env_for_backend("vertex"):
        assert os.environ.get("GOOGLE_GENAI_USE_VERTEXAI") == "TRUE"
    assert os.environ.get("GOOGLE_GENAI_USE_VERTEXAI") == "maybe"


def test_google_env_for_backend_ai_studio_sets_false(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("GOOGLE_GENAI_USE_VERTEXAI", "TRUE")
    with google_env_for_backend("ai_studio"):
        assert os.environ.get("GOOGLE_GENAI_USE_VERTEXAI") == "FALSE"
    assert os.environ.get("GOOGLE_GENAI_USE_VERTEXAI") == "TRUE"


def test_mock_llm_decisao_hedge_on_alta_regime() -> None:
    prompt = "Regime de volatilidade: alta\nMétricas calculadas (proxy): {'breach_reasons': []}"
    out = mock_llm_response(agent_name="decisao_comite", user_prompt=prompt)
    # Token canônico alinhado a `src/nodes._parse_decision` (7 chars: h-e-d-g-e-a-r)
    assert "hedgear" in out.splitlines()[0]


def test_mock_llm_decisao_reduzir_on_breach_reasons() -> None:
    prompt = (
        "Regime de volatilidade: normal\n"
        "Métricas calculadas (proxy): {'breach_reasons': ['VaR alto']}"
    )
    out = mock_llm_response(agent_name="decisao_comite", user_prompt=prompt)
    assert "ACTION: reduzir" in out


def test_mock_llm_revisao_ajustar_on_breach() -> None:
    out = mock_llm_response(
        agent_name="revisao_comite",
        user_prompt="Breach?: True\n",
    )
    assert "AJUSTAR" in out

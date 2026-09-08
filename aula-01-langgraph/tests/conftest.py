"""
Fixtures compartilhadas: ambiente LLM isolado e Langfuse mockado (sem servidor).
"""

from __future__ import annotations

import os
from collections.abc import Generator
from unittest.mock import MagicMock

import pytest


# Chaves que interferem na resolução do backend / chamadas Google
_ENV_KEYS_TO_SAVE = (
    "GOOGLE_CLOUD_PROJECT",
    "GOOGLE_CLOUD_LOCATION",
    "GOOGLE_GENAI_USE_VERTEXAI",
    "GOOGLE_API_KEY",
    "GEMINI_BACKEND",
    "GEMINI_FALLBACK_MOCK_ON_INVALID_API_KEY",
    "SIMULATE_HUMAN_APPROVAL",
)

# Variáveis da Aula 2 (Guardrails) — isoladas por teste para não vazar modo/backend
_GUARDRAIL_ENV_KEYS = (
    "GUARDRAILS_ENABLED",
    "GUARDRAILS_ADK",
    "GUARDRAIL_INPUT_MODE",
    "GUARDRAIL_MAX_RETRIES",
    "GUARDRAIL_FAILURE_MODE",
    "GUARDRAIL_MAX_LLM_CALLS",
    "GUARDRAIL_MAX_TOTAL_CHARS",
    "GUARDRAIL_RECURSION_LIMIT",
    "GUARDRAIL_JUDGE_ALWAYS",
    "GUARDRAIL_MODEL_ARMOR",
    "GUARDRAIL_NEMO",
    "JUDGE_BACKEND",
    "JUDGE_MODEL",
    "MODEL_ARMOR_BACKEND",
    "MODEL_ARMOR_PROJECT",
    "MODEL_ARMOR_LOCATION",
    "MODEL_ARMOR_TEMPLATE",
    "MODEL_ARMOR_INLINE",
    "NEMO_BACKEND",
    "LANGGRAPH_CHECKPOINTER",
    "LANGGRAPH_SQLITE_PATH",
)


@pytest.fixture
def clean_llm_env() -> Generator[None, None, None]:
    """Remove variáveis Google/Gemini e limpa cache do backend entre testes."""
    from src.llm_config import reset_llm_backend_cache

    saved: dict[str, str | None] = {}
    for key in _ENV_KEYS_TO_SAVE:
        saved[key] = os.environ.pop(key, None)
    reset_llm_backend_cache()
    try:
        yield
    finally:
        for key, val in saved.items():
            if val is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = val
        reset_llm_backend_cache()


@pytest.fixture
def guardrails_env(clean_llm_env: None) -> Generator[None, None, None]:
    """
    Aula 2: rails ligados, backend LLM em mock e todo backend externo em mock.

    Restaura o ambiente e o cache do checkpointer no teardown — sem isso um
    teste que muda `GUARDRAIL_INPUT_MODE` contamina o próximo.
    """
    from src.guardrails.checkpointing import reset_checkpointer_cache
    from src.llm_config import reset_llm_backend_cache

    saved = {key: os.environ.pop(key, None) for key in _GUARDRAIL_ENV_KEYS}
    os.environ["GEMINI_BACKEND"] = "mock"
    os.environ["GUARDRAILS_ENABLED"] = "true"
    os.environ["SIMULATE_HUMAN_APPROVAL"] = "true"
    os.environ["JUDGE_BACKEND"] = "mock"
    os.environ["MODEL_ARMOR_BACKEND"] = "mock"
    os.environ["NEMO_BACKEND"] = "mock"
    reset_llm_backend_cache()
    reset_checkpointer_cache()
    try:
        yield
    finally:
        for key, val in saved.items():
            if val is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = val
        reset_checkpointer_cache()


@pytest.fixture(autouse=True)
def mock_langfuse_in_nodes() -> Generator[None, None, None]:
    """
    `get_client()` nos nós abre spans; sem API keys o cliente pode variar.
    Mock estável para todos os testes que importam `src.nodes`.
    """
    import src.nodes as nodes_module

    gen_obs = MagicMock()
    gen_obs.update = MagicMock()

    obs_cm = MagicMock()
    obs_cm.__enter__ = MagicMock(return_value=gen_obs)
    obs_cm.__exit__ = MagicMock(return_value=False)

    lf = MagicMock()
    lf.start_as_current_observation.return_value = obs_cm
    lf.flush = MagicMock()

    prop_cm = MagicMock()
    prop_cm.__enter__ = MagicMock(return_value=None)
    prop_cm.__exit__ = MagicMock(return_value=False)
    lf.propagate_attributes = MagicMock(return_value=prop_cm)

    import src.guardrails.base as guardrails_base

    old = nodes_module.get_client
    old_span = guardrails_base._langfuse_span
    nodes_module.get_client = MagicMock(return_value=lf)
    # Sem isso os spans `guardrail.*` tentam exportar para o Langfuse do .env.
    guardrails_base._langfuse_span = MagicMock(return_value=None)
    try:
        yield
    finally:
        nodes_module.get_client = old
        guardrails_base._langfuse_span = old_span


@pytest.fixture
def mock_langfuse_main(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    """Mock de Langfuse para `src.main._run_scenario`."""
    import src.main as main_module

    gen_obs = MagicMock()
    gen_obs.update = MagicMock()
    obs_cm = MagicMock()
    obs_cm.__enter__ = MagicMock(return_value=gen_obs)
    obs_cm.__exit__ = MagicMock(return_value=False)

    lf = MagicMock()
    lf.start_as_current_observation.return_value = obs_cm
    lf.flush = MagicMock()

    prop_cm = MagicMock()
    prop_cm.__enter__ = MagicMock(return_value=None)
    prop_cm.__exit__ = MagicMock(return_value=False)

    def fake_propagate(**_kwargs):
        return prop_cm

    monkeypatch.setattr(main_module, "get_client", lambda *a, **k: lf)
    monkeypatch.setattr(main_module, "propagate_attributes", fake_propagate)
    return lf

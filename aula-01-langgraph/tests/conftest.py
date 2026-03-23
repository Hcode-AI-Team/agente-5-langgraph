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

    old = nodes_module.get_client
    nodes_module.get_client = MagicMock(return_value=lf)
    try:
        yield
    finally:
        nodes_module.get_client = old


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

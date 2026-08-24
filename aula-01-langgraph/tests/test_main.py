"""Testes utilitários do ponto de entrada."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from pydantic import ValidationError

from src.main import _load_scenario


def test_load_scenario_valid_json(tmp_path: Path) -> None:
    p = tmp_path / "c.json"
    payload = {"portfolio_book": "X", "notionals_usd": 100}
    p.write_text(json.dumps(payload), encoding="utf-8")
    data = _load_scenario(p)
    assert data["portfolio_book"] == "X"


def test_load_scenario_pydantic_validates(tmp_path: Path) -> None:
    p = tmp_path / "c.json"
    payload = {"portfolio_book": "X", "notionals_usd": 100, "volatility_regime": "baixa"}
    p.write_text(json.dumps(payload), encoding="utf-8")
    data = _load_scenario(p, state_model="pydantic")
    assert data["volatility_regime"] == "baixa"


def test_load_scenario_pydantic_rejects_invalid_regime(tmp_path: Path) -> None:
    p = tmp_path / "c.json"
    payload = {"portfolio_book": "X", "volatility_regime": "extreme"}
    p.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(ValidationError):
        _load_scenario(p, state_model="pydantic")


def test_load_scenario_rejects_non_object(tmp_path: Path) -> None:
    p = tmp_path / "bad.json"
    p.write_text("[1,2,3]", encoding="utf-8")
    with pytest.raises(ValueError, match="objeto"):
        _load_scenario(p)


@pytest.mark.asyncio
async def test_run_scenario_integration_mock(
    clean_llm_env: None,
    mock_langfuse_main: object,
    tmp_path: Path,
) -> None:
    """Smoke test de `_run_scenario` sem servidor Langfuse real."""
    import os

    from src.main import _run_scenario

    os.environ["GEMINI_BACKEND"] = "mock"
    os.environ["SIMULATE_HUMAN_APPROVAL"] = "true"

    from src.llm_config import reset_llm_backend_cache

    reset_llm_backend_cache()

    scen = tmp_path / "s.json"
    scen.write_text(
        json.dumps(
            {
                "portfolio_book": "Int",
                "notionals_usd": 1_000_000,
                "market_events": [],
                "var_limit_pct": 20.0,
                "liquidity_days": 1.0,
                "volatility_regime": "normal",
            }
        ),
        encoding="utf-8",
    )

    result = await _run_scenario(_load_scenario(scen), "s")
    assert "final_memo" in result


@pytest.mark.asyncio
async def test_run_scenario_pydantic_model(
    clean_llm_env: None,
    mock_langfuse_main: object,
    tmp_path: Path,
) -> None:
    import os

    from src.llm_config import reset_llm_backend_cache
    from src.main import _run_scenario

    os.environ["GEMINI_BACKEND"] = "mock"
    os.environ["SIMULATE_HUMAN_APPROVAL"] = "true"
    reset_llm_backend_cache()

    scen = tmp_path / "s.json"
    scen.write_text(
        json.dumps(
            {
                "portfolio_book": "Pyd",
                "notionals_usd": 1_000_000,
                "market_events": [],
                "var_limit_pct": 20.0,
                "liquidity_days": 1.0,
                "volatility_regime": "normal",
            }
        ),
        encoding="utf-8",
    )

    initial = _load_scenario(scen, state_model="pydantic")
    result = await _run_scenario(initial, "s", state_model="pydantic")
    assert "final_memo" in result
    assert "Pyd" in result["final_memo"]

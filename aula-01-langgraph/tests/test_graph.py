"""Testes de integração do LangGraph com backend LLM em modo mock."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from src.graph import build_risk_committee_graph
from src.llm_config import reset_llm_backend_cache

STATE_MODELS = ("typeddict", "pydantic")


@pytest.mark.asyncio
@pytest.mark.parametrize("state_model", STATE_MODELS)
async def test_graph_quieto_completes_with_mock(
    clean_llm_env: None, state_model: str
) -> None:
    os.environ["GEMINI_BACKEND"] = "mock"
    os.environ["SIMULATE_HUMAN_APPROVAL"] = "true"
    reset_llm_backend_cache()

    graph = build_risk_committee_graph(state_model)
    initial = {
        "portfolio_book": "ALM_Test",
        "notionals_usd": 5_000_000,
        "market_events": ["Mercado calmo."],
        "var_limit_pct": 15.0,
        "liquidity_days": 2.0,
        "volatility_regime": "normal",
    }
    result = await graph.ainvoke(initial)
    assert "final_memo" in result
    assert "MEMORANDO" in result["final_memo"]
    assert result.get("limit_breach") is False
    assert result.get("recommended_action") == "manter"


@pytest.mark.asyncio
@pytest.mark.parametrize("state_model", STATE_MODELS)
async def test_graph_estresse_goes_through_hedge_branch(
    clean_llm_env: None, state_model: str
) -> None:
    os.environ["GEMINI_BACKEND"] = "mock"
    reset_llm_backend_cache()

    graph = build_risk_committee_graph(state_model)
    scenario_path = Path(__file__).resolve().parents[1] / "scenarios" / "cenario_estresse.json"
    initial = json.loads(scenario_path.read_text(encoding="utf-8"))
    result = await graph.ainvoke(initial)
    assert result.get("high_volatility") is True
    assert "hedge" in (result.get("hedge_context_note") or "").lower()
    # Mock prioriza breach de VaR sobre regime alta → reduzir neste cenário
    assert result.get("recommended_action") == "reduzir"


@pytest.mark.asyncio
@pytest.mark.parametrize("state_model", STATE_MODELS)
async def test_graph_liquidez_extra_hits_breach_path(
    clean_llm_env: None, state_model: str
) -> None:
    os.environ["GEMINI_BACKEND"] = "mock"
    os.environ["SIMULATE_HUMAN_APPROVAL"] = "true"
    reset_llm_backend_cache()

    graph = build_risk_committee_graph(state_model)
    scenario_path = (
        Path(__file__).resolve().parents[1] / "scenarios" / "cenario_liquidez_extra.json"
    )
    initial = json.loads(scenario_path.read_text(encoding="utf-8"))
    result = await graph.ainvoke(initial)
    assert result.get("limit_breach") is True
    assert result.get("human_approved") is True
    assert result.get("final_memo")

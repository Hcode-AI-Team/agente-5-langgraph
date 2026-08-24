"""Testes dos nós do grafo e roteadores (LLM mockado)."""

from __future__ import annotations

import os

import pytest

from src import nodes
from src.llm_config import reset_llm_backend_cache
from src.state import RiskCommitteeState
from src.state_pydantic import RiskCommitteeStatePydantic, RiskMetrics


@pytest.mark.asyncio
async def test_node_ingestao_defaults() -> None:
    out = await nodes.node_ingestao({})
    assert out["portfolio_book"] == "BOOK_NAO_INFORMADO"
    assert out["volatility_regime"] == "normal"
    assert out["notionals_usd"] == 0.0


@pytest.mark.asyncio
async def test_node_ingestao_invalid_regime_normalized() -> None:
    out = await nodes.node_ingestao({"volatility_regime": "extreme"})  # type: ignore[arg-type]
    assert out["volatility_regime"] == "normal"


@pytest.mark.asyncio
async def test_node_analise_risco_high_vol_flag() -> None:
    state: RiskCommitteeState = {
        "volatility_regime": "alta",
        "notionals_usd": 10_000_000,
        "var_limit_pct": 50.0,
        "liquidity_days": 2.0,
    }
    out = await nodes.node_analise_risco(state)
    assert out["high_volatility"] is True
    assert "risk_metrics" in out


@pytest.mark.asyncio
async def test_node_analise_risco_limit_breach_liquidity() -> None:
    state: RiskCommitteeState = {
        "volatility_regime": "normal",
        "notionals_usd": 1_000_000,
        "var_limit_pct": 1.0,
        "liquidity_days": 10.0,
    }
    out = await nodes.node_analise_risco(state)
    assert out["limit_breach"] is True


@pytest.mark.asyncio
async def test_route_after_vol() -> None:
    assert nodes.route_after_vol({"high_volatility": True}) == "hedge_context"
    assert nodes.route_after_vol({"high_volatility": False}) == "decisao"


@pytest.mark.asyncio
async def test_route_after_decisao() -> None:
    assert nodes.route_after_decisao({"limit_breach": True}) == "revisao_humana"
    assert nodes.route_after_decisao({"limit_breach": False}) == "resposta"


@pytest.mark.asyncio
async def test_node_decisao_parses_llm_output(monkeypatch: pytest.MonkeyPatch) -> None:
    async def fake_run(**_kwargs: object) -> str:
        return "ACTION: hedgear\nRATIONALE: stress de mercado"

    monkeypatch.setattr(nodes, "run_adk_llm", fake_run)

    state: RiskCommitteeState = {
        "portfolio_book": "BK",
        "notionals_usd": 1.0,
        "volatility_regime": "alta",
        "risk_metrics": {},
        "market_events": [],
    }
    out = await nodes.node_decisao(state)
    assert out["recommended_action"] == "hedgear"
    assert "stress" in out["rationale"].lower()


@pytest.mark.asyncio
async def test_node_revisao_simulada(clean_llm_env: None) -> None:
    os.environ["SIMULATE_HUMAN_APPROVAL"] = "true"
    reset_llm_backend_cache()
    state: RiskCommitteeState = {
        "recommended_action": "manter",
        "volatility_regime": "normal",
        "limit_breach": False,
    }
    out = await nodes.node_revisao_humana(state)
    assert out["human_approved"] is True
    assert "compliance_checklist" in out


@pytest.mark.asyncio
async def test_node_resposta_builds_memo() -> None:
    state: RiskCommitteeState = {
        "portfolio_book": "P",
        "recommended_action": "manter",
        "rationale": "ok",
        "risk_metrics": {"implied_var_pct": 3.5},
        "var_limit_pct": 10.0,
        "limit_breach": False,
        "compliance_checklist": ["item a"],
        "human_approved": True,
        "human_reviewer_notes": "n",
    }
    out = await nodes.node_resposta(state)
    assert "MEMORANDO" in out["final_memo"]
    assert "P" in out["final_memo"]


@pytest.mark.asyncio
async def test_nodes_accept_pydantic_instance() -> None:
    ingested = await nodes.node_ingestao(
        RiskCommitteeStatePydantic(portfolio_book="PYD", volatility_regime="alta")
    )
    assert ingested["portfolio_book"] == "PYD"
    assert ingested["volatility_regime"] == "alta"

    analysed = await nodes.node_analise_risco(
        RiskCommitteeStatePydantic(
            volatility_regime="alta",
            notionals_usd=10_000_000,
            var_limit_pct=50.0,
            liquidity_days=2.0,
        )
    )
    assert analysed["high_volatility"] is True

    assert nodes.route_after_vol(RiskCommitteeStatePydantic(high_volatility=True)) == (
        "hedge_context"
    )
    memo = await nodes.node_resposta(
        RiskCommitteeStatePydantic(
            portfolio_book="PYD",
            recommended_action="manter",
            rationale="ok",
            risk_metrics=RiskMetrics(implied_var_pct=1.2),
            var_limit_pct=10.0,
            limit_breach=False,
            compliance_checklist=["item"],
            human_approved=True,
            human_reviewer_notes="n",
        )
    )
    assert "PYD" in memo["final_memo"]
    assert "1.2" in memo["final_memo"]

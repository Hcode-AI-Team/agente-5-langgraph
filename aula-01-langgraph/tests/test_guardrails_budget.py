"""Exercício 7 — orçamento de chamadas/caracteres e `recursion_limit`."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest
from langgraph.errors import GraphRecursionError

from src.graph import build_guarded_graph
from src.guardrails.budget import BudgetGuard, prompt_char_proxy
from src.guardrails.checkpointing import graph_config

SCENARIOS = Path(__file__).resolve().parents[1] / "scenarios"

# Faz o mock inventar um número em toda tentativa (laço infinito controlado).
LOOP_SCENARIO = {
    "portfolio_book": "Loop_Test",
    "notionals_usd": 30000000,
    "market_events": ["[[MOCK_HALLUCINATE]] [[MOCK_HALLUCINATE_ALWAYS]]"],
    "var_limit_pct": 12.0,
    "liquidity_days": 2.0,
    "volatility_regime": "normal",
}


def test_budget_allows_below_ceiling() -> None:
    verdict = BudgetGuard(max_llm_calls=6, max_total_chars=1000).check(
        llm_calls=5, chars_used=999
    )
    assert verdict.action == "allow"


def test_budget_blocks_on_call_ceiling() -> None:
    verdict = BudgetGuard(max_llm_calls=6, max_total_chars=1000).check(
        llm_calls=6, chars_used=0
    )
    assert verdict.blocked is True
    assert "chamadas de LLM" in " ".join(verdict.reasons)


def test_budget_blocks_on_char_ceiling() -> None:
    verdict = BudgetGuard(max_llm_calls=6, max_total_chars=100).check(
        llm_calls=0, chars_used=100
    )
    assert verdict.blocked is True
    assert "caracteres" in " ".join(verdict.reasons)


def test_budget_from_env_reads_overrides(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GUARDRAIL_MAX_LLM_CALLS", "2")
    monkeypatch.setenv("GUARDRAIL_MAX_TOTAL_CHARS", "500")
    guard = BudgetGuard.from_env()
    assert (guard.max_llm_calls, guard.max_total_chars) == (2, 500)


def test_prompt_char_proxy_counts_prompt_fields() -> None:
    assert prompt_char_proxy({"portfolio_book": "ABC", "market_events": []}) == 3


@pytest.mark.asyncio
async def test_budget_stops_loop_at_six_calls(guardrails_env: None) -> None:
    """Retentativas generosas + mock sempre alucinando: o teto segura em 6."""
    os.environ["GUARDRAIL_MAX_RETRIES"] = "10"
    os.environ["GUARDRAIL_MAX_LLM_CALLS"] = "6"

    result = await build_guarded_graph("typeddict").ainvoke(
        dict(LOOP_SCENARIO), config=graph_config("t-budget-6")
    )

    assert result["llm_calls"] == 6
    assert result["guard_halted"] is True
    assert result["guard_halt_reason"] == "budget_exceeded"
    assert "[budget] BLOCK" in result["final_memo"]


@pytest.mark.asyncio
async def test_budget_ceiling_is_configurable(guardrails_env: None) -> None:
    os.environ["GUARDRAIL_MAX_RETRIES"] = "10"
    os.environ["GUARDRAIL_MAX_LLM_CALLS"] = "2"

    result = await build_guarded_graph("typeddict").ainvoke(
        dict(LOOP_SCENARIO), config=graph_config("t-budget-2")
    )

    assert result["llm_calls"] == 2
    assert result["guard_halt_reason"] == "budget_exceeded"


@pytest.mark.asyncio
async def test_recursion_limit_raises_before_main_catches_it(
    guardrails_env: None,
) -> None:
    """O grafo estoura; quem transforma em memorando é `src/main.py`."""
    os.environ["GUARDRAIL_RECURSION_LIMIT"] = "3"

    initial = json.loads((SCENARIOS / "cenario_quieto.json").read_text(encoding="utf-8"))
    with pytest.raises(GraphRecursionError):
        await build_guarded_graph("typeddict").ainvoke(
            initial, config=graph_config("t-recursion")
        )


def test_main_prints_blocked_memo_on_recursion_limit(
    guardrails_env: None,
    mock_langfuse_main: object,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """`--guardrails` com teto de passos baixo imprime memorando, não traceback."""
    from src import main as main_module

    monkeypatch.setenv("GUARDRAIL_RECURSION_LIMIT", "3")
    monkeypatch.setattr(
        "sys.argv",
        [
            "src.main",
            "--guardrails",
            "--scenario",
            str(SCENARIOS / "cenario_quieto.json"),
        ],
    )

    main_module.main()

    out = capsys.readouterr().out
    assert "EXECUÇÃO BLOQUEADA" in out
    assert "recursion_limit" in out

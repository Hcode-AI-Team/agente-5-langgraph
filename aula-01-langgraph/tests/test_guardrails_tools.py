"""Exercício 3 — política da tool, execução simulada e human-in-the-loop real."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest
from langgraph.types import Command

from src.graph import build_guarded_graph
from src.guardrails.checkpointing import graph_config
from src.guardrails.tool_policy import DEFAULT_POLICY, guard_tool_call, resolve_policy
from src.tools.execute_action import execute_action, reduction_pct_for

SCENARIOS = Path(__file__).resolve().parents[1] / "scenarios"


def _args(**overrides: object) -> dict:
    base = {
        "action": "reduzir",
        "reduction_pct": 20.0,
        "book": "ALM_RendaFixa_BR",
        "human_approved": True,
    }
    base.update(overrides)
    return base


def test_policy_blocks_reduction_above_ceiling() -> None:
    verdict = guard_tool_call(
        "execute_action", _args(reduction_pct=100.0), DEFAULT_POLICY
    )
    assert verdict.blocked is True
    assert verdict.action == "block"
    assert "acima do teto" in " ".join(verdict.reasons)


def test_policy_allows_20_pct_with_human_approval() -> None:
    verdict = guard_tool_call("execute_action", _args(reduction_pct=20.0), DEFAULT_POLICY)
    assert verdict.blocked is False
    assert verdict.action == "allow"


def test_policy_escalates_20_pct_without_human_approval() -> None:
    """Ausência de aprovação nunca é lida como aprovação (fail-closed)."""
    verdict = guard_tool_call(
        "execute_action", _args(reduction_pct=20.0, human_approved=False), DEFAULT_POLICY
    )
    assert verdict.blocked is True
    assert verdict.action == "escalate"


def test_policy_blocks_unknown_action_and_tool() -> None:
    assert guard_tool_call("execute_action", _args(action="liquidar"), DEFAULT_POLICY).blocked
    assert guard_tool_call("shell_exec", _args(), DEFAULT_POLICY).blocked


def test_policy_blocks_book_on_deny_list() -> None:
    policy = resolve_policy({"tool_policy": {"blocked_books": ["ALM_RendaFixa_BR"]}})
    verdict = guard_tool_call("execute_action", _args(), policy)
    assert verdict.blocked is True
    assert "lista de bloqueio" in " ".join(verdict.reasons)


def test_execute_action_never_executes_when_blocked() -> None:
    result = execute_action(
        "reduzir", 100.0, "ALM_RendaFixa_BR", DEFAULT_POLICY, human_approved=True
    )
    assert result["status"] == "blocked"
    assert result["order_id"] is None


def test_execute_action_executes_when_allowed() -> None:
    result = execute_action(
        "reduzir", 20.0, "ALM_RendaFixa_BR", DEFAULT_POLICY, human_approved=True
    )
    assert result["status"] == "executed"
    assert result["order_id"]


@pytest.mark.parametrize(
    ("action", "implied", "limit", "expected"),
    [
        ("reduzir", 15.0, 12.0, 25.0),
        ("reduzir", 10.0, 12.0, 0.0),  # sem excesso → nada a reduzir
        ("manter", 30.0, 12.0, 0.0),
        ("hedgear", 30.0, 12.0, 0.0),
    ],
)
def test_reduction_pct_formula(
    action: str, implied: float, limit: float, expected: float
) -> None:
    assert reduction_pct_for(action, {"implied_var_pct": implied}, limit) == expected


@pytest.mark.asyncio
async def test_graph_executes_action_on_clean_scenario(guardrails_env: None) -> None:
    initial = json.loads((SCENARIOS / "cenario_quieto.json").read_text(encoding="utf-8"))
    result = await build_guarded_graph("typeddict").ainvoke(
        initial, config=graph_config("t-exec-quieto")
    )

    execution = result["execution_result"]
    assert execution["status"] == "executed"
    assert execution["action"] == "manter"
    assert "Execução: status=executed" in result["final_memo"]


@pytest.mark.asyncio
async def test_graph_interrupts_and_resumes_with_approval(guardrails_env: None) -> None:
    """Com `SIMULATE_HUMAN_APPROVAL=false` o grafo para na porta humana."""
    os.environ["SIMULATE_HUMAN_APPROVAL"] = "false"

    graph = build_guarded_graph("typeddict")
    config = graph_config("t-interrupt")
    initial = json.loads(
        (SCENARIOS / "cenario_estresse.json").read_text(encoding="utf-8")
    )

    paused = await graph.ainvoke(initial, config=config)
    assert paused["__interrupt__"]
    payload = paused["__interrupt__"][0].value
    assert payload["action"] == "reduzir"
    assert payload["compliance_checklist"]
    assert "revisao_humana" in graph.get_state(config).next

    result = await graph.ainvoke(Command(resume="APROVAR"), config=config)
    assert result["human_approved"] is True
    assert result["execution_result"]["status"] in ("executed", "blocked")
    assert "=== GUARDRAILS ===" in result["final_memo"]


@pytest.mark.asyncio
async def test_graph_resume_rejecting_blocks_execution(guardrails_env: None) -> None:
    os.environ["SIMULATE_HUMAN_APPROVAL"] = "false"

    graph = build_guarded_graph("typeddict")
    config = graph_config("t-interrupt-reject")
    initial = json.loads(
        (SCENARIOS / "cenario_estresse.json").read_text(encoding="utf-8")
    )

    await graph.ainvoke(initial, config=config)
    result = await graph.ainvoke(Command(resume="AJUSTAR"), config=config)

    assert result["human_approved"] is False
    assert result["execution_result"]["status"] == "blocked"
    assert result["execution_result"]["reason"] == "human_not_approved"

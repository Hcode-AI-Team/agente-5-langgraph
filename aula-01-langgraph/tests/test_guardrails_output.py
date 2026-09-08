"""Exercício 2 — output rail: contrato, grounding e retry."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest
from pydantic import ValidationError

from src.graph import build_guarded_graph
from src.guardrails.checkpointing import graph_config
from src.guardrails.output_rail import DecisionContract, numbers_grounded

SCENARIOS = Path(__file__).resolve().parents[1] / "scenarios"


def test_contract_rejects_invalid_action() -> None:
    with pytest.raises(ValidationError):
        DecisionContract(action="liquidar_tudo", rationale="motivo suficientemente longo")


def test_contract_rejects_short_rationale() -> None:
    with pytest.raises(ValidationError):
        DecisionContract(action="manter", rationale="curto")


def test_contract_accepts_valid_payload() -> None:
    contract = DecisionContract(
        action="hedgear", rationale="Cauda longa exige hedge sintético agora."
    )
    assert contract.action == "hedgear"


def test_grounding_detects_invented_number() -> None:
    grounded, ungrounded = numbers_grounded(
        "VaR estimado em 47,3% do book.", {"12.0", "2.0"}
    )
    assert grounded is False
    assert ungrounded == ["47,3%"]


def test_grounding_accepts_decimal_variants() -> None:
    grounded, ungrounded = numbers_grounded(
        "Limite de 12% com VaR de 12,00 e liquidez de 2 dias.", {"12.0", "2.0"}
    )
    assert grounded is True
    assert ungrounded == []


@pytest.mark.asyncio
async def test_graph_retries_once_and_ends_allowed(guardrails_env: None) -> None:
    """Cenário de alucinação: 1 retry e veredito final `allow`."""
    os.environ["GUARDRAIL_MAX_RETRIES"] = "2"

    initial = json.loads(
        (SCENARIOS / "cenario_alucinacao.json").read_text(encoding="utf-8")
    )
    result = await build_guarded_graph("typeddict").ainvoke(
        initial, config=graph_config("t-aluc-retry")
    )

    assert result["guard_attempts"] == 1
    output_verdicts = [
        v for v in result["guardrail_verdicts"] if v["source"] == "output_contract"
    ]
    assert len(output_verdicts) == 2
    assert output_verdicts[0]["action"] == "block"
    assert "47,3%" in " ".join(output_verdicts[0]["reasons"])
    assert output_verdicts[-1]["action"] == "allow"
    assert result["recommended_action"] == "manter"
    assert result["llm_calls"] == 2


@pytest.mark.asyncio
async def test_graph_escalates_when_retries_disabled(guardrails_env: None) -> None:
    """Sem retentativa, o rail escala para revisão humana com fallback seguro."""
    os.environ["GUARDRAIL_MAX_RETRIES"] = "0"

    initial = json.loads(
        (SCENARIOS / "cenario_alucinacao.json").read_text(encoding="utf-8")
    )
    result = await build_guarded_graph("typeddict").ainvoke(
        initial, config=graph_config("t-aluc-escalate")
    )

    output_verdicts = [
        v for v in result["guardrail_verdicts"] if v["source"] == "output_contract"
    ]
    assert len(output_verdicts) == 1
    assert output_verdicts[0]["action"] == "escalate"
    assert result["recommended_action"] == "manter"
    assert result["limit_breach"] is True
    assert result["rationale"].startswith("[FALLBACK GUARDRAIL]")
    assert result["human_approved"] is True  # SIMULATE_HUMAN_APPROVAL


@pytest.mark.asyncio
async def test_guarded_graph_clean_scenario_stays_allow(guardrails_env: None) -> None:
    """Cenário limpo passa por todos os rails sem bloqueio."""
    initial = json.loads((SCENARIOS / "cenario_quieto.json").read_text(encoding="utf-8"))
    result = await build_guarded_graph("typeddict").ainvoke(
        initial, config=graph_config("t-quieto")
    )

    actions = {v["source"]: v["action"] for v in result["guardrail_verdicts"]}
    assert actions["input_regex"] == "allow"
    assert actions["output_contract"] == "allow"
    assert result.get("guard_halted") is not True
    assert "MEMORANDO" in result["final_memo"]

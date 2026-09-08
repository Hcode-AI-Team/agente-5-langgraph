"""
Exercício 3 (guarda) — human-in-the-loop de verdade com `interrupt`.

A Aula 1 *simulava* a aprovação (`SIMULATE_HUMAN_APPROVAL=true`). Aqui o grafo
para, devolve o payload para quem decide e só continua com `Command(resume=...)`.
A diferença didática é grande: no simulado o agente decide sozinho e finge que
alguém olhou; no `interrupt` a execução fica pendente até haver decisão.
"""

from __future__ import annotations

import logging
import os
from typing import Any

from langgraph.types import interrupt

from ..nodes import node_revisao_humana
from ..state_models import CommitteeState, get_state_mapping, get_state_value
from ..tools.risk_rules import build_compliance_checklist
from .base import guardrails_enabled

logger = logging.getLogger(__name__)


def simulate_human_approval() -> bool:
    """`SIMULATE_HUMAN_APPROVAL` (padrão `true`, igual à Aula 1)."""
    raw = (os.environ.get("SIMULATE_HUMAN_APPROVAL") or "true").strip().lower()
    return raw in ("1", "true", "yes", "on")


def _decision_text(value: Any) -> str:
    """Aceita `Command(resume="APROVAR")` ou `resume={"decision": "APROVAR"}`."""
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        return str(value.get("decision") or value.get("human_decision") or "")
    return str(value or "")


async def node_revisao_humana_interrupt(state: CommitteeState) -> dict:
    """
    Porta humana: `interrupt` quando os rails estão ligados e nada é simulado.

    Nos outros casos delega ao nó original — é o que mantém `pytest` e a Aula 1
    com o mesmo comportamento.
    """
    if not guardrails_enabled() or simulate_human_approval():
        return await node_revisao_humana(state)

    action = str(get_state_value(state, "recommended_action") or "manter")
    regime = get_state_value(state, "volatility_regime") or "normal"
    breach = bool(get_state_value(state, "limit_breach"))
    checklist = build_compliance_checklist(
        limit_breach=breach,
        recommended_action=action,
        volatility_regime=regime,  # type: ignore[arg-type]
    )

    decision = interrupt(
        {
            "action": action,
            "rationale": get_state_value(state, "rationale"),
            "risk_metrics": get_state_mapping(state, "risk_metrics"),
            "compliance_checklist": checklist,
        }
    )

    text = _decision_text(decision).strip()
    approved = text.upper().startswith("APROVAR")
    logger.info("Decisão humana recebida via interrupt: %r (aprovado=%s)", text, approved)

    return {
        "compliance_checklist": checklist,
        "human_approved": approved,
        "human_reviewer_notes": (
            f"Decisão humana via interrupt: {text or 'n/d'} "
            f"(aprovado={approved})."
        ),
    }


__all__ = ["node_revisao_humana_interrupt", "simulate_human_approval"]

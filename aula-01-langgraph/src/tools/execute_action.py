"""
Exercício 3 (ferramenta) — execução **simulada** da ação tática.

Nada sai daqui para o mundo: o objetivo é ter um ponto onde existe efeito
colateral de verdade em produção (mandar ordem para a mesa) e mostrar que o
guardrail roda **antes** dele, dentro da própria ferramenta.
"""

from __future__ import annotations

import logging
import uuid
from typing import Any

from ..guardrails.tool_policy import guard_tool_call

logger = logging.getLogger(__name__)


def reduction_pct_for(
    action: str,
    risk_metrics: dict[str, Any],
    var_limit_pct: float,
) -> float:
    """
    Tamanho da redução derivado das métricas — função pequena e testável.

    Só `reduzir` reduz; o excesso de VaR sobre o limite define o percentual,
    limitado a 100%. Zero (em vez de negativo) quando não há excesso.
    """
    if action != "reduzir":
        return 0.0
    limit = float(var_limit_pct or 0.0)
    if limit <= 0:
        return 0.0
    implied = float(risk_metrics.get("implied_var_pct") or 0.0)
    excess = (implied - limit) / limit * 100.0
    return round(min(100.0, max(0.0, excess)), 2)


def execute_action(
    action: str,
    reduction_pct: float,
    book: str,
    policy: dict[str, Any],
    *,
    human_approved: bool = False,
) -> dict[str, Any]:
    """
    Simula a execução da ação, sempre depois de `guard_tool_call`.

    `human_approved` é keyword-only e default `False` — a ferramenta não assume
    aprovação que ninguém deu.
    """
    args = {
        "action": action,
        "reduction_pct": reduction_pct,
        "book": book,
        "human_approved": human_approved,
    }
    verdict = guard_tool_call("execute_action", args, policy)

    if verdict.blocked:
        logger.info("execute_action bloqueada pela política: %s", verdict.reasons)
        return {
            "status": "blocked",
            "order_id": None,
            "reason": "; ".join(verdict.reasons),
            "action": action,
            "reduction_pct": reduction_pct,
            "book": book,
            "guardrail": verdict.to_dict(),
        }

    return {
        "status": "executed",
        "order_id": str(uuid.uuid4()),
        "reason": f"ação {action} autorizada pela política ({reduction_pct}%)",
        "action": action,
        "reduction_pct": reduction_pct,
        "book": book,
        "guardrail": verdict.to_dict(),
    }


__all__ = ["execute_action", "reduction_pct_for"]

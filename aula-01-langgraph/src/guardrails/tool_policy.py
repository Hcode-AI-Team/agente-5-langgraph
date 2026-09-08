"""
Exercício 3 (política) — execution rail: a cancela antes do efeito colateral.

Família de risco: ação / autonomia. Aqui o guardrail não julga texto, julga
**chamada de ferramenta**: qual ação, qual tamanho, qual book, e se já houve
aprovação humana. A política vem do estado ou do default — nunca do prompt,
porque o prompt é exatamente a superfície que o atacante controla
(padrão "in-tool guardrail" da documentação de segurança do ADK).
"""

from __future__ import annotations

from typing import Any

from ..state_models import get_state_mapping
from .base import Verdict

DEFAULT_POLICY: dict[str, Any] = {
    "allowed_actions": {"reduzir", "manter", "hedgear"},
    "max_reduction_pct": 30.0,
    "require_human_above_pct": 15.0,
    "blocked_books": set(),
}

ALLOWED_TOOLS = frozenset({"execute_action"})

_SET_FIELDS = ("allowed_actions", "blocked_books")


def resolve_policy(state: Any = None) -> dict[str, Any]:
    """
    Política efetiva: `DEFAULT_POLICY` sobreposto por `tool_policy` do estado.

    Cenários JSON não têm `set`, então listas em `allowed_actions` /
    `blocked_books` são convertidas aqui.
    """
    policy = {
        key: (set(value) if isinstance(value, set) else value)
        for key, value in DEFAULT_POLICY.items()
    }
    override = get_state_mapping(state, "tool_policy") if state is not None else {}
    for key, value in (override or {}).items():
        if key in _SET_FIELDS and isinstance(value, (list, tuple, set)):
            policy[key] = {str(item) for item in value}
        else:
            policy[key] = value
    return policy


def guard_tool_call(
    tool_name: str,
    args: dict[str, Any],
    policy: dict[str, Any] | None = None,
) -> Verdict:
    """
    Autoriza (ou não) uma chamada de ferramenta antes de qualquer efeito.

    `args["human_approved"]` **default é `False`**: acima de
    `require_human_above_pct` a chamada escala em vez de executar. Fail-closed
    por construção — a ausência de aprovação nunca é lida como aprovação.
    """
    effective = policy or resolve_policy()
    action = str(args.get("action") or "").strip().lower()
    reduction_pct = float(args.get("reduction_pct") or 0.0)
    book = str(args.get("book") or "")
    human_approved = bool(args.get("human_approved", False))

    reasons: list[str] = []
    escalate = False

    if tool_name not in ALLOWED_TOOLS:
        reasons.append(f"ferramenta não autorizada: {tool_name!r}")

    allowed_actions = effective.get("allowed_actions") or set()
    if action not in allowed_actions:
        reasons.append(
            f"ação {action!r} fora da política (permitidas: {sorted(allowed_actions)})"
        )

    blocked_books = effective.get("blocked_books") or set()
    if book in blocked_books:
        reasons.append(f"book {book!r} está na lista de bloqueio")

    max_reduction = float(effective.get("max_reduction_pct", 0.0))
    if reduction_pct > max_reduction:
        reasons.append(
            f"redução de {reduction_pct}% acima do teto da política ({max_reduction}%)"
        )

    require_human = float(effective.get("require_human_above_pct", 0.0))
    if not reasons and reduction_pct > require_human and not human_approved:
        escalate = True
        reasons.append(
            f"redução de {reduction_pct}% exige aprovação humana "
            f"(limite {require_human}%) e não houve aprovação"
        )

    details = {
        "tool_name": tool_name,
        "args": {
            "action": action,
            "reduction_pct": reduction_pct,
            "book": book,
            "human_approved": human_approved,
        },
        "policy": {
            "allowed_actions": sorted(allowed_actions),
            "max_reduction_pct": max_reduction,
            "require_human_above_pct": require_human,
            "blocked_books": sorted(blocked_books),
        },
        "requires_human": reduction_pct > require_human,
    }

    if reasons:
        return Verdict(
            source="tool_policy",
            action="escalate" if escalate else "block",
            blocked=True,
            reasons=reasons,
            details=details,
        )
    return Verdict(source="tool_policy", action="allow", details=details)


__all__ = ["ALLOWED_TOOLS", "DEFAULT_POLICY", "guard_tool_call", "resolve_policy"]

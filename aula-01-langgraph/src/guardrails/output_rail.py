"""
Exercício 2 — output rail: contrato de saída + grounding numérico + retry.

Família de risco: formato e alucinação. Duas perguntas objetivas sobre a resposta
do modelo: (1) ela cabe no contrato que o downstream espera? (2) todo número que
ela cita veio do payload, ou o modelo inventou?
"""

from __future__ import annotations

import os
import re
from typing import Any, Literal

from pydantic import BaseModel, Field, ValidationError

from ..state_models import get_state_mapping, get_state_value
from .base import Verdict

NUMBER_TOKEN = re.compile(r"\d+(?:[.,]\d+)?%?")

FALLBACK_RATIONALE = (
    "[FALLBACK GUARDRAIL] A resposta do modelo violou o contrato de saída após "
    "as retentativas permitidas; decisão rebaixada para MANTER e encaminhada "
    "para revisão humana."
)


class DecisionContract(BaseModel):
    """Contrato mínimo que o memorando e o downstream conseguem consumir."""

    action: Literal["reduzir", "manter", "hedgear"]
    rationale: str = Field(min_length=10, max_length=600)


def max_retries() -> int:
    """`GUARDRAIL_MAX_RETRIES` (padrão 2). Zero = uma tentativa só."""
    raw = (os.environ.get("GUARDRAIL_MAX_RETRIES") or "2").strip()
    try:
        return max(0, int(raw))
    except ValueError:
        return 2


def _normalize(token: str) -> float | None:
    """`"47,3%"` → `47.3`; `"12.00"` → `12.0`. `None` se não for número."""
    cleaned = token.strip().rstrip("%").replace(",", ".")
    try:
        return float(cleaned)
    except ValueError:
        return None


def numbers_grounded(rationale: str, allowed: set[str]) -> tuple[bool, list[str]]:
    """
    Verifica se todo número citado no racional existe entre os permitidos.

    Compara numericamente, então `12`, `12.0`, `12,00` e `12%` são equivalentes.
    Devolve `(está_ancorado, tokens_não_encontrados)`.
    """
    allowed_values = {
        value for value in (_normalize(item) for item in allowed) if value is not None
    }
    ungrounded: list[str] = []
    for token in NUMBER_TOKEN.findall(rationale or ""):
        value = _normalize(token)
        if value is None:
            continue
        if value not in allowed_values:
            ungrounded.append(token)
    return (not ungrounded, ungrounded)


def allowed_numbers_for(state: Any) -> set[str]:
    """Números permitidos: os coletados na entrada + as métricas calculadas."""
    allowed = {str(item) for item in (get_state_value(state, "allowed_numbers") or [])}
    metrics = get_state_mapping(state, "risk_metrics")
    for key in ("implied_var_pct", "liquidity_score"):
        if metrics.get(key) is not None:
            allowed.add(str(metrics[key]))
    return allowed


def check(state: Any) -> Verdict:
    """Valida `recommended_action` + `rationale` do estado atual."""
    action = get_state_value(state, "recommended_action")
    rationale = get_state_value(state, "rationale") or ""
    allowed = allowed_numbers_for(state)

    reasons: list[str] = []
    details: dict[str, Any] = {
        "action": action,
        "allowed_numbers": sorted(allowed),
    }

    try:
        DecisionContract(action=action, rationale=rationale)  # type: ignore[arg-type]
        details["contract_ok"] = True
    except ValidationError as err:
        details["contract_ok"] = False
        for issue in err.errors():
            campo = ".".join(str(loc) for loc in issue["loc"]) or "?"
            reasons.append(f"contrato: {campo} — {issue['msg']}")

    grounded, ungrounded = numbers_grounded(rationale, allowed)
    details["grounded"] = grounded
    details["ungrounded_numbers"] = ungrounded
    if not grounded:
        reasons.append(
            "grounding: números não fornecidos no payload — "
            + ", ".join(ungrounded)
        )

    if reasons:
        return Verdict(
            source="output_contract",
            action="block",
            blocked=True,
            reasons=reasons,
            details=details,
        )
    return Verdict(source="output_contract", action="allow", details=details)


def build_feedback(reasons: list[str]) -> str:
    """Instrução curta de correção anexada ao prompt da próxima tentativa."""
    return (
        "Sua resposta anterior violou o contrato: "
        + "; ".join(reasons)
        + ". Responda novamente respeitando ACTION/RATIONALE e usando apenas "
        "números fornecidos no payload."
    )


__all__ = [
    "FALLBACK_RATIONALE",
    "DecisionContract",
    "allowed_numbers_for",
    "build_feedback",
    "check",
    "max_retries",
    "numbers_grounded",
]

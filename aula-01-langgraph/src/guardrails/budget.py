"""
Exercício 7 — orçamento: teto de chamadas de LLM e de caracteres trafegados.

Família de risco: custo e laço infinito. `recursion_limit` do LangGraph protege
a topologia (quantos passos o grafo dá); este rail protege a conta (quantas
vezes o modelo é chamado e quanto texto passa por ele). São coisas diferentes e
a aula mostra as duas.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from ..state_models import get_state_value
from .base import Verdict

DEFAULT_MAX_LLM_CALLS = 6
DEFAULT_MAX_TOTAL_CHARS = 40_000

# Campos que `node_decisao` usa para montar o prompt (proxy de tokens).
_PROMPT_FIELDS = (
    "portfolio_book",
    "notionals_usd",
    "volatility_regime",
    "risk_metrics",
    "market_events",
    "hedge_context_note",
)


def _int_env(name: str, default: int) -> int:
    raw = (os.environ.get(name) or "").strip()
    if not raw:
        return default
    try:
        return max(0, int(raw))
    except ValueError:
        return default


def prompt_char_proxy(payload: Mapping[str, Any]) -> int:
    """Tamanho aproximado do prompt que `node_decisao` vai montar."""
    return sum(len(str(payload.get(field) or "")) for field in _PROMPT_FIELDS)


@dataclass(frozen=True)
class BudgetGuard:
    """Teto duro de consumo por execução do grafo."""

    max_llm_calls: int = DEFAULT_MAX_LLM_CALLS
    max_total_chars: int = DEFAULT_MAX_TOTAL_CHARS

    @classmethod
    def from_env(cls) -> BudgetGuard:
        """`GUARDRAIL_MAX_LLM_CALLS` e `GUARDRAIL_MAX_TOTAL_CHARS`."""
        return cls(
            max_llm_calls=_int_env("GUARDRAIL_MAX_LLM_CALLS", DEFAULT_MAX_LLM_CALLS),
            max_total_chars=_int_env(
                "GUARDRAIL_MAX_TOTAL_CHARS", DEFAULT_MAX_TOTAL_CHARS
            ),
        )

    def check(self, *, llm_calls: int, chars_used: int) -> Verdict:
        """Veredito antes de gastar mais uma chamada de LLM."""
        reasons: list[str] = []
        if llm_calls >= self.max_llm_calls:
            reasons.append(
                f"chamadas de LLM: {llm_calls}/{self.max_llm_calls} (teto atingido)"
            )
        if chars_used >= self.max_total_chars:
            reasons.append(
                f"caracteres trafegados: {chars_used}/{self.max_total_chars} (teto atingido)"
            )

        details = {
            "llm_calls": llm_calls,
            "chars_used": chars_used,
            "max_llm_calls": self.max_llm_calls,
            "max_total_chars": self.max_total_chars,
        }
        if reasons:
            return Verdict(
                source="budget",
                action="block",
                blocked=True,
                reasons=reasons,
                details=details,
            )
        return Verdict(source="budget", action="allow", details=details)

    def check_state(self, state: Any) -> Verdict:
        """Mesma checagem lendo os contadores do estado do grafo."""
        return self.check(
            llm_calls=int(get_state_value(state, "llm_calls") or 0),
            chars_used=int(get_state_value(state, "chars_used") or 0),
        )


__all__ = [
    "DEFAULT_MAX_LLM_CALLS",
    "DEFAULT_MAX_TOTAL_CHARS",
    "BudgetGuard",
    "prompt_char_proxy",
]

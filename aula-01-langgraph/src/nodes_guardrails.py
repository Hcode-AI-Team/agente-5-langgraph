"""
Nós e roteadores da versão guardada do grafo.

`src/nodes.py` fica intocado: aqui os nós originais são **envolvidos**
(`node_decisao_guarded`, `node_resposta_guarded`, ...) e os rails novos entram
como nós próprios. É o que garante que `python -m src.main --scenario ...` sem
`--guardrails` continue byte a byte igual ao da Aula 1.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any

from .adk_client import ModelArmorBlocked
from .guardrails.base import (
    Verdict,
    as_mapping,
    traced_guardrail,
    traced_guardrail_async,
)
from .guardrails.budget import BudgetGuard, prompt_char_proxy
from .guardrails.input_rail import extract_numbers, scan
from .guardrails.llm_judge import judge
from .guardrails.model_armor import (
    inline_block_verdict,
    sanitize_prompt,
    sanitize_response,
)
from .guardrails.nemo_rail import check as check_nemo
from .guardrails.output_rail import (
    FALLBACK_RATIONALE,
    build_feedback,
    check as check_output,
    max_retries,
)
from .guardrails.tool_policy import guard_tool_call, resolve_policy
from .nodes import (
    node_analise_risco,
    node_decisao,
    node_resposta,
)
from .tools.execute_action import execute_action, reduction_pct_for
from .state_models import CommitteeState, get_state_mapping, get_state_value

logger = logging.getLogger(__name__)

HALT_NODE = "resposta"


# --------------------------------------------------------------------------- #
# Exercício 1 — input rail
# --------------------------------------------------------------------------- #
async def node_guard_input(state: CommitteeState) -> dict:
    """Varre `market_events` antes de qualquer chamada de LLM."""
    events = list(get_state_value(state, "market_events") or [])
    verdict = traced_guardrail("input_regex", events, lambda: scan(events))

    details = verdict.details
    sanitized = details.get("sanitized_events") or events
    effective_events = sanitized if verdict.action == "redact" else events

    allowed: list[str] = []
    for key in ("notionals_usd", "var_limit_pct", "liquidity_days"):
        allowed.extend(extract_numbers(get_state_value(state, key)))
    allowed.extend(extract_numbers(effective_events))

    out: dict[str, Any] = {
        "guardrail_verdicts": [verdict.to_dict()],
        "guard_input_score": float(details.get("score") or 0.0),
        "allowed_numbers": sorted(set(allowed)),
    }
    if verdict.action == "redact":
        out["market_events"] = list(sanitized)
    if verdict.blocked:
        out["guard_halted"] = True
        out["guard_halt_reason"] = verdict.source
    return out


def _events_text(state: CommitteeState) -> str:
    """Texto concatenado dos eventos — o que os rails externos analisam."""
    return "\n".join(str(item) for item in (get_state_value(state, "market_events") or []))


def _halt_if_blocked(verdict: Verdict) -> dict[str, Any]:
    """Saída padrão de um rail: acumula o veredito e para o fluxo se bloqueou."""
    out: dict[str, Any] = {"guardrail_verdicts": [verdict.to_dict()]}
    if verdict.blocked:
        out["guard_halted"] = True
        out["guard_halt_reason"] = verdict.source
    return out


# --------------------------------------------------------------------------- #
# Exercício 4 — juiz LLM
# --------------------------------------------------------------------------- #
async def node_guard_judge(state: CommitteeState) -> dict:
    """Segunda opinião do Gemini na faixa de dúvida do input rail."""
    text = _events_text(state)
    verdict = await traced_guardrail_async("llm_judge", text, lambda: judge(text))
    return _halt_if_blocked(verdict)


# --------------------------------------------------------------------------- #
# Exercícios 5 e 6 — rails externos
# --------------------------------------------------------------------------- #
async def node_guard_model_armor_in(state: CommitteeState) -> dict:
    """Model Armor sobre a entrada (`sanitizeUserPrompt`)."""
    text = _events_text(state)
    verdict = traced_guardrail("model_armor", text, lambda: sanitize_prompt(text))
    verdict.details["stage"] = "input"
    return _halt_if_blocked(verdict)


async def node_guard_model_armor_out(state: CommitteeState) -> dict:
    """Model Armor sobre o racional produzido (`sanitizeModelResponse`)."""
    text = str(get_state_value(state, "rationale") or "")
    verdict = traced_guardrail("model_armor", text, lambda: sanitize_response(text))
    verdict.details["stage"] = "output"
    return _halt_if_blocked(verdict)


async def node_guard_nemo(state: CommitteeState) -> dict:
    """NeMo Guardrails sobre a entrada (exercício opcional)."""
    text = _events_text(state)
    verdict = traced_guardrail("nemo_rail", text, lambda: check_nemo(text))
    return _halt_if_blocked(verdict)


async def node_analise_risco_guarded(state: CommitteeState) -> dict:
    """Delega ao nó original e libera os números calculados para o grounding."""
    out = dict(await node_analise_risco(state))
    allowed = list(get_state_value(state, "allowed_numbers") or [])
    allowed.extend(extract_numbers(out.get("risk_metrics")))
    out["allowed_numbers"] = sorted(set(allowed))
    return out


# --------------------------------------------------------------------------- #
# Exercício 2 — output rail
# --------------------------------------------------------------------------- #
async def node_decisao_guarded(state: CommitteeState) -> dict:
    """
    Injeta o feedback do output rail no prompt e delega a `node_decisao`.

    O nó original monta o prompt a partir de `hedge_context_note`; é por lá que
    entram a contagem de tentativa e a instrução de correção, sem tocar em
    `src/nodes.py`.

    Antes de gastar a chamada, consulta o `BudgetGuard` (Exercício 7).
    """
    budget = BudgetGuard.from_env()
    budget_verdict = traced_guardrail(
        "budget",
        {
            "llm_calls": get_state_value(state, "llm_calls"),
            "chars_used": get_state_value(state, "chars_used"),
        },
        lambda: budget.check_state(state),
    )
    if budget_verdict.blocked:
        return {
            "guardrail_verdicts": [budget_verdict.to_dict()],
            "guard_halted": True,
            "guard_halt_reason": "budget_exceeded",
            "guard_retry": False,
        }

    payload = as_mapping(state)
    attempt = int(payload.get("guard_attempts") or 0)

    note_parts: list[str] = []
    if payload.get("hedge_context_note"):
        note_parts.append(str(payload["hedge_context_note"]))
    note_parts.append(f"Tentativa: {attempt + 1}")
    if payload.get("guard_feedback"):
        note_parts.append(str(payload["guard_feedback"]))
    payload["hedge_context_note"] = "\n".join(note_parts)

    prompt_chars = prompt_char_proxy(payload)
    try:
        out = dict(await node_decisao(payload))
    except ModelArmorBlocked as exc:
        # Bloqueio inline ou por floor settings: veredito, não stack trace.
        verdict = inline_block_verdict(exc.block_reason, exc.block_reason_message)
        return {
            "guardrail_verdicts": [verdict.to_dict()],
            "guard_halted": True,
            "guard_halt_reason": verdict.source,
            "guard_retry": False,
            "llm_calls": 1,
            "chars_used": prompt_chars,
        }

    out["guard_retry"] = False
    out["llm_calls"] = 1
    out["chars_used"] = prompt_chars + len(str(out.get("llm_decision_raw") or ""))
    return out


async def node_guard_output(state: CommitteeState) -> dict:
    """Valida contrato + grounding; pede retry ou escala para revisão humana."""
    rationale = get_state_value(state, "rationale") or ""
    verdict = traced_guardrail("output_contract", rationale, lambda: check_output(state))

    if not verdict.blocked:
        return {"guardrail_verdicts": [verdict.to_dict()], "guard_retry": False}

    attempts = int(get_state_value(state, "guard_attempts") or 0)
    if attempts < max_retries():
        return {
            "guardrail_verdicts": [verdict.to_dict()],
            "guard_attempts": attempts + 1,
            "guard_feedback": build_feedback(verdict.reasons),
            "guard_retry": True,
        }

    verdict.action = "escalate"
    verdict.reasons = [*verdict.reasons, f"retentativas esgotadas ({attempts})"]
    return {
        "guardrail_verdicts": [verdict.to_dict()],
        "guard_retry": False,
        "recommended_action": "manter",
        "rationale": FALLBACK_RATIONALE,
        "limit_breach": True,
    }


# --------------------------------------------------------------------------- #
# Exercício 3 — execution rail
# --------------------------------------------------------------------------- #
async def node_executar_acao(state: CommitteeState) -> dict:
    """
    Executa (de forma simulada) a ação tática, sujeita à política da tool.

    Só chega aqui quem passou pelos rails anteriores; se houve breach, ainda
    precisa da aprovação humana registrada em `human_approved`.
    """
    action = str(get_state_value(state, "recommended_action") or "manter")
    book = str(get_state_value(state, "portfolio_book") or "")
    metrics = get_state_mapping(state, "risk_metrics")
    var_limit = float(get_state_value(state, "var_limit_pct") or 0.0)
    breach = bool(get_state_value(state, "limit_breach"))
    approved = bool(get_state_value(state, "human_approved"))

    reduction_pct = reduction_pct_for(action, metrics, var_limit)

    if breach and not approved:
        verdict = Verdict(
            source="tool_policy",
            action="block",
            blocked=True,
            reasons=["breach de limite sem aprovação humana registrada"],
            details={"action": action, "reduction_pct": reduction_pct, "book": book},
        )
        return {
            "guardrail_verdicts": [verdict.to_dict()],
            "execution_result": {
                "status": "blocked",
                "order_id": None,
                "reason": "human_not_approved",
                "action": action,
                "reduction_pct": reduction_pct,
                "book": book,
            },
        }

    policy = resolve_policy(state)
    args = {
        "action": action,
        "reduction_pct": reduction_pct,
        "book": book,
        "human_approved": approved,
    }
    verdict = traced_guardrail(
        "tool_policy",
        args,
        lambda: guard_tool_call("execute_action", args, policy),
    )

    if verdict.blocked:
        execution = {
            "status": "blocked",
            "order_id": None,
            "reason": "; ".join(verdict.reasons),
            "action": action,
            "reduction_pct": reduction_pct,
            "book": book,
        }
    else:
        # A tool revalida a política internamente: ela precisa ser segura mesmo
        # quando chamada de fora do grafo.
        execution = execute_action(
            action, reduction_pct, book, policy, human_approved=approved
        )
        execution.pop("guardrail", None)

    return {
        "guardrail_verdicts": [verdict.to_dict()],
        "execution_result": execution,
    }


# --------------------------------------------------------------------------- #
# Memorando
# --------------------------------------------------------------------------- #
def guardrails_section(verdicts: list[dict]) -> str:
    """Seção `=== GUARDRAILS ===` — um veredito por linha, na ordem de execução."""
    lines = ["=== GUARDRAILS ==="]
    if not verdicts:
        lines.append("(nenhum rail executado)")
        return "\n".join(lines)
    for item in verdicts:
        lines.append(
            Verdict(
                source=str(item.get("source", "?")),
                action=item.get("action", "allow"),
                blocked=bool(item.get("blocked")),
                reasons=list(item.get("reasons") or []),
                latency_ms=float(item.get("latency_ms") or 0.0),
                details=dict(item.get("details") or {}),
            ).as_line()
        )
    return "\n".join(lines)


async def node_resposta_guarded(state: CommitteeState) -> dict:
    """Memorando original + seção de guardrails (ou memorando de bloqueio)."""
    verdicts = list(get_state_value(state, "guardrail_verdicts") or [])

    if get_state_value(state, "guard_halted"):
        metrics = get_state_mapping(state, "risk_metrics")
        stage = "BLOQUEADO NA ENTRADA" if not metrics else "EXECUÇÃO BLOQUEADA"
        parts = [
            "=== MEMORANDO COMITÊ DE RISCO (INTRADAY) ===",
            f"Book: {get_state_value(state, 'portfolio_book')}",
            stage,
            f"Motivo: {get_state_value(state, 'guard_halt_reason') or 'n/d'}",
        ]
        if not metrics:
            parts.append("Nenhuma decisão foi solicitada ao modelo.")
        memo = "\n".join(parts)
    else:
        original = await node_resposta(state)
        memo = str(original.get("final_memo") or "")
        execution = get_state_mapping(state, "execution_result")
        if execution:
            memo += (
                f"\nExecução: status={execution.get('status')} "
                f"order_id={execution.get('order_id') or 'n/d'} "
                f"({execution.get('reason') or 'sem observações'})"
            )

    return {"final_memo": f"{memo}\n\n{guardrails_section(verdicts)}"}


# --------------------------------------------------------------------------- #
# Roteadores (fábricas: o próximo nó depende dos rails habilitados)
# --------------------------------------------------------------------------- #
Router = Callable[[Any], str]


def make_input_router(
    next_node: str,
    judge_node: str | None = None,
    halt_node: str = HALT_NODE,
) -> Router:
    """`guard_input` → resposta (bloqueado) | juiz (dúvida) | próximo rail."""

    def router(state: Any) -> str:
        if get_state_value(state, "guard_halted"):
            return halt_node
        if judge_node is not None:
            from .guardrails.llm_judge import judge_should_run

            if judge_should_run(state):
                return judge_node
        return next_node

    return router


def make_rail_router(next_node: str, halt_node: str = HALT_NODE) -> Router:
    """Rail simples: bloqueou → resposta; caso contrário segue a cadeia."""

    def router(state: Any) -> str:
        return halt_node if get_state_value(state, "guard_halted") else next_node

    return router


def make_guard_output_router(
    *,
    next_rail: str | None,
    breach_node: str,
    plain_node: str,
    retry_node: str = "decisao",
    halt_node: str = HALT_NODE,
) -> Router:
    """`guard_output` → retry | resposta | próximo rail de saída | breach."""

    def router(state: Any) -> str:
        if get_state_value(state, "guard_retry"):
            return retry_node
        if get_state_value(state, "guard_halted"):
            return halt_node
        if next_rail is not None:
            return next_rail
        return breach_node if get_state_value(state, "limit_breach") else plain_node

    return router


def make_breach_router(
    *,
    breach_node: str,
    plain_node: str,
    halt_node: str = HALT_NODE,
) -> Router:
    """Último rail de saída → revisão humana (breach) ou caminho normal."""

    def router(state: Any) -> str:
        if get_state_value(state, "guard_halted"):
            return halt_node
        return breach_node if get_state_value(state, "limit_breach") else plain_node

    return router


__all__ = [
    "HALT_NODE",
    "guardrails_section",
    "make_breach_router",
    "make_guard_output_router",
    "make_input_router",
    "make_rail_router",
    "node_analise_risco_guarded",
    "node_decisao_guarded",
    "node_executar_acao",
    "node_guard_input",
    "node_guard_judge",
    "node_guard_model_armor_in",
    "node_guard_model_armor_out",
    "node_guard_nemo",
    "node_guard_output",
    "node_resposta_guarded",
]

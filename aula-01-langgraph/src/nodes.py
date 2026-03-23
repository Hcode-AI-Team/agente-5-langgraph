"""Nós do grafo — orquestração de estado + chamadas ao LLM (ADK)."""

from __future__ import annotations

import logging
import os
from typing import Literal

from langfuse import get_client

from .adk_client import run_adk_llm
from .state import RecommendedAction, RiskCommitteeState
from .tools.risk_rules import (
    build_compliance_checklist,
    detect_limit_breach,
    implied_var_pct,
    liquidity_score,
)

logger = logging.getLogger(__name__)


def _parse_decision(raw: str) -> tuple[RecommendedAction | str, str]:
    """Extrai ACTION e RATIONALE do texto livre do modelo."""
    action: RecommendedAction | str = "manter"
    rationale_lines: list[str] = []
    for line in raw.splitlines():
        upper = line.upper().strip()
        if upper.startswith("ACTION:"):
            val = line.split(":", 1)[1].strip().lower()
            if val in ("reduzir", "manter", "hedgear"):
                action = val  # type: ignore[assignment]
            else:
                action = val
        elif upper.startswith("RATIONALE:"):
            rationale_lines.append(line.split(":", 1)[1].strip())
        elif line.strip():
            rationale_lines.append(line.strip())
    rationale = " ".join(rationale_lines) if rationale_lines else raw.strip()
    return action, rationale


async def node_ingestao(state: RiskCommitteeState) -> dict:
    """Normaliza entradas e aplica defaults seguros para o laboratório."""
    book = state.get("portfolio_book") or "BOOK_NAO_INFORMADO"
    notionals = float(state.get("notionals_usd") or 0.0)
    events = state.get("market_events") or []
    var_limit = float(state.get("var_limit_pct") or 10.0)
    liq_days = float(state.get("liquidity_days") or 2.0)
    regime = state.get("volatility_regime") or "normal"
    if regime not in ("baixa", "normal", "alta"):
        regime = "normal"

    return {
        "portfolio_book": book,
        "notionals_usd": notionals,
        "market_events": events,
        "var_limit_pct": var_limit,
        "liquidity_days": liq_days,
        "volatility_regime": regime,  # type: ignore[dict-item]
    }


async def node_analise_risco(state: RiskCommitteeState) -> dict:
    """Calcula métricas determinísticas e sinais de roteamento."""
    regime = state.get("volatility_regime") or "normal"
    notionals = float(state.get("notionals_usd") or 0.0)
    var_limit = float(state.get("var_limit_pct") or 10.0)
    liq_days = float(state.get("liquidity_days") or 2.0)

    var_proxy = implied_var_pct(notionals, regime)  # type: ignore[arg-type]
    liq_score = liquidity_score(liq_days)
    breach, reasons = detect_limit_breach(
        implied_var_pct_value=var_proxy,
        var_limit_pct=var_limit,
        liquidity_days=liq_days,
    )

    high_vol = regime == "alta" or var_proxy >= (var_limit * 0.92)

    metrics = {
        "implied_var_pct": var_proxy,
        "liquidity_score": liq_score,
        "breach_reasons": reasons,
    }
    return {
        "risk_metrics": metrics,
        "high_volatility": high_vol,
        "limit_breach": breach,
    }


async def node_hedge_context(state: RiskCommitteeState) -> dict:
    """Ramificação didática: enriquece contexto antes da decisão em regime tenso."""
    events = state.get("market_events") or []
    note = (
        "Ramificação ALTA_VOL: considerar hedge sintético / redução de cauda e "
        "stress de correlações. Eventos relevantes: "
        + ("; ".join(events) if events else "nenhum evento textual informado.")
    )
    return {"hedge_context_note": note}


async def node_decisao(state: RiskCommitteeState) -> dict:
    """Chama o Gemini (via ADK) para propor ação tática e justificativa."""
    model = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash")
    instruction = (
        "Você é um especialista sênior de risco de mercado em um grande banco. "
        "Responda de forma objetiva e auditável. "
        "Sempre use exatamente duas linhas no início:\n"
        "ACTION: reduzir|manter|hedgear\n"
        "RATIONALE: <uma frase curta + bullets curtos se necessário>\n"
        "Não invente números que não foram fornecidos."
    )

    prompt_parts = [
        f"Book: {state.get('portfolio_book')}",
        f"Nocional USD (proxy): {state.get('notionals_usd')}",
        f"Regime de volatilidade: {state.get('volatility_regime')}",
        f"Métricas calculadas (proxy): {state.get('risk_metrics')}",
        f"Eventos de mercado: {state.get('market_events')}",
    ]
    if state.get("hedge_context_note"):
        prompt_parts.append(f"Contexto adicional: {state.get('hedge_context_note')}")

    user_prompt = "\n".join(prompt_parts)

    lf = get_client()
    with lf.start_as_current_observation(
        as_type="generation",
        name="decisao_llm_adk",
        model=model,
        input=user_prompt,
    ) as gen:
        raw = await run_adk_llm(
            user_prompt=user_prompt,
            instruction=instruction,
            agent_name="decisao_comite",
            model=model,
        )
        gen.update(output=raw)

    action, rationale = _parse_decision(raw)
    return {
        "llm_decision_raw": raw,
        "recommended_action": action,
        "rationale": rationale,
    }


async def node_revisao_humana(state: RiskCommitteeState) -> dict:
    """
    Human-in-the-loop (didático).

    Em produção: aprovação no workflow corporativo / ServiceNow / fila de risco.
    No laboratório: use SIMULATE_HUMAN_APPROVAL=true para não bloquear o fluxo.
    """
    action = str(state.get("recommended_action") or "manter")
    regime = state.get("volatility_regime") or "normal"
    breach = bool(state.get("limit_breach"))

    checklist = build_compliance_checklist(
        limit_breach=breach,
        recommended_action=action,
        volatility_regime=regime,  # type: ignore[arg-type]
    )

    simulate = os.environ.get("SIMULATE_HUMAN_APPROVAL", "true").lower() in (
        "1",
        "true",
        "yes",
    )

    if simulate:
        return {
            "compliance_checklist": checklist,
            "human_approved": True,
            "human_reviewer_notes": (
                "Aprovação simulada para laboratório (SIMULATE_HUMAN_APPROVAL)."
            ),
        }

    model = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash")
    instruction = (
        "Você é revisão independente (segunda linha). "
        "Valide se a ação proposta respeita o espírito dos limites e da liquidez. "
        "Responda com:\n"
        "HUMAN_DECISION: APROVAR|AJUSTAR\n"
        "NOTES: <texto curto>\n"
    )
    user_prompt = (
        f"Ação proposta: {action}\n"
        f"Racional modelo: {state.get('rationale')}\n"
        f"Métricas: {state.get('risk_metrics')}\n"
        f"Breach?: {breach}\n"
    )

    lf = get_client()
    with lf.start_as_current_observation(
        as_type="generation",
        name="revisao_humana_llm_adk",
        model=model,
        input=user_prompt,
    ) as gen:
        raw = await run_adk_llm(
            user_prompt=user_prompt,
            instruction=instruction,
            agent_name="revisao_comite",
            model=model,
        )
        gen.update(output=raw)

    upper = raw.upper()
    approved = (
        "APROVAR" in upper
        or "APPROVE" in upper
        or "HUMAN_DECISION: APROVAR" in upper
    )
    return {
        "compliance_checklist": checklist,
        "human_approved": approved,
        "human_reviewer_notes": raw.strip(),
        "llm_review_raw": raw,
    }


async def node_resposta(state: RiskCommitteeState) -> dict:
    """Consolida o memorando final — artefato auditável do fluxo."""
    lines = [
        "=== MEMORANDO COMITÊ DE RISCO (INTRADAY) ===",
        f"Book: {state.get('portfolio_book')}",
        f"Ação recomendada: {state.get('recommended_action')}",
        f"Justificativa (modelo): {state.get('rationale')}",
        f"VaR proxy: {state.get('risk_metrics', {}).get('implied_var_pct')}% "
        f"(limite {state.get('var_limit_pct')}%)",
        f"Breaches (proxy): {state.get('limit_breach')}",
        "",
        "Checklist:",
        *[f" - {c}" for c in state.get("compliance_checklist") or []],
        "",
        f"Human loop: aprovado={state.get('human_approved')} — "
        f"{state.get('human_reviewer_notes') or 'n/d'}",
    ]
    return {"final_memo": "\n".join(lines)}


def route_after_vol(
    state: RiskCommitteeState,
) -> Literal["hedge_context", "decisao"]:
    return "hedge_context" if state.get("high_volatility") else "decisao"


def route_after_decisao(
    state: RiskCommitteeState,
) -> Literal["revisao_humana", "resposta"]:
    return "revisao_humana" if state.get("limit_breach") else "resposta"

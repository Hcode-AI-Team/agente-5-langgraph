"""
Contrato de estado do grafo — Pydantic v2 (validação em runtime).

Espelha `state.py` (TypedDict): mesmos campos, mesma separação
entrada / derivados / decisão / revisão / saída.

Diferença didática:
- TypedDict documenta o formato, mas não valida o payload.
- Pydantic recusa tipos inválidos e `volatility_regime` fora do literal.
"""

from __future__ import annotations

import operator
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .state import RecommendedAction

VolatilityRegime = Literal["baixa", "normal", "alta"]


class RiskMetrics(BaseModel):
    """Métricas calculadas por ferramentas (não-LLM)."""

    model_config = ConfigDict(extra="allow")

    implied_var_pct: float | None = None
    liquidity_score: float | None = None
    breach_reasons: list[str] = Field(default_factory=list)


class RiskCommitteeStatePydantic(BaseModel):
    """Estado compartilhado entre os nós do LangGraph (Pydantic)."""

    model_config = ConfigDict(extra="allow")

    # --- Entrada (cenário / payload simplificado) ---
    portfolio_book: str | None = Field(
        default=None,
        description="Nome ou identificador do book (ex.: ALM_RendaFixa_BR).",
    )
    notionals_usd: float | None = Field(
        default=None,
        description="Exposição nocional agregada em USD (proxy didático).",
    )
    market_events: list[str] = Field(
        default_factory=list,
        description="Eventos de mercado / macro em linguagem natural (didático).",
    )
    var_limit_pct: float | None = Field(
        default=None,
        description="Limite de VaR relativo (%) acordado pelo comitê (proxy).",
    )
    liquidity_days: float | None = Field(
        default=None,
        description="Dias para liquidação de posições relevantes (proxy de liquidez).",
    )
    volatility_regime: VolatilityRegime | None = Field(
        default=None,
        description="Regime de volatilidade pré-classificado (pode vir de um modelo upstream).",
    )

    # --- Derivados (cálculo determinístico / regras) ---
    # dict (não RiskMetrics) para o LangGraph guardar o mesmo formato do TypedDict
    # e o mock LLM conseguir fazer ast.literal_eval no prompt.
    risk_metrics: dict[str, Any] | None = Field(
        default=None,
        description="Métricas calculadas por ferramentas (não-LLM). Ver RiskMetrics.",
    )
    high_volatility: bool | None = Field(
        default=None,
        description="Sinaliza rota condicional (aula: branching no grafo).",
    )
    limit_breach: bool | None = Field(
        default=None,
        description="True se algum limite rígido foi violado (ex.: VaR, liquidez).",
    )
    hedge_context_note: str | None = Field(
        default=None,
        description="Contexto extra injetado no ramo de alta volatilidade.",
    )

    # --- Decisão (LLM via ADK) ---
    recommended_action: RecommendedAction | str | None = None
    rationale: str | None = None
    llm_decision_raw: str | None = None

    # --- Revisão (human-in-the-loop simulado + checklist) ---
    compliance_checklist: list[str] = Field(default_factory=list)
    human_reviewer_notes: str | None = None
    human_approved: bool | None = None
    llm_review_raw: str | None = None

    # --- Saída ---
    final_memo: str | None = Field(
        default=None,
        description="Texto consolidado para auditoria / comitê.",
    )

    # --- Guardrails (Aula 2 — só populado por `build_guarded_graph`) ---
    guardrail_verdicts: Annotated[list[dict], operator.add] = Field(
        default_factory=list,
        description="Vereditos acumulados de todos os rails (reducer: concatena).",
    )
    guard_halted: bool | None = Field(
        default=None,
        description="True quando um rail fail-closed encerrou o fluxo antes do fim.",
    )
    guard_halt_reason: str | None = Field(
        default=None,
        description="Motivo curto do encerramento (ex.: input_regex, budget_exceeded).",
    )
    guard_attempts: int | None = Field(
        default=None,
        description="Contador de retentativas do output rail.",
    )
    guard_feedback: str | None = Field(
        default=None,
        description="Instrução de correção injetada no prompt da próxima tentativa.",
    )
    guard_retry: bool | None = Field(
        default=None,
        description="Sinaliza ao roteador que guard_output pediu nova decisão.",
    )
    guard_input_score: float | None = Field(
        default=None,
        description="0.0–1.0 — quanto a entrada parece ataque (aciona o juiz LLM).",
    )
    allowed_numbers: list[str] = Field(
        default_factory=list,
        description="Números presentes no payload de entrada (grounding do output rail).",
    )
    tool_policy: dict[str, Any] | None = Field(
        default=None,
        description="Política da tool execute_action (sobrepõe DEFAULT_POLICY).",
    )
    execution_result: dict[str, Any] | None = Field(
        default=None,
        description="Resultado da tool execute_action (status, order_id, motivo).",
    )
    thread_id: str | None = Field(
        default=None,
        description="Identificador de thread do checkpointer (interrupt / resume).",
    )
    llm_calls: Annotated[int, operator.add] = Field(
        default=0,
        description="Chamadas de LLM feitas pelos nós guardados (orçamento).",
    )
    chars_used: Annotated[int, operator.add] = Field(
        default=0,
        description="Caracteres trafegados (proxy de tokens) para o orçamento.",
    )

    @field_validator("risk_metrics", mode="before")
    @classmethod
    def _coerce_risk_metrics(cls, value: Any) -> dict[str, Any] | None:
        if value is None or isinstance(value, dict):
            return value
        dump = getattr(value, "model_dump", None)
        if callable(dump):
            return dump()
        return value


__all__ = [
    "RecommendedAction",
    "RiskCommitteeStatePydantic",
    "RiskMetrics",
    "VolatilityRegime",
]

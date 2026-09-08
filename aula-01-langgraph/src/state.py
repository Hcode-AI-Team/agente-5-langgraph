"""
Contrato de estado do grafo — TypedDict (sem validação em runtime).

Boas práticas (discutidas na aula):
- campos explícitos e tipados (evita “estado bagunçado”);
- separar *fatos* (métricas) de *interpretação* (LLM);
- manter rastreabilidade: tudo que vai para o memo final deve ter origem no estado.

O mesmo contrato em Pydantic v2 está em `state_pydantic.py`.
A escolha do schema em tempo de execução fica em `state_models.py`
(`--state-model typeddict|pydantic` ou `STATE_MODEL` no ambiente).
"""

from __future__ import annotations

import operator
from typing import Annotated, Literal, TypedDict


RecommendedAction = Literal["reduzir", "manter", "hedgear"]


class RiskCommitteeState(TypedDict, total=False):
    """Estado compartilhado entre os nós do LangGraph."""

    # --- Entrada (cenário / payload simplificado) ---
    portfolio_book: str
    """Nome ou identificador do book (ex.: ALM_RendaFixa_BR)."""

    notionals_usd: float
    """Exposição nocional agregada em USD (proxy didático)."""

    market_events: list[str]
    """Eventos de mercado / macro em linguagem natural (didático)."""

    var_limit_pct: float
    """Limite de VaR relativo (%) acordado pelo comitê (proxy)."""

    liquidity_days: float
    """Dias para liquidação de posições relevantes (proxy de liquidez)."""

    volatility_regime: Literal["baixa", "normal", "alta"]
    """Regime de volatilidade pré-classificado (pode vir de um modelo upstream)."""

    # --- Derivados (cálculo determinístico / regras) ---
    risk_metrics: dict
    """Métricas calculadas por ferramentas (não-LLM)."""

    high_volatility: bool
    """Sinaliza rota condicional (aula: branching no grafo)."""

    limit_breach: bool
    """True se algum limite rígido foi violado (ex.: VaR, liquidez)."""

    hedge_context_note: str
    """Contexto extra injetado no ramo de alta volatilidade."""

    # --- Decisão (LLM via ADK) ---
    recommended_action: RecommendedAction | str
    rationale: str
    llm_decision_raw: str

    # --- Revisão (human-in-the-loop simulado + checklist) ---
    compliance_checklist: list[str]
    human_reviewer_notes: str
    human_approved: bool
    llm_review_raw: str

    # --- Saída ---
    final_memo: str
    """Texto consolidado para auditoria / comitê."""

    # --- Guardrails (Aula 2 — só populado por `build_guarded_graph`) ---
    guardrail_verdicts: Annotated[list[dict], operator.add]
    """Vereditos acumulados de todos os rails (reducer: concatena)."""

    guard_halted: bool
    """True quando um rail fail-closed encerrou o fluxo antes do fim."""

    guard_halt_reason: str
    """Motivo curto do encerramento (ex.: `input_regex`, `budget_exceeded`)."""

    guard_attempts: int
    """Contador de retentativas do output rail."""

    guard_feedback: str
    """Instrução de correção injetada no prompt da próxima tentativa."""

    guard_retry: bool
    """Sinaliza ao roteador que `guard_output` pediu nova decisão."""

    guard_input_score: float
    """0.0–1.0 — "quanto parece ataque" (aciona o juiz LLM sob demanda)."""

    allowed_numbers: list[str]
    """Números presentes no payload de entrada (grounding do output rail)."""

    tool_policy: dict
    """Política da tool `execute_action` (sobrepõe `DEFAULT_POLICY`)."""

    execution_result: dict
    """Resultado da tool `execute_action` (status, order_id, motivo)."""

    thread_id: str
    """Identificador de thread do checkpointer (interrupt / resume)."""

    llm_calls: Annotated[int, operator.add]
    """Chamadas de LLM feitas pelos nós guardados (orçamento)."""

    chars_used: Annotated[int, operator.add]
    """Caracteres trafegados (proxy de tokens) para o orçamento."""

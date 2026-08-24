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

from typing import Literal, TypedDict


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

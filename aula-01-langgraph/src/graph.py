"""Definição do LangGraph — nós, arestas condicionais e compilação."""

from __future__ import annotations

from langgraph.graph import END, START, StateGraph

from .nodes import (
    node_analise_risco,
    node_decisao,
    node_hedge_context,
    node_ingestao,
    node_resposta,
    node_revisao_humana,
    route_after_decisao,
    route_after_vol,
)
from .state_models import StateModelKind, get_state_schema, resolve_state_model


def build_risk_committee_graph(state_model: StateModelKind | str | None = None):
    """
    Fluxo:

    START → ingestao → analise_risco → (alta vol?) hedge_context → decisao
         → (breach?) revisao_humana → resposta → END

    `state_model`: `typeddict` (padrão) ou `pydantic`. Se omitido, usa
    `STATE_MODEL` no ambiente ou TypedDict.
    """
    kind = resolve_state_model(state_model)
    workflow = StateGraph(get_state_schema(kind))

    workflow.add_node("ingestao", node_ingestao)
    workflow.add_node("analise_risco", node_analise_risco)
    workflow.add_node("hedge_context", node_hedge_context)
    workflow.add_node("decisao", node_decisao)
    workflow.add_node("revisao_humana", node_revisao_humana)
    workflow.add_node("resposta", node_resposta)

    workflow.add_edge(START, "ingestao")
    workflow.add_edge("ingestao", "analise_risco")

    workflow.add_conditional_edges(
        "analise_risco",
        route_after_vol,
        {
            "hedge_context": "hedge_context",
            "decisao": "decisao",
        },
    )
    workflow.add_edge("hedge_context", "decisao")

    workflow.add_conditional_edges(
        "decisao",
        route_after_decisao,
        {
            "revisao_humana": "revisao_humana",
            "resposta": "resposta",
        },
    )
    workflow.add_edge("revisao_humana", "resposta")
    workflow.add_edge("resposta", END)

    return workflow.compile()


__all__ = ["build_risk_committee_graph"]

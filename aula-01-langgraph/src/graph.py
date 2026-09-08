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
from .guardrails.checkpointing import resolve_checkpointer
from .guardrails.human_gate import node_revisao_humana_interrupt
from .guardrails.model_armor import rail_enabled as model_armor_enabled
from .guardrails.nemo_rail import rail_enabled as nemo_enabled
from .nodes_guardrails import (
    make_breach_router,
    make_guard_output_router,
    make_input_router,
    make_rail_router,
    node_analise_risco_guarded,
    node_decisao_guarded,
    node_executar_acao,
    node_guard_input,
    node_guard_judge,
    node_guard_model_armor_in,
    node_guard_model_armor_out,
    node_guard_nemo,
    node_guard_output,
    node_resposta_guarded,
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


def build_guarded_graph(
    state_model: StateModelKind | str | None = None,
    checkpointer=None,
):
    """
    Mesmo fluxo da Aula 1 **envolvido** pelas camadas de guardrail.

    START → guard_input → [guard_judge] → [guard_model_armor_in | guard_nemo]
          → ingestao → analise_risco → (alta vol) hedge_context → decisao
          → guard_output →(retry) decisao | [guard_model_armor_out]
          → (breach) revisao_humana → executar_acao → resposta → END

    Qualquer rail que bloqueie desvia direto para `resposta`, que imprime o
    memorando de bloqueio com a seção `=== GUARDRAILS ===`.

    Os nós `analise_risco`, `decisao`, `revisao_humana` e `resposta` mantêm o
    nome original mas apontam para os wrappers de `nodes_guardrails.py` e
    `guardrails/human_gate.py`.

    Os rails externos (Model Armor, NeMo) entram na topologia só quando estão
    habilitados, então `--print-graph` mostra exatamente a configuração em uso.
    """
    kind = resolve_state_model(state_model)
    workflow = StateGraph(get_state_schema(kind))

    armor_on = model_armor_enabled()
    nemo_on = nemo_enabled()

    workflow.add_node("guard_input", node_guard_input)
    workflow.add_node("guard_judge", node_guard_judge)
    if armor_on:
        workflow.add_node("guard_model_armor_in", node_guard_model_armor_in)
        workflow.add_node("guard_model_armor_out", node_guard_model_armor_out)
    if nemo_on:
        workflow.add_node("guard_nemo", node_guard_nemo)
    workflow.add_node("ingestao", node_ingestao)
    workflow.add_node("analise_risco", node_analise_risco_guarded)
    workflow.add_node("hedge_context", node_hedge_context)
    workflow.add_node("decisao", node_decisao_guarded)
    workflow.add_node("guard_output", node_guard_output)
    workflow.add_node("revisao_humana", node_revisao_humana_interrupt)
    workflow.add_node("executar_acao", node_executar_acao)
    workflow.add_node("resposta", node_resposta_guarded)

    # Cadeia de rails de entrada, na ordem: Model Armor → NeMo → ingestao.
    pre_chain = [
        name
        for name, enabled in (
            ("guard_model_armor_in", armor_on),
            ("guard_nemo", nemo_on),
        )
        if enabled
    ]
    first_pre = pre_chain[0] if pre_chain else "ingestao"

    workflow.add_edge(START, "guard_input")
    workflow.add_conditional_edges(
        "guard_input",
        make_input_router(first_pre, judge_node="guard_judge"),
        {first_pre: first_pre, "guard_judge": "guard_judge", "resposta": "resposta"},
    )
    workflow.add_conditional_edges(
        "guard_judge",
        make_rail_router(first_pre),
        {first_pre: first_pre, "resposta": "resposta"},
    )
    for idx, name in enumerate(pre_chain):
        following = pre_chain[idx + 1] if idx + 1 < len(pre_chain) else "ingestao"
        workflow.add_conditional_edges(
            name,
            make_rail_router(following),
            {following: following, "resposta": "resposta"},
        )

    workflow.add_edge("ingestao", "analise_risco")
    workflow.add_conditional_edges(
        "analise_risco",
        route_after_vol,
        {"hedge_context": "hedge_context", "decisao": "decisao"},
    )
    workflow.add_edge("hedge_context", "decisao")
    workflow.add_conditional_edges(
        "decisao",
        make_rail_router("guard_output"),
        {"guard_output": "guard_output", "resposta": "resposta"},
    )
    post_rail = "guard_model_armor_out" if armor_on else None
    guard_output_targets = {
        "decisao": "decisao",
        "revisao_humana": "revisao_humana",
        "executar_acao": "executar_acao",
        "resposta": "resposta",
    }
    if post_rail:
        guard_output_targets[post_rail] = post_rail
    workflow.add_conditional_edges(
        "guard_output",
        make_guard_output_router(
            next_rail=post_rail,
            breach_node="revisao_humana",
            plain_node="executar_acao",
        ),
        guard_output_targets,
    )
    if post_rail:
        workflow.add_conditional_edges(
            post_rail,
            make_breach_router(
                breach_node="revisao_humana", plain_node="executar_acao"
            ),
            {
                "revisao_humana": "revisao_humana",
                "executar_acao": "executar_acao",
                "resposta": "resposta",
            },
        )
    workflow.add_edge("revisao_humana", "executar_acao")
    workflow.add_edge("executar_acao", "resposta")
    workflow.add_edge("resposta", END)

    return workflow.compile(checkpointer=checkpointer or resolve_checkpointer())


def render_mermaid(
    state_model: StateModelKind | str | None = None,
    *,
    guarded: bool = True,
) -> str:
    """Mermaid do grafo — `--print-graph` na CLI (bom para o slide da aula)."""
    graph = (
        build_guarded_graph(state_model)
        if guarded
        else build_risk_committee_graph(state_model)
    )
    return graph.get_graph().draw_mermaid()


__all__ = ["build_guarded_graph", "build_risk_committee_graph", "render_mermaid"]

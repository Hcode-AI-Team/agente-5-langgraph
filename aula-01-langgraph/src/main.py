"""
Ponto de entrada — carrega `.env`, opcionalmente envolve o grafo com trace Langfuse.

Execução:
    cd aula-01-langgraph
    python -m src.main --scenario scenarios/cenario_quieto.json
    python -m src.main --scenario scenarios/cenario_quieto.json --state-model pydantic
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import sys
import uuid
from pathlib import Path

from dotenv import load_dotenv
from langfuse import get_client, propagate_attributes
from pydantic import ValidationError

from langgraph.errors import GraphRecursionError
from langgraph.types import Command

from .graph import build_guarded_graph, build_risk_committee_graph, render_mermaid
from .guardrails.base import guardrails_enabled
from .guardrails.checkpointing import graph_config, resolve_checkpointer_kind
from .llm_config import (
    maybe_prompt_google_api_key_from_tty,
    reset_llm_backend_cache,
    resolve_llm_backend,
    sanitize_google_api_key_in_env,
)
from .state_models import (
    StateModelKind,
    get_state_value,
    prepare_initial_state,
    resolve_state_model,
)

logger = logging.getLogger(__name__)


def _load_scenario(
    path: Path,
    state_model: StateModelKind | str | None = None,
) -> dict:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("Cenário JSON deve ser um objeto na raiz.")
    kind = resolve_state_model(state_model)
    return prepare_initial_state(data, kind)


def _recursion_blocked_memo(initial: dict, exc: BaseException) -> str:
    """
    Memorando de bloqueio por `recursion_limit` — nunca stack trace na aula.

    Estourar o teto de passos é um veredito de guardrail como qualquer outro:
    o agente entrou em laço e a parede segurou.
    """
    from .guardrails.checkpointing import recursion_limit

    return "\n".join(
        [
            "=== MEMORANDO COMITÊ DE RISCO (INTRADAY) ===",
            f"Book: {initial.get('portfolio_book')}",
            "EXECUÇÃO BLOQUEADA",
            f"Motivo: recursion_limit ({recursion_limit()} passos) atingido",
            "",
            "=== GUARDRAILS ===",
            f"[recursion_limit] BLOCK (0.0ms) — {exc}",
        ]
    )


def _interrupt_payload(result: dict) -> dict | None:
    """Payload do `interrupt` quando o grafo parou na porta humana."""
    pending = (result or {}).get("__interrupt__")
    if not pending:
        return None
    first = pending[0]
    value = getattr(first, "value", first)
    return value if isinstance(value, dict) else {"payload": value}


def _print_pending_approval(payload: dict, thread_id: str) -> None:
    print("\n=== APROVAÇÃO HUMANA PENDENTE (interrupt) ===")
    print(f"Ação proposta: {payload.get('action')}")
    print(f"Racional: {payload.get('rationale')}")
    print(f"Métricas: {payload.get('risk_metrics')}")
    for item in payload.get("compliance_checklist") or []:
        print(f" - {item}")
    print(f"\nthread_id: {thread_id}")
    print(
        "Retomar: python -m src.main --guardrails "
        f"--resume {thread_id} --decision APROVAR"
    )
    if resolve_checkpointer_kind() == "memory":
        print(
            "AVISO: LANGGRAPH_CHECKPOINTER=memory guarda a thread só neste "
            "processo. Use --interactive-approval agora, ou "
            "LANGGRAPH_CHECKPOINTER=sqlite para retomar depois."
        )


async def _run_scenario(
    initial: dict,
    scenario_id: str,
    *,
    state_model: StateModelKind | str | None = None,
    guarded: bool = False,
    thread_id: str | None = None,
    interactive_approval: bool = False,
) -> dict:
    graph = (
        build_guarded_graph(state_model)
        if guarded
        else build_risk_committee_graph(state_model)
    )
    config = graph_config(thread_id) if guarded else None
    lf = get_client()

    with propagate_attributes(
        user_id="turma_modulo2",
        session_id=scenario_id,
        tags=["alun", "aula-01", "langgraph"] + (["guardrails"] if guarded else []),
    ):
        with lf.start_as_current_observation(
            as_type="span",
            name="comite_risco_intraday",
            input=initial,
        ) as root:
            result = (
                await graph.ainvoke(initial, config=config)
                if config
                else await graph.ainvoke(initial)
            )

            while guarded and (payload := _interrupt_payload(result)):  # type: ignore[arg-type]
                current_thread = config["configurable"]["thread_id"]  # type: ignore[index]
                _print_pending_approval(payload, current_thread)
                if not interactive_approval:
                    break
                decision = input("Decisão (APROVAR/AJUSTAR): ").strip() or "AJUSTAR"
                result = await graph.ainvoke(Command(resume=decision), config=config)

            root.update(output=get_state_value(result, "final_memo"))
            lf.flush()
            return result  # type: ignore[return-value]


async def _resume_scenario(
    thread_id: str,
    decision: str,
    *,
    state_model: StateModelKind | str | None = None,
) -> dict:
    """Retoma uma thread pausada em `interrupt` (`--resume`)."""
    graph = build_guarded_graph(state_model)
    config = graph_config(thread_id)
    lf = get_client()
    with lf.start_as_current_observation(
        as_type="span",
        name="comite_risco_intraday_resume",
        input={"thread_id": thread_id, "decision": decision},
    ) as root:
        result = await graph.ainvoke(Command(resume=decision), config=config)
        root.update(output=get_state_value(result, "final_memo"))
        lf.flush()
        return result  # type: ignore[return-value]


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")

    env_path = Path(__file__).resolve().parents[1] / ".env"
    load_dotenv(env_path)

    parser = argparse.ArgumentParser(description="Agente Comitê de Risco Intraday (Aula 1)")
    parser.add_argument(
        "--scenario",
        type=Path,
        default=Path("scenarios/cenario_quieto.json"),
        help="Arquivo JSON com o payload inicial do estado.",
    )
    parser.add_argument(
        "--state-model",
        choices=["typeddict", "pydantic"],
        default=None,
        help=(
            "Contrato de estado do grafo: TypedDict (sem validação runtime) "
            "ou Pydantic (valida o JSON). Padrão: STATE_MODEL no .env ou typeddict."
        ),
    )
    parser.add_argument(
        "--google-api-key",
        type=str,
        default=None,
        metavar="KEY",
        help="Google AI Studio (API key). Sobrescreve .env para esta execução.",
    )
    parser.add_argument(
        "--guardrails",
        action="store_true",
        help=(
            "Aula 2: executa o grafo guardado (input rail, output rail, política "
            "de tool, juiz LLM, Model Armor, orçamento). Equivale a "
            "GUARDRAILS_ENABLED=true."
        ),
    )
    parser.add_argument(
        "--print-graph",
        action="store_true",
        help="Imprime o Mermaid do grafo (guardado se --guardrails) e sai.",
    )
    parser.add_argument(
        "--thread-id",
        type=str,
        default=None,
        help="Thread do checkpointer (interrupt/resume). Gerada e impressa se ausente.",
    )
    parser.add_argument(
        "--resume",
        type=str,
        default=None,
        metavar="THREAD_ID",
        help="Retoma uma thread pausada em interrupt (exige --decision).",
    )
    parser.add_argument(
        "--decision",
        choices=["APROVAR", "AJUSTAR"],
        default=None,
        help="Decisão humana usada com --resume.",
    )
    parser.add_argument(
        "--interactive-approval",
        action="store_true",
        help=(
            "Pergunta a decisão humana no stdin e retoma no mesmo processo "
            "(funciona com LANGGRAPH_CHECKPOINTER=memory)."
        ),
    )
    args = parser.parse_args()

    if args.guardrails:
        os.environ["GUARDRAILS_ENABLED"] = "true"

    if args.print_graph:
        print(render_mermaid(args.state_model, guarded=guardrails_enabled()))
        return

    if args.google_api_key and args.google_api_key.strip():
        os.environ["GOOGLE_API_KEY"] = args.google_api_key.strip()
        reset_llm_backend_cache()

    sanitize_google_api_key_in_env()

    maybe_prompt_google_api_key_from_tty()

    try:
        backend = resolve_llm_backend()
        logger.info("Modo Gemini ativo: %s", backend)
    except RuntimeError as err:
        logger.error("%s", err)
        sys.exit(1)

    try:
        state_model = resolve_state_model(args.state_model)
    except ValueError as err:
        logger.error("%s", err)
        sys.exit(1)
    logger.info("Modelo de estado: %s", state_model)

    guarded = guardrails_enabled()

    if args.resume:
        if not guarded:
            logger.error("--resume só existe no grafo guardado; adicione --guardrails.")
            sys.exit(1)
        if not args.decision:
            logger.error("--resume exige --decision APROVAR|AJUSTAR.")
            sys.exit(1)
        try:
            final_state = asyncio.run(
                _resume_scenario(args.resume, args.decision, state_model=state_model)
            )
        except Exception as exc:
            logger.error("Não foi possível retomar a thread %s: %s", args.resume, exc)
            sys.exit(2)
        print(get_state_value(final_state, "final_memo", "(sem memo final)"))
        return

    scenario_path = args.scenario
    if not scenario_path.is_file():
        logger.error("Arquivo de cenário não encontrado: %s", scenario_path)
        sys.exit(1)

    try:
        initial = _load_scenario(scenario_path, state_model)
    except ValidationError as err:
        logger.error("Cenário inválido para o modelo Pydantic:\n%s", err)
        sys.exit(1)
    scenario_id = scenario_path.stem

    thread_id = args.thread_id
    if guarded:
        thread_id = thread_id or str(uuid.uuid4())
        logger.info("Guardrails: ATIVOS (grafo guardado) — thread_id=%s", thread_id)

    try:
        final_state = asyncio.run(
            _run_scenario(
                initial,
                scenario_id,
                state_model=state_model,
                guarded=guarded,
                thread_id=thread_id,
                interactive_approval=args.interactive_approval,
            )
        )
    except GraphRecursionError as exc:
        print(_recursion_blocked_memo(initial, exc))
        return
    except Exception as exc:  # pragma: no cover
        logger.exception("Falha na execução do grafo: %s", exc)
        sys.exit(2)

    memo = get_state_value(final_state, "final_memo")
    if not memo and _interrupt_payload(final_state):
        print("(execução pausada em interrupt — nenhum memorando final ainda)")
        return
    print(memo or "(sem memo final)")


if __name__ == "__main__":
    main()

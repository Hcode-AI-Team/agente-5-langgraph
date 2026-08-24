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
from pathlib import Path

from dotenv import load_dotenv
from langfuse import get_client, propagate_attributes
from pydantic import ValidationError

from .graph import build_risk_committee_graph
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


async def _run_scenario(
    initial: dict,
    scenario_id: str,
    *,
    state_model: StateModelKind | str | None = None,
) -> dict:
    graph = build_risk_committee_graph(state_model)
    lf = get_client()

    with propagate_attributes(
        user_id="turma_modulo2",
        session_id=scenario_id,
        tags=["fiap", "aula-01", "langgraph"],
    ):
        with lf.start_as_current_observation(
            as_type="span",
            name="comite_risco_intraday",
            input=initial,
        ) as root:
            result = await graph.ainvoke(initial)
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
    args = parser.parse_args()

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

    try:
        final_state = asyncio.run(
            _run_scenario(initial, scenario_id, state_model=state_model)
        )
    except Exception as exc:  # pragma: no cover
        logger.exception("Falha na execução do grafo: %s", exc)
        sys.exit(2)

    print(get_state_value(final_state, "final_memo", "(sem memo final)"))


if __name__ == "__main__":
    main()

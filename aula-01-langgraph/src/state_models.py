"""
Seleção do contrato de estado e acesso unificado (TypedDict ou Pydantic).

O LangGraph aceita os dois schemas em `StateGraph(...)`. Os nós recebem
dict (TypedDict) ou instância Pydantic conforme o caminho de chamada;
`get_state_value` esconde essa diferença.
"""

from __future__ import annotations

import os
from typing import Any, Literal, TypeAlias, get_args

from .state import RiskCommitteeState
from .state_pydantic import RiskCommitteeStatePydantic

StateModelKind = Literal["typeddict", "pydantic"]
CommitteeState: TypeAlias = RiskCommitteeState | RiskCommitteeStatePydantic

DEFAULT_STATE_MODEL: StateModelKind = "typeddict"

_ALIASES: dict[str, StateModelKind] = {
    "typeddict": "typeddict",
    "typed_dict": "typeddict",
    "dict": "typeddict",
    "pydantic": "pydantic",
    "model": "pydantic",
}

STATE_SCHEMAS: dict[StateModelKind, type] = {
    "typeddict": RiskCommitteeState,
    "pydantic": RiskCommitteeStatePydantic,
}


def resolve_state_model(value: str | None = None) -> StateModelKind:
    """
    Resolve o modelo de estado.

    Ordem: argumento explícito → `STATE_MODEL` no ambiente → typeddict.
    """
    raw = (value or os.environ.get("STATE_MODEL") or DEFAULT_STATE_MODEL).strip().lower()
    kind = _ALIASES.get(raw)
    if kind is None:
        allowed = ", ".join(get_args(StateModelKind))
        raise ValueError(
            f"Modelo de estado inválido: {value!r}. Use um de: {allowed}."
        )
    return kind


def get_state_schema(kind: StateModelKind | str | None = None) -> type:
    """Retorna a classe de schema para o `StateGraph`."""
    return STATE_SCHEMAS[resolve_state_model(kind)]


def get_state_value(state: Any, key: str, default: Any = None) -> Any:
    """Lê um campo tanto de dict/TypedDict quanto de modelo Pydantic."""
    if isinstance(state, dict):
        return state.get(key, default)
    value = getattr(state, key, default)
    if value is None and default is not None:
        return default
    return value


def get_state_mapping(state: Any, key: str) -> dict[str, Any]:
    """Lê um campo aninhado (ex.: `risk_metrics`) como dicionário."""
    value = get_state_value(state, key, {})
    if not value:
        return {}
    if isinstance(value, dict):
        return value
    dump = getattr(value, "model_dump", None)
    if callable(dump):
        return dump()
    return {}


def prepare_initial_state(data: dict[str, Any], kind: StateModelKind) -> dict[str, Any]:
    """
    Prepara o payload inicial.

    - typeddict: devolve o dict como veio do JSON (sem validação runtime).
    - pydantic: valida com `RiskCommitteeStatePydantic` e devolve só o que foi
      informado (`exclude_unset`), para o grafo se comportar como o TypedDict.
    """
    if kind == "pydantic":
        return RiskCommitteeStatePydantic.model_validate(data).model_dump(
            exclude_unset=True
        )
    return data


__all__ = [
    "CommitteeState",
    "DEFAULT_STATE_MODEL",
    "STATE_SCHEMAS",
    "StateModelKind",
    "get_state_mapping",
    "get_state_schema",
    "get_state_value",
    "prepare_initial_state",
    "resolve_state_model",
]

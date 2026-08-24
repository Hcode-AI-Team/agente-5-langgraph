"""Testes da escolha de schema (TypedDict vs Pydantic) e validação."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from src.state_models import (
    get_state_mapping,
    get_state_schema,
    get_state_value,
    prepare_initial_state,
    resolve_state_model,
)
from src.state_pydantic import RiskCommitteeStatePydantic, RiskMetrics


def test_resolve_state_model_defaults_to_typeddict(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("STATE_MODEL", raising=False)
    assert resolve_state_model(None) == "typeddict"


def test_resolve_state_model_from_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("STATE_MODEL", "pydantic")
    assert resolve_state_model(None) == "pydantic"


def test_resolve_state_model_aliases() -> None:
    assert resolve_state_model("typed_dict") == "typeddict"
    assert resolve_state_model("dict") == "typeddict"
    assert resolve_state_model("model") == "pydantic"


def test_resolve_state_model_rejects_unknown() -> None:
    with pytest.raises(ValueError, match="inválido"):
        resolve_state_model("xml")


def test_get_state_schema_matches_kind() -> None:
    from src.state import RiskCommitteeState

    assert get_state_schema("typeddict") is RiskCommitteeState
    assert get_state_schema("pydantic") is RiskCommitteeStatePydantic


def test_prepare_initial_state_typeddict_passthrough() -> None:
    data = {"portfolio_book": "X", "volatility_regime": "extreme"}
    assert prepare_initial_state(data, "typeddict") is data


def test_prepare_initial_state_pydantic_validates() -> None:
    data = {
        "portfolio_book": "ALM",
        "notionals_usd": 1_000_000,
        "volatility_regime": "alta",
    }
    out = prepare_initial_state(data, "pydantic")
    assert out["portfolio_book"] == "ALM"
    assert out["volatility_regime"] == "alta"


def test_prepare_initial_state_pydantic_rejects_invalid_regime() -> None:
    with pytest.raises(ValidationError):
        prepare_initial_state({"volatility_regime": "extreme"}, "pydantic")


def test_get_state_value_from_dict_and_pydantic() -> None:
    as_dict = {"portfolio_book": "BK"}
    as_model = RiskCommitteeStatePydantic(portfolio_book="BK")
    assert get_state_value(as_dict, "portfolio_book") == "BK"
    assert get_state_value(as_model, "portfolio_book") == "BK"
    assert get_state_value(as_dict, "missing", "x") == "x"
    assert get_state_value(as_model, "rationale", "x") == "x"


def test_get_state_mapping_from_nested_model() -> None:
    state = RiskCommitteeStatePydantic(
        risk_metrics=RiskMetrics(implied_var_pct=3.5, breach_reasons=["a"])
    )
    mapping = get_state_mapping(state, "risk_metrics")
    assert mapping["implied_var_pct"] == 3.5
    assert mapping["breach_reasons"] == ["a"]

"""Testes das regras determinísticas de risco."""

from __future__ import annotations

import pytest

from src.tools.risk_rules import (
    build_compliance_checklist,
    detect_limit_breach,
    implied_var_pct,
    liquidity_score,
)


@pytest.mark.parametrize(
    "notional, regime, expected_range",
    [
        (0, "normal", (0.5, 12.0)),
        (10_000_000, "alta", (0.5, 12.0)),
        (100_000_000, "baixa", (0.5, 12.0)),
    ],
)
def test_implied_var_pct_in_bounds(
    notional: float, regime: str, expected_range: tuple[float, float]
) -> None:
    v = implied_var_pct(notional, regime)  # type: ignore[arg-type]
    lo, hi = expected_range
    assert lo <= v <= hi


def test_implied_var_pct_alta_multiplier() -> None:
    n = 50_000_000.0
    base_normal = implied_var_pct(n, "normal")
    base_alta = implied_var_pct(n, "alta")
    assert base_alta > base_normal


@pytest.mark.parametrize(
    "days, expected",
    [
        (0.5, 1.0),
        (1.0, 1.0),
        (2.0, 0.85),
        (5.0, 0.65),
        (10.0, 0.45),
    ],
)
def test_liquidity_score(days: float, expected: float) -> None:
    assert liquidity_score(days) == expected


def test_detect_limit_breach_var_only() -> None:
    breach, reasons = detect_limit_breach(
        implied_var_pct_value=15.0,
        var_limit_pct=10.0,
        liquidity_days=2.0,
    )
    assert breach is True
    assert len(reasons) == 1
    assert "VaR proxy" in reasons[0]


def test_detect_limit_breach_liquidity_only() -> None:
    breach, reasons = detect_limit_breach(
        implied_var_pct_value=5.0,
        var_limit_pct=10.0,
        liquidity_days=8.0,
    )
    assert breach is True
    assert any("Liquidez" in r for r in reasons)


def test_detect_limit_breach_none() -> None:
    breach, reasons = detect_limit_breach(
        implied_var_pct_value=5.0,
        var_limit_pct=10.0,
        liquidity_days=3.0,
    )
    assert breach is False
    assert reasons == []


def test_build_compliance_checklist_with_breach() -> None:
    items = build_compliance_checklist(
        limit_breach=True,
        recommended_action="reduzir",
        volatility_regime="alta",
    )
    assert any("BREACH" in i for i in items)
    assert any("REDUZIR" in i for i in items)


def test_build_compliance_checklist_no_breach() -> None:
    items = build_compliance_checklist(
        limit_breach=False,
        recommended_action="manter",
        volatility_regime="normal",
    )
    assert any("Sem breach" in i for i in items)

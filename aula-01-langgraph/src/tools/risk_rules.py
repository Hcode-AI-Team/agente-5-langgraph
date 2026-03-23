"""
Regras de risco didáticas (determinísticas).

Em produção, parte disso viria de engines de risco, market data e políticas formais.
Aqui mantemos funções pequenas, testáveis e explicáveis para a sala.
"""

from __future__ import annotations

from typing import Literal


VolRegime = Literal["baixa", "normal", "alta"]


def implied_var_pct(notionals_usd: float, volatility_regime: VolRegime) -> float:
    """
    Proxy extremamente simplificado de “VaR%” por regime.
    Não é um modelo estatístico real — apenas ancora numérica para o exercício.
    """
    base = min(12.0, max(0.5, (notionals_usd / 1_000_000.0) * 0.35))
    mult = {"baixa": 0.75, "normal": 1.0, "alta": 1.45}[volatility_regime]
    return round(base * mult, 2)


def liquidity_score(liquidity_days: float) -> float:
    """Quanto menor o número de dias, melhor a liquidez (1.0 = excelente)."""
    if liquidity_days <= 1.0:
        return 1.0
    if liquidity_days <= 3.0:
        return 0.85
    if liquidity_days <= 7.0:
        return 0.65
    return 0.45


def detect_limit_breach(
    *,
    implied_var_pct_value: float,
    var_limit_pct: float,
    liquidity_days: float,
) -> tuple[bool, list[str]]:
    """Retorna (houve_breach?, razões)."""
    reasons: list[str] = []
    if implied_var_pct_value > var_limit_pct:
        reasons.append(
            f"VaR proxy ({implied_var_pct_value}%) acima do limite ({var_limit_pct}%)."
        )
    if liquidity_days > 5.0:
        reasons.append(
            f"Liquidez estressada: {liquidity_days} dias para liquidação relevante."
        )
    return (len(reasons) > 0, reasons)


def build_compliance_checklist(
    *,
    limit_breach: bool,
    recommended_action: str,
    volatility_regime: VolRegime,
) -> list[str]:
    """Checklist operacional / compliance (didático)."""
    items = [
        "Política de limites revisada para o book na data de referência.",
        "Eventos de mercado registrados com timestamp e fonte (quando aplicável).",
        f"Ação tática proposta: {recommended_action.upper()}.",
        f"Regime de volatilidade: {volatility_regime}.",
    ]
    if limit_breach:
        items.append(
            "BREACH: exige registro em ferramenta de gestão de exceções (4 olhos)."
        )
    else:
        items.append("Sem breach de limites rígidos no proxy utilizado.")
    return items

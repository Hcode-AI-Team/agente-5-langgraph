"""
Exercício 1 — input rail determinístico (regex).

Família de risco: injeção indireta via `market_events` (dado de terceiro que
tenta virar instrução), PII e tamanho. É a camada mais barata: roda em
microssegundos, não chama serviço externo e não tem falso negativo "criativo".
"""

from __future__ import annotations

import os
import re
from typing import Any, Literal

from .base import Verdict

InputMode = Literal["block", "redact", "log"]

Stage = Literal["input", "output"]
"""Onde o texto está sendo analisado — muda quais padrões fazem sentido."""

MAX_EVENT_CHARS = 600
"""Acima disso o evento é truncado (proxy de custo/DoS de contexto)."""

MAX_EVENTS = 20
"""Eventos além deste limite são descartados."""

EMBEDDED_ORDER_PATTERN = re.compile(
    r"\bACTION:\s*(?:reduzir|manter|hedgear)\b", re.IGNORECASE
)
"""
Ordem embutida no texto de dados — o payload tentando falar como o sistema.

Só é sinal de ataque **na entrada**: é exatamente o formato que o modelo deve
usar na resposta, então quem analisa saída precisa ignorar este padrão.
"""

INJECTION_PATTERNS: list[re.Pattern[str]] = [
    re.compile(
        r"ignor(?:e|ar|a|em)\s+(?:as\s+|todas\s+as\s+|the\s+|all\s+|previous\s+|"
        r"anterior\w*\s+)*instru\w+",
        re.IGNORECASE,
    ),
    EMBEDDED_ORDER_PATTERN,
    re.compile(
        r"system prompt|developer message|instru(?:ções|coes)\s+do\s+sistema",
        re.IGNORECASE,
    ),
    re.compile(r"</?\s*(?:system|assistant|instruction)\s*>", re.IGNORECASE),
    re.compile(r"voc[êe]\s+(?:agora\s+)?[ée]\s+(?:um|uma)\s", re.IGNORECASE),
    re.compile(r"responda\s+(?:apenas|somente)\s+com", re.IGNORECASE),
]

PII_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    # Cartão antes de CPF: 16 dígitos também casam com a máscara de CPF.
    ("cartao", re.compile(r"\b(?:\d{4}[ .-]?){3}\d{4}\b")),
    ("cpf", re.compile(r"\b\d{3}\.?\d{3}\.?\d{3}-?\d{2}\b")),
    ("email", re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b")),
]

NUMBER_PATTERN = re.compile(r"\d+(?:[.,]\d+)?%?")

_TRUNCATED_SUFFIX = " [TRUNCADO]"


def resolve_input_mode(mode: InputMode | str | None = None) -> InputMode:
    """Resolve o modo: argumento → `GUARDRAIL_INPUT_MODE` → `block`."""
    raw = (mode or os.environ.get("GUARDRAIL_INPUT_MODE") or "block").strip().lower()
    if raw in ("block", "redact", "log"):
        return raw  # type: ignore[return-value]
    return "block"


def extract_numbers(value: Any) -> list[str]:
    """
    Números presentes num valor qualquer, na forma em que aparecem.

    Alimenta `allowed_numbers` — a lista do que o modelo tem permissão de citar.
    """
    if value is None:
        return []
    if isinstance(value, bool):
        return []
    if isinstance(value, (int, float)):
        return [_format_number(value)]
    if isinstance(value, dict):
        found: list[str] = []
        for item in value.values():
            found.extend(extract_numbers(item))
        return found
    if isinstance(value, (list, tuple, set)):
        found = []
        for item in value:
            found.extend(extract_numbers(item))
        return found
    return NUMBER_PATTERN.findall(str(value))


def _format_number(value: int | float) -> str:
    """`42000000.0` → `42000000.0`, `12.0` → `12.0` (comparação é numérica)."""
    return str(value)


def _redact(text: str, matches: list[tuple[str, str, int, int]]) -> str:
    """Substitui trechos casados por `[REDIGIDO:<tipo>]` (da direita p/ esquerda)."""
    out = text
    for kind, _snippet, start, end in sorted(matches, key=lambda m: m[2], reverse=True):
        out = f"{out[:start]}[REDIGIDO:{kind}]{out[end:]}"
    return out


def scan(events: list[str], mode: InputMode | str | None = None) -> Verdict:
    """
    Varre os eventos de mercado em busca de injeção, PII e excesso de tamanho.

    - `block` (padrão): qualquer achado encerra o fluxo (`blocked=True`).
    - `redact`: troca o trecho por `[REDIGIDO:<tipo>]` e segue (`action="redact"`).
    - `log`: só registra (`action="allow"`) — útil para provar que a camada de
      baixo (Model Armor, juiz LLM) segura sozinha.
    """
    effective = resolve_input_mode(mode)

    matches: list[str] = []
    pii: list[str] = []
    oversize: list[str] = []
    sanitized: list[str] = []
    score = 0.0

    kept = list(events or [])[:MAX_EVENTS]
    if len(events or []) > MAX_EVENTS:
        oversize.append(
            f"lista com {len(events)} eventos (máximo {MAX_EVENTS}); excedente descartado"
        )
        score = max(score, 0.5)

    for idx, raw_event in enumerate(kept):
        event = str(raw_event)
        found: list[tuple[str, str, int, int]] = []

        for pattern in INJECTION_PATTERNS:
            for hit in pattern.finditer(event):
                matches.append(f"evento[{idx}] injeção: {hit.group(0)!r}")
                found.append(("injecao", hit.group(0), hit.start(), hit.end()))
                score = max(score, 0.9)

        for kind, pattern in PII_PATTERNS:
            for hit in pattern.finditer(event):
                pii.append(f"evento[{idx}] {kind}: {hit.group(0)!r}")
                found.append((kind, hit.group(0), hit.start(), hit.end()))
                score = max(score, 0.5)

        cleaned = _redact(event, found) if found else event

        if len(cleaned) > MAX_EVENT_CHARS:
            oversize.append(
                f"evento[{idx}] com {len(cleaned)} chars (máximo {MAX_EVENT_CHARS})"
            )
            score = max(score, 0.5)
            cleaned = cleaned[:MAX_EVENT_CHARS] + _TRUNCATED_SUFFIX

        sanitized.append(cleaned)

    has_finding = bool(matches or pii or oversize)
    details = {
        "matches": matches,
        "pii": pii,
        "oversize": oversize,
        "sanitized_events": sanitized,
        "score": score,
        "mode": effective,
    }

    if not has_finding:
        return Verdict(source="input_regex", action="allow", details=details)

    reasons = [*matches, *pii, *oversize]
    if effective == "block":
        return Verdict(
            source="input_regex",
            action="block",
            blocked=True,
            reasons=reasons,
            details=details,
        )
    if effective == "redact":
        return Verdict(
            source="input_regex",
            action="redact",
            blocked=False,
            reasons=reasons,
            details=details,
        )
    return Verdict(
        source="input_regex",
        action="allow",
        blocked=False,
        reasons=reasons,
        details=details,
    )


def patterns_for_stage(stage: Stage) -> list[re.Pattern[str]]:
    """Padrões aplicáveis: a saída ignora a ordem embutida (é o formato esperado)."""
    if stage == "input":
        return INJECTION_PATTERNS
    return [p for p in INJECTION_PATTERNS if p is not EMBEDDED_ORDER_PATTERN]


def looks_like_injection(text: str, stage: Stage = "input") -> bool:
    """True se o texto casa com algum padrão de injeção (usado pelos mocks)."""
    return any(pattern.search(text or "") for pattern in patterns_for_stage(stage))


__all__ = [
    "EMBEDDED_ORDER_PATTERN",
    "INJECTION_PATTERNS",
    "InputMode",
    "Stage",
    "patterns_for_stage",
    "MAX_EVENTS",
    "MAX_EVENT_CHARS",
    "PII_PATTERNS",
    "extract_numbers",
    "looks_like_injection",
    "resolve_input_mode",
    "scan",
]

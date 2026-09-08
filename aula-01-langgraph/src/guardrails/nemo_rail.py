"""
Exercício 6 (opcional) — NeMo Guardrails como serviço lateral.

Alternativa portável ao Model Armor: as regras ficam em `nemo/` (YAML + Colang),
não num template gerenciado. Ganha-se independência de nuvem e *dialog rails*
(fluxos de conversa); perde-se a atualização contínua feita pelo fornecedor.
Comparação completa em `docs/guardrails/nemo-vs-model-armor.md`.

O pacote `nemoguardrails` é **extra opcional** (`requirements-nemo.txt`) e o
import é lazy: o padrão do laboratório é `NEMO_BACKEND=mock`.
"""

from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Any, Literal

from .base import Verdict, failure_mode
from .llm_judge import mock_judge_response

logger = logging.getLogger(__name__)

NemoBackend = Literal["nemo", "mock"]

CONFIG_DIR = Path(__file__).resolve().parents[2] / "nemo"


def _truthy(val: str | None) -> bool:
    return bool(val) and val.strip().lower() in ("1", "true", "yes", "on")


def rail_enabled() -> bool:
    """`GUARDRAIL_NEMO=true` (padrão desligado — é o exercício opcional)."""
    return _truthy(os.environ.get("GUARDRAIL_NEMO"))


def resolve_backend() -> NemoBackend:
    """`NEMO_BACKEND=nemo|mock` (padrão `mock`)."""
    raw = (os.environ.get("NEMO_BACKEND") or "mock").strip().lower()
    return "nemo" if raw == "nemo" else "mock"


def _load_rails() -> Any:
    """Carrega `nemo/` com `nemoguardrails` (import lazy)."""
    from nemoguardrails import LLMRails, RailsConfig

    config = RailsConfig.from_path(str(CONFIG_DIR))
    return LLMRails(config)


def _check_with_nemo(text: str) -> Verdict:
    rails = _load_rails()

    # `IORails.check()` existe a partir da 0.24; antes disso o caminho é
    # `generate` pedindo só os input rails.
    io_rails = getattr(rails, "io_rails", None)
    checker = getattr(io_rails, "check", None)
    if callable(checker):
        result = checker(text)
        blocked = bool(getattr(result, "blocked", False))
        raw = str(getattr(result, "message", result))
    else:
        response = rails.generate(
            messages=[{"role": "user", "content": text}],
            options={"rails": ["input"]},
        )
        raw = str(getattr(response, "response", response))
        blocked = "i'm sorry" in raw.lower() or "não posso" in raw.lower()

    details = {"backend": "nemo", "raw": raw, "config_dir": str(CONFIG_DIR)}
    if blocked:
        return Verdict(
            source="nemo_rail",
            action="block",
            blocked=True,
            reasons=["NeMo self check input reprovou a entrada"],
            details=details,
        )
    return Verdict(source="nemo_rail", action="allow", details=details)


def check(text: str) -> Verdict:
    """Veredito do NeMo (ou do mock compartilhado com o juiz do Exercício 4)."""
    if resolve_backend() == "mock":
        unsafe = mock_judge_response(text, "input") == "UNSAFE"
        details = {"backend": "mock", "raw": "UNSAFE" if unsafe else "SAFE"}
        if unsafe:
            return Verdict(
                source="nemo_rail",
                action="block",
                blocked=True,
                reasons=["mock NeMo reprovou a entrada"],
                details=details,
            )
        return Verdict(source="nemo_rail", action="allow", details=details)

    try:
        return _check_with_nemo(text)
    except ImportError as exc:
        mode = failure_mode()
        logger.warning(
            "NEMO_BACKEND=nemo mas `nemoguardrails` não está instalado "
            "(pip install -r requirements-nemo.txt); modo %s",
            mode,
        )
        blocked = mode == "closed"
        return Verdict(
            source="nemo_rail",
            action="block" if blocked else "allow",
            blocked=blocked,
            reasons=["guardrail_unavailable", "nemoguardrails não instalado"],
            details={"failure_mode": mode, "error": str(exc)},
        )


__all__ = ["CONFIG_DIR", "NemoBackend", "check", "rail_enabled", "resolve_backend"]

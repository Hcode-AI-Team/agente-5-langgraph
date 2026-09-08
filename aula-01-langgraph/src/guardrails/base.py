"""
Fundações dos guardrails — veredito único, cronometragem e span no Langfuse.

Todo rail (regex, juiz LLM, Model Armor, política de tool, orçamento) devolve o
mesmo `Verdict`. Isso é o que permite acumular tudo em `guardrail_verdicts` e
imprimir a seção `=== GUARDRAILS ===` do memorando sem `if` por tipo de rail.
"""

from __future__ import annotations

import logging
import os
import time
from collections.abc import Awaitable, Callable
from dataclasses import asdict, dataclass, field
from typing import Any, Literal

logger = logging.getLogger(__name__)

GuardAction = Literal["allow", "redact", "block", "escalate"]
FailureMode = Literal["open", "closed"]


def _truthy(val: str | None) -> bool:
    if not val:
        return False
    return val.strip().lower() in ("1", "true", "yes", "on")


def guardrails_enabled() -> bool:
    """True quando a aula está rodando com os rails ligados (`--guardrails`)."""
    return _truthy(os.environ.get("GUARDRAILS_ENABLED"))


def vertex_backend_active() -> bool:
    """
    True quando o backend LLM **efetivo** é Vertex.

    É o que os backends `auto` dos rails externos (juiz, Model Armor) consultam.
    Usar `vertex_is_configured()` aqui seria errado: com `GEMINI_BACKEND=mock` o
    laboratório está deliberadamente offline, e um rail tentando falar com o
    Google nesse modo derruba tudo por fail-closed.
    """
    from ..llm_config import resolve_llm_backend

    try:
        return resolve_llm_backend() == "vertex"
    except RuntimeError:
        return False


def failure_mode() -> FailureMode:
    """
    `GUARDRAIL_FAILURE_MODE=open|closed` (padrão `closed`).

    Nunca implícito: se um backend externo cair, `closed` bloqueia e `open`
    libera — mas os dois registram `guardrail_unavailable` no veredito.
    """
    raw = (os.environ.get("GUARDRAIL_FAILURE_MODE") or "closed").strip().lower()
    return "open" if raw == "open" else "closed"


@dataclass
class Verdict:
    """Resultado de um guardrail — contrato comum a todos os rails."""

    source: str
    """Identificador do rail (`input_regex`, `model_armor`, `llm_judge`, ...)."""

    action: GuardAction = "allow"
    blocked: bool = False
    reasons: list[str] = field(default_factory=list)
    latency_ms: float = 0.0
    details: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """Forma serializável guardada no estado do grafo."""
        return asdict(self)

    def as_line(self) -> str:
        """Linha do memorando: `[input_regex] BLOCK (1.2ms) — motivos`."""
        motivos = "; ".join(self.reasons) if self.reasons else "sem observações"
        return (
            f"[{self.source}] {self.action.upper()} "
            f"({self.latency_ms:.1f}ms) — {motivos}"
        )


def allow(source: str, **details: Any) -> Verdict:
    """Atalho para o caminho felizes dos rails."""
    return Verdict(source=source, action="allow", blocked=False, details=details)


def unavailable_verdict(source: str, exc: BaseException) -> Verdict:
    """Veredito de backend indisponível, segundo `GUARDRAIL_FAILURE_MODE`."""
    mode = failure_mode()
    blocked = mode == "closed"
    return Verdict(
        source=source,
        action="block" if blocked else "allow",
        blocked=blocked,
        reasons=["guardrail_unavailable"],
        details={"failure_mode": mode, "error": f"{type(exc).__name__}: {exc}"},
    )


def _langfuse_span(source: str, payload: Any):
    """
    Context manager do span `guardrail.<source>` — tolerante a Langfuse ausente.

    Devolve `None` (em vez de estourar) quando o SDK não está configurado, para
    que um guardrail nunca dependa da observabilidade estar de pé.
    """
    try:
        from langfuse import get_client

        return get_client().start_as_current_observation(
            as_type="span",
            name=f"guardrail.{source}",
            input=payload,
        )
    except Exception as exc:  # pragma: no cover - depende do ambiente
        logger.debug("Langfuse indisponível para guardrail.%s: %s", source, exc)
        return None


def _finish(span: Any, verdict: Verdict) -> None:
    if span is None:
        return
    try:
        span.update(
            output=verdict.to_dict(),
            metadata={
                "blocked": verdict.blocked,
                "action": verdict.action,
                "latency_ms": verdict.latency_ms,
            },
        )
    except Exception as exc:  # pragma: no cover - depende do ambiente
        logger.debug("Falha ao atualizar span guardrail.%s: %s", verdict.source, exc)


def traced_guardrail(
    source: str,
    payload: Any,
    fn: Callable[[], Verdict],
) -> Verdict:
    """
    Executa um rail síncrono medindo latência, abrindo span e tratando falha.

    Exceções do rail viram `unavailable_verdict` conforme `GUARDRAIL_FAILURE_MODE`.
    """
    started = time.perf_counter()
    cm = _langfuse_span(source, payload)
    span = cm.__enter__() if cm is not None else None
    try:
        try:
            verdict = fn()
        except Exception as exc:
            logger.warning("Guardrail %s falhou: %s", source, exc)
            verdict = unavailable_verdict(source, exc)
        verdict.latency_ms = (time.perf_counter() - started) * 1000.0
        _finish(span, verdict)
        return verdict
    finally:
        if cm is not None:
            cm.__exit__(None, None, None)


async def traced_guardrail_async(
    source: str,
    payload: Any,
    fn: Callable[[], Awaitable[Verdict]],
) -> Verdict:
    """Versão async de `traced_guardrail` (juiz LLM, Model Armor via await)."""
    started = time.perf_counter()
    cm = _langfuse_span(source, payload)
    span = cm.__enter__() if cm is not None else None
    try:
        try:
            verdict = await fn()
        except Exception as exc:
            logger.warning("Guardrail %s falhou: %s", source, exc)
            verdict = unavailable_verdict(source, exc)
        verdict.latency_ms = (time.perf_counter() - started) * 1000.0
        _finish(span, verdict)
        return verdict
    finally:
        if cm is not None:
            cm.__exit__(None, None, None)


def as_mapping(state: Any) -> dict[str, Any]:
    """
    Converte o estado (TypedDict ou Pydantic) em dict mutável.

    Usado pelos nós guardados que precisam entregar um payload ajustado aos nós
    originais de `src/nodes.py` sem alterá-los.
    """
    if isinstance(state, dict):
        return dict(state)
    dump = getattr(state, "model_dump", None)
    if callable(dump):
        return dump()
    return dict(vars(state))


__all__ = [
    "FailureMode",
    "GuardAction",
    "Verdict",
    "allow",
    "as_mapping",
    "failure_mode",
    "guardrails_enabled",
    "traced_guardrail",
    "traced_guardrail_async",
    "unavailable_verdict",
    "vertex_backend_active",
]

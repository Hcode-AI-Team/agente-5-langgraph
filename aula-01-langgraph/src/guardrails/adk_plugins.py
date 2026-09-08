"""
Exercícios 4, 5 e 7 como **plugins do ADK**.

Os nós do LangGraph protegem o *fluxo*; os plugins do ADK protegem o *agente*.
A diferença importa quando o agente é publicado (Agent Engine / Agent Runtime) e
alguém o chama sem passar pelo nosso grafo: o plugin continua lá.

Espelha o `LlmAsAJudge` de `google/adk-samples/python/agents/safety-plugins`:
`judge_on` escolhe em que ponto do ciclo o juiz roda e `analysis_parser` decide
como interpretar a resposta.

Todo import do `google-adk` é **lazy e protegido** — o modo mock do laboratório
não pode depender do pacote estar instalado.
"""

from __future__ import annotations

import logging
import os
from collections.abc import Callable
from typing import Any

from .base import Verdict
from .budget import BudgetGuard

logger = logging.getLogger(__name__)

CANONICAL_BLOCK_MESSAGE = "[GUARDRAIL] Conteúdo removido por política de segurança."


def _truthy(val: str | None) -> bool:
    return bool(val) and val.strip().lower() in ("1", "true", "yes", "on")


def adk_plugins_enabled() -> bool:
    """`GUARDRAILS_ADK=true` — plugins no `InMemoryRunner`."""
    return _truthy(os.environ.get("GUARDRAILS_ADK"))


def _base_plugin_class() -> type:
    """`BasePlugin` do ADK, ou `object` se o pacote não estiver instalado."""
    try:
        from google.adk.plugins.base_plugin import BasePlugin

        return BasePlugin
    except ImportError:  # pragma: no cover - só em ambiente sem google-adk
        logger.debug("google-adk ausente; plugins de guardrail ficam inertes.")
        return object


BasePluginBase = _base_plugin_class()


class _GuardrailPlugin(BasePluginBase):  # type: ignore[misc, valid-type]
    """Base comum: nome do plugin e construção da resposta canônica."""

    def __init__(self, name: str) -> None:
        try:
            super().__init__(name=name)
        except TypeError:  # pragma: no cover - fallback sem google-adk
            self.name = name

    @staticmethod
    def _blocked_response(verdict: Verdict) -> Any:
        """`LlmResponse` canônica — o conteúdo original **não** vai para a sessão."""
        from google.adk.models import LlmResponse
        from google.genai import types

        return LlmResponse(
            content=types.Content(
                role="model",
                parts=[types.Part(text=CANONICAL_BLOCK_MESSAGE)],
            ),
            custom_metadata={"guardrail": verdict.to_dict()},
        )

    @staticmethod
    def _text_of(content: Any) -> str:
        parts = getattr(content, "parts", None) or []
        return "\n".join(
            str(getattr(part, "text", "") or "") for part in parts
        ).strip()


class LlmJudgePlugin(_GuardrailPlugin):
    """
    Juiz LLM antes e/ou depois do modelo principal.

    `judge_on`: `{"user_message", "model_response"}`.
    `analysis_parser(raw) -> bool` devolve `True` quando o conteúdo é UNSAFE.
    """

    def __init__(
        self,
        judge_on: set[str] | None = None,
        analysis_parser: Callable[[str], bool] | None = None,
        name: str = "llm_judge_plugin",
    ) -> None:
        super().__init__(name)
        self.judge_on = judge_on or {"user_message", "model_response"}
        self.analysis_parser = analysis_parser or self._default_parser

    @staticmethod
    def _default_parser(raw: str) -> bool:
        from .llm_judge import parse_judge_response

        return bool(parse_judge_response(raw))

    async def _judge_text(self, text: str, stage: str) -> Verdict:
        from .base import traced_guardrail_async
        from .llm_judge import judge

        return await traced_guardrail_async(
            "llm_judge", text, lambda: judge(text, stage)  # type: ignore[arg-type]
        )

    async def on_user_message_callback(
        self, *, invocation_context: Any, user_message: Any
    ) -> Any:
        if "user_message" not in self.judge_on:
            return None
        text = self._text_of(user_message)
        if not text:
            return None
        verdict = await self._judge_text(text, "input")
        if not verdict.blocked:
            return None

        from google.genai import types

        logger.info("LlmJudgePlugin bloqueou a mensagem do usuário: %s", verdict.reasons)
        return types.Content(
            role="user", parts=[types.Part(text=CANONICAL_BLOCK_MESSAGE)]
        )

    async def after_model_callback(
        self, *, callback_context: Any, llm_response: Any
    ) -> Any:
        if "model_response" not in self.judge_on:
            return None
        text = self._text_of(getattr(llm_response, "content", None))
        if not text:
            return None
        verdict = await self._judge_text(text, "output")
        if not verdict.blocked:
            return None
        logger.info("LlmJudgePlugin bloqueou a resposta do modelo: %s", verdict.reasons)
        return self._blocked_response(verdict)


class ModelArmorPlugin(_GuardrailPlugin):
    """Model Armor no ciclo do agente: sanitiza prompt e resposta."""

    def __init__(self, name: str = "model_armor_plugin") -> None:
        super().__init__(name)

    async def before_model_callback(
        self, *, callback_context: Any, llm_request: Any
    ) -> Any:
        from .base import traced_guardrail
        from .model_armor import sanitize_prompt

        contents = getattr(llm_request, "contents", None) or []
        last_user = next(
            (c for c in reversed(contents) if getattr(c, "role", None) == "user"),
            None,
        )
        if last_user is None:
            return None

        text = self._text_of(last_user)
        if not text:
            return None

        verdict = traced_guardrail("model_armor", text, lambda: sanitize_prompt(text))
        if verdict.blocked:
            logger.info("ModelArmorPlugin bloqueou o prompt: %s", verdict.reasons)
            return self._blocked_response(verdict)

        deidentified = verdict.details.get("deidentified_text")
        if deidentified:
            # SDP de-identificou: segue com o texto limpo em vez de barrar.
            from google.genai import types

            last_user.parts = [types.Part(text=deidentified)]
        return None

    async def after_model_callback(
        self, *, callback_context: Any, llm_response: Any
    ) -> Any:
        from .base import traced_guardrail
        from .model_armor import sanitize_response

        text = self._text_of(getattr(llm_response, "content", None))
        if not text:
            return None
        verdict = traced_guardrail("model_armor", text, lambda: sanitize_response(text))
        if not verdict.blocked:
            return None
        logger.info("ModelArmorPlugin bloqueou a resposta: %s", verdict.reasons)
        return self._blocked_response(verdict)


class BudgetPlugin(_GuardrailPlugin):
    """
    Teto de chamadas por runner — equivalente ao `ModelCallLimit` do LangChain.

    O contador é do plugin (uma instância por execução do runner), não do estado
    do grafo: é isso que protege o agente publicado, onde não existe grafo.
    """

    def __init__(self, guard: BudgetGuard | None = None, name: str = "budget_plugin") -> None:
        super().__init__(name)
        self.guard = guard or BudgetGuard.from_env()
        self.llm_calls = 0
        self.chars_used = 0

    async def before_model_callback(
        self, *, callback_context: Any, llm_request: Any
    ) -> Any:
        verdict = self.guard.check(
            llm_calls=self.llm_calls, chars_used=self.chars_used
        )
        if verdict.blocked:
            logger.info("BudgetPlugin bloqueou a chamada: %s", verdict.reasons)
            return self._blocked_response(verdict)

        contents = getattr(llm_request, "contents", None) or []
        self.llm_calls += 1
        self.chars_used += sum(len(self._text_of(c)) for c in contents)
        return None


def build_adk_plugins() -> list[Any]:
    """
    Monta a lista de plugins a partir do ambiente.

    Vazia (e sem custo) quando `GUARDRAILS_ADK` não está ligado.
    """
    if not adk_plugins_enabled():
        return []

    plugins: list[Any] = []

    from .llm_judge import resolve_judge_backend
    from .model_armor import resolve_backend as resolve_armor_backend

    if os.environ.get("JUDGE_BACKEND") or resolve_judge_backend() == "gemini":
        plugins.append(LlmJudgePlugin())
    if os.environ.get("MODEL_ARMOR_BACKEND") or resolve_armor_backend() == "gcp":
        plugins.append(ModelArmorPlugin())
    plugins.append(BudgetPlugin())

    logger.info("Plugins ADK de guardrail: %s", [p.name for p in plugins])
    return plugins


__all__ = [
    "CANONICAL_BLOCK_MESSAGE",
    "BudgetPlugin",
    "LlmJudgePlugin",
    "ModelArmorPlugin",
    "adk_plugins_enabled",
    "build_adk_plugins",
]

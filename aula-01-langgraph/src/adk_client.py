"""
Invocação do Gemini via **Google ADK** (`LlmAgent` + `InMemoryRunner`).

Backends suportados (ver `llm_config.py`):
- **Vertex AI** — ADC (`gcloud auth application-default login`) + `GOOGLE_CLOUD_*`
- **Google AI Studio** — `GOOGLE_API_KEY` + `GOOGLE_GENAI_USE_VERTEXAI=FALSE`
- **Mock** — sem credenciais; respostas determinísticas para o laboratório

Documentação: https://google.github.io/adk-docs/agents/models/google-gemini/
"""

from __future__ import annotations

import logging
import os
import uuid

from .llm_config import (
    google_env_for_backend,
    mock_llm_response,
    resolve_llm_backend,
)

logger = logging.getLogger(__name__)


def _fallback_mock_on_invalid_api_key() -> bool:
    """Se false, propaga o erro da API (útil para depurar). Padrão: true (laboratório)."""
    v = (os.environ.get("GEMINI_FALLBACK_MOCK_ON_INVALID_API_KEY") or "true").strip().lower()
    return v not in ("0", "false", "no", "off")


def _is_invalid_google_api_key_error(exc: BaseException) -> bool:
    text = str(exc).upper()
    return (
        "API_KEY_INVALID" in text
        or "API KEY NOT VALID" in text
        or ("INVALID_ARGUMENT" in text and "API KEY" in text)
    )


class ModelArmorBlocked(RuntimeError):
    """
    Geração bloqueada pelo Vertex (Aula 2, Exercício 5).

    `block_reason == "MODEL_ARMOR"` vem da variante inline; um bloqueio sem
    nenhuma configuração no agente vem das **floor settings** do projeto.
    """

    def __init__(self, block_reason: str, block_reason_message: str | None = None):
        super().__init__(
            f"Geração bloqueada pelo Vertex: blockReason={block_reason} "
            f"({block_reason_message or 'sem mensagem'})"
        )
        self.block_reason = block_reason
        self.block_reason_message = block_reason_message


def _extract_block_reason(event: object) -> tuple[str | None, str | None]:
    """Procura `promptFeedback.blockReason` / `finish_reason` no evento do ADK."""
    for holder in (event, getattr(event, "llm_response", None)):
        if holder is None:
            continue
        feedback = getattr(holder, "prompt_feedback", None)
        reason = getattr(feedback, "block_reason", None)
        if reason:
            return (
                getattr(reason, "name", str(reason)),
                getattr(feedback, "block_reason_message", None),
            )
        error_code = getattr(holder, "error_code", None)
        if error_code and "ARMOR" in str(error_code).upper():
            return str(error_code), getattr(holder, "error_message", None)
    return (None, None)


def _maybe_model_armor_inline_config() -> object | None:
    """`GenerateContentConfig` com o template do Model Armor, se habilitado."""
    try:
        from .guardrails.model_armor import inline_config

        return inline_config()
    except Exception as exc:  # pragma: no cover - configuração do ambiente
        logger.warning("Model Armor inline indisponível: %s", exc)
        return None


def _maybe_adk_plugins() -> list[object] | None:
    """Plugins de guardrail do ADK (`GUARDRAILS_ADK=true`), com import protegido."""
    try:
        from .guardrails.adk_plugins import build_adk_plugins

        plugins = build_adk_plugins()
    except ImportError as exc:  # pragma: no cover - ambiente sem google-adk
        logger.warning("Plugins ADK de guardrail indisponíveis: %s", exc)
        return None
    return plugins or None


async def _run_adk_llm_real(
    *,
    user_prompt: str,
    instruction: str,
    agent_name: str,
    model: str | None = None,
) -> str:
    """Chamada real ao ADK (Vertex ou AI Studio), com `google-genai` já configurado via env."""
    try:
        from google.adk.agents import LlmAgent
        from google.adk.runners import InMemoryRunner
        from google.genai import types
    except ImportError as e:  # pragma: no cover
        raise ImportError(
            "Instale as dependências da aula: pip install -r requirements.txt "
            "(pacote `google-adk`)."
        ) from e

    resolved_model = model or os.environ.get("GEMINI_MODEL", "gemini-2.5-flash")
    app_name = "risk_committee_lab"

    agent_kwargs: dict[str, object] = {
        "model": resolved_model,
        "name": agent_name,
        "instruction": instruction,
    }

    # Aula 2, Exercício 5 (variante zero-código): template do Model Armor na
    # própria chamada `generateContent`, sem código de sanitização.
    generate_config = _maybe_model_armor_inline_config()
    if generate_config is not None:
        agent_kwargs["generate_content_config"] = generate_config

    agent = LlmAgent(**agent_kwargs)  # type: ignore[arg-type]
    runner = InMemoryRunner(
        agent=agent, app_name=app_name, plugins=_maybe_adk_plugins()
    )
    session_id = str(uuid.uuid4())
    user_id = "senior_engineer"

    await runner.session_service.create_session(
        app_name=app_name,
        user_id=user_id,
        session_id=session_id,
    )

    message = types.Content(role="user", parts=[types.Part(text=user_prompt)])
    chunks: list[str] = []
    block_reason: str | None = None
    block_message: str | None = None

    try:
        async for event in runner.run_async(
            user_id=user_id,
            session_id=session_id,
            new_message=message,
        ):
            reason, reason_message = _extract_block_reason(event)
            if reason:
                block_reason, block_message = reason, reason_message
            if event.is_final_response() and event.content and event.content.parts:
                for part in event.content.parts:
                    text = getattr(part, "text", None)
                    if text:
                        chunks.append(text)
    finally:
        await runner.close()

    result = "".join(chunks).strip()
    if not result:
        if block_reason:
            # Aula 2: resposta vazia + blockReason é veredito de guardrail, não
            # "o ADK falhou". `MODEL_ARMOR` = inline; sem isso = floor settings.
            raise ModelArmorBlocked(block_reason, block_message)
        logger.warning("ADK retornou resposta vazia; verifique modelo, quota e credenciais.")
    return result


async def run_adk_llm(
    *,
    user_prompt: str,
    instruction: str,
    agent_name: str,
    model: str | None = None,
) -> str:
    """
    Executa um turno com o LLM (Vertex, AI Studio ou mock).

    A seleção é automática; use `GEMINI_BACKEND` para forçar `vertex`, `ai_studio` ou `mock`.
    """
    backend = resolve_llm_backend()

    if backend == "mock":
        return mock_llm_response(agent_name=agent_name, user_prompt=user_prompt)

    with google_env_for_backend(backend):
        try:
            return await _run_adk_llm_real(
                user_prompt=user_prompt,
                instruction=instruction,
                agent_name=agent_name,
                model=model,
            )
        except Exception as exc:
            if (
                backend == "ai_studio"
                and _fallback_mock_on_invalid_api_key()
                and _is_invalid_google_api_key_error(exc)
            ):
                logger.warning(
                    "GOOGLE_API_KEY rejeitada pela API (inválida, revogada ou sem "
                    "Generative Language API habilitada). Continuando com MOCK. "
                    "Gere outra chave em https://aistudio.google.com/app/apikey — "
                    "sem aspas no .env. Para falhar em vez de mock: "
                    "GEMINI_FALLBACK_MOCK_ON_INVALID_API_KEY=false"
                )
                return mock_llm_response(
                    agent_name=agent_name, user_prompt=user_prompt
                )
            raise

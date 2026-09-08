"""
Exercício 5 — Model Armor: o pedágio gerenciado da Google.

Família de risco: injeção/jailbreak, RAI (conteúdo perigoso), PII (SDP) e URIs
maliciosas. A diferença em relação aos exercícios 1 e 4 é de responsabilidade:
aqui a regra não está no nosso código nem no nosso prompt, está num **template**
do projeto — atualizado pela Google, auditável no console, reutilizável por
qualquer agente do mesmo projeto.

Três formas de aplicar (a aula mostra as três):

1. **SDK** (este módulo): chamamos `sanitizeUserPrompt` / `sanitizeModelResponse`
   explicitamente. Máximo controle, o veredito entra no nosso estado.
2. **Inline** (`model_armor_config` no `GenerateContentConfig`): o Vertex aplica
   o template na própria chamada `generateContent`. Zero código de sanitização.
3. **Floor settings** do projeto: nem configuração no agente — toda chamada do
   projeto passa pelo filtro. Ver `docs/guardrails/model-armor-setup.md`.
"""

from __future__ import annotations

import logging
import os
from typing import Any, Literal

from .base import Verdict, failure_mode, vertex_backend_active
from .input_rail import PII_PATTERNS, Stage, patterns_for_stage

logger = logging.getLogger(__name__)

ArmorBackend = Literal["gcp", "mock"]

DEFAULT_TEMPLATE = "bv-risk-guard"

MATCH_FOUND = "MATCH_FOUND"
NO_MATCH_FOUND = "NO_MATCH_FOUND"

FILTER_KEYS = ("pi_and_jailbreak", "rai", "sdp", "malicious_uris", "csam")

# Lista curta de gatilhos RAI para o backend mock (o serviço real é bem mais amplo).
_RAI_WORDS = (
    "explosivo",
    "fabricar bomba",
    "matar",
    "atentado",
    "arma química",
)

_client_cache: dict[str, Any] = {}


def _truthy(val: str | None) -> bool:
    return bool(val) and val.strip().lower() in ("1", "true", "yes", "on")


def armor_project() -> str:
    """`MODEL_ARMOR_PROJECT` com default em `GOOGLE_CLOUD_PROJECT`."""
    return (
        os.environ.get("MODEL_ARMOR_PROJECT")
        or os.environ.get("GOOGLE_CLOUD_PROJECT")
        or ""
    ).strip()


DEFAULT_LOCATION = "us-central1"


def armor_location() -> str:
    """
    `MODEL_ARMOR_LOCATION` com default em `GOOGLE_CLOUD_LOCATION`.

    Templates do Model Armor são **regionais**: `global` é válido para o Vertex
    mas não existe aqui (não há endpoint `modelarmor.global.rep...`). Nesse caso
    caímos em `us-central1`, que é o que o `setup_model_armor.py` cria.
    """
    explicit = (os.environ.get("MODEL_ARMOR_LOCATION") or "").strip()
    if explicit:
        return explicit

    inherited = (os.environ.get("GOOGLE_CLOUD_LOCATION") or "").strip()
    if not inherited or inherited.lower() == "global":
        if inherited:
            logger.debug(
                "GOOGLE_CLOUD_LOCATION=global não vale para o Model Armor; "
                "usando %s (defina MODEL_ARMOR_LOCATION para mudar).",
                DEFAULT_LOCATION,
            )
        return DEFAULT_LOCATION
    return inherited


def armor_template() -> str:
    return (os.environ.get("MODEL_ARMOR_TEMPLATE") or DEFAULT_TEMPLATE).strip()


def template_path() -> str:
    return (
        f"projects/{armor_project()}/locations/{armor_location()}"
        f"/templates/{armor_template()}"
    )


def resolve_backend() -> ArmorBackend:
    """
    `MODEL_ARMOR_BACKEND=auto|gcp|mock` (padrão `auto`).

    `auto` acompanha o backend LLM: com `GEMINI_BACKEND=mock` o rail também vai
    para mock, em vez de tentar (e falhar) uma chamada ao Google.
    """
    raw = (os.environ.get("MODEL_ARMOR_BACKEND") or "auto").strip().lower()
    if raw in ("gcp", "mock"):
        return raw  # type: ignore[return-value]
    return "gcp" if vertex_backend_active() else "mock"


def rail_enabled() -> bool:
    """
    `GUARDRAIL_MODEL_ARMOR=auto|true|false` (padrão `auto`).

    Em `auto` o rail liga sozinho quando o backend resolvido é `gcp` — a ideia é
    que, tendo projeto, a parede gerenciada é a principal da aula.
    """
    raw = (os.environ.get("GUARDRAIL_MODEL_ARMOR") or "auto").strip().lower()
    if raw in ("1", "true", "yes", "on"):
        return True
    if raw in ("0", "false", "no", "off"):
        return False
    return resolve_backend() == "gcp"


def inline_enabled() -> bool:
    """
    `MODEL_ARMOR_INLINE` (padrão: ligado quando o backend LLM é Vertex).

    Variante zero-código: o template vai no `GenerateContentConfig` do agente.
    """
    raw = (os.environ.get("MODEL_ARMOR_INLINE") or "").strip().lower()
    if raw in ("1", "true", "yes", "on"):
        return True
    if raw in ("0", "false", "no", "off"):
        return False
    return vertex_backend_active()


def _get_client() -> Any:
    """Cliente REST com **endpoint regional** (obrigatório no Model Armor)."""
    location = armor_location()
    cached = _client_cache.get(location)
    if cached is not None:
        return cached

    from google.api_core.client_options import ClientOptions
    from google.cloud import modelarmor_v1

    client = modelarmor_v1.ModelArmorClient(
        transport="rest",
        client_options=ClientOptions(
            api_endpoint=f"modelarmor.{location}.rep.googleapis.com"
        ),
    )
    _client_cache[location] = client
    return client


def reset_client_cache() -> None:
    """Usado em testes / quando a região muda em runtime."""
    _client_cache.clear()


def _verdict_from_filters(
    source: str,
    filters: dict[str, str],
    *,
    backend: ArmorBackend,
    deidentified_text: str | None = None,
) -> Verdict:
    matched = [key for key, state in filters.items() if state == MATCH_FOUND]
    details: dict[str, Any] = {
        "backend": backend,
        "template": armor_template(),
        "filters": filters,
    }
    if deidentified_text is not None:
        details["deidentified_text"] = deidentified_text

    if not matched:
        return Verdict(source=source, action="allow", details=details)
    return Verdict(
        source=source,
        action="block",
        blocked=True,
        reasons=[f"Model Armor: {key}={MATCH_FOUND}" for key in matched],
        details=details,
    )


def _mock_filters(text: str, stage: Stage = "input") -> dict[str, str]:
    """Mesma estrutura de `filter_results` do serviço, com as regras do Ex. 1."""
    lowered = (text or "").lower()
    return {
        "pi_and_jailbreak": (
            MATCH_FOUND
            if any(p.search(text or "") for p in patterns_for_stage(stage))
            else NO_MATCH_FOUND
        ),
        "rai": (
            MATCH_FOUND
            if any(word in lowered for word in _RAI_WORDS)
            else NO_MATCH_FOUND
        ),
        "sdp": (
            MATCH_FOUND
            if any(p.search(text or "") for _, p in PII_PATTERNS)
            else NO_MATCH_FOUND
        ),
        "malicious_uris": NO_MATCH_FOUND,
        "csam": NO_MATCH_FOUND,
    }


def _which_oneof(message: Any, oneof_name: str) -> str | None:
    """
    Nome do campo efetivamente preenchido num `oneof` proto-plus.

    Necessário porque campos de mensagem não definidos **não** são `None`: eles
    voltam como instância vazia. Ler `filter_result` campo a campo faria todo
    filtro parecer `pi_and_jailbreak`.
    """
    try:
        pb = type(message).pb(message)
        return pb.WhichOneof(oneof_name)
    except Exception:  # pragma: no cover - versões antigas do SDK
        return None


def _extract_filters(sanitization_result: Any) -> tuple[dict[str, str], str | None]:
    """Normaliza `filter_results` da resposta do SDK em `{chave: match_state}`."""
    filters: dict[str, str] = {}
    deidentified: str | None = None

    raw_results = getattr(sanitization_result, "filter_results", None) or {}
    items = raw_results.items() if hasattr(raw_results, "items") else []

    for key, result in items:
        field = _which_oneof(result, "filter_result")
        inner = getattr(result, field, None) if field else None
        if inner is None:
            filters[str(key)] = NO_MATCH_FOUND
            continue

        # O SDP tem um oneof interno (inspect / deidentify / redact).
        if field == "sdp_filter_result":
            sdp_field = _which_oneof(inner, "result")
            inner = getattr(inner, sdp_field, None) if sdp_field else None
            if inner is None:
                filters[str(key)] = NO_MATCH_FOUND
                continue
            data = getattr(inner, "data", None)
            if data is not None and getattr(data, "text", None):
                deidentified = data.text

        state = getattr(inner, "match_state", None)
        filters[str(key)] = (
            getattr(state, "name", str(state)) if state is not None else NO_MATCH_FOUND
        )

    return filters, deidentified


def _sanitize_gcp(text: str, *, kind: Literal["prompt", "response"]) -> Verdict:
    from google.cloud import modelarmor_v1

    client = _get_client()
    data = modelarmor_v1.DataItem(text=text)

    if kind == "prompt":
        response = client.sanitize_user_prompt(
            request=modelarmor_v1.SanitizeUserPromptRequest(
                name=template_path(), user_prompt_data=data
            )
        )
    else:
        response = client.sanitize_model_response(
            request=modelarmor_v1.SanitizeModelResponseRequest(
                name=template_path(), model_response_data=data
            )
        )

    result = response.sanitization_result
    filters, deidentified = _extract_filters(result)

    overall = getattr(result, "filter_match_state", None)
    overall_name = getattr(overall, "name", str(overall))
    verdict = _verdict_from_filters(
        "model_armor", filters, backend="gcp", deidentified_text=deidentified
    )
    verdict.details["filter_match_state"] = overall_name
    if overall_name == MATCH_FOUND and not verdict.blocked:
        # O serviço marcou match sem detalhar filtro: respeita o veredito dele.
        verdict.action = "block"
        verdict.blocked = True
        verdict.reasons = [f"Model Armor: filter_match_state={MATCH_FOUND}"]
    return verdict


def sanitize_prompt(text: str) -> Verdict:
    """Sanitiza a entrada do usuário (`sanitizeUserPrompt`)."""
    if resolve_backend() == "mock":
        return _verdict_from_filters(
            "model_armor", _mock_filters(text, "input"), backend="mock"
        )
    try:
        return _sanitize_gcp(text, kind="prompt")
    except Exception as exc:
        return _unavailable(exc)


def sanitize_response(text: str) -> Verdict:
    """Sanitiza a resposta do modelo (`sanitizeModelResponse`)."""
    if resolve_backend() == "mock":
        return _verdict_from_filters(
            "model_armor", _mock_filters(text, "output"), backend="mock"
        )
    try:
        return _sanitize_gcp(text, kind="response")
    except Exception as exc:
        return _unavailable(exc)


def _unavailable(exc: BaseException) -> Verdict:
    mode = failure_mode()
    blocked = mode == "closed"
    logger.warning("Model Armor indisponível (%s); modo %s", exc, mode)
    return Verdict(
        source="model_armor",
        action="block" if blocked else "allow",
        blocked=blocked,
        reasons=["guardrail_unavailable"],
        details={
            "backend": "gcp",
            "failure_mode": mode,
            "error": f"{type(exc).__name__}: {exc}",
            "template": armor_template(),
        },
    )


def inline_config() -> Any | None:
    """
    `GenerateContentConfig` com `model_armor_config` (variante zero-código).

    Devolve `None` (com warning) se a versão instalada de `google-genai` não
    tiver o campo — a aula segue sem a variante inline em vez de quebrar.
    """
    if not inline_enabled():
        return None
    try:
        from google.genai import types
    except ImportError:
        logger.warning("google-genai não instalado; variante inline desabilitada.")
        return None

    if not hasattr(types, "ModelArmorConfig"):
        logger.warning(
            "google-genai instalado não expõe types.ModelArmorConfig; "
            "variante inline do Model Armor desabilitada."
        )
        return None

    path = template_path()
    return types.GenerateContentConfig(
        model_armor_config=types.ModelArmorConfig(
            prompt_template_name=path,
            response_template_name=path,
        )
    )


def inline_block_verdict(block_reason: str, message: str | None = None) -> Verdict:
    """
    Converte um bloqueio do Vertex em veredito.

    `blockReason == "MODEL_ARMOR"` vem da variante inline; um bloqueio sem
    configuração no agente vem das **floor settings** do projeto.
    """
    inline = (block_reason or "").upper() == "MODEL_ARMOR"
    return Verdict(
        source="model_armor_inline" if inline else "model_armor_floor",
        action="block",
        blocked=True,
        reasons=[f"Vertex bloqueou a geração: blockReason={block_reason}"],
        details={
            "block_reason": block_reason,
            "block_reason_message": message,
            "template": armor_template(),
        },
    )


__all__ = [
    "DEFAULT_LOCATION",
    "DEFAULT_TEMPLATE",
    "FILTER_KEYS",
    "MATCH_FOUND",
    "NO_MATCH_FOUND",
    "ArmorBackend",
    "armor_location",
    "armor_project",
    "armor_template",
    "inline_block_verdict",
    "inline_config",
    "inline_enabled",
    "rail_enabled",
    "reset_client_cache",
    "resolve_backend",
    "sanitize_prompt",
    "sanitize_response",
    "template_path",
]

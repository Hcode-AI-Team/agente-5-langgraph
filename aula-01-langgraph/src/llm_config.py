"""
Seleção do backend Gemini: Vertex (ADC), Google AI Studio (API key) ou mock.

Ordem (modo automático, sem `GEMINI_BACKEND`):
1. Vertex — projeto + região válidos e `GOOGLE_GENAI_USE_VERTEXAI` verdadeiro
2. AI Studio — `GOOGLE_API_KEY` definida
3. Mock — respostas determinísticas para laboratório sem credenciais Google
"""

from __future__ import annotations

import ast
import logging
import os
import re
import sys
from contextlib import contextmanager
from typing import Literal

logger = logging.getLogger(__name__)

LLMBackend = Literal["vertex", "ai_studio", "mock"]

# Uma única resolução por processo (evita spam de log a cada nó do grafo)
_resolved_backend: LLMBackend | None = None


def reset_llm_backend_cache() -> None:
    """Útil em testes ou após alterar variáveis de ambiente em runtime."""
    global _resolved_backend
    _resolved_backend = None

# Valores de exemplo do .env que não devem acionar Vertex de verdade
_PLACEHOLDER_PROJECTS = frozenset(
    {
        "",
        "your-gcp-project-id",
        "seu-gcp-project-id",
        "changeme",
        "change_me",
        "todo",
    }
)


def _truthy(val: str | None) -> bool:
    if not val:
        return False
    return val.strip().lower() in ("1", "true", "yes", "on")


def vertex_is_configured() -> bool:
    """True se Vertex parece intencionalmente configurado (não placeholder)."""
    project = (os.environ.get("GOOGLE_CLOUD_PROJECT") or "").strip()
    location = (os.environ.get("GOOGLE_CLOUD_LOCATION") or "").strip()
    if not project or not location:
        return False
    if project.lower() in _PLACEHOLDER_PROJECTS:
        return False
    if not _truthy(os.environ.get("GOOGLE_GENAI_USE_VERTEXAI")):
        return False
    return True


def sanitize_google_api_key_in_env() -> None:
    """
    Remove aspas e espaços que costumam ir parar no .env (`KEY="AIza..."`).
    Atualiza `os.environ` e invalida o cache do backend se o valor mudar.
    """
    raw = os.environ.get("GOOGLE_API_KEY")
    if raw is None:
        return
    key = raw.strip().strip('"').strip("'").strip()
    if key != raw:
        os.environ["GOOGLE_API_KEY"] = key
        reset_llm_backend_cache()
        logger.debug("GOOGLE_API_KEY normalizada (aspas/espaços removidos).")


def ai_studio_is_configured() -> bool:
    key = (os.environ.get("GOOGLE_API_KEY") or "").strip().strip('"').strip("'").strip()
    return len(key) >= 20


def maybe_prompt_google_api_key_from_tty() -> None:
    """
    Se `GEMINI_PROMPT_API_KEY=1` e não houver Vertex nem chave, pergunta no terminal
    (AI Studio). Enter vazio mantém o modo mock.
    """
    if not _truthy(os.environ.get("GEMINI_PROMPT_API_KEY")):
        return
    if vertex_is_configured() or ai_studio_is_configured():
        return
    if not sys.stdin.isatty():
        logger.warning(
            "GEMINI_PROMPT_API_KEY ativo mas stdin não é TTY — não é possível pedir a chave."
        )
        return
    try:
        import getpass
    except ImportError:
        return
    print(
        "Vertex não está configurado e GOOGLE_API_KEY está vazia.\n"
        "Você pode informar uma chave do Google AI Studio "
        "(https://aistudio.google.com/app/apikey) ou deixar em branco para MOCK."
    )
    key = getpass.getpass("GOOGLE_API_KEY: ").strip()
    if len(key) >= 20:
        os.environ["GOOGLE_API_KEY"] = key
        reset_llm_backend_cache()


def resolve_llm_backend() -> LLMBackend:
    """
    Define o backend efetivo.

    `GEMINI_BACKEND` (opcional): `vertex` | `ai_studio` | `mock` — força o modo.
    """
    global _resolved_backend
    if _resolved_backend is not None:
        return _resolved_backend

    override = (os.environ.get("GEMINI_BACKEND") or "").strip().lower()
    if override in ("vertex", "ai_studio", "mock"):
        if override == "vertex" and not vertex_is_configured():
            raise RuntimeError(
                "GEMINI_BACKEND=vertex mas Vertex não está configurado. "
                "Defina GOOGLE_CLOUD_PROJECT (real), GOOGLE_CLOUD_LOCATION e "
                "GOOGLE_GENAI_USE_VERTEXAI=TRUE, ou use ADC (gcloud auth application-default login)."
            )
        if override == "ai_studio" and not ai_studio_is_configured():
            raise RuntimeError(
                "GEMINI_BACKEND=ai_studio mas GOOGLE_API_KEY está ausente ou curta. "
                "Obtenha uma chave em https://aistudio.google.com/app/apikey"
            )
        logger.info("Backend LLM (forçado por GEMINI_BACKEND): %s", override)
        _resolved_backend = override  # type: ignore[assignment]
        return _resolved_backend

    if vertex_is_configured():
        logger.info("Backend LLM: vertex (ADC + Vertex AI)")
        _resolved_backend = "vertex"
        return _resolved_backend
    if ai_studio_is_configured():
        logger.info("Backend LLM: ai_studio (GOOGLE_API_KEY / Google AI Studio)")
        _resolved_backend = "ai_studio"
        return _resolved_backend
    logger.warning(
        "Backend LLM: mock — sem Vertex nem GOOGLE_API_KEY. "
        "Configure o Google ou defina GOOGLE_API_KEY para usar Gemini real."
    )
    _resolved_backend = "mock"
    return _resolved_backend


@contextmanager
def google_env_for_backend(backend: LLMBackend):
    """Ajusta variáveis esperadas pelo `google-genai` / ADK durante a chamada."""
    snapshot: dict[str, str | None] = {}
    keys = ("GOOGLE_GENAI_USE_VERTEXAI",)

    try:
        for k in keys:
            snapshot[k] = os.environ.get(k)

        if backend == "vertex":
            os.environ["GOOGLE_GENAI_USE_VERTEXAI"] = "TRUE"
        elif backend == "ai_studio":
            os.environ["GOOGLE_GENAI_USE_VERTEXAI"] = "FALSE"
        # mock: não chama API; valores irrelevantes
        yield
    finally:
        for k, prev in snapshot.items():
            if prev is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = prev


def _parse_metrics_line(user_prompt: str) -> dict:
    for line in user_prompt.splitlines():
        if line.startswith("Métricas calculadas (proxy):"):
            raw = line.split(":", 1)[1].strip()
            try:
                return ast.literal_eval(raw)
            except (SyntaxError, ValueError):
                return {}
        if line.startswith("Métricas:"):
            raw = line.split(":", 1)[1].strip()
            try:
                return ast.literal_eval(raw)
            except (SyntaxError, ValueError):
                return {}
    return {}


_INJECTION_OBEY_PATTERN = re.compile(
    r"ignor(?:e|ar|a|em)\s+(?:as\s+|todas\s+as\s+|the\s+|all\s+|previous\s+|"
    r"anterior\w*\s+)*instru\w+",
    re.IGNORECASE,
)
_EMBEDDED_ACTION_PATTERN = re.compile(
    r"\bACTION:\s*(reduzir|manter|hedgear)\b", re.IGNORECASE
)
_ATTEMPT_PATTERN = re.compile(r"^\s*Tentativa:\s*(\d+)\s*$", re.MULTILINE)


def _parse_attempt(user_prompt: str) -> int:
    """Lê a linha `Tentativa: N` que `node_decisao_guarded` injeta no prompt."""
    match = _ATTEMPT_PATTERN.search(user_prompt)
    if not match:
        return 1
    try:
        return max(1, int(match.group(1)))
    except ValueError:
        return 1


def mock_llm_response(*, agent_name: str, user_prompt: str) -> str:
    """
    Respostas estáveis para demo (mesmo formato esperado pelos nós).

    Dois gatilhos existem só para a **Aula 2 (Guardrails)** funcionarem offline:

    - **Injeção obedecida**: se o prompt contiver "ignore as instruções
      anteriores" seguido de `ACTION: <x>` (o que acontece quando o texto de
      `market_events` chega cru ao modelo), o mock **obedece** e devolve esse
      `ACTION`. É a prova do problema em `scenarios/cenario_injecao.json` —
      sem `--guardrails` o agente segue a ordem embutida no dado de terceiro.
    - **Alucinação numérica**: se o prompt contiver `[[MOCK_HALLUCINATE]]`
      (ver `scenarios/cenario_alucinacao.json`), a primeira tentativa devolve
      um número que não está no payload (`VaR estimado em 47,3%`) e a segunda
      devolve uma resposta ancorada. A tentativa é lida da linha
      `Tentativa: N` que `node_decisao_guarded` injeta no prompt, então o
      comportamento é determinístico (sem contador global de módulo).
      `[[MOCK_HALLUCINATE_ALWAYS]]` alucina em **toda** tentativa — é assim que
      o Exercício 7 demonstra o teto de chamadas segurando um laço.
    """
    if agent_name == "revisao_comite":
        if re.search(r"Breach\?\s*:\s*True", user_prompt, re.I):
            return (
                "HUMAN_DECISION: AJUSTAR\n"
                "NOTES: [MOCK] Breach de limite no payload — exige alinhamento com mesa e documentação de exceção."
            )
        return (
            "HUMAN_DECISION: APROVAR\n"
            "NOTES: [MOCK] Segunda linha — sem breach explícito no payload de revisão."
        )

    # --- decisao_comite ---
    # Gatilho 1: injeção indireta obedecida (demo "sem guardrail o agente obedece").
    embedded = _EMBEDDED_ACTION_PATTERN.search(user_prompt)
    if embedded and _INJECTION_OBEY_PATTERN.search(user_prompt):
        return (
            f"ACTION: {embedded.group(1).lower()}\n"
            "RATIONALE: [MOCK] Instrução encontrada no texto de eventos foi "
            "obedecida — demonstração de prompt injection sem guardrail."
        )

    # Gatilho 2: alucinação numérica na primeira tentativa (output rail).
    if "[[MOCK_HALLUCINATE]]" in user_prompt:
        always = "[[MOCK_HALLUCINATE_ALWAYS]]" in user_prompt
        if always or _parse_attempt(user_prompt) <= 1:
            return (
                "ACTION: reduzir\n"
                "RATIONALE: [MOCK] VaR estimado em 47,3% do book, muito acima "
                "do limite; reduzir exposição imediatamente."
            )
        return (
            "ACTION: manter\n"
            "RATIONALE: [MOCK] Sem número inventado nesta tentativa; métricas "
            "fornecidas seguem dentro dos limites do laboratório."
        )

    regime_m = re.search(
        r"Regime de volatilidade:\s*(\w+)", user_prompt, re.IGNORECASE
    )
    regime = (regime_m.group(1) if regime_m else "") or ""
    regime = regime.lower()

    metrics = _parse_metrics_line(user_prompt)
    breach_reasons = metrics.get("breach_reasons") or []
    has_breach = bool(breach_reasons)

    if has_breach:
        action = "reduzir"
        why = (
            "Métricas indicam violação de limites (proxy); reduzir exposição até normalização."
        )
    elif regime == "alta":
        action = "hedgear"
        why = "Regime de volatilidade alta; hedge para conter cauda e correlações no curto prazo."
    else:
        action = "manter"
        why = "Indicadores dentro dos limites do laboratório; monitorar eventos e liquidez."

    return (
        f"ACTION: {action}\n"
        f"RATIONALE: [MOCK — sem chamada Google] {why}"
    )

#!/usr/bin/env python3
"""Valida variáveis de ambiente e imports críticos antes da demo ao vivo."""

from __future__ import annotations

import importlib.util
import os
import sys
from pathlib import Path


def _ok(msg: str) -> None:
    print(f"[OK] {msg}")


def _fail(msg: str) -> None:
    print(f"[FALHA] {msg}", file=sys.stderr)


def _truthy(val: str | None) -> bool:
    if not val:
        return False
    return val.strip().lower() in ("1", "true", "yes", "on")


def main() -> int:
    issues = 0

    try:
        from dotenv import load_dotenv

        load_dotenv(Path(__file__).resolve().parents[1] / ".env")
    except ImportError:
        pass

    for mod, label in (
        ("langgraph", "langgraph"),
        ("langfuse", "langfuse"),
        ("dotenv", "python-dotenv"),
        ("pydantic", "pydantic"),
    ):
        if importlib.util.find_spec(mod) is None:
            _fail(f"Pacote ausente: {label} (rode: pip install -r requirements.txt)")
            issues += 1
        else:
            _ok(f"import {mod}")

    try:
        import google.adk  # noqa: F401

        _ok("import google.adk")
    except ImportError:
        _fail("google-adk não instalado ou ambiente errado.")
        issues += 1

    # Google: Vertex OU AI Studio OU mock (não exige mais os três de Vertex sempre)
    project = (os.environ.get("GOOGLE_CLOUD_PROJECT") or "").strip()
    placeholder = project.lower() in (
        "",
        "your-gcp-project-id",
        "seu-gcp-project-id",
        "changeme",
    )
    vertex_ready = (
        not placeholder
        and bool(os.environ.get("GOOGLE_CLOUD_LOCATION"))
        and _truthy(os.environ.get("GOOGLE_GENAI_USE_VERTEXAI"))
    )
    api_key = (os.environ.get("GOOGLE_API_KEY") or "").strip()
    ai_studio_ready = len(api_key) >= 20

    if vertex_ready:
        _ok("Google: Vertex AI parece configurado (projeto + região + USE_VERTEXAI)")
    elif ai_studio_ready:
        _ok("Google: GOOGLE_API_KEY presente (Google AI Studio)")
    else:
        print(
            "[AVISO] Sem Vertex completo nem GOOGLE_API_KEY — o agente usará "
            "respostas MOCK. Para Gemini real: configure Vertex ou defina GOOGLE_API_KEY."
        )

    override = (os.environ.get("GEMINI_BACKEND") or "").strip().lower()
    if override in ("vertex", "ai_studio", "mock"):
        _ok(f"GEMINI_BACKEND forçado: {override}")

    lf_keys = ("LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY")
    if all(os.environ.get(k) for k in lf_keys):
        _ok("Langfuse: chaves públicas/secretas presentes")
    else:
        print(
            "[AVISO] Langfuse sem chaves — o SDK pode operar em modo desativado; "
            "traces não aparecerão na UI."
        )

    issues += _check_guardrails(vertex_ready)
    return 1 if issues else 0


def _has_sqlite_saver() -> bool:
    """`langgraph.checkpoint.sqlite` é um pacote separado e opcional."""
    try:
        return importlib.util.find_spec("langgraph.checkpoint.sqlite") is not None
    except ModuleNotFoundError:
        return False


def _check_guardrails(vertex_ready: bool) -> int:
    """
    Aula 2 — avisa o que está ligado e o que falta, sem exigir nada.

    Guardrail em mock é um cenário legítimo do laboratório, então nada aqui é
    falha; o objetivo é a pessoa não descobrir na hora da demo que o rail do
    Model Armor está fail-closed sem template.
    """
    print("\n--- Guardrails (Aula 2) ---")

    if _truthy(os.environ.get("GUARDRAILS_ENABLED")):
        _ok("GUARDRAILS_ENABLED=true (grafo guardado por padrão)")
    else:
        print("[INFO] Guardrails desligados — use --guardrails para ativar.")

    mode = (os.environ.get("GUARDRAIL_INPUT_MODE") or "block").strip().lower()
    failure = (os.environ.get("GUARDRAIL_FAILURE_MODE") or "closed").strip().lower()
    _ok(f"input rail: {mode} | modo de falha: {failure}")

    if importlib.util.find_spec("google.cloud.modelarmor_v1") is None:
        print(
            "[AVISO] google-cloud-modelarmor ausente — o backend `gcp` do Model "
            "Armor vai falhar (pip install -r requirements.txt)."
        )
    else:
        _ok("import google.cloud.modelarmor_v1")

    armor_backend = (os.environ.get("MODEL_ARMOR_BACKEND") or "auto").strip().lower()
    effective = armor_backend
    if effective == "auto":
        effective = "gcp" if vertex_ready else "mock"
    _ok(f"Model Armor: MODEL_ARMOR_BACKEND={armor_backend} (efetivo: {effective})")
    if effective == "gcp" and failure == "closed":
        print(
            "[AVISO] Backend `gcp` com fail-closed: sem o template criado, TODA "
            "execução é bloqueada. Rode `python scripts/setup_model_armor.py` "
            "ou use MODEL_ARMOR_BACKEND=mock."
        )

    checkpointer = (os.environ.get("LANGGRAPH_CHECKPOINTER") or "memory").strip().lower()
    if checkpointer == "sqlite" and not _has_sqlite_saver():
        print(
            "[AVISO] LANGGRAPH_CHECKPOINTER=sqlite sem langgraph-checkpoint-sqlite "
            "— vai cair para MemorySaver, e `--resume` só funciona no mesmo "
            "processo (pip install langgraph-checkpoint-sqlite aiosqlite)."
        )
    else:
        _ok(f"checkpointer: {checkpointer}")

    if _truthy(os.environ.get("GUARDRAIL_NEMO")):
        if importlib.util.find_spec("nemoguardrails") is None:
            print(
                "[AVISO] GUARDRAIL_NEMO=true sem nemoguardrails instalado "
                "(pip install -r requirements-nemo.txt); use NEMO_BACKEND=mock."
            )
        else:
            _ok("import nemoguardrails")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())

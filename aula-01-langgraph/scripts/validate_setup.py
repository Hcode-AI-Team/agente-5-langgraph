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

    return 1 if issues else 0


if __name__ == "__main__":
    raise SystemExit(main())

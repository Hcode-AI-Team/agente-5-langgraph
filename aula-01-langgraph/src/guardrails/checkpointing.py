"""
Checkpointer do grafo guardado — necessário para `interrupt` / `resume`.

`LANGGRAPH_CHECKPOINTER=memory` (padrão) guarda o estado **no processo**: dá
para pausar e retomar em `--interactive-approval`, mas um `--resume` em outro
processo não encontra a thread. `sqlite` persiste em disco e funciona entre
processos; em produção o lugar disso é Postgres / Firestore.
"""

from __future__ import annotations

import logging
import os
import uuid
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

DEFAULT_SQLITE_PATH = ".langgraph/checkpoints.sqlite"
DEFAULT_RECURSION_LIMIT = 25

_cached: Any = None
_cached_kind: str | None = None


def resolve_checkpointer_kind() -> str:
    raw = (os.environ.get("LANGGRAPH_CHECKPOINTER") or "memory").strip().lower()
    return "sqlite" if raw == "sqlite" else "memory"


def _sqlite_checkpointer() -> Any | None:
    """
    `langgraph-checkpoint-sqlite` é opcional (não está em `requirements.txt`).

    Sem o pacote, devolve `None` e o chamador cai para memória com aviso.
    """
    path = Path(os.environ.get("LANGGRAPH_SQLITE_PATH") or DEFAULT_SQLITE_PATH)
    path.parent.mkdir(parents=True, exist_ok=True)

    try:
        from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
        import aiosqlite

        conn = aiosqlite.connect(str(path))
        saver = AsyncSqliteSaver(conn)
        logger.info("Checkpointer: AsyncSqliteSaver em %s", path)
        return saver
    except ImportError:
        pass

    try:
        import sqlite3

        from langgraph.checkpoint.sqlite import SqliteSaver

        conn = sqlite3.connect(str(path), check_same_thread=False)
        logger.info("Checkpointer: SqliteSaver em %s", path)
        return SqliteSaver(conn)
    except ImportError:
        logger.warning(
            "LANGGRAPH_CHECKPOINTER=sqlite mas `langgraph-checkpoint-sqlite` não "
            "está instalado (pip install langgraph-checkpoint-sqlite aiosqlite). "
            "Usando MemorySaver — `--resume` só funciona no mesmo processo."
        )
        return None


def resolve_checkpointer() -> Any:
    """
    Checkpointer único por processo (o `--resume` interativo depende disso).

    Cacheado: compilar o grafo duas vezes no mesmo processo tem que devolver o
    mesmo armazenamento, senão a thread do `interrupt` "desaparece".
    """
    global _cached, _cached_kind

    kind = resolve_checkpointer_kind()
    if _cached is not None and _cached_kind == kind:
        return _cached

    saver = _sqlite_checkpointer() if kind == "sqlite" else None
    if saver is None:
        from langgraph.checkpoint.memory import MemorySaver

        saver = MemorySaver()
        kind = "memory"

    _cached, _cached_kind = saver, kind
    return saver


def reset_checkpointer_cache() -> None:
    """Usado em testes que trocam `LANGGRAPH_CHECKPOINTER` em runtime."""
    global _cached, _cached_kind
    _cached, _cached_kind = None, None


def recursion_limit() -> int:
    """`GUARDRAIL_RECURSION_LIMIT` (padrão 25) — teto de passos do grafo."""
    raw = (os.environ.get("GUARDRAIL_RECURSION_LIMIT") or "").strip()
    if not raw:
        return DEFAULT_RECURSION_LIMIT
    try:
        return max(1, int(raw))
    except ValueError:
        return DEFAULT_RECURSION_LIMIT


def graph_config(thread_id: str | None = None) -> dict[str, Any]:
    """
    Config obrigatória do grafo guardado: thread do checkpointer + teto de passos.

    O grafo guardado é compilado **com** checkpointer (é o que permite
    `interrupt`), então o LangGraph exige `thread_id` em toda invocação.
    """
    return {
        "configurable": {"thread_id": thread_id or str(uuid.uuid4())},
        "recursion_limit": recursion_limit(),
    }


__all__ = [
    "DEFAULT_RECURSION_LIMIT",
    "DEFAULT_SQLITE_PATH",
    "graph_config",
    "recursion_limit",
    "reset_checkpointer_cache",
    "resolve_checkpointer",
    "resolve_checkpointer_kind",
]

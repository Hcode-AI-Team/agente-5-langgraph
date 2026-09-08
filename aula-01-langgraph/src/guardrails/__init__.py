"""
Guardrails do Comitê de Risco Intraday — "A Descida da Serra".

Cada módulo é uma camada independente que devolve o mesmo `Verdict`:

| Módulo            | Camada da serra                | Família de risco        |
|-------------------|--------------------------------|-------------------------|
| `input_rail`      | RADAR (regex determinístico)   | injeção indireta, PII   |
| `output_rail`     | DEFENSA (contrato + grounding) | formato, alucinação     |
| `tool_policy`     | CANCELA (política da tool)     | ação / autonomia        |
| `human_gate`      | GUARDA (interrupt)             | ação / autonomia        |
| `llm_judge`       | RADAR caro (Gemini juiz)       | injeção, fora de tópico |
| `model_armor`     | PEDÁGIO (serviço gerenciado)   | jailbreak, RAI, PII     |
| `nemo_rail`       | PEDÁGIO alternativo (NeMo)     | injeção, fora de tópico |
| `budget`          | LIMITADOR de velocidade        | custo, laço infinito    |

Nada aqui é importado pelo caminho padrão do grafo: só `build_guarded_graph()`.
"""

from __future__ import annotations

from .base import (
    Verdict,
    failure_mode,
    guardrails_enabled,
    traced_guardrail,
    traced_guardrail_async,
)

__all__ = [
    "Verdict",
    "failure_mode",
    "guardrails_enabled",
    "traced_guardrail",
    "traced_guardrail_async",
]

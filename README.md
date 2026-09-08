# Módulo II — Agentes de IA (FIAP / Banco)

Repositório da trilha **LangGraph + Langfuse + Google ADK (Vertex / ADC)**.

## Estrutura

| Pasta | Propósito |
|-------|-----------|
| [`observability/langfuse/`](observability/langfuse/) | **Stack Langfuse isolada** (Docker Compose). Não faz parte do código do agente. |
| [`aula-01-langgraph/`](aula-01-langgraph/) | **Aula 1** — Agente financeiro *Comitê de Risco Intraday* com orquestração de estado (`LangGraph`), LLM via **ADK** e traces no **Langfuse**. |
| [`aula-01-langgraph/lab/`](aula-01-langgraph/lab/) | **Aula Guardrails** — *A Descida da Serra*: sete camadas de proteção sobre o mesmo agente (`--guardrails`), incluindo **Model Armor**. Demo guiada + 3 labs em grupo. |

## Pré-requisitos

- Python **3.10+**
- Docker Desktop (para Langfuse self-hosted, opcional se usar Langfuse Cloud)
- `gcloud` CLI + projeto GCP com **Vertex AI** habilitado
- Aula 1 usa **Application Default Credentials** (`gcloud auth application-default login`)

## Ordem recomendada (Aula 1)

1. Subir o Langfuse em [`observability/langfuse/README.md`](observability/langfuse/README.md)
2. Seguir [`aula-01-langgraph/README.md`](aula-01-langgraph/README.md) para variáveis de ambiente e execução
3. Laboratório: [`aula-01-langgraph/lab/guia.md`](aula-01-langgraph/lab/guia.md)

## Ordem recomendada (Aula Guardrails)

Os guardrails **já vêm implementados** no repositório e ficam desligados por
padrão — sem `--guardrails`, o agente é exatamente o da Aula 1. Os alunos fazem
`git pull` e acompanham.

1. Demo do professor: [`aula-01-langgraph/lab/demo-guardrails-guiada.md`](aula-01-langgraph/lab/demo-guardrails-guiada.md) (Ex. 1 e 2)
2. Lab 1 em grupo: [`lab-guardrails-1-tool-policy.md`](aula-01-langgraph/lab/lab-guardrails-1-tool-policy.md)
3. Lab 2 em grupo: [`lab-guardrails-2-juiz-orcamento.md`](aula-01-langgraph/lab/lab-guardrails-2-juiz-orcamento.md)
4. Lab 3 em grupo: [`lab-guardrails-3-model-armor.md`](aula-01-langgraph/lab/lab-guardrails-3-model-armor.md)

Visão de arquitetura em [`docs/guardrails/arquitetura.md`](aula-01-langgraph/docs/guardrails/arquitetura.md).
Para rodar o Model Armor no projeto real: `python scripts/setup_model_armor.py`.

## Próxima aula (Vertex AI)

Pontos de continuidade descritos em [`aula-01-langgraph/docs/vertex-aula-02.md`](aula-01-langgraph/docs/vertex-aula-02.md).

# Módulo II — Agentes de IA (FIAP / Banco)

Repositório da trilha **LangGraph + Langfuse + Google ADK (Vertex / ADC)**.

## Estrutura

| Pasta | Propósito |
|-------|-----------|
| [`observability/langfuse/`](observability/langfuse/) | **Stack Langfuse isolada** (Docker Compose). Não faz parte do código do agente. |
| [`aula-01-langgraph/`](aula-01-langgraph/) | **Aula 1** — Agente financeiro *Comitê de Risco Intraday* com orquestração de estado (`LangGraph`), LLM via **ADK** e traces no **Langfuse**. |

## Pré-requisitos

- Python **3.10+**
- Docker Desktop (para Langfuse self-hosted, opcional se usar Langfuse Cloud)
- `gcloud` CLI + projeto GCP com **Vertex AI** habilitado
- Aula 1 usa **Application Default Credentials** (`gcloud auth application-default login`)

## Ordem recomendada (Aula 1)

1. Subir o Langfuse em [`observability/langfuse/README.md`](observability/langfuse/README.md)
2. Seguir [`aula-01-langgraph/README.md`](aula-01-langgraph/README.md) para variáveis de ambiente e execução
3. Laboratório: [`aula-01-langgraph/lab/guia.md`](aula-01-langgraph/lab/guia.md)

## Próxima aula (Vertex AI)

Pontos de continuidade descritos em [`aula-01-langgraph/docs/vertex-aula-02.md`](aula-01-langgraph/docs/vertex-aula-02.md).

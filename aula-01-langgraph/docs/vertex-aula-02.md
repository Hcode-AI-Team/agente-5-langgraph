# Ponte para Aula 2 — Deploy em Vertex AI (Agent Engine)

Este documento evita retrabalho estrutural: o que você construiu na **Aula 1** já está alinhado aos requisitos típicos de empacotamento em runtime gerenciado.

## O que reaproveitar sem mudanças grandes

| Artefato | Por quê |
|----------|---------|
| [`src/state.py`](../src/state.py) | Contrato de estado estável para versão de política / replay. |
| [`src/tools/risk_rules.py`](../src/tools/risk_rules.py) | Lógica determinística isolada — fácil de testar em CI. |
| [`src/graph.py`](../src/graph.py) + [`src/nodes.py`](../src/nodes.py) | O grafo é o “cérebro” deployável; ADK permanece como adaptador de LLM. |
| Langfuse | Continue enviando traces a partir do runtime — apenas ajuste rede/VPC e segredos. |

## O que muda do “local” para o “Vertex”

1. **Identidade**
   - Local: ADC do desenvolvedor.
   - Vertex: **Service Account** / **Workload Identity** com papéis mínimos (`Vertex AI User`, acesso a Secret Manager se necessário).

2. **Sessão ADK**
   - Local: `InMemoryRunner` + `InMemorySessionService`.
   - Gerenciado: sessão persistente conforme o runtime do Agent Engine (ver documentação atual de *sessions* na Vertex AI Agent Builder).

3. **Configuração**
   - Variáveis de ambiente e segredos injetados pelo runtime (não commitar `.env`).
   - `GEMINI_MODEL` como parâmetro de release (blue/green por versão de modelo).

4. **Rede corporativa**
   - Langfuse self-hosted: Private Service Connect / peering / allowlists para ingestão de traces.
   - Alternativa: Langfuse Cloud com IP allowlist (se disponível no seu contrato).

## Checklist de preparação (pré-aula 2)

- [ ] Grafo executa com SA de staging (sem ADC interativo).
- [ ] Política de retenção de traces definida (LGPD / dados de mercado sensíveis).
- [ ] Testes unitários em `risk_rules` (pytest) — mínimo 3 casos de breach.
- [ ] Imagem/container ou pacote exigido pelo Agent Engine preparado conforme guia oficial da Google.

## Referências oficiais (atualize na semana da aula)

- [Agent Development Kit — Vertex](https://google.github.io/adk-docs/agents/models/vertex/)
- [Vertex AI — Agent Engine quickstart](https://cloud.google.com/vertex-ai/generative-ai/docs/agent-engine/quickstart)
- [Gemini on Vertex — model IDs](https://cloud.google.com/vertex-ai/generative-ai/docs/learn/models)

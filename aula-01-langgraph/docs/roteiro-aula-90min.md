# Roteiro — Aula 1 (90 minutos)

Público: engenheiros sênior de grande banco.  
Objetivo: **LangGraph como orquestrador de estado** + observabilidade (Langfuse) + autenticação **ADC** no ecossistema Google.

---

## Bloco 1 — Contexto e arquitetura (15 min)

**Mensagens-chave**

- Agente financeiro ≠ só LLM: precisa de **contrato de estado**, políticas, trilha de auditoria e governança.
- **Separar** stack de observabilidade (Langfuse) do serviço do agente reduz acoplamento e facilita padrões corporativos (VPC, SSO, retenção).
- O que será deployado na **Aula 2** (Vertex AI) reaproveita o mesmo grafo e o mesmo contrato de estado.

**Demo sugerida (slides)**

- Diagrama: `Entrada → Estado → Nós → Decisão → Memo auditável → Langfuse trace`.

---

## Bloco 2 — Langfuse separado (15 min)

**Ao vivo (ou gravado)**

1. Em `observability/langfuse/`: `cp .env.example .env` e ajustar segredos.
2. `docker compose up -d` e acessar `http://localhost:3000`.
3. Criar projeto e copiar **Public/Secret key**.

**Mensagens-chave**

- Trace = unidade de auditoria operacional (quem pediu, o que entrou, o que saiu).
- *Span* raiz por execução do comitê; *generations* por chamada de modelo.

---

## Bloco 3 — ADC e Vertex (10 min)

**Comandos**

```bash
gcloud auth application-default login
gcloud config set project SEU_PROJECT_ID
```

**Variáveis**

- `GOOGLE_GENAI_USE_VERTEXAI=TRUE`
- `GOOGLE_CLOUD_PROJECT` / `GOOGLE_CLOUD_LOCATION`

**Mensagens-chave**

- ADC para dev local; em runtime gerenciado (Aula 2) entra identidade de workload (SA / WIF), não login interativo.

---

## Bloco 4 — LangGraph no código (35 min)

Arquivos: [`src/state.py`](../src/state.py), [`src/graph.py`](../src/graph.py), [`src/nodes.py`](../src/nodes.py).

**4.1 Estado (10 min)**

- `RiskCommitteeState`: fatos vs interpretação; campos de entrada vs derivados vs saída.
- Por que métricas determinísticas **não** ficam na “cabeça” do LLM.

**4.2 Nós e políticas (10 min)**

- [`tools/risk_rules.py`](../src/tools/risk_rules.py): funções puras, testáveis.
- `analise_risco` produz `risk_metrics`, `high_volatility`, `limit_breach`.

**4.3 Arestas condicionais (10 min)**

- Após `analise_risco`: ramo **alta vol** → `hedge_context` → `decisao`.
- Após `decisao`: se **breach** → `revisao_humana` → `resposta`; senão direto a `resposta`.
- Mostrar `path_map` explícito e por que isso ajuda visualização e manutenção.

**4.4 Human-in-the-loop (5 min)**

- `SIMULATE_HUMAN_APPROVAL=true` para laboratório.
- Em produção: fila de aprovação / segunda linha / registro de exceção.

---

## Bloco 5 — ADK + Langfuse no fluxo (15 min)

Arquivos: [`src/adk_client.py`](../src/adk_client.py), [`src/nodes.py`](../src/nodes.py) (`decisao`, `revisao_humana`), [`src/main.py`](../src/main.py).

**Mensagens-chave**

- ADK: `LlmAgent` efêmero + `InMemoryRunner` (padrão didático; produção → sessões persistentes / Agent Engine).
- Langfuse: `propagate_attributes` para `user_id` / `session_id` / `tags`; span raiz + generations aninhadas.

**Demo**

```bash
python -m src.main --scenario scenarios/cenario_estresse.json
```

Mostrar trace no Langfuse: span `comite_risco_intraday` + `decisao_llm_adk`.

---

## Bloco 6 — Fechamento e ponte para Vertex (10 min)

- Checklist de maturidade: estado tipado, ramificações explícitas, métricas determinísticas, observabilidade, segregação de segredos.
- Próxima aula: empacotar o mesmo grafo para **Vertex AI Agent Engine** / runtime gerenciado (ver [`vertex-aula-02.md`](vertex-aula-02.md)).

**Perguntas para a sala**

1. O que muda se o comitê for **multi-agente** (LangGraph como supervisor)?
2. Como versionar o **contrato de estado** quando políticas de risco mudam trimestralmente?

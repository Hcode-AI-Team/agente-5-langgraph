# Laboratório guiado — ~60 minutos

## Objetivo

Implementar e validar, com mínima supervisão, os pilares da **Aula 1**:

1. Contrato de estado (`RiskCommitteeState`).
2. Nó de análise + **roteamento condicional**.
3. Instrumentação **Langfuse** (trace visível).
4. Execução com **ADC + Vertex**.

---

## Pré-check (5 min)

- [ ] Langfuse no ar (self-hosted ou cloud) e chaves no `.env`.
- [ ] `gcloud auth application-default login` executado.
- [ ] `python scripts/validate_setup.py` sem falhas críticas.

---

## Parte A — Estado e análise (20 min)

**Meta:** reforçar o contrato de estado e a análise determinística.

1. Abra [`src/state.py`](../src/state.py) e **adicione** um campo opcional, por exemplo:
   - `stress_tag: str` — etiqueta curta do cenário (`QUIETO`, `ESTRESSE`, `LIQUIDEZ`).
2. No nó `node_ingestao` em [`src/nodes.py`](../src/nodes.py), preencha `stress_tag` com base em regras simples:
   - `volatility_regime == "alta"` → `ESTRESSE`
   - `liquidity_days > 5` → `LIQUIDEZ`
   - caso contrário → `QUIETO`
3. Inclua `stress_tag` no memorando final em `node_resposta`.

**Validação**

- Rodar `cenario_quieto`, `cenario_estresse` e `cenario_liquidez_extra` e verificar o campo no `final_memo`.

---

## Parte B — Novo ramo condicional (20 min)

**Meta:** alterar o grafo sem quebrar o fluxo existente.

1. Abra [`src/graph.py`](../src/graph.py).
2. Crie um nó opcional `alerta_liquidez` (pode começar como cópia de `node_hedge_context` com texto focado em **liquidez**).
3. Ajuste o roteamento após `analise_risco` para suportar **três** destinos:
   - `hedge_context` se `high_volatility`
   - `alerta_liquidez` se `liquidity_days > 5` (use o valor já normalizado no estado)
   - caso contrário vá direto a `decisao`

> Dica: use `add_conditional_edges` com uma função roteadora que retorna strings estáveis e um `path_map` explícito.

4. Conecte ambos os ramos (`hedge_context` e `alerta_liquidez`) para convergir em `decisao`.

**Validação**

- `cenario_liquidez_extra.json` deve passar por `alerta_liquidez` (adicione um comentário temporário `print` ou um campo `debug_route` no estado, **removendo antes do commit**).

---

## Parte C — Langfuse (15 min)

**Meta:** evidência de observabilidade no painel.

1. No nó `node_analise_risco`, envolva o retorno com um **span** filho:

   - `as_type="span"`
   - `name="analise_risco_deterministica"`
   - `input`: subset do estado (book, nocional, regime)
   - `output`: `risk_metrics`

   Use `get_client().start_as_current_observation(...)` como em `node_decisao`.

2. Execute um cenário e confirme no Langfuse:
   - trace com `user_id` / `session_id` / `tags`
   - span filho `analise_risco_deterministica`
   - generation `decisao_llm_adk`

---

## Parte D — Checklist final (5 min)

- [ ] Dois cenários distintos executam sem exceção.
- [ ] Trace completo visível no Langfuse.
- [ ] `final_memo` contém ação, rationale, métricas e checklist.
- [ ] Código sem credenciais hardcoded.

---

## Trilha extra (quem terminar cedo)

- Persistência: compile o grafo com `MemorySaver` e documente como fariam **resume** após `interrupt_before` (sem implementar UI).
- Segurança: liste quais campos do estado **não** devem ser enviados ao Langfuse em produção.

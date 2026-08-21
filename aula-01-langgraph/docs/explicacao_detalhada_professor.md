# Explicacao Detalhada para Professor - LangGraph na Pratica

Este material foi escrito para uma explicacao de **30 a 40 minutos** sobre o projeto da Aula 1.
O foco e ensinar **orquestracao de estado** com LangGraph de forma didatica, conectando negocio, arquitetura e codigo.

---

## 1) Objetivo do agente (abertura da explicacao)

### Problema de negocio
No contexto de um **Comite de Risco Intraday**, o time precisa responder perguntas como:

- A exposicao atual esta adequada ao regime de volatilidade?
- Houve violacao de limite de VaR ou deterioracao de liquidez?
- A acao recomendada deve ser `reduzir`, `manter` ou `hedgear`?

### Objetivo tecnico do agente
Este agente nao e apenas um "chat com LLM". Ele e um fluxo que:

1. Recebe entradas estruturadas (livro, nocional, regime, eventos).
2. Calcula metricas deterministicas de risco.
3. Aplica regras e politicas de decisao.
4. Chama LLM em pontos controlados para complementar analise.
5. Produz uma saida auditavel (acao + racional + checklist).

### Mensagem pedagogica principal
**LangGraph entra como orquestrador de estado**: ele garante que cada etapa receba contexto correto, atualize o estado e encaminhe o fluxo pelo caminho certo.

---

## 2) Como conduzir a explicacao em 30-40 minutos

Sugestao de ritmo:

- **5 min**: contexto e objetivo do agente.
- **8 min**: mapa dos arquivos e responsabilidades.
- **15 min**: orquestracao de estado (parte central).
- **7 min**: observabilidade e integracao com LLM.
- **5 min**: fechamento, riscos e extensoes.

Se tiver 40 minutos, use o tempo extra para abrir o codigo ao vivo.

---

## 3) Sequencia dos arquivos (ordem recomendada para explicar)

Explique nesta ordem para manter a logica "contrato -> regras -> comportamento -> execucao":

1. `src/state.py`
2. `src/tools/risk_rules.py`
3. `src/nodes.py`
4. `src/graph.py`
5. `src/adk_client.py`
6. `src/llm_config.py`
7. `src/main.py`
8. `scenarios/*.json`
9. `tests/*`

### 3.1 `src/state.py` (o contrato do sistema)
Ponto didatico: **estado e o produto principal**.

- Define o `RiskCommitteeState` (TypedDict).
- Separa campos de entrada, campos derivados e campos de saida.
- Formaliza o dicionario que circula entre os nos.

Frase para usar em aula:
> "Se o estado estiver mal definido, o grafo vira improviso. Se o estado estiver bem definido, o grafo vira engenharia."

### 3.2 `src/tools/risk_rules.py` (regras deterministicas)
Ponto didatico: **nem tudo deve ir para LLM**.

- Funcoes puras para `implied_var_pct`, liquidez e violacao de limite.
- Facilita teste unitario e previsibilidade.
- Deixa explicito o que e politica quantitativa e o que e interpretacao textual.

### 3.3 `src/nodes.py` (unidades de trabalho)
Ponto didatico: cada no:

- Le partes do estado.
- Executa uma responsabilidade clara.
- Retorna um `dict` com atualizacoes de estado.

Nos importantes para comentar:

- `node_ingestao`: normaliza entradas.
- `node_analise_risco`: calcula metricas e flags (`high_volatility`, `limit_breach`).
- `node_hedge_context`: adiciona contexto quando volatilidade esta alta.
- `node_decisao`: chama LLM e parseia `ACTION`/`RATIONALE`.
- `node_revisao_humana`: simula etapa de aprovacao.
- `node_resposta`: monta memo final.

Tambem destaque os roteadores:

- `route_after_vol`
- `route_after_decisao`

### 3.4 `src/graph.py` (topologia e fluxo)
Ponto didatico: aqui mora a orquestracao.

- Monta `StateGraph(RiskCommitteeState)`.
- Registra nos e arestas.
- Define arestas condicionais com `path_map`.
- Compila o grafo executavel.

### 3.5 `src/adk_client.py` e `src/llm_config.py` (LLM desacoplado)
Ponto didatico:

- A logica de negocio nao conhece detalhes de provider.
- Backend pode ser Vertex, AI Studio ou mock.
- Fallback para mock ajuda didatica e resiliencia em laboratorio.

### 3.6 `src/main.py` (entrada CLI + span raiz)
Ponto didatico:

- Carrega cenario.
- Inicializa execucao do grafo.
- Gera contexto de rastreabilidade (Langfuse).

### 3.7 `scenarios/*.json` e `tests/*`
Ponto didatico:

- Cenarios mostram variacao de comportamento do mesmo grafo.
- Testes mostram contratos, invariantes e confianca de evolucao.

---

## 4) Explicacao detalhada de Orquestracao de Estado (parte central da aula)

Esta e a secao principal para voce aprofundar.

## 4.1 Conceito base
No LangGraph, o "fio condutor" nao e a conversa; e o **estado compartilhado**.
Cada no trabalha sobre um snapshot do estado e devolve updates.
O runtime agrega esses updates e passa adiante.

Interpretacao didatica:

- Sem estado: temos funcoes isoladas.
- Com estado: temos processo decisorio rastreavel.

## 4.2 Anatomia do estado no projeto
Explique o estado em tres blocos:

1. **Entrada**  
   Ex.: `portfolio_book`, `notionals_usd`, `volatility_regime`, `market_events`.

2. **Derivados intermediarios**  
   Ex.: `risk_metrics`, `high_volatility`, `limit_breach`, `hedge_context_note`.

3. **Saida decisoria**  
   Ex.: `recommended_action`, `rationale`, `compliance_checklist`, `final_memo`.

Mensagem para a turma:
> "A cada no, o estado fica menos bruto e mais decisorio."

## 4.3 Ciclo de vida do estado (passo a passo narrado)

### Etapa A - Ingestao
- Entra dado cru do cenario.
- Normaliza default e validade minima.
- Evita que lixo de entrada contamine o restante do grafo.

### Etapa B - Analise de risco
- Usa regras deterministicas para calcular metricas.
- Define se o caso esta em alta volatilidade.
- Define se ha breach de limite.

### Etapa C - Roteamento por condicao
- Se `high_volatility == True`, passa por `hedge_context`.
- Caso contrario, vai direto para `decisao`.

Aqui esta a essencia da orquestracao: **o proprio estado determina o caminho**.

### Etapa D - Decisao via LLM
- O prompt usa estado ja enriquecido.
- Modelo retorna acao e justificativa.
- Parser transforma texto livre em campos estruturados.

### Etapa E - Revisao humana (quando aplicavel)
- Se `limit_breach == True`, entra revisao adicional.
- Em laboratorio, isso pode ser simulado.
- Em producao, pode virar fila de aprovacao real.

### Etapa F - Resposta final
- Consolida decisao, racional e checklist.
- Produz memo que pode ser auditado.

## 4.4 Por que isso e melhor que "chamar LLM direto"

Use estes contrastes:

- **Chamada unica ao LLM**: rapido para demo, ruim para controle.
- **Orquestracao por estado**: mais robusta, auditavel e evolutiva.

Beneficios concretos:

- Separacao de responsabilidades.
- Reprodutibilidade (mesma entrada, mesma regra deterministica).
- Governanca (pontos de controle claros).
- Testabilidade por no e por fluxo.

## 4.5 Arestas condicionais como politica explicita

Em vez de "if espalhado", o fluxo esta declarado no grafo:

- Condicao de volatilidade decide necessidade de contexto extra.
- Condicao de breach decide necessidade de revisao humana.

Fale explicitamente:
> "Nao estamos escondendo regra em prompt. Estamos declarando regra na topologia do grafo."

## 4.6 Estado como contrato entre times

Ponto organizacional importante:

- Time de risco define campos e semantica.
- Time de engenharia implementa nos e garantias.
- Time de auditoria/controles entende onde cada decisao foi tomada.

Isso reduz ambiguidades entre negocio e tecnologia.

---

## 5) Script de fala sugerido (quase pronto para apresentar)

Use como guia oral:

1. "Vou comecar pelo problema: comite de risco precisa decidir rapido, mas com trilha de auditoria."
2. "Agora olhem o `state.py`: tudo que importa passa por esse contrato."
3. "Em `risk_rules.py`, vemos o que e regra objetiva, sem LLM."
4. "Em `nodes.py`, cada no transforma o estado em um nivel mais rico."
5. "Em `graph.py`, declaramos o processo e as bifurcacoes."
6. "So depois disso o LLM entra, de forma controlada."
7. "No fim, temos memo final e observabilidade no Langfuse."
8. "Esse desenho permite crescer para multiagente sem perder governanca."

---

## 6) Pontos de enfase para perguntas em sala

Perguntas que voce pode fazer para engajar:

- "O que quebraria se removessemos o contrato de estado?"
- "Quais campos deveriam ser obrigatorios em producao?"
- "Onde colocar politica: no prompt ou no grafo?"
- "Como versionar o estado quando a norma de risco mudar?"
- "Qual etapa exigiria aprovacao humana real no banco?"

---

## 7) Extensoes recomendadas (gancho para proxima aula)

Para continuidade:

- Persistir historico de decisoes em armazenamento dedicado.
- Trocar revisao simulada por workflow real de aprovacao.
- Adicionar novos nos especializados (liquidez, macro, concentracao).
- Evoluir para multiagente com supervisor mantendo o mesmo estado base.
- Levar execucao para ambiente gerenciado (Vertex/infra corporativa).

---

## 8) Fechamento (mensagem final da aula)

Resumo para encerrar em voz alta:

> "LangGraph nao e apenas encadear chamadas. E modelar decisao como processo de estado.  
> Quando o estado e bem projetado, o agente fica previsivel, auditavel e pronto para producao."


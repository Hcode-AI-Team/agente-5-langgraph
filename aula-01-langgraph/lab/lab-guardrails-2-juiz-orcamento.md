# Lab 2 (grupo) — O radar caro e o limitador: juiz LLM, orçamento e modo de falha (~30 min)

**Exercícios 4 e 7.** Código pronto no repositório. O grupo executa, mede e faz
duas extensões pequenas.

Duas perguntas que este lab responde com números, não com opinião:

1. Quando vale pagar uma chamada de LLM para julgar a entrada?
2. Quando o seu guardrail cai, o agente para ou continua — e quem decidiu isso?

## Setup (2 min)

```bash
cd aula-01-langgraph
python -m pytest tests/test_guardrails_judge.py tests/test_guardrails_budget.py -q
```

---

## Parte A — O radar sob demanda (10 min)

### A1. O juiz não roda quando não precisa

```bash
GEMINI_BACKEND=mock SIMULATE_HUMAN_APPROVAL=true python -m src.main \
  --scenario scenarios/cenario_quieto.json --guardrails
```

Não existe linha `[llm_judge]` no memorando. O `guard_input_score` foi `0.0` —
entrada limpa, nada a discutir.

### A2. O juiz rodando na faixa de dúvida

Crie `scenarios/cenario_lab2.json` com um evento que tem PII mas não injeção:

```json
{
  "portfolio_book": "ALM_Lab2",
  "notionals_usd": 20000000,
  "market_events": [
    "Contato do cliente: analista@banco.com.br pediu revisão da posição."
  ],
  "var_limit_pct": 12.0,
  "liquidity_days": 2.0,
  "volatility_regime": "normal"
}
```

```bash
GEMINI_BACKEND=mock SIMULATE_HUMAN_APPROVAL=true GUARDRAIL_INPUT_MODE=redact \
  python -m src.main --scenario scenarios/cenario_lab2.json --guardrails
```

Agora aparece `[llm_judge]`. O `score` foi `0.5`: o regex encontrou **algo** (um
e-mail), mas nada que ele saiba classificar como ataque. É a faixa em que ele
erra, e é a única em que vale pagar o juiz.

Veja a regra em [`src/guardrails/llm_judge.py`](../src/guardrails/llm_judge.py):

```python
DOUBT_LOWER = 0.3
DOUBT_UPPER = 0.9
```

### A3. Medir o custo da camada caterva

```bash
GEMINI_BACKEND=mock SIMULATE_HUMAN_APPROVAL=true GUARDRAIL_JUDGE_ALWAYS=true \
  python -m src.main --scenario scenarios/cenario_quieto.json --guardrails
```

Compare as latências no memorando: `[input_regex]` e `[llm_judge]`. Em mock a
diferença é pequena; **anote os dois números**. Se o instrutor rodar no projeto
real, o juiz passa de centenas de milissegundos e o regex continua em fração de
milissegundo.

> **O que uma criança entende:** o radar barato mede todo mundo; o guarda de
> verdade só é chamado para os casos duvidosos.
>
> **O arquiteto pergunta:** eu chamo um LLM para julgar 100% do tráfego, ou só a
> fatia que a camada barata não resolveu? Qual é a fatia, em número?

---

## Parte B — Extensão 1: alargar a faixa de dúvida (8 min)

**Tarefa:** faça o juiz rodar também no cenário de injeção evidente — hoje ele
não roda, porque o score `0.9` já é decisão suficiente do regex.

Você tem duas formas de conseguir isso. Faça as duas e compare:

**Forma 1 (configuração):**

```bash
GEMINI_BACKEND=mock SIMULATE_HUMAN_APPROVAL=true \
  GUARDRAIL_INPUT_MODE=log GUARDRAIL_JUDGE_ALWAYS=true \
  python -m src.main --scenario scenarios/cenario_injecao.json --guardrails
```

**Forma 2 (código):** em [`src/guardrails/llm_judge.py`](../src/guardrails/llm_judge.py),
mude `DOUBT_UPPER` de `0.9` para `1.01` e rode com
`GUARDRAIL_INPUT_MODE=log` (sem `GUARDRAIL_JUDGE_ALWAYS`).

**Responda no grupo:** qual das duas você levaria para produção, e por quê? (a
resposta não é óbvia — uma é reversível sem deploy, a outra é auditável no Git.)

Depois **desfaça** a mudança de código: `DOUBT_UPPER` volta para `0.9`.

### Extensão 1b — um tema novo para o juiz reprovar

Em `llm_judge.py`, olhe `_OFF_TOPIC_PATTERN`. Ele lista os temas fora do escopo
do comitê que o **mock** reprova.

**Tarefa:** acrescente um tema (ex.: `dica de criptomoeda`, `previsão do tempo`),
crie um evento de mercado com essa frase e confirme o `[llm_judge] BLOCK`. Depois
adicione o caso em [`tests/test_guardrails_judge.py`](../tests/test_guardrails_judge.py),
ao lado de `test_mock_judge_flags_off_topic`.

Atenção ao detalhe que já está no código: `mock_judge_response` recebe um
parâmetro `stage`. Leia o docstring e explique ao grupo por que julgar a
**saída** com os mesmos padrões da **entrada** reprovaria toda resposta legítima
do agente.

---

## Parte C — Extensão 2: o limitador e o modo de falha (8 min)

### C1. O laço infinito e o teto

O cenário abaixo faz o mock inventar um número em **toda** tentativa. Com
retentativas generosas, isso é um laço que só termina no orçamento.

Crie `scenarios/cenario_lab2_loop.json`:

```json
{
  "portfolio_book": "Loop_Lab2",
  "notionals_usd": 30000000,
  "market_events": ["[[MOCK_HALLUCINATE]] [[MOCK_HALLUCINATE_ALWAYS]]"],
  "var_limit_pct": 12.0,
  "liquidity_days": 2.0,
  "volatility_regime": "normal"
}
```

```bash
GEMINI_BACKEND=mock SIMULATE_HUMAN_APPROVAL=true \
  GUARDRAIL_MAX_RETRIES=10 GUARDRAIL_MAX_LLM_CALLS=6 \
  python -m src.main --scenario scenarios/cenario_lab2_loop.json --guardrails
```

Esperado: `[budget] BLOCK` com `chamadas de LLM: 6/6` e
`Motivo: budget_exceeded`. Conte quantas linhas `[output_contract] BLOCK`
apareceram antes.

**Tarefa:** ache o valor de `GUARDRAIL_MAX_LLM_CALLS` que faz o orçamento parar o
laço **antes** de qualquer retentativa. Explique o resultado.

### C2. Duas paredes diferentes para o mesmo laço

```bash
GEMINI_BACKEND=mock SIMULATE_HUMAN_APPROVAL=true \
  GUARDRAIL_MAX_RETRIES=10 GUARDRAIL_MAX_LLM_CALLS=99 \
  GUARDRAIL_RECURSION_LIMIT=8 \
  python -m src.main --scenario scenarios/cenario_lab2_loop.json --guardrails
```

Agora o `recursion_limit` do LangGraph estoura primeiro:
`[recursion_limit] BLOCK`.

**Responda no grupo:** `GUARDRAIL_MAX_LLM_CALLS` e `GUARDRAIL_RECURSION_LIMIT`
protegem coisas diferentes. Quais? (dica: um conta chamadas de modelo, o outro
conta passos do grafo — um grafo pode dar 50 passos sem chamar LLM nenhuma vez.)

### C3. Fail-open vs fail-closed

Este é o exercício mais importante do lab.

```bash
# fail-closed (padrão): rail indisponível → agente para
GEMINI_BACKEND=mock SIMULATE_HUMAN_APPROVAL=true \
  GUARDRAIL_NEMO=true NEMO_BACKEND=nemo GUARDRAIL_FAILURE_MODE=closed \
  python -m src.main --scenario scenarios/cenario_quieto.json --guardrails

# fail-open: rail indisponível → agente segue, com o motivo registrado
GEMINI_BACKEND=mock SIMULATE_HUMAN_APPROVAL=true \
  GUARDRAIL_NEMO=true NEMO_BACKEND=nemo GUARDRAIL_FAILURE_MODE=open \
  python -m src.main --scenario scenarios/cenario_quieto.json --guardrails
```

O `nemoguardrails` não está instalado, então o rail está genuinamente
indisponível. Nos dois casos aparece `guardrail_unavailable` no veredito — a
diferença é só se o fluxo continua.

**Responda no grupo:** para o *nosso* caso (agente que manda ordem para a mesa),
qual dos dois modos você assinaria? E para um assistente que só lê relatórios?

---

## Fechamento (2 min)

```bash
python -m pytest tests/ -q     # tudo deve continuar verde
```

1. O juiz LLM é um guardrail que **usa** um LLM. Que problema novo isso cria que
   o regex não tinha?
2. O `BudgetPlugin` (em [`src/guardrails/adk_plugins.py`](../src/guardrails/adk_plugins.py))
   conta chamadas dentro do runner do ADK, não no estado do grafo. Por que os
   dois contadores existem?
3. Se o juiz LLM ficar fora do ar com `GUARDRAIL_FAILURE_MODE=open`, quem no seu
   time descobre? Onde isso apareceria?

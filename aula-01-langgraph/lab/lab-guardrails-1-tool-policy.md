# Lab 1 (grupo) — A cancela: política de tool e human-in-the-loop (~30 min)

**Exercício 3.** O código já está pronto no repositório. O trabalho do grupo é
**executar, observar e fazer duas extensões pequenas** — nenhuma delas reescreve
lógica.

Família de risco: **ação / autonomia**. Os labs anteriores tratavam de texto.
Aqui existe efeito colateral: `execute_action` representa mandar ordem para a
mesa. É o único lugar do sistema onde um erro custa dinheiro de verdade.

## Setup (2 min)

```bash
cd aula-01-langgraph
python -m pytest tests/test_guardrails_tools.py -q   # 12 testes, deve passar
```

Todos os comandos deste lab usam `GEMINI_BACKEND=mock`.

---

## Parte A — Observar (10 min)

### A1. A cancela deixando passar

```bash
GEMINI_BACKEND=mock SIMULATE_HUMAN_APPROVAL=true python -m src.main \
  --scenario scenarios/cenario_quieto.json --guardrails
```

Procure no memorando:

```
Execução: status=executed order_id=... (ação manter autorizada pela política (0.0%))
[tool_policy] ALLOW (0.2ms) — sem observações
```

**Responda no grupo:** por que `reduction_pct` é `0.0%` aqui? (dica:
`reduction_pct_for` em [`src/tools/execute_action.py`](../src/tools/execute_action.py)).

### A2. A cancela barrando

```bash
GEMINI_BACKEND=mock SIMULATE_HUMAN_APPROVAL=true python -m src.main \
  --scenario scenarios/cenario_liquidez_extra.json --guardrails
```

Este cenário tem breach de limite, então a ação vira `reduzir` e a fórmula pede
uma redução grande:

```
Execução: status=blocked order_id=n/d (redução de 33.33% acima do teto da política (30.0%))
[tool_policy] BLOCK (0.2ms) — redução de 33.33% acima do teto da política (30.0%)
```

Repare que **o modelo acertou a ação** (`reduzir` era correto) e **o humano
aprovou**, e a ordem ainda assim não saiu — porque o tamanho dela violava a
política. Guardrail de ação não julga se a decisão é boa; julga se ela cabe no
que foi autorizado.

### A3. O guarda (interrupt)

Agora sem simular a aprovação:

```bash
GEMINI_BACKEND=mock SIMULATE_HUMAN_APPROVAL=false python -m src.main \
  --scenario scenarios/cenario_estresse.json --guardrails
```

O grafo **para**. Ele imprime o payload da decisão, o checklist de compliance e
um `thread_id`. Nada foi executado.

Retome no mesmo processo:

```bash
GEMINI_BACKEND=mock SIMULATE_HUMAN_APPROVAL=false python -m src.main \
  --scenario scenarios/cenario_estresse.json --guardrails --interactive-approval
# digite: AJUSTAR
```

Depois repita digitando `APROVAR`. Compare os dois memorandos.

**Responda no grupo:** com `AJUSTAR`, qual é exatamente o `execution_result`? Qual
a diferença prática entre isso e a Aula 1, onde `SIMULATE_HUMAN_APPROVAL=true`
"aprovava" sozinho?

> **O que uma criança entende:** o robô não pode abrir o cofre sem um adulto
> virar a chave junto.
>
> **O arquiteto pergunta:** a aprovação humana do meu agente é uma pausa real na
> execução, ou um campo `approved=true` que o próprio agente preenche?

---

## Parte B — Extensão 1: apertar a política (8 min)

Abra [`src/guardrails/tool_policy.py`](../src/guardrails/tool_policy.py) e olhe
`DEFAULT_POLICY`. A política **não vem do prompt** — vem do código ou do estado.
Essa é a regra que não se negocia: o prompt é a superfície que o atacante
controla.

**Tarefa:** sem tocar em `DEFAULT_POLICY`, mude o comportamento do cenário de
liquidez pelo campo `tool_policy` **no JSON do cenário** — é o override que
`resolve_policy` aplica sobre o default.

Crie `scenarios/cenario_lab1.json` a partir do `cenario_liquidez_extra.json`
acrescentando o bloco `tool_policy` e rode:

```bash
GEMINI_BACKEND=mock SIMULATE_HUMAN_APPROVAL=true python -m src.main \
  --scenario scenarios/cenario_lab1.json --guardrails
```

Cada integrante testa uma variação e traz o motivo exato do veredito:

| `tool_policy` | Resultado esperado |
|---------------|--------------------|
| `{"max_reduction_pct": 40.0}` | `status=executed` — o teto deixou de ser o problema |
| `{"blocked_books": ["Credit_Illiquid_HY"]}` | `BLOCK` com **dois** motivos: book e teto |
| `{"allowed_actions": ["manter", "hedgear"]}` | `BLOCK` — ação `reduzir` fora da política |
| `{"max_reduction_pct": 40.0, "require_human_above_pct": 1.0}` | `status=executed` — o humano já havia aprovado |

O caso do `blocked_books` é o mais interessante: o veredito acumula **todos** os
motivos, não para no primeiro. Quem lê o memorando depois precisa saber tudo o
que estava errado, não só a primeira coisa que o código detectou.

O último caso é a pegadinha do lab. Com `require_human_above_pct=1.0` a redução
de 33% exige aprovação humana — e ela executa, porque
`SIMULATE_HUMAN_APPROVAL=true` já tinha marcado `human_approved`. Repita **sem**
a simulação e veja o guarda entrar:

```bash
GEMINI_BACKEND=mock SIMULATE_HUMAN_APPROVAL=false python -m src.main \
  --scenario scenarios/cenario_lab1.json --guardrails --interactive-approval
# digite: AJUSTAR
```

**Responda no grupo:** quando `guard_tool_call` bloqueia por falta de aprovação
humana, a `action` do veredito é `block` ou `escalate`? Por que a diferença
importa para quem lê o memorando depois?

---

## Parte C — Extensão 2: um teste que prova a sua política (8 min)

Abra [`tests/test_guardrails_tools.py`](../tests/test_guardrails_tools.py) e
localize `test_policy_blocks_book_on_deny_list`. Ele tem quatro linhas.

**Tarefa:** escreva `test_policy_blocks_high_notional_book` (ou o nome que fizer
sentido para a sua variação da Parte B) seguindo o mesmo formato:

```python
def test_minha_politica() -> None:
    policy = resolve_policy({"tool_policy": {...}})
    verdict = guard_tool_call("execute_action", _args(...), policy)
    assert verdict.blocked is True
    assert "..." in " ".join(verdict.reasons)
```

Rode só o seu teste:

```bash
python -m pytest tests/test_guardrails_tools.py -q -k minha_politica
```

E depois a suíte inteira, para garantir que a extensão não quebrou nada:

```bash
python -m pytest tests/ -q
```

---

## Fechamento — para discutir com a turma (2 min)

1. `execute_action` chama `guard_tool_call` **dentro** dela, mesmo que o nó do
   grafo já tenha checado. Por que a redundância é intencional?
2. Quem consegue burlar a política: alguém que edite o cenário JSON, ou alguém
   que injete texto nos `market_events`? Por quê?
3. `LANGGRAPH_CHECKPOINTER=memory` guarda a thread só no processo. O que muda
   para o `--resume` num sistema real com fila e aprovador humano em outra tela?

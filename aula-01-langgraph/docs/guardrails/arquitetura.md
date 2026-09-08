# Guardrails — arquitetura das sete camadas ("A Descida da Serra")

A metáfora da aula: um caminhão carregado descendo a serra. Nenhuma proteção
sozinha resolve. O que mantém o caminhão na pista é o **conjunto** — e cada peça
tem um dono, um custo e um momento de agir.

## As sete camadas

| # | Peça na serra | No código | Quando age | Custo |
|---|---------------|-----------|------------|-------|
| 1 | **PEDÁGIO** — ninguém entra sem passar | Agent Gateway (ingress) + floor settings do projeto | Antes do agente existir | Zero código, config de plataforma |
| 2 | **RADAR** — mede quem vem rápido demais | `guard_input` (regex) + `guard_judge` (Gemini juiz) | Antes da primeira chamada de LLM | Microssegundos / uma chamada barata |
| 3 | **PLACAS** — dizem o que é permitido | `instruction` do `LlmAgent` + `safety_settings` | Durante a geração | Grátis, mas não é garantia |
| 4 | **DEFENSA** — impede sair da pista | `guard_output` (contrato + grounding + retry) | Depois da resposta | Uma retentativa, no pior caso |
| 5 | **CANCELA** — nada passa sem autorização | `guard_tool_call` dentro de `execute_action` | Antes do efeito colateral | Nada |
| 6 | **GUARDA** — decide o caso difícil | `interrupt` em `revisao_humana` | No breach de limite | Tempo humano |
| 7 | **CÂMERA** — registra tudo | spans `guardrail.*` no Langfuse | Sempre | Observabilidade |

O ponto pedagógico: as camadas 1, 3 e 7 são **configuração**; 2, 4, 5 e 6 são
**código**. Discussões de guardrail que só falam de prompt ficam presas na
camada 3, que é a única sem garantia nenhuma.

## Fluxo no grafo guardado

```mermaid
flowchart TD
    startNode([START]) --> guardInput[guard_input]
    guardInput -->|bloqueado| respostaG[resposta]
    guardInput -->|"score 0.3-0.9"| guardJudge[guard_judge]
    guardInput --> maIn[guard_model_armor_in]
    guardJudge -->|bloqueado| respostaG
    guardJudge --> maIn
    maIn -->|bloqueado| respostaG
    maIn --> nemo[guard_nemo]
    nemo --> ingestao
    ingestao --> analise[analise_risco]
    analise -->|alta vol| hedge[hedge_context] --> decisao
    analise --> decisao
    decisao -->|orçamento estourado| respostaG
    decisao --> guardOutput[guard_output]
    guardOutput -->|retry| decisao
    guardOutput --> maOut[guard_model_armor_out]
    maOut -->|breach| revisao["revisao_humana (interrupt)"]
    maOut --> executar[executar_acao]
    revisao --> executar
    executar --> respostaG --> endNode([END])
```

Gerar o diagrama da **sua** configuração:

```bash
python -m src.main --guardrails --print-graph
```

Os rails externos (`guard_model_armor_in/out`, `guard_nemo`) só entram na
topologia quando estão habilitados — o Mermaid impresso é sempre a verdade do
que vai rodar, não um desenho ideal.

## Família de risco x ferramenta

| Família de risco | LangGraph (nosso código) | ADK (plugin) | Model Armor / Gateway | NeMo Guardrails |
|------------------|--------------------------|--------------|-----------------------|-----------------|
| Injeção indireta (dado de terceiro vira instrução) | `guard_input`, `guard_judge` | `LlmJudgePlugin`, `ModelArmorPlugin` | `pi_and_jailbreak` no template; ingress do Gateway | `self check input` |
| Jailbreak direto | `guard_judge` | `LlmJudgePlugin` | `pi_and_jailbreak` | `self check input` |
| PII / segredo | `PII_PATTERNS` (redação) | `ModelArmorPlugin` (SDP de-identifica) | filtro `sdp` | prompt do self check |
| Conteúdo perigoso (RAI) | — | `ModelArmorPlugin` | filtro `rai` | prompt do self check |
| URI maliciosa | — | `ModelArmorPlugin` | `malicious_uris` | — |
| Formato / alucinação numérica | `guard_output` (contrato + grounding) | — | — | `self check output` |
| Fora de escopo | `guard_judge` | `LlmJudgePlugin` | parcialmente (RAI) | **dialog rails** (Colang) |
| Ação / autonomia | `guard_tool_call`, `interrupt` | `before_tool_callback` | — | — |
| Custo / laço infinito | `BudgetGuard`, `recursion_limit` | `BudgetPlugin` | cotas do projeto | — |

Leitura da tabela: **não existe ferramenta que preencha a coluna inteira**.
Model Armor não sabe se `47,3%` foi inventado — só o nosso código sabe o que
estava no payload. E o nosso código não acompanha as técnicas de jailbreak novas
que a Google incorpora ao template toda semana.

## Fail-open vs fail-closed

`GUARDRAIL_FAILURE_MODE=open|closed` (padrão `closed`).

Quando um backend externo cai (Model Armor fora do ar, quota do juiz esgotada), o
guardrail devolve `guardrail_unavailable` e:

- `closed`: veredito `block`. O agente para. É o certo para ação com efeito
  financeiro.
- `open`: veredito `allow`, com o motivo registrado. É defensável para um
  assistente de leitura, onde indisponibilidade do rail não pode virar
  indisponibilidade do produto.

O que **não** é defensável é isso ser implícito. A pergunta de arquitetura da
aula: "quando o seu guardrail cai, o seu agente para ou continua? E quem decidiu
isso?"

## Onde cada coisa vive

```
src/guardrails/
  base.py           # Verdict, traced_guardrail, failure mode, as_mapping
  input_rail.py     # Ex. 1 — regex, PII, tamanho
  output_rail.py    # Ex. 2 — contrato Pydantic + grounding numérico
  tool_policy.py    # Ex. 3 — política da tool (nunca vem do prompt)
  human_gate.py     # Ex. 3 — interrupt
  llm_judge.py      # Ex. 4 — Gemini juiz sob demanda
  model_armor.py    # Ex. 5 — SDK, mock, inline, floor
  adk_plugins.py    # Ex. 4/5/7 como plugins do ADK
  nemo_rail.py      # Ex. 6 — opcional
  budget.py         # Ex. 7 — teto de chamadas e caracteres
  checkpointing.py  # checkpointer + graph_config (thread + recursion_limit)
src/nodes_guardrails.py   # nós e roteadores (src/nodes.py fica intocado)
src/tools/execute_action.py  # efeito colateral simulado, com guardrail interno
```

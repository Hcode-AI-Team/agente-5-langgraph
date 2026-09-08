# NeMo Guardrails x Model Armor (Exercício 6)

Duas respostas para a mesma pergunta — "onde ficam as regras?" — com
consequências bem diferentes de operação.

## Comparação

| Dimensão | NeMo Guardrails (NVIDIA) | Model Armor (Google) |
|----------|--------------------------|----------------------|
| Onde as regras vivem | arquivos no repositório (`nemo/config.yml`, `prompts.yml`, `rails.co`) | template no projeto GCP (`bv-risk-guard`) |
| Quem atualiza | você | a Google, continuamente |
| Portabilidade | roda em qualquer nuvem e on-premise | ligado ao Google Cloud |
| Tipos de rail | 5: input, output, dialog, retrieval, execution | input e output (prompt / resposta) |
| Dialog rails (Colang) | **sim** — fluxos de conversa, recusa com redirecionamento | não |
| Detecção especializada | NemoGuard NIMs self-hosted (jailbreak, tópico, segurança) | filtros gerenciados: `pi_and_jailbreak`, `rai`, `sdp`, `malicious_uris`, `csam` |
| PII | via prompt do self check (ou integração externa) | filtro `sdp` nativo, com **de-identificação** do texto |
| Custo | infraestrutura própria + chamadas de LLM do self check | por chamada de API, sem infra |
| Latência | uma ou mais chamadas de LLM por rail | uma chamada de API dedicada (mais previsível) |
| Zero-código | não — sempre precisa do runtime no caminho | **sim** (inline, floor settings, Agent Gateway) |
| Auditoria | diff no Git | console + Cloud Audit Logs |
| Versionamento | Git, natural | versão do template, gerenciada na plataforma |

## Quando usar cada um

**Model Armor** quando o agente roda no Google Cloud e o valor está em não
manter regra de segurança na mão: as técnicas de jailbreak mudam toda semana e
manter um regex acompanhando isso é uma dívida que ninguém paga. Ganho decisivo:
floor settings e Agent Gateway protegem o agente **publicado**, inclusive
chamadas que não passam pelo nosso código.

**NeMo Guardrails** quando:

- é preciso rodar fora do Google (multi-cloud, on-premise, requisito regulatório);
- as regras precisam ser revisadas em pull request pelo time de compliance;
- há necessidade de **dialog rails** — recusar com redirecionamento, manter o
  usuário dentro de um escopo de conversa. Isso o Model Armor não faz, porque não
  é problema de segurança e sim de produto.

**Os dois** é a resposta honesta para um banco: Model Armor como pedágio
gerenciado (camada de plataforma) e NeMo, ou o nosso próprio `guard_input`, como
regra de negócio versionada no repositório. Eles não competem pela mesma vaga.

## O que este repositório demonstra

```bash
# NeMo em mock (padrão) — mesma estrutura de veredito, sem instalar nada
GUARDRAIL_NEMO=true python -m src.main \
  --scenario scenarios/cenario_injecao.json --guardrails

# NeMo de verdade
pip install -r requirements-nemo.txt
GUARDRAIL_NEMO=true NEMO_BACKEND=nemo python -m src.main \
  --scenario scenarios/cenario_injecao.json --guardrails
```

Os arquivos de configuração ficam em [`nemo/`](../../nemo/):

- `config.yml` — modelo `main` (`google_genai` / `gemini-2.5-flash`) e os rails
  `self check input` / `self check output`;
- `prompts.yml` — os prompts do self check, em português, focados nos quatro
  problemas do nosso caso: instruir o agente, sair do escopo de risco de mercado,
  dado pessoal e ordem embutida em texto de terceiro;
- `rails.co` — Colang 1.0 com `define flow off topic` e
  `define flow embedded order`, os dialog rails que recusam **e explicam**.

O rail entra na mesma posição do `guard_model_armor_in`, então dá para rodar os
dois lado a lado e comparar latência no Langfuse:

```bash
GUARDRAIL_NEMO=true MODEL_ARMOR_BACKEND=mock GUARDRAIL_MODEL_ARMOR=true \
  python -m src.main --scenario scenarios/cenario_injecao.json \
  --guardrails --print-graph
```

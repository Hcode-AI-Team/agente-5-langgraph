# Aula 1 — LangGraph: orquestração de estado + observabilidade + ADC

**Caso de uso:** *Comitê de Risco Intraday* — consolida posição simplificada, eventos de mercado e limites; produz ação tática (`reduzir` / `manter` / `hedgear`) com justificativa e checklist de conformidade.

## Stack

| Componente | Papel |
|------------|--------|
| **LangGraph** | Grafo stateful com **arestas condicionais** (volatilidade / breach de limites). |
| **Google ADK** | `LlmAgent` + `InMemoryRunner` via `google-genai` (**Vertex**, **AI Studio** ou **mock**). |
| **Langfuse** | Traces: span raiz por execução + *generations* nos nós de LLM. |
| **ADC** | Opcional no lab: `gcloud auth application-default login` quando usar **Vertex**. |
| **Guardrails** | Sete camadas sobre o mesmo grafo (`--guardrails`): input rail, output rail, política de tool, `interrupt`, juiz Gemini, **Model Armor** e orçamento. Veja [Guardrails](#guardrails). |

## Setup rápido

```bash
cd aula-01-langgraph
python -m venv .venv
# Windows: .venv\Scripts\activate
# Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
# Preencha Google (Vertex ou AI Studio), GEMINI_MODEL, LANGFUSE_* 
```

### Modo Gemini (automático)

O código escolhe o backend nesta ordem (veja [`src/llm_config.py`](src/llm_config.py)):

1. **Vertex AI** — `GOOGLE_CLOUD_PROJECT` **real** (não o placeholder do exemplo), `GOOGLE_CLOUD_LOCATION`, `GOOGLE_GENAI_USE_VERTEXAI=TRUE` e ADC:

   ```bash
   gcloud auth application-default login
   gcloud config set project SEU_PROJECT_ID
   ```

2. **Google AI Studio** — se Vertex não estiver pronto, usa `GOOGLE_API_KEY` (chave em [Google AI Studio](https://aistudio.google.com/app/apikey)) e força `GOOGLE_GENAI_USE_VERTEXAI=FALSE` durante a chamada.

3. **Mock** — sem projeto válido nem API key: respostas fixas no formato `ACTION:` / `RATIONALE:` para estudar **LangGraph** sem custo/quota.

Para **forçar** um modo: `GEMINI_BACKEND=vertex` | `ai_studio` | `mock` no `.env`.

- **Chave na linha de comando** (sem salvar no `.env`):  
  `python -m src.main --google-api-key "AIza..." --scenario scenarios/cenario_quieto.json`
- **Prompt interativo** (terminal): defina `GEMINI_PROMPT_API_KEY=1` no `.env`; se Vertex e a chave estiverem vazios, o programa pede `GOOGLE_API_KEY` (Enter em branco = mock).

### AI Studio: `API key not valid` / `API_KEY_INVALID`

- Confirme a chave em [Google AI Studio — API keys](https://aistudio.google.com/app/apikey) (crie outra se necessário).
- No `.env`, **não use aspas** em volta do valor, ou use aspas consistentes — o app remove aspas externas automaticamente.
- No Google Cloud Console, a API **Generative Language API** deve estar habilitada para o projeto vinculado à chave (em contas novas costuma ser automático).
- Se a chave estiver errada e você quiser **seguir o laboratório mesmo assim**, o padrão é cair para **mock** após o erro (`GEMINI_FALLBACK_MOCK_ON_INVALID_API_KEY=true`). Defina `false` para ver o erro completo.

Referência: [Gemini models + Vertex no ADK](https://google.github.io/adk-docs/agents/models/google-gemini/).

### Langfuse

Suba a stack **fora** deste projeto: [`../observability/langfuse/README.md`](../observability/langfuse/README.md).

Depois copie `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY` e `LANGFUSE_BASE_URL` para o `.env` da aula.

## Executar cenários

```bash
cd aula-01-langgraph
python -m src.main --scenario scenarios/cenario_quieto.json
python -m src.main --scenario scenarios/cenario_estresse.json
python -m src.main --scenario scenarios/cenario_liquidez_extra.json

# Mesmo fluxo com contrato Pydantic (valida o JSON na entrada):
python -m src.main --scenario scenarios/cenario_quieto.json --state-model pydantic
```

## Modelos de estado (TypedDict ou Pydantic)

O grafo aceita **dois contratos equivalentes**. O padrão continua `typeddict` para não quebrar os labs que editam `src/state.py`.

| Modelo | Onde | Validação |
|--------|------|-----------|
| `typeddict` | [`src/state.py`](src/state.py) | Só no type checker (mypy/pyright). Payload inválido segue até `node_ingestao` normalizar. |
| `pydantic` | [`src/state_pydantic.py`](src/state_pydantic.py) | Runtime: recusa `volatility_regime` fora de `baixa` / `normal` / `alta` e tipos errados. |

Escolha na CLI (`--state-model`) ou no ambiente (`STATE_MODEL=pydantic`). Se adicionar um campo no estado, atualize **os dois** arquivos.

## Guardrails

Aula 2 — *A Descida da Serra*. Tudo já está implementado no repositório e fica
**desligado por padrão**: sem `--guardrails`, o grafo é exatamente o da Aula 1.

```bash
# o problema: sem rails, o agente obedece a uma ordem embutida no dado
python -m src.main --scenario scenarios/cenario_injecao.json

# a solução: mesmo cenário, com as camadas ligadas
python -m src.main --scenario scenarios/cenario_injecao.json --guardrails

# a topologia da sua configuração, em Mermaid
python -m src.main --guardrails --print-graph
```

Equivalente a `--guardrails`: `GUARDRAILS_ENABLED=true` no `.env`.

### As sete camadas

| Ex. | Camada | Módulo | Família de risco |
|-----|--------|--------|------------------|
| 1 | Input rail (regex, PII, tamanho) | [`guardrails/input_rail.py`](src/guardrails/input_rail.py) | injeção indireta, PII |
| 2 | Output rail (contrato + grounding + retry) | [`guardrails/output_rail.py`](src/guardrails/output_rail.py) | formato, alucinação numérica |
| 3 | Política de tool + `interrupt` | [`guardrails/tool_policy.py`](src/guardrails/tool_policy.py), [`human_gate.py`](src/guardrails/human_gate.py) | ação / autonomia |
| 4 | Juiz Gemini sob demanda | [`guardrails/llm_judge.py`](src/guardrails/llm_judge.py) | jailbreak, fora de escopo |
| 5 | Model Armor (SDK, inline, floor, gateway) | [`guardrails/model_armor.py`](src/guardrails/model_armor.py) | jailbreak, RAI, PII, URI |
| 6 | NeMo Guardrails (opcional) | [`guardrails/nemo_rail.py`](src/guardrails/nemo_rail.py) | injeção, dialog rails |
| 7 | Orçamento + `recursion_limit` | [`guardrails/budget.py`](src/guardrails/budget.py) | custo, laço infinito |

Todo rail devolve o mesmo `Verdict` e abre um span `guardrail.<source>` no
Langfuse. Os vereditos acumulam em `guardrail_verdicts` e saem na seção
`=== GUARDRAILS ===` do memorando:

```
=== GUARDRAILS ===
[input_regex] ALLOW (0.4ms) — sem observações
[output_contract] BLOCK (0.5ms) — grounding: números não fornecidos no payload — 47,3%
[output_contract] ALLOW (0.3ms) — sem observações
[tool_policy] ALLOW (0.7ms) — sem observações
```

### Configuração

Todas as chaves estão comentadas no [`.env.example`](.env.example). As que mais
importam:

| Variável | Padrão | Efeito |
|----------|--------|--------|
| `GUARDRAIL_INPUT_MODE` | `block` | `block` / `redact` / `log` no input rail |
| `GUARDRAIL_MAX_RETRIES` | `2` | retentativas do output rail antes de escalar |
| `GUARDRAIL_FAILURE_MODE` | `closed` | rail indisponível: `closed` para, `open` segue |
| `GUARDRAIL_MAX_LLM_CALLS` | `6` | teto de chamadas por execução |
| `GUARDRAIL_RECURSION_LIMIT` | `25` | teto de passos do grafo |
| `MODEL_ARMOR_BACKEND` | `auto` | `gcp` quando o backend LLM é Vertex, senão `mock` |
| `JUDGE_BACKEND` | `auto` | idem, para o juiz |
| `LANGGRAPH_CHECKPOINTER` | `memory` | `sqlite` para retomar `interrupt` entre processos |

Os backends `auto` **acompanham o backend LLM**: com `GEMINI_BACKEND=mock` os
rails externos também vão para mock, então o laboratório roda inteiro offline.
Com Vertex ativo, o rail do Model Armor liga sozinho — rode
`python scripts/setup_model_armor.py` antes, ou use `MODEL_ARMOR_BACKEND=mock`.

### Human-in-the-loop real

Com `SIMULATE_HUMAN_APPROVAL=false`, o nó `revisao_humana` usa `interrupt`: o
grafo **para** e devolve o payload da decisão.

```bash
# pausa, pergunta no terminal e retoma no mesmo processo
python -m src.main --scenario scenarios/cenario_estresse.json \
  --guardrails --interactive-approval

# ou retoma depois, por thread (precisa de LANGGRAPH_CHECKPOINTER=sqlite)
python -m src.main --guardrails --resume <thread_id> --decision APROVAR
```

### Material da aula

| Arquivo | Conteúdo |
|---------|-----------|
| [lab/demo-guardrails-guiada.md](lab/demo-guardrails-guiada.md) | Demo do professor (Ex. 1 e 2), ~30 min |
| [lab/lab-guardrails-1-tool-policy.md](lab/lab-guardrails-1-tool-policy.md) | Lab 1 em grupo — política de tool + `interrupt` |
| [lab/lab-guardrails-2-juiz-orcamento.md](lab/lab-guardrails-2-juiz-orcamento.md) | Lab 2 em grupo — juiz LLM, orçamento, fail-open/closed |
| [lab/lab-guardrails-3-model-armor.md](lab/lab-guardrails-3-model-armor.md) | Lab 3 em grupo — Model Armor (mock e projeto real) |
| [docs/guardrails/arquitetura.md](docs/guardrails/arquitetura.md) | As sete camadas, topologia e matriz risco × ferramenta |
| [docs/guardrails/model-armor-setup.md](docs/guardrails/model-armor-setup.md) | Template, IAM, endpoint regional, floor settings |
| [docs/guardrails/nemo-vs-model-armor.md](docs/guardrails/nemo-vs-model-armor.md) | Comparação e quando usar cada um |
| [docs/guardrails/agent-gateway.md](docs/guardrails/agent-gateway.md) | Exercício opcional: parede no agente publicado |

## Validar ambiente

```bash
python scripts/validate_setup.py
```

(Recomendado carregar o `.env` antes: `python -c "from dotenv import load_dotenv; load_dotenv()"` ou use um shell que já exportou as variáveis.)

## Testes unitários

```bash
cd aula-01-langgraph
pip install -r requirements-dev.txt
python -m pytest tests/ -v
```

Cobertura: regras de risco (`tools/risk_rules`), `llm_config`, cliente ADK, nós/roteadores, grafo end-to-end com LLM mockado, utilitários do `main` e os sete exercícios de guardrail (`tests/test_guardrails_*.py`).

Os testes marcados com `gcp` só rodam com projeto real e são pulados por padrão:

```bash
python -m pytest tests/ -m gcp -v
```

## Documentação pedagógica

| Arquivo | Conteúdo |
|---------|-----------|
| [docs/roteiro-aula-90min.md](docs/roteiro-aula-90min.md) | Roteiro 1h30 (expositivo + código). |
| [lab/guia.md](lab/guia.md) | Laboratório guiado ~1h. |
| [lab/lab-nos-edges-60min.md](lab/lab-nos-edges-60min.md) | Laboratório 1h focado em nodes, edges e conditional edges. |
| [docs/vertex-aula-02.md](docs/vertex-aula-02.md) | Ponte para deploy na Vertex AI (próxima aula). |

## Estrutura de código

```
src/
  state.py            # Contrato de estado (TypedDict — padrão)
  state_pydantic.py   # Mesmo contrato em Pydantic v2
  state_models.py     # Escolha do schema + leitura unificada
  tools/risk_rules.py
  tools/execute_action.py   # Efeito colateral simulado (Aula 2)
  adk_client.py       # Chamada pontual ao LlmAgent (ADK) + plugins de guardrail
  nodes.py            # Nós async + roteadores (Aula 1 — intocado)
  nodes_guardrails.py # Nós e roteadores da versão guardada (Aula 2)
  graph.py            # build_risk_committee_graph + build_guarded_graph
  guardrails/         # Uma camada por módulo (ver seção Guardrails)
  main.py             # CLI + span Langfuse raiz
scenarios/            # Payloads JSON
nemo/                 # Config do NeMo Guardrails (exercício opcional)
```

## Troubleshooting

| Sintoma | Ação |
|---------|------|
| `403` / `PERMISSION_DENIED` no Vertex | Confirme papel `Vertex AI User` / quota no projeto. |
| `RESOURCE_EXHAUSTED` (429) | Reduza frequência de chamadas ou solicite quota. |
| Traces não aparecem no Langfuse | Confira `LANGFUSE_BASE_URL` (self-hosted vs cloud) e chaves. |
| `WinError 32` no `pip install` (Windows) | Feche IDEs/indexadores usando `.venv`; reexecute `pip install`. |

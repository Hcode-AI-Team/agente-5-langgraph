# Aula 1 — LangGraph: orquestração de estado + observabilidade + ADC

**Caso de uso:** *Comitê de Risco Intraday* — consolida posição simplificada, eventos de mercado e limites; produz ação tática (`reduzir` / `manter` / `hedgear`) com justificativa e checklist de conformidade.

## Stack

| Componente | Papel |
|------------|--------|
| **LangGraph** | Grafo stateful com **arestas condicionais** (volatilidade / breach de limites). |
| **Google ADK** | `LlmAgent` + `InMemoryRunner` via `google-genai` (**Vertex**, **AI Studio** ou **mock**). |
| **Langfuse** | Traces: span raiz por execução + *generations* nos nós de LLM. |
| **ADC** | Opcional no lab: `gcloud auth application-default login` quando usar **Vertex**. |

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

Cobertura: regras de risco (`tools/risk_rules`), `llm_config`, cliente ADK, nós/roteadores, grafo end-to-end com LLM mockado e utilitários do `main`.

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
  adk_client.py       # Chamada pontual ao LlmAgent (ADK)
  nodes.py            # Nós async + roteadores
  graph.py            # StateGraph + conditional edges
  main.py             # CLI + span Langfuse raiz
scenarios/            # Payloads JSON
```

## Troubleshooting

| Sintoma | Ação |
|---------|------|
| `403` / `PERMISSION_DENIED` no Vertex | Confirme papel `Vertex AI User` / quota no projeto. |
| `RESOURCE_EXHAUSTED` (429) | Reduza frequência de chamadas ou solicite quota. |
| Traces não aparecem no Langfuse | Confira `LANGFUSE_BASE_URL` (self-hosted vs cloud) e chaves. |
| `WinError 32` no `pip install` (Windows) | Feche IDEs/indexadores usando `.venv`; reexecute `pip install`. |

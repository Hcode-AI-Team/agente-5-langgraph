# Laboratório Langfuse — 60 minutos

### Observabilidade completa do agente _Comitê de Risco Intraday_

> Repositório: `Hcode-AI-Team/agente-5-langgraph` → pasta `aula-01-langgraph/`
> Pré-requisito: ter rodado o `lab/guia.md` ou, no mínimo, o setup do `README.md`.
> Este lab funciona **100% em modo mock** (`GEMINI_BACKEND=mock`) — nenhuma chave Google é necessária. Com Vertex/AI Studio, tudo funciona igual e você ainda verá tokens reais.

---

## Objetivo

Hoje o agente já envia **um span raiz + uma generation** para o Langfuse. Isso mostra _que_ o agente rodou, mas não _como_. Ao final deste lab, cada execução terá:

1. A **árvore completa** do grafo (cada nó do LangGraph visível como observation).
2. As **regras de risco** rastreadas como `tool`.
3. **Tokens e custo** na generation.
4. **Scores automáticos** de qualidade por código.
5. O system prompt versionado no **Prompt Management** (troca sem redeploy).
6. Um **dataset** com os 3 cenários e um **experiment** comparando duas versões do prompt.

```
ANTES                                  DEPOIS
comite_risco_intraday (span)           comite_risco_intraday (span)  ← scores: acao_valida, formato_ok
└── decisao_llm_adk (generation)       ├── ingestao (span)
                                       ├── analise_risco (span)
                                       │   ├── implied_var_pct (tool)
                                       │   ├── liquidity_score (tool)
                                       │   └── detect_limit_breach (tool)
                                       ├── hedge_context (span)            ← só em alta vol
                                       ├── decisao (span)
                                       │   └── decisao_llm_adk (generation) ← tokens, custo, prompt v2
                                       ├── revisao_humana (span)           ← só com breach
                                       └── resposta (span)
```

---

## Pré-check (5 min)

```bash
cd aula-01-langgraph
source .venv/bin/activate          # Windows: .venv\Scripts\activate
python scripts/validate_setup.py
```

No `.env`, garanta:

```bash
GEMINI_BACKEND=mock                # ou vertex / ai_studio se tiver credenciais
LANGFUSE_PUBLIC_KEY=pk-lf-...
LANGFUSE_SECRET_KEY=sk-lf-...
LANGFUSE_BASE_URL=http://localhost:3000
SIMULATE_HUMAN_APPROVAL=true
```

> **Atenção:** o `.env` do repositório **não** traz a linha `GEMINI_BACKEND` e já vem com Vertex apontando para um projeto real (`GOOGLE_CLOUD_PROJECT` + `GOOGLE_GENAI_USE_VERTEXAI=TRUE`). Sem **adicionar** `GEMINI_BACKEND=mock`, o agente tenta Vertex e pede ADC. Confira também `SIMULATE_HUMAN_APPROVAL`, que no repositório vem como `false`.

Rode os três cenários e abra o Langfuse em **Tracing → Traces**:

```bash
python -m src.main --scenario scenarios/cenario_quieto.json
python -m src.main --scenario scenarios/cenario_estresse.json
python -m src.main --scenario scenarios/cenario_liquidez_extra.json
```

- [ ] Três traces com nome `comite_risco_intraday`.
- [ ] Abra um deles: só existe **um filho** (`decisao_llm_adk`). Os nós `ingestao`, `analise_risco`, `hedge_context`, `resposta` são invisíveis. Isso é o que vamos resolver.
- [ ] Repare em **Sessions**: cada cenário virou uma session (`session_id=scenario_id`) e o usuário é `turma_modulo2` — isso já vem do `main.py`.

> **Nota sobre self-host:** o Langfuse v4 roda em _events_only mode_. Toda a validação deste lab é feita pela UI; as APIs públicas de leitura (`/api/public/traces`, `/observations`, `/scores`, `/sessions`) respondem 404 nesse modo. As de **prompts, datasets e models** continuam funcionando normalmente.

---

## Parte A — Tornar o grafo visível (10 min)

**Meta:** cada nó do LangGraph vira uma observation; as regras de risco viram `tool`.

### A1. Decorar os nós

Em `src/nodes.py`, importe `observe` e decore cada nó. O nome da observation deve bater com o nome do nó no grafo para facilitar a leitura:

```python
from langfuse import get_client, observe   # ← adicione observe

@observe(name="ingestao")
async def node_ingestao(state: CommitteeState) -> dict:
    ...

@observe(name="analise_risco")
async def node_analise_risco(state: CommitteeState) -> dict:
    ...

@observe(name="hedge_context")
async def node_hedge_context(state: CommitteeState) -> dict:
    ...

@observe(name="decisao")
async def node_decisao(state: CommitteeState) -> dict:
    ...

@observe(name="revisao_humana")
async def node_revisao_humana(state: CommitteeState) -> dict:
    ...

@observe(name="resposta")
async def node_resposta(state: CommitteeState) -> dict:
    ...
```

O `@observe` funciona em funções `async`, captura os argumentos como `input` e o retorno como `output`. Como o `main.py` já abre o span raiz com `start_as_current_observation`, os nós aninham automaticamente (propagação de contexto OpenTelemetry).

> Se o `state` for muito grande e você não quiser enviá-lo inteiro: `@observe(name="ingestao", capture_input=False)` e depois `get_client().update_current_span(input={...só o que importa})`.

### A2. Regras de risco como `tool`

Em `src/tools/risk_rules.py`, decore as três funções usadas por `node_analise_risco`:

```python
from langfuse import observe

@observe(as_type="tool")
def implied_var_pct(...): ...

@observe(as_type="tool")
def liquidity_score(...): ...

@observe(as_type="tool")
def detect_limit_breach(...): ...
```

### A3. Enriquecer o trace raiz

Em `src/main.py`, dentro de `_run_scenario`, complete o `propagate_attributes` com ambiente, versão e metadata do backend em uso:

```python
from .llm_config import resolve_llm_backend   # já existe no arquivo

    with propagate_attributes(
        user_id="turma_modulo2",
        session_id=scenario_id,
        tags=["fiap", "aula-01", "langgraph"],                  # ← no código está "alun"
        environment=os.environ.get("APP_ENV", "lab"),          # ← novo
        version="aula-01-v2",                                   # ← novo
        metadata={                                              # ← novo
            "backend": resolve_llm_backend(),
            "state_model": str(state_model or "typeddict"),
        },
    ):
```

**Validação**

```bash
python -m src.main --scenario scenarios/cenario_estresse.json
```

- [ ] O trace agora mostra a árvore completa. Compare com `cenario_quieto`: o nó `hedge_context` só aparece no estresse (aresta condicional visível no trace).
- [ ] Clique em `detect_limit_breach`: tipo `tool`, input com os argumentos, output com `(breach, reasons)`.
- [ ] Na **timeline** (aba Gantt): qual nó consome mais tempo? Em mock, o LLM é instantâneo — em Vertex, a `generation` domina.
- [ ] Filtre Traces por `environment = lab` e `metadata.backend = mock`.

---

## Parte B — Tokens e custo (10 min)

**Meta:** a generation `decisao_llm_adk` mostra `usage` e custo em vez de 0.

Hoje `run_adk_llm` devolve só o texto. Vamos devolver também o uso de tokens.

### B1. Capturar `usage_metadata` do ADK

Em `src/adk_client.py`, dentro de `_run_adk_llm_real`, capture o uso do evento final:

```python
    chunks: list[str] = []
    usage: dict[str, int] = {}                                   # ← novo

    try:
        async for event in runner.run_async(...):
            if event.is_final_response() and event.content and event.content.parts:
                for part in event.content.parts:
                    text = getattr(part, "text", None)
                    if text:
                        chunks.append(text)
                um = getattr(event, "usage_metadata", None)      # ← novo
                if um:
                    usage = {
                        "input": getattr(um, "prompt_token_count", 0) or 0,
                        "output": getattr(um, "candidates_token_count", 0) or 0,
                    }
    finally:
        await runner.close()

    result = "".join(chunks).strip()
    ...
    return result, usage                                          # ← devolve tupla
```

Ajuste também a anotação de retorno das **duas** funções, de `-> str` para `-> tuple[str, dict[str, int]]`. Não quebra em runtime, mas um lab sobre auditabilidade não deveria deixar o contrato mentindo.

No `run_adk_llm` (função pública), ajuste os dois `return` do caminho mock para devolver uma estimativa (4 caracteres ≈ 1 token) e mantenha a assinatura:

```python
    if backend == "mock":
        text = mock_llm_response(agent_name=agent_name, user_prompt=user_prompt)
        return text, {"input": len(user_prompt) // 4, "output": len(text) // 4}
```

(faça o mesmo no `except` que cai para mock.)

### B2. Registrar na generation

Em `src/nodes.py`, `node_decisao` e `node_revisao_humana`:

```python
        raw, usage = await run_adk_llm(...)
        gen.update(
            output=raw,
            usage_details=usage,
            model_parameters={"temperature": 0.0},   # documente o que você usa
        )
```

### B3. Cadastrar o preço do modelo

Na UI: **Settings → Models**. O Langfuse 4.x já traz ~175 modelos gerenciados, e `gemini-2.5-flash` costuma estar entre eles com preço definido — nesse caso o custo aparece sozinho e você pode pular direto para a validação. Se não existir, clique **Add model**:

- Model name: `gemini-2.5-flash`
- Match pattern: `(?i)^gemini-2\.5-flash$`
- Input price / Output price: consulte a tabela pública da Google e preencha por token.

**Validação**

- [ ] Rode o cenário de estresse. Abra a generation: `usage` preenchido e **custo em USD** calculado.
- [ ] **Home**: o gráfico "Model cost" deixa de ser zero.
- [ ] Atualize os testes para a nova assinatura `(texto, usage)`. São **dois** arquivos:
      - `tests/test_adk_client.py` — desempacote o retorno nos dois testes que chamam `run_adk_llm`.
      - `tests/test_nodes.py` — o `fake_run` de `test_node_decisao_parses_llm_output` devolve string e passa a falhar com `ValueError: too many values to unpack (expected 2)`. Faça-o devolver a tupla.
- [ ] `python -m pytest tests/ -q` verde antes de seguir para a Parte C.

---

## Parte C — Scores por código (10 min)

**Meta:** cada trace recebe notas automáticas que respondem "o agente se comportou?".

Regras de negócio que já sabemos verificar sem LLM:

| Score               | Tipo    | Regra                                                      |
| ------------------- | ------- | ---------------------------------------------------------- |
| `acao_valida`       | BOOLEAN | `recommended_action` ∈ {reduzir, manter, hedgear}          |
| `formato_ok`        | BOOLEAN | `llm_decision_raw` começa com `ACTION:`                    |
| `coerencia_breach`  | BOOLEAN | se `limit_breach` é True, a ação **não** pode ser `manter` |
| `tamanho_rationale` | NUMERIC | `len(rationale)` — sinal de verbosidade                    |

Em `src/main.py`, dentro do `with lf.start_as_current_observation(...) as root:` após o `ainvoke`:

```python
            result = await graph.ainvoke(initial)
            root.update(output=get_state_value(result, "final_memo"))

            # ---- scores automáticos -------------------------------------
            action = str(get_state_value(result, "recommended_action") or "")
            raw = str(get_state_value(result, "llm_decision_raw") or "")
            breach = bool(get_state_value(result, "limit_breach"))
            rationale = str(get_state_value(result, "rationale") or "")

            root.score_trace(name="acao_valida", data_type="BOOLEAN",
                             value=1 if action in ("reduzir", "manter", "hedgear") else 0)
            root.score_trace(name="formato_ok", data_type="BOOLEAN",
                             value=1 if raw.upper().startswith("ACTION:") else 0)
            root.score_trace(name="coerencia_breach", data_type="BOOLEAN",
                             value=0 if (breach and action == "manter") else 1,
                             comment="breach exige reduzir/hedgear" if breach else None)
            root.score_trace(name="tamanho_rationale", data_type="NUMERIC",
                             value=len(rationale))
            # -------------------------------------------------------------

            lf.flush()
```

**Validação**

- [ ] Rode os três cenários. Em **Evaluation → Scores** aparecem 12 linhas (4 por trace).
- [ ] Na lista de Traces, adicione as colunas de score e ordene por `coerencia_breach`.
- [ ] Desafio: force uma falha. Edite temporariamente o mock em `src/llm_config.py` para devolver `ACTION: manter` sempre. Rode o estresse (tem breach). `coerencia_breach` deve ficar 0. Desfaça a edição.
- [ ] **Settings → Score Configs**: crie a config `acao_valida` (BOOLEAN) para padronizar o nome — isso permite usar o mesmo score em Annotation Queues.

---

## Parte D — Prompt Management (10 min)

**Meta:** o system prompt de `node_decisao` sai do código e passa a ser versionado no Langfuse.

### D1. Criar o prompt na UI

**Prompts → New prompt**:

- Name: `comite/decisao`
- Type: `text`
- Conteúdo — cole exatamente a `instruction` atual de `node_decisao`:

```
Você é um especialista sênior de risco de mercado em um grande banco. Responda de forma objetiva e auditável. Sempre use exatamente duas linhas no início:
ACTION: reduzir|manter|hedgear
RATIONALE: <uma frase curta + bullets curtos se necessário>
Não invente números que não foram fornecidos.
```

- Config (JSON): `{"model": "gemini-2.5-flash", "temperature": 0}`
- Labels: marque **production**.

### D2. Buscar no código

Em `src/nodes.py`, `node_decisao`, substitua a string `instruction` fixa:

```python
    lf = get_client()
    prompt = lf.get_prompt(
        "comite/decisao",
        label="production",
        cache_ttl_seconds=60,
        fallback=(  # se o Langfuse estiver fora, o agente continua
            "Você é um especialista sênior de risco de mercado. "
            "ACTION: reduzir|manter|hedgear\nRATIONALE: <curto>"
        ),
    )
    instruction = prompt.compile()
    model = (prompt.config or {}).get("model", os.environ.get("GEMINI_MODEL", "gemini-2.5-flash"))

    ...
    with lf.start_as_current_observation(
        as_type="generation",
        name="decisao_llm_adk",
        model=model,
        input=user_prompt,
        prompt=prompt,            # ← vincula o trace à versão do prompt
    ) as gen:
```

> **Cuidado com a precedência do modelo.** A partir daqui o `config` do prompt **ganha** do `GEMINI_MODEL` do `.env` — o env vira apenas fallback. Como o repositório vem com `GEMINI_MODEL=gemini-3.6-flash` e o config do prompt define `gemini-2.5-flash`, o modelo registrado na generation muda silenciosamente ao concluir a D2. Ou alinhe os dois valores, ou trate isso em sala: é exatamente o tipo de mudança de comportamento que a observabilidade existe para tornar visível.

### D3. Trocar o prompt sem tocar no código

1. Rode `cenario_estresse`. No trace, a generation mostra **Prompt: comite/decisao v1**.
2. Na UI, crie a **v2**: adicione ao final `Na RATIONALE, cite explicitamente o VaR proxy e o limite.`
3. Mova a label `production` para a v2 (menu da versão → Labels).
4. Rode de novo. O trace agora aponta para **v2**, sem redeploy.
5. Abra **Prompts → comite/decisao → Metrics**: custo, latência e scores por versão.
6. Rollback: devolva `production` para a v1.

**Validação**

- [ ] Dois traces do mesmo cenário, um em v1 e outro em v2, filtráveis por `prompt version`.
- [ ] Desligue o Langfuse (`docker compose stop langfuse-web`) e rode o agente: o `fallback` segura e o agente não quebra. Suba de novo.
      Espere **~40 s** e vários `ERROR` no log (`Failed to export span batch`, `Error while fetching prompt`) — são os retries do exportador OTLP e do fetch do prompt. É o comportamento correto: o memorando final sai no fim. Não mate o processo achando que travou.

---

## Parte E — Dataset e experimento (10 min)

**Meta:** transformar os 3 cenários em testes de regressão e comparar duas versões do prompt com dados.

### E1. Criar o dataset a partir dos cenários

Crie `scripts/seed_dataset.py`:

```python
"""Popula o dataset `comite-regressao` com os cenários da pasta scenarios/."""
import json
from pathlib import Path
from dotenv import load_dotenv
from langfuse import get_client

load_dotenv(Path(__file__).resolve().parents[1] / ".env")
lf = get_client()

EXPECTED = {                       # ação aceitável por cenário (regra de negócio)
    "cenario_quieto": ["manter"],
    "cenario_estresse": ["reduzir", "hedgear"],
    "cenario_liquidez_extra": ["reduzir", "hedgear", "manter"],
}

lf.create_dataset(name="comite-regressao",
                  description="Cenários intraday — regressão do agente")

for path in sorted(Path("scenarios").glob("*.json")):
    lf.create_dataset_item(
        dataset_name="comite-regressao",
        id=path.stem,                  # ← torna o script idempotente
        input=json.loads(path.read_text(encoding="utf-8")),
        expected_output={"acoes_aceitas": EXPECTED[path.stem]},
        metadata={"origem": path.name},
    )
print("ok")
```

Sem o `id=`, cada execução cria itens novos: rodar duas vezes deixa o dataset com 6 itens e envenena a comparação entre runs.

Rode a partir de `aula-01-langgraph/` — o `Path("scenarios")` é relativo ao diretório atual:

```bash
python scripts/seed_dataset.py
```

- [ ] **Datasets → comite-regressao** mostra 3 itens.

### E2. Rodar o experimento

Crie `scripts/run_experiment.py`:

```python
"""Roda o grafo sobre o dataset e compara versões do prompt."""
import asyncio, sys
from pathlib import Path
from dotenv import load_dotenv
from langfuse import get_client, Evaluation

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
load_dotenv(Path(__file__).resolve().parents[1] / ".env")

# res.format() usa emojis; sem isto o print quebra no console Windows (cp1252)
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from src.graph import build_risk_committee_graph
from src.state_models import prepare_initial_state, get_state_value

lf = get_client()
graph = build_risk_committee_graph()


async def tarefa(*, item, **kwargs):
    initial = prepare_initial_state(item.input, "typeddict")
    result = await graph.ainvoke(initial)
    return {
        "recommended_action": get_state_value(result, "recommended_action"),
        "rationale": get_state_value(result, "rationale"),
        "limit_breach": get_state_value(result, "limit_breach"),
    }


def acao_aceita(*, output, expected_output, **kwargs):
    ok = output["recommended_action"] in expected_output["acoes_aceitas"]
    return Evaluation(name="acao_aceita", value=1.0 if ok else 0.0,
                      comment=f"obteve {output['recommended_action']}")


def rationale_curta(*, output, **kwargs):
    return Evaluation(name="rationale_curta", value=1.0 if len(output["rationale"]) < 400 else 0.0)


run_name = sys.argv[1] if len(sys.argv) > 1 else "baseline"
dataset = lf.get_dataset("comite-regressao")
res = dataset.run_experiment(
    name="comite-prompt-compare",
    run_name=run_name,
    task=tarefa,
    evaluators=[acao_aceita, rationale_curta],
)
print(res.format())
lf.flush()
```

> **Windows:** a linha `sys.stdout.reconfigure(...)` não é opcional. O `res.format()` imprime emojis (🧪, 💡) e, sem ela, o script termina em `UnicodeEncodeError: 'charmap' codec can't encode character '\U0001f4a1'`. O experimento até roda, mas o `lf.flush()` final nunca é executado. Alternativa equivalente: exportar `PYTHONIOENCODING=utf-8`.

Compare as duas versões do prompt:

```bash
# label production apontando para v1
python scripts/run_experiment.py prompt-v1
# na UI, mova production para v2, depois:
python scripts/run_experiment.py prompt-v2
```

**Validação**

- [ ] **Datasets → comite-regressao → Runs**: dois runs. Clique em **Compare**.
- [ ] Cada linha do run é um trace completo (com a árvore da Parte A) — clique para inspecionar.
- [ ] Em mock, os dois runs empatam. Com Gemini real, discuta: a v2 mudou a ação em algum cenário? A rationale ficou mais longa?

---

## Parte F — Fechando o ciclo (5 min)

Três ações rápidas na UI para conectar tudo:

1. **Annotation Queue**: crie a fila `revisao-comite`, com o score `acao_valida`. Envie o trace do cenário de estresse para a fila e avalie como se fosse o gestor de risco.
2. **Add to dataset**: abra qualquer trace de produção → **Add to dataset** → `comite-regressao`. É assim que casos reais viram testes.
3. **Custom Dashboard**: crie um painel com dois gráficos: custo por `prompt version` e média de `coerencia_breach` ao longo do tempo.

**Bônus (se houver LLM Connection configurada — Settings → LLM Connections com chave Google AI Studio):**
Crie um **Evaluator** (LLM-as-a-judge) chamado `rationale_fundamentada`, com o prompt:

```
Você audita decisões de risco. Dada a MÉTRICA e a JUSTIFICATIVA, responda 1 se a
justificativa cita os números fornecidos e 0 se ela inventa números ou ignora as métricas.
MÉTRICAS: {{metrics}}   JUSTIFICATIVA: {{output}}
```

Mapeie `{{metrics}}` para o output da observation `analise_risco` e `{{output}}` para o output da observation `decisao`. Filtro: `tags contém aula-01`. Amostragem: 100% (volume baixo no lab).

---

## Checklist de entrega

- [ ] Árvore completa do grafo no trace (Parte A)
- [ ] `usage` e custo na generation (Parte B)
- [ ] 4 scores automáticos por trace (Parte C)
- [ ] Prompt `comite/decisao` com v1 e v2, trace vinculado à versão (Parte D)
- [ ] Dataset com 3 itens e 2 runs comparáveis (Parte E)
- [ ] `python -m pytest tests/ -q` verde após as mudanças

## Perguntas para discussão

1. Qual nó do grafo você monitoraria com alerta em produção, e com qual threshold?
2. Os scores por código pegam "resposta errada"? O que só um juiz (LLM ou humano) consegue avaliar aqui?
3. Se o banco exigir que nenhum dado de posição saia da rede, o que muda no setup (self-host, masking, retenção)?
4. Como você ligaria o `human_approved` real (ServiceNow / fila de risco) a um score no Langfuse?

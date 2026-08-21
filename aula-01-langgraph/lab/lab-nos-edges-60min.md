# Laboratorio Guiado (1 hora) - Nodes, Edges e Conditional Edges com LangGraph

## Objetivo do laboratorio

Ao final de 60 minutos, cada aluno deve ser capaz de:

1. Criar e editar **nodes** no LangGraph.
2. Conectar nodes com **edges** lineares.
3. Implementar **conditional edges** para ramificacoes de fluxo.
4. Validar, via execucao de cenarios, qual caminho o grafo percorreu.

Contexto do caso: **Comite de Risco Intraday** (acao final: `reduzir`, `manter`, `hedgear`).

---

## Estrutura de tempo (60 min)

- **Bloco 0 (5 min):** aquecimento e setup.
- **Bloco 1 (15 min):** criar/ajustar um node.
- **Bloco 2 (15 min):** criar um edge linear novo.
- **Bloco 3 (20 min):** adicionar conditional edge com 3 caminhos.
- **Bloco 4 (5 min):** checklist final + consolidacao.

---

## Pre-requisitos (antes de iniciar)

- Ambiente Python ativo na pasta `aula-01-langgraph`.
- Dependencias instaladas (`requirements.txt` e, opcionalmente, `requirements-dev.txt`).
- Execucao basica funcionando com:

```bash
python -m src.main --scenario scenarios/cenario_quieto.json
```

Se o provider Google nao estiver disponivel, use o modo mock:

```bash
# Windows (PowerShell): $env:GEMINI_BACKEND="mock"
# bash:
export GEMINI_BACKEND=mock
python -m src.main --scenario scenarios/cenario_quieto.json
```

---

## Bloco 0 (5 min) - Leitura guiada do fluxo atual

### Arquivos para abrir

- `src/state.py`
- `src/nodes.py`
- `src/graph.py`

### O que identificar rapidamente

1. Onde o estado e definido (`RiskCommitteeState`).
2. Quais nodes existem hoje.
3. Onde o grafo e montado (`StateGraph`, `add_node`, `add_edge`, `add_conditional_edges`).

### Checkpoint

Aluno consegue responder:
"Hoje, depois de `analise_risco`, para quais caminhos o grafo pode ir?"

---

## Bloco 1 (15 min) - Exercicio de Node

## Meta
Criar um node novo chamado `node_qualidade_dados` para enriquecer o estado com um resumo simples da qualidade dos dados de entrada.

### Passo 1 - Atualizar o estado

No arquivo `src/state.py`, adicionar um campo opcional:

- `data_quality_note: str`

> Dica: mantenha o estilo do `TypedDict` ja existente.

### Passo 2 - Implementar o node

No arquivo `src/nodes.py`, criar:

- `async def node_qualidade_dados(state: RiskCommitteeState) -> dict:`

Regra didatica sugerida:

- Se `notionals_usd <= 0`: `"DADO_CRITICO: nocional ausente ou invalido"`.
- Se `portfolio_book` vazio ou default: `"DADO_ALERTA: book nao informado"`.
- Caso contrario: `"DADO_OK: campos minimos consistentes"`.

Retornar apenas:

- `{"data_quality_note": "..."}`

### Passo 3 - Exibir no memo final

Ainda em `src/nodes.py`, atualizar `node_resposta` para incluir `data_quality_note` no texto final.

### Validacao do bloco

Rodar:

```bash
python -m src.main --scenario scenarios/cenario_quieto.json
```

Conferir se `final_memo` mostra a nota de qualidade.

### Criterio de pronto

- Campo novo existe no estado.
- Node roda sem quebrar o fluxo.
- Memo final exibe a informacao.

---

## Bloco 2 (15 min) - Exercicio de Edge linear

## Meta
Inserir `qualidade_dados` no fluxo principal antes da analise de risco.

### Passo 1 - Registrar o node no grafo

No arquivo `src/graph.py`:

1. Importar `node_qualidade_dados`.
2. Adicionar `workflow.add_node("qualidade_dados", node_qualidade_dados)`.

### Passo 2 - Ajustar edges lineares

Trocar a sequencia inicial de:

- `START -> ingestao -> analise_risco`

para:

- `START -> ingestao -> qualidade_dados -> analise_risco`

### Passo 3 - Verificacao do caminho

Rodar:

```bash
python -m src.main --scenario scenarios/cenario_estresse.json
```

Opcao didatica: incluir temporariamente um `logger.info` dentro de `node_qualidade_dados` para evidenciar a passagem.

### Criterio de pronto

- Grafo compila.
- Execucao passa por `qualidade_dados`.
- Resultado final continua saindo normalmente.

---

## Bloco 3 (20 min) - Exercicio de Conditional Edge (3 caminhos)

## Meta
Apos `analise_risco`, criar 3 possibilidades de fluxo:

1. `hedge_context` (quando volatilidade alta).
2. `alerta_liquidez` (quando liquidez piorada).
3. `decisao` (fluxo padrao).

### Passo 1 - Criar node `node_alerta_liquidez`

No `src/nodes.py`, adicionar:

- `async def node_alerta_liquidez(state: RiskCommitteeState) -> dict:`

Comportamento sugerido:

- Ler `liquidity_days` do estado.
- Retornar `{"hedge_context_note": "Liquidez pressionada; considerar execucao fatiada e protecao adicional."}`

> Reaproveitar `hedge_context_note` simplifica o laboratorio sem criar muitos campos.

### Passo 2 - Criar roteador condicional novo

No `src/nodes.py`, criar uma funcao de roteamento:

- Nome sugerido: `route_after_risk(state: RiskCommitteeState) -> Literal["hedge_context", "alerta_liquidez", "decisao"]`

Regras sugeridas:

1. Se `high_volatility` for `True` -> `"hedge_context"`.
2. Senao, se `liquidity_days > 5` -> `"alerta_liquidez"`.
3. Senao -> `"decisao"`.

### Passo 3 - Ligar no grafo

No `src/graph.py`:

1. Registrar node `alerta_liquidez`.
2. Substituir condicional antiga apos `analise_risco` por `route_after_risk`.
3. Definir `path_map` explicito com os 3 destinos.
4. Convergir os dois ramos de contexto em `decisao`:
   - `hedge_context -> decisao`
   - `alerta_liquidez -> decisao`

### Passo 4 - Validar os 3 caminhos

#### Cenario A: quieto (deve ir direto para decisao)
```bash
python -m src.main --scenario scenarios/cenario_quieto.json
```

#### Cenario B: estresse (deve passar por hedge_context)
```bash
python -m src.main --scenario scenarios/cenario_estresse.json
```

#### Cenario C: liquidez extra (deve passar por alerta_liquidez)
```bash
python -m src.main --scenario scenarios/cenario_liquidez_extra.json
```

Se precisar, use log temporario para provar o caminho de execucao.

### Criterio de pronto

- Condicional com 3 caminhos funcionando.
- Pelo menos 1 cenario confirmado para cada caminho.
- Fluxo final ainda entrega `final_memo`.

---

## Bloco 4 (5 min) - Fechamento e validacao final

## Checklist de entrega (aluno)

- [ ] Criei/atualizei ao menos 1 node de enriquecimento de estado.
- [ ] Inseri node novo no fluxo com edge linear.
- [ ] Implementei conditional edge com 3 rotas.
- [ ] Executei os 3 cenarios e validei os caminhos.
- [ ] Mantive o retorno final do agente funcionando.

---

## Rubrica rapida para o professor (avaliacao)

Cada item vale 0, 1 ou 2 pontos (maximo: 10):

1. **Node correto** (assinatura, leitura de estado, retorno parcial).
2. **Edge linear correto** (ordem de execucao sem quebrar grafo).
3. **Conditional edge correto** (regras claras e path_map explicito).
4. **Validacao por cenarios** (evidencia de teste dos 3 caminhos).
5. **Qualidade de codigo** (clareza, nomes, sem hardcode perigoso).

Faixas sugeridas:

- 9-10: dominio excelente.
- 7-8: bom dominio, pequenos ajustes.
- 5-6: entendimento parcial.
- 0-4: precisa reforcar fundamentos.

---

## Dificuldades comuns (e como destravar rapido)

1. **Erro de import no grafo**
   - Conferir se o node foi importado em `src/graph.py`.

2. **Condicional nunca entra no ramo esperado**
   - Revisar nomes de campos no estado (`high_volatility`, `liquidity_days`).
   - Garantir que a funcao roteadora retorna strings exatamente iguais ao `path_map`.

3. **Memo final sem novo campo**
   - Verificar se `node_resposta` realmente le o campo adicionado.

4. **Fluxo quebra em provider**
   - Forcar `GEMINI_BACKEND=mock` para foco no conceito de grafo.

---

## Extensao (se sobrar tempo)

1. Adicionar um quarto caminho condicional para `revisao_humana_imediata` quando houver dois sinais simultaneos (alta vol + baixa liquidez).
2. Criar teste unitario para a funcao roteadora nova.
3. Incluir um campo `route_taken` no estado para auditoria explicita do caminho.

---

## Mensagem final para os alunos

Se voce domina este laboratorio, voce ja consegue:

- modelar decisao com estado,
- separar regra deterministica de interpretacao por LLM,
- e desenhar fluxos robustos com LangGraph para casos reais de negocio.


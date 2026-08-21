# Laboratório guiado — Pipeline n8n: Google Drive → Vertex AI (RAG / ingestão)

**Duração sugerida:** 90–120 minutos  
**Ferramenta:** [n8n](https://n8n.io/) (self-hosted ou cloud)  
**Objetivo:** **montar do zero** no n8n o fluxo **“Google Drive to Vertex AI RAG Document Ingestion Pipeline”**: detectar PDFs novos ou alterados, extrair texto, fatiar em chunks, gerar embeddings no Vertex AI, gravar no **Vector Search** e registrar estado no **Firestore** — sem reprocessar arquivos inalterados.

> **Importante:** não há importação de JSON neste roteiro. Você cria cada nó, configura e conecta na ordem indicada.

---

## O que você vai construir (visão geral)

```mermaid
flowchart LR
  A[Trigger Drive] --> B[Firestore: ler estado]
  B --> C{Arquivo novo ou mudou?}
  C -->|Não| Fim[Encerra]
  C -->|Sim| D[Download PDF]
  D --> E[Extrair texto]
  E --> F[Chunk + IDs]
  F --> G[Loop em lotes]
  G --> H[Embedding Vertex]
  H --> I[Upsert Vector Search]
  I --> G
  G --> J[Preparar estado]
  J --> K[Firestore: upsert]
```

**Conceitos:** gatilho por pasta, idempotência (hash), chunking com sobreposição, batch loop, APIs REST do Vertex AI, credencial de **Service Account** (Google API).

---

## Pré-requisitos (antes de começar)

### 1. Google Cloud

- Projeto com faturamento habilitado.
- APIs ativadas (Console → Biblioteca), conforme o GCP solicitar ao usar: **Vertex AI API**, **AI Platform API**, **Firestore** (Firebase).

### 2. Dados que você vai anotar

| Dado | Onde achar |
|------|------------|
| **ID do projeto** (string, ex.: `meu-projeto-dev`) | Cabeçalho do Console GCP |
| **Número do projeto** (só dígitos) | Página “Configurações do projeto” |
| **Região** (ex.: `us-east1` ou `southamerica-east1`) | Onde você criou o índice e o endpoint deve ser o **mesmo** |
| **ID do índice** Vector Search | Console Vertex AI → Vector Search → detalhes do índice |
| **Coleção Firestore** | Ex.: `rag_document_state` (crie se ainda não existir) |
| **Pasta no Google Drive** | Pasta de testes para PDFs |

### 3. Google Drive

- Pasta dedicada; a mesma conta será usada no OAuth do n8n (trigger + download).

### 4. n8n

- Instância recente, com acesso aos nós: Google Drive Trigger, Google Drive, Extract from File, Code, Set, Split in Batches, HTTP Request, IF, Google Firebase Cloud Firestore.

---

## Segurança

- Não commite credenciais nem chaves JSON em repositório público.
- Use workflow **Inactive** até validar URLs e permissões.

---

## Parte 0 — Credenciais (faça antes ou em paralelo aos primeiros nós)

Crie três credenciais em **Credentials** (nomes sugeridos entre aspas só para organização):

1. **Google Drive OAuth2 API** — para trigger e download.  
2. **Google Firebase Cloud Firestore OAuth2 API** — para ler/gravar estado.  
3. **Google API / Service Account** (JWT) — para os dois **HTTP Request** do Vertex. No GCP: conta de serviço + chave JSON + papéis para **Vertex AI** e **Vector Search** (upsert no índice).

Guarde a service account para os nós da Parte 4.

---

## Parte 1 — Workflow novo e trigger (5 min)

1. **Workflows** → **Add workflow** → renomeie para algo como `Drive → Vertex RAG (lab)`.
2. Deixe **Inactive**.
3. Adicione o primeiro nó (**+** no canvas):
   - Busque **Google Drive Trigger**.
   - **Nome exato do nó:** `New File in Drive` (os próximos passos usam esse nome em expressões).
4. Configure o trigger:
   - Credencial **Google Drive OAuth2**.
   - **Trigger on:** pasta específica → escolha a pasta de testes no Drive.
   - **Event:** arquivo criado (`fileCreated`).
   - **Poll times:** por exemplo a cada **1 minuto** (ajuste se a turma preferir).

---

## Parte 2 — Firestore: leitura e decisão “processar ou não?” (15 min)

### Nó 2 — `Check File State`

1. **+** → **Google Firebase Cloud Firestore**.
2. **Nome:** `Check File State`.
3. Operação equivalente a **obter documento** / **get** (conforme labels da sua versão do nó).
4. **Project ID:** o do seu Firebase/GCP (pode ser expressão `=` + ID fixo).
5. **Collection:** `rag_document_state`.
6. **Document ID:** `={{ $json.id }}` — aqui `$json` é o item vindo do trigger; `id` é o ID do arquivo no Drive.
7. Credencial Firestore OAuth2.
8. Ative opções que evitem falhar o fluxo inteiro quando o documento não existe (no export de referência: **Always Output Data** e **On Error: Continue**), para o próximo nó conseguir decidir.

**Conecte:** `New File in Drive` → `Check File State`.

### Nó 3 — `File Changed?`

1. **+** → **IF**.
2. **Nome:** `File Changed?`.
3. **Combinador:** **OR** (qualquer condição verdadeira → ramo “true”).
4. **Condição 1 — documento ainda não existe no Firestore**  
   - Expressão (ajuste ao que o n8n oferecer para “documento vazio” / resultado vazio do Firestore):  
     `={{ $('Check File State').item.json.isEmpty() }}`  
   - Operador: **is true** (booleano).
5. **Condição 2 — hash mudou**  
   - Esquerda: `={{ $('Check File State').item.json.hash }}`  
   - Direita: `={{ $('New File in Drive').item.json.md5Checksum }}`  
   - Operador: **not equals** (string).  
   - *Se o primeiro item do IF não tiver `md5Checksum` no contexto, use também `$('New File in Drive').item.json.md5Checksum` na direita.*

**Conecte:** `Check File State` → `File Changed?`.

**Regra:** saída **true** do IF = “preciso processar” → vai para o download. Saída **false** = não conecte a nada (fluxo encerra).

---

## Parte 3 — Download e extração de texto do PDF (10 min)

### Nó 4 — `Download File`

1. **+** → **Google Drive** (não é o trigger).
2. **Nome:** `Download File`.
3. **Operation:** Download.
4. **File ID:** `={{ $('New File in Drive').item.json.id }}`.
5. Mesma credencial OAuth do Drive.

**Conecte:** saída **true** de `File Changed?` → `Download File`.

### Nó 5 — `Extract Text from PDF`

1. **+** → **Extract from File** (às vezes agrupado em “Files”).
2. **Nome:** `Extract Text from PDF`.
3. **Operation:** PDF (extrair texto).

**Conecte:** `Download File` → `Extract Text from PDF`.

---

## Parte 4 — Chunking e IDs determinísticos (15 min)

### Nó 6 — `Chunk Text`

1. **+** → **Code** (JavaScript).
2. **Nome:** `Chunk Text`.
3. Cole o código abaixo (mesma lógica do projeto de referência: janela 1000 caracteres, sobreposição 200):

```javascript
const extractedText = $input.first().json.text || '';

const chunkSize = 1000;
const chunkOverlap = 200;

function chunkText(text, size, overlap) {
  const chunks = [];
  let start = 0;

  while (start < text.length) {
    const end = Math.min(start + size, text.length);
    const slice = text.slice(start, end);

    chunks.push({
      text: slice,
      metadata: {
        start: start,
        end: end,
        length: slice.length,
        chunkIndex: chunks.length
      }
    });

    start += (size - overlap);
    if (end >= text.length) break;
  }

  return chunks;
}

const chunks = chunkText(extractedText, chunkSize, chunkOverlap);

return chunks.map((chunk) => ({ json: chunk }));
```

**Conecte:** `Extract Text from PDF` → `Chunk Text`.

### Nó 7 — `Create Deterministic IDs`

1. **+** → **Set** (Edit Fields).
2. **Nome:** `Create Deterministic IDs`.
3. **Include other fields:** ligado (para manter `text`, `metadata`, etc.).
4. Adicione campo:
   - **Name:** `deterministic_id`
   - **Value:** `={{ $('Download File').item.json.id }}_{{ $itemIndex }}`
   - **Type:** string

**Conecte:** `Chunk Text` → `Create Deterministic IDs`.

---

## Parte 5 — Loop em lotes + Vertex AI (25 min)

### Nó 8 — `Loop Over Items`

1. **+** → **Split In Batches** (no n8n costuma aparecer como “Loop Over Items” ou similar).
2. **Nome:** `Loop Over Items`.
3. **Batch size:** `100` (ou menor para teste, ex. `5`).

**Conecte:** `Create Deterministic IDs` → `Loop Over Items` (entrada principal do nó de batch).

O nó tem **duas saídas**:

- Uma saída = **lotes a processar** (loop) → próximo embedding.
- Outra saída = **terminou todos os lotes** (done) → preparar estado no Firestore.

*(Os rótulos podem ser “0” e “1” ou “done”/“loop” conforme a versão; use a documentação do nó na sua tela.)*

### Nó 9 — `Generate Embeddings Batch`

1. **+** → **HTTP Request**.
2. **Nome:** `Generate Embeddings Batch`.
3. **Method:** POST.
4. **URL** (substitua `SEU_PROJECT_ID` e a região):

   `https://REGIAO-aiplatform.googleapis.com/v1/projects/SEU_PROJECT_ID/locations/REGIAO/publishers/google/models/text-embedding-004:predict`

5. **Authentication:** tipo compatível com **Google API** / service account (o mesmo padrão do n8n para Vertex).
6. **Header:** `Content-Type` = `application/json`.
7. **Body** — JSON, usando expressão para montar o payload:

   O corpo deve enviar o texto do chunk atual, por exemplo:

   `={{ JSON.stringify({ instances: [{ content: $json.text }] }) }}`

   *(Se o editor tiver modo “JSON” com expressão, adapte para a sintaxe que o n8n aceitar na sua versão.)*

8. Associe a credencial da **service account**.

**Conecte:** saída de **loop / batch** do `Loop Over Items` → `Generate Embeddings Batch`.

### Nó 10 — `Upsert Batch to Vector Search`

1. **+** → **HTTP Request**.
2. **Nome:** `Upsert Batch to Vector Search`.
3. **Method:** POST.
4. **URL** (substitua número do projeto, região e ID do índice):

   `https://REGIAO-aiplatform.googleapis.com/v1/projects/NUMERO_DO_PROJETO/locations/REGIAO/indexes/ID_DO_INDICE:upsertDatapoints`

5. Mesma autenticação Google API / service account.
6. **Body** — JSON com `datapoints`: para cada item, `datapointId` e o vetor de embedding vindo da resposta do passo anterior.

   Exemplo de estrutura (ajuste o caminho `predictions[0]...` após ver a resposta real do modelo na primeira execução):

   `={{ JSON.stringify({ datapoints: [{ datapointId: $('Create Deterministic IDs').item.json.deterministic_id, featureVector: $json.predictions[0].embeddings.values }] }) }}`

7. **Conecte:** `Generate Embeddings Batch` → `Upsert Batch to Vector Search`.
8. **Conecte de volta:** `Upsert Batch to Vector Search` → **entrada do mesmo** `Loop Over Items` (fecha o loop até acabarem os lotes).

**Dica:** rode só o nó de embedding uma vez com dados fixos e copie o caminho exato até o array de números na resposta.

---

## Parte 6 — Gravar estado no Firestore após o loop (10 min)

### Nó 11 — `Prepare State Data`

1. **+** → **Set**.
2. **Nome:** `Prepare State Data`.
3. Campos sugeridos (alinhados ao que o IF compara e ao upsert):

| Campo | Valor (expressão) |
|-------|-------------------|
| `file_id` | `={{ $('New File in Drive').item.json.id }}` |
| `file_name` | `={{ $('New File in Drive').item.json.name }}` |
| `hash` | `={{ $('New File in Drive').item.json.md5Checksum }}` |
| `last_processed` | `={{ $now }}` |

**Conecte:** saída **done** (fim dos lotes) do `Loop Over Items` → `Prepare State Data`.

### Nó 12 — `Update File State`

1. **+** → **Google Firebase Cloud Firestore**.
2. **Nome:** `Update File State`.
3. Operação **Upsert** (ou equivalente).
4. **Project ID**, **collection** `rag_document_state`, chave de upsert e colunas: configure de modo que o documento fique recuperável na próxima execução com o campo **`hash`** usado no IF (ex.: documento indexado por `file_id` ou pelo ID do Drive).  
5. Marque **Execute Once** se o nó oferecer (executar uma vez após todos os chunks, não por item).
6. Credencial Firestore.

**Conecte:** `Prepare State Data` → `Update File State`.

> **Consistência:** o IF compara `hash` (Firestore) com `md5Checksum` (Drive). Garanta que o upsert **persista** `hash` (ou o campo que você usou na condição 2).

---

## Parte 7 — Revisão das conexões (checklist visual)

Confira no canvas:

| De | Para |
|----|------|
| `New File in Drive` | `Check File State` |
| `Check File State` | `File Changed?` |
| `File Changed?` (true) | `Download File` |
| `Download File` | `Extract Text from PDF` |
| `Extract Text from PDF` | `Chunk Text` |
| `Chunk Text` | `Create Deterministic IDs` |
| `Create Deterministic IDs` | `Loop Over Items` |
| `Loop Over Items` (done) | `Prepare State Data` |
| `Loop Over Items` (loop) | `Generate Embeddings Batch` |
| `Generate Embeddings Batch` | `Upsert Batch to Vector Search` |
| `Upsert Batch to Vector Search` | `Loop Over Items` |
| `Prepare State Data` | `Update File State` |

---

## Parte 8 — Teste ponta a ponta (15 min)

1. Workflow **Inactive**; use **Execute workflow** quando o n8n permitir pinar dados do trigger, ou ative o trigger após validar credenciais.
2. Suba um **PDF pequeno** na pasta monitorada.
3. **Executions:** trigger → Firestore → IF → download → chunks → loop → HTTP 200.
4. Confira **Vector Search** e **Firestore**.
5. Segunda execução **sem mudar** o arquivo: espera-se **não** entrar no download (ramo false do IF).
6. Altere o arquivo ou substitua por outro checksum: novo processamento.

---

## Checklist de conclusão (aluno)

- [ ] Workflow criado **do zero**, sem importar JSON.
- [ ] Nomes dos nós conferem com a tabela (ou todas as expressões `$('...')` foram atualizadas).
- [ ] Três credenciais: Drive, Firestore, Service Account (Vertex).
- [ ] URLs com **projeto**, **região** e **ID do índice** corretos.
- [ ] Primeiro PDF indexado; estado gravado no Firestore.
- [ ] Reexecução sem mudança **não** reprocessa o pipeline principal.

---

## Solução de problemas (rápido)

| Sintoma | O que verificar |
|--------|------------------|
| 401/403 no Vertex | Papel da service account, APIs, projeto/região. |
| Embedding sem `predictions[0]...` | Inspecionar JSON da resposta; ajustar caminho no upsert. |
| Loop não termina | `Upsert` → volta ao **mesmo** `Split In Batches`; saída **done** → `Prepare State Data`. |
| IF sempre errado | `isEmpty()` do Firestore; comparação `hash` vs `md5Checksum`; nomes dos nós nas expressões. |

---

## Referência opcional (professor)

Um JSON exportado do mesmo pipeline pode existir em `lab/workflows/` **apenas** para conferência de parâmetros — **não** faz parte do roteiro do aluno.

---

**Fim do roteiro.** Se a interface do seu n8n diferir nos nomes de operações, siga o desenho lógico acima e os equivalentes na ajuda oficial do n8n.

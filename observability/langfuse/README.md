# Langfuse (observabilidade isolada)

Esta pasta existe **fora** do projeto Python do agente para reforçar a separação de responsabilidades: _observabilidade_ vs _domínio do agente_.

## Opções de implantação

### A) Self-hosted com Docker Compose (recomendado para a turma em laboratório)

1. Copie o ambiente:

   ```bash
   cp .env.example .env
   ```

2. **Altere** no `.env` os valores marcados como `CHANGEME` (senhas, `SALT`, `ENCRYPTION_KEY`, `NEXTAUTH_SECRET`).
   openssl rand -hex 32
3. Suba a stack:

   ```bash
   docker compose up -d
   ```

4. Acesse a UI: **http://localhost:3000**  
   Crie organização/projeto e gere **Public Key** e **Secret Key**.

5. No projeto do agente (`aula-01-langgraph`), configure:
   - `LANGFUSE_PUBLIC_KEY`
   - `LANGFUSE_SECRET_KEY`
   - `LANGFUSE_BASE_URL=http://localhost:3000` (ou a URL do seu host)

### B) Langfuse Cloud

Use o projeto hospedado na região correta (EU/US) e defina `LANGFUSE_BASE_URL` conforme a documentação oficial.

## Erro interno do servidor (500) / “Invalid environment variables”

Se a UI retornar **erro interno** e nos logs do `langfuse-web` aparecer `Invalid environment variables`, a causa mais comum é a **`ENCRYPTION_KEY`**.

- Deve ter **exatamente 64 caracteres** e apenas **0-9** e **a-f** (hexadecimal).
- Valores como `CHANGEME_64_hex_chars` **não são válidos** e derrubam o Next.js na subida.

Corrija no `.env`:

```bash
openssl rand -hex 32
```

Cole o resultado em `ENCRYPTION_KEY=` (64 caracteres). Reinicie:

```bash
docker compose down
docker compose up -d
docker compose logs langfuse-web --tail 50
```

Outras checagens:

- **`NEXTAUTH_URL`** deve coincidir com a URL que você usa no navegador (`http://localhost:3000` vs `http://127.0.0.1:3000` podem afetar sessão).
- **`DATABASE_URL`** deve usar a **mesma senha** que `POSTGRES_PASSWORD`.

## Validação rápida

Após subir o Langfuse, na UI:

1. **Settings → API Keys** — confirme que as chaves foram criadas.
2. Execute o agente da aula 1 com variáveis Langfuse definidas; deve aparecer um **trace** por execução.

## Segurança (contexto banco)

- Não exponha Postgres/Redis/Clickhouse para a rede corporativa sem firewall.
- O `docker-compose.yml` oficial do Langfuse costuma bindar serviços internos em `127.0.0.1`; mantenha esse padrão em ambientes sensíveis.

## Referência

- [Langfuse — Self-hosting](https://langfuse.com/docs/deployment/self-host)
- [Langfuse — Get Started](https://langfuse.com/docs/get-started)

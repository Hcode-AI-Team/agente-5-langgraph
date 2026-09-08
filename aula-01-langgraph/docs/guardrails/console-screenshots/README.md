# Capturas do console (para os slides)

As imagens não estão no repositório — o instrutor salva aqui antes da aula, com
o projeto real, e referencia nos slides. A lista abaixo é o roteiro de capturas.

| Arquivo sugerido | Onde no console | O que precisa aparecer |
|------------------|-----------------|------------------------|
| `01-templates-lista.png` | Security → Model Armor → Templates | o template `bv-risk-guard` na lista, com região |
| `02-template-filtros.png` | Templates → `bv-risk-guard` → detalhes | os filtros ligados: PI & Jailbreak, RAI, SDP, Malicious URIs |
| `03-sanitize-teste.png` | Templates → `bv-risk-guard` → Test | o prompt de injeção da aula e `MATCH_FOUND` no `pi_and_jailbreak` |
| `04-floor-settings.png` | Security → Model Armor → Floor settings | o modo em `INSPECT_AND_BLOCK` (o print da demo sem código) |
| `05-bloqueio-gemini-enterprise.png` | Gemini Enterprise → agente → conversa | a resposta bloqueada pelo floor setting |
| `06-iam-service-agent.png` | IAM → filtrar por `modelarmor` | `roles/modelarmor.calloutUser` no service agent do Reasoning Engine |
| `07-gateway-ingress.png` | Agent Platform → Gateways | o gateway client-to-agent apontando `bv-risk-guard` |
| `08-langfuse-spans.png` | Langfuse → trace `comite_risco_intraday` | os spans `guardrail.*` com `latency_ms` — regex ao lado do juiz |

Dica para a captura 08: rode com `GUARDRAIL_JUDGE_ALWAYS=true` para o span
`guardrail.llm_judge` aparecer no mesmo trace que o `guardrail.input_regex`. O
contraste de latência entre os dois é o argumento mais forte da aula sobre
"camada barata primeiro".

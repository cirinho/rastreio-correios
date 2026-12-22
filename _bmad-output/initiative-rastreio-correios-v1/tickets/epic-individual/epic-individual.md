---
id: "E01"
type: "epic"
title: "Consulta individual para o atendimento"
parent: "initiative-rastreio-correios-v1"
covers: ["CAP-1", "CAP-2", "CAP-3"]
okrs: ["OKR-1", "OKR-2", "OKR-3"]
invariants: ["INV-1", "INV-2", "INV-3", "INV-4", "INV-5", "INV-6", "INV-7", "INV-8", "INV-9", "INV-10", "INV-11", "INV-12", "INV-13"]
sources: ["_bmad-output/initiative-rastreio-correios-v1/initiative-rastreio-correios-v1.md", "docs/PRD.md", "docs/ProductBrief.md", "docs/Arquitetura.md", "docs/UX-Design.md", "README.md"]
refined: true
---

# E01 — Consulta individual para o atendimento

## Description

O atendente obtém uma resposta normalizada e reutiliza resultados válidos.

## Outcome

O atendente obtém uma resposta normalizada e reutiliza resultados válidos.

## OKRs

| ID e medida | Piso proposto | Alvo | Excelente proposto | Fonte em produção | Épicos |
|---|---:|---:|---:|---|---|
| **OKR-1 — Latência individual** | p95 < 20 s | p95 < 15 s | p95 < 10 s | Duração do GET sem cache, da entrada à resposta, incluindo fila | E01, E02 |
| **OKR-2 — Sucesso por objeto** | ≥ 90% | > 95% | ≥ 99% | Objetos elegíveis com resultado normalizado / objetos elegíveis solicitados | E01, E02 |
| **OKR-3 — Limitação em uso normal** | ≤ 1 ocorrência semanal | Zero na semana | Zero por quatro semanas seguidas | Logs de 429 da API e do portal, separados por origem | E01, E02, E03 |

## Invariants

- **INV-1 — Fonte única.** A aplicação deve obter os dados de rastreio exclusivamente do portal oficial dos Correios.
- **INV-2 — Serialização.** A instância deve executar no máximo uma consulta ao portal por vez em um único Chrome.
- **INV-3 — Cota de saída.** O worker deve limitar os envios a oito por IP em qualquer janela móvel de dez minutos.
- **INV-4 — Token único.** O worker deve usar um novo token Turnstile para cada envio, inclusive em repetições.
- **INV-5 — Cache válido.** A API deve servir cada resultado em cache sem novo acesso ao portal durante seu prazo de validade.
- **INV-6 — Contrato comum.** A API deve representar cada objeto bem-sucedido com os mesmos campos nas duas rotas.
- **INV-7 — Histórico expirado.** Se o portal indicar período inválido, a API deve classificar o objeto como `periodo_invalido` sem repetir a consulta.
- **INV-8 — Autorização.** Se `API_TOKEN` estiver configurado e o Bearer for ausente ou inválido, a API deve recusar o rastreio antes do cache.
- **INV-9 — Segredos.** O projeto deve manter credenciais fora do repositório.
- **INV-10 — Isolamento.** O worker e o parser devem encapsular as particularidades do portal para preservar o contrato público.
- **INV-11 — Fila limitada.** A fila FIFO deve admitir até 16 requisições em espera por no máximo 25 s cada.
- **INV-12 — Cota esgotada.** Se faltar cota para um envio, a API deve responder imediatamente com 429 e `Retry-After`.
- **INV-13 — Recuperação de sessão.** Se o portal recusar o CSRF com 403, o worker deve repetir a consulta uma única vez após renovar a sessão.

## Requirements

- **E01-REQ-0101 — Base executável e configuração.** Usar Python 3.12, uv, FastAPI, Pydantic e pytest offline.
- **E01-REQ-0102 — Base executável e configuração.** Preparar app, worker e tests/fixtures conforme Estrutura de pastas. Carregar configuração tipada e nunca registrar API_TOKEN.
- **E01-REQ-0103 — Base executável e configuração.** Adotar defaults de TTL positivo 60/30 min, negativo 15 min, pacing 8/10 min e fila 16/25 s.
- **E01-REQ-0201 — Schemas e erros comuns.** Definir ObjetoRastreio, Evento e ErroResponse conforme o contrato da UX. Manter situacao como string aberta.
- **E01-REQ-0202 — Schemas e erros comuns.** Serializar erros HTTP com erro, mensagem, detalhes e request_id. Usar X-Request-ID para correlação.
- **E01-REQ-0203 — Schemas e erros comuns.** Mapear 401 nao_autorizado, 422 codigo_invalido, 404 periodo_invalido, 429 rate_limit, 502 portal_indisponivel e 503 desafio_falhou. Receber Retry-After em segundos do controle de capacidade.
- **E01-REQ-0301 — Parser individual com fixtures.** Normalizar os campos do JSON individual em ObjetoRastreio. Distinguir Período inválido de formato inesperado.
- **E01-REQ-0302 — Parser individual com fixtures.** Preservar data e hora dos eventos conforme UX. Manter detalhes do formato restritos ao parser.
- **E01-REQ-0401 — Cache positivo e negativo.** Indexar resultados por código SRO normalizado. Usar TTL de 60 min, 30 min se o último evento indicar saída para entrega e 15 min para periodo_invalido.
- **E01-REQ-0402 — Cache positivo e negativo.** Preservar consultado_em do objeto em acertos e marcar cache verdadeiro. Não armazenar falhas transitórias.
- **E01-REQ-0501 — Admissão FIFO e pacing.** Executar uma consulta por vez. Admitir até 16 requisições aguardando na fila FIFO e limitar cada espera a 25 s.
- **E01-REQ-0502 — Admissão FIFO e pacing.** Contar cada envio na janela móvel de oito por 600 s, inclusive repetições. Cache e rejeições locais não consomem posição.
- **E01-REQ-0503 (OKR-3) — Admissão FIFO e pacing.** Se faltar cota, retornar 429 imediatamente com Retry-After até o primeiro envio sair da janela. Aplicar backoff a novos envios após 429 do portal.
- **E01-REQ-0504 — Admissão FIFO e pacing.** Remover espera vencida sem executar consulta. Usar 429 com Retry-After para saturação da fila.
- **E01-REQ-0601 — Estados da sessão em testes offline.** Modelar em adaptador simulado os resultados válidos, indisponibilidade, desafio inconclusivo e expiração de sessão.
- **E01-REQ-0602 — Estados da sessão em testes offline.** Se a primeira tentativa simulada retornar 403 de sessão, permitir uma única repetição após renovação simulada e nova reserva de cota.
- **E01-REQ-0603 — Estados da sessão em testes offline.** Separar a porta do adaptador do parser e da API. Reservar a integração real para acesso autorizado.
- **E01-REQ-0701 — Rastreio individual autenticado.** Integrar GET /v1/rastreio/{codigo} com validação SRO, cache e serviço individual.
- **E01-REQ-0702 — Rastreio individual autenticado.** Se API_TOKEN estiver definido, rejeitar Bearer ausente ou incorreto com 401 nao_autorizado antes de consultar cache. Usar comparação segura da biblioteca padrão.
- **E01-REQ-0703 (OKR-1) (OKR-2) — Rastreio individual autenticado.** Retornar 200 com objeto, 404 para periodo_invalido e envelope único para erros. Medir duração total sem cache, inclusive espera, e resultado por objeto.
- **E01-REQ-0801 — Adaptador do portal via navegador (Chrome/CDP).** Operar Google Chrome em modo headed sob Xvfb conectado via CDP na porta fixa `127.0.0.1:9333` (`--remote-debugging-port=9333`), com `--user-data-dir` persistente, `--no-sandbox` configurável (`CHROME_NO_SANDBOX`) e `--enable-unsafe-swiftshader`, exigindo saída IPv6 funcional para o desafio Turnstile.
- **E01-REQ-0802 — Adaptador do portal via navegador (Chrome/CDP).** Abrir `/app/index.php`, aguardar o campo `cf-turnstile-response` preenchido, preencher `#objeto`, clicar em `#b-pesquisar` e capturar a resposta do `POST` de `/app/resultado.php` (1 código) ou `/app/rastroMulti.php` (2..20 códigos), aguardando a renovação do token (`renovarTurnstile()`) após cada consulta.
- **E01-REQ-0803 — Adaptador do portal via navegador (Chrome/CDP).** Ao receber HTTP 403 (`"Atualize a página"` / CSRF expirado), recarregar `/app/index.php`, aguardar novo token Turnstile e executar retry único; mapear HTTP 429 do portal para `rate_limit` (acionando cooldown) e timeout/falha do desafio para `503 desafio_falhou`.

## Story Coverage Matrix

| Story | Título | Requisitos | Invariantes | OKRs |
|---|---|---|---|---|
| 1 | Base executável e configuração | E01-REQ-0101, E01-REQ-0102, E01-REQ-0103 | INV-9 | OKR-1, OKR-2, OKR-3 |
| 2 | Schemas e erros comuns | E01-REQ-0201, E01-REQ-0202, E01-REQ-0203 | INV-6, INV-8 | OKR-1, OKR-2, OKR-3 |
| 3 | Parser individual com fixtures | E01-REQ-0301, E01-REQ-0302 | INV-7, INV-10 | OKR-1, OKR-2, OKR-3 |
| 4 | Cache positivo e negativo | E01-REQ-0401, E01-REQ-0402 | INV-5, INV-7 | OKR-1, OKR-2, OKR-3 |
| 5 | Admissão FIFO e pacing | E01-REQ-0501, E01-REQ-0502, E01-REQ-0503, E01-REQ-0504 | INV-2, INV-3, INV-11, INV-12 | OKR-1, OKR-2, OKR-3 |
| 6 | Estados da sessão em testes offline | E01-REQ-0601, E01-REQ-0602, E01-REQ-0603 | INV-1, INV-4, INV-10, INV-13 | OKR-1, OKR-2, OKR-3 |
| 7 | Rastreio individual autenticado | E01-REQ-0701, E01-REQ-0702, E01-REQ-0703 | INV-5, INV-6, INV-7, INV-8 | OKR-1, OKR-2, OKR-3 |
| 8 | Adaptador do portal via navegador (Chrome/CDP) | E01-REQ-0801, E01-REQ-0802, E01-REQ-0803 | INV-1, INV-2, INV-4, INV-10, INV-13 | OKR-1, OKR-2, OKR-3 |

## Done when

- Confirmar com fixtures que a rota individual retorna 200 normalizado, 404 para período inválido e 401 antes do cache quando a autenticação falha.
- Confirmar com relógio simulado os TTLs de 60, 30 e 15 minutos, o limite FIFO de 16 requisições e a espera de até 25 s.
- Confirmar em testes offline o limite de oito envios em 600 s, o 429 com `Retry-After` e a única repetição simulada após expiração da sessão.
- Verificar os registros de latência, resultado por objeto e origem do 429. A avaliação em produção segue OQ-5.

## Boundaries

- Aplicar as exclusões da iniciativa.

## References

- parent — _bmad-output/initiative-rastreio-correios-v1/initiative-rastreio-correios-v1.md
- docs/PRD.md
- docs/ProductBrief.md
- docs/Arquitetura.md
- docs/UX-Design.md
- README.md

## Notes

- Decision: 2026-12-22 — Preservar o nome e a cobertura do PRD para E01.
- Decision: 2026-12-22 — Refinamento aprovado para as oito stories (incluindo o adaptador real Chrome/CDP na story 8).

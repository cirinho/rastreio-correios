---
title: "Checklist Operacional de Aceite UX/DX por Story — rastreio-correios (v1)"
status: final
created: "2026-12-22"
updated: "2026-12-22"
sources:
  - UX-Design.md
  - Arquitetura.md
  - PRD.md
  - ../_bmad-output/initiative-rastreio-correios-v1/tickets/tickets.toml
---

# Checklist Operacional de Aceite UX/DX por Story — rastreio-correios (v1)

> **Para o implementador:** guia prático de verificação de UX/DX (contratos JSON, mensagens em `pt-BR`, headers HTTP, erros, OpenAPI e diagnósticos) para cada uma das **11 stories** da `v1` (`E01`..`E03`). Não reabra decisões já fechadas: lote deduplica `2..20` códigos únicos preservando 1ª ocorrência; envelope de lote `{total, sucesso, falha, consultado_em, resultados[{codigo, ok, rastreio, erro, mensagem}]}`; `401 nao_autorizado`; cache `60/30 min` + negativo `15 min`; pacing `8/10 min`; fila `16/25 s`; retry único em `403` CSRF.

## Sumário

- [Mapa rápido de validação por story](#mapa-rápido-de-validação-por-story)
- [Épico E01 — Consulta individual para o atendimento (7 stories)](#épico-e01--consulta-individual-para-o-atendimento-7-stories)
  - [E01-S1 — Base executável e configuração](#e01-s1--base-executável-e-configuração)
  - [E01-S2 — Schemas e erros comuns](#e01-s2--schemas-e-erros-comuns)
  - [E01-S3 — Parser individual com fixtures](#e01-s3--parser-individual-com-fixtures)
  - [E01-S4 — Cache positivo e negativo](#e01-s4--cache-positivo-e-negativo)
  - [E01-S5 — Admissão FIFO e pacing](#e01-s5--admissão-fifo-e-pacing)
  - [E01-S6 — Estados da sessão em testes offline](#e01-s6--estados-da-sessão-em-testes-offline)
  - [E01-S7 — Rastreio individual autenticado](#e01-s7--rastreio-individual-autenticado)
- [Épico E02 — Lote para sistemas internos (2 stories)](#épico-e02--lote-para-sistemas-internos-2-stories)
  - [E02-S1 — Parser de lote com fixtures](#e02-s1--parser-de-lote-com-fixtures)
  - [E02-S2 — Lote deduplicado com resultado parcial](#e02-s2--lote-deduplicado-com-resultado-parcial)
- [Épico E03 — Implantação autônoma e diagnóstico (2 stories)](#épico-e03--implantação-autônoma-e-diagnóstico-2-stories)
  - [E03-S1 — Healthcheck e imagem Docker](#e03-s1--healthcheck-e-imagem-docker)
  - [E03-S2 — OpenAPI, diagnóstico e deploy](#e03-s2--openapi-diagnóstico-e-deploy)
- [Divergências](#divergências)

---

## Mapa rápido de validação por story

| Ref | Arquivo de story | Requisitos | Onde validar (testes / OpenAPI / smoke) |
|---|---|---|---|
| **E01-S1** | `epic-individual/tickets/story-fundacao.md` | `E01-REQ-0101`..`0103` | `uv sync`, `uv run pytest tests/test_config.py` |
| **E01-S2** | `epic-individual/tickets/story-contratos.md` | `E01-REQ-0201`..`0203` | `pytest tests/test_schemas.py` + `tests/test_api.py` (handlers) |
| **E01-S3** | `epic-individual/tickets/story-parser-single.md` | `E01-REQ-0301`..`0302` | `pytest tests/test_parser.py` (fixtures single) |
| **E01-S4** | `epic-individual/tickets/story-cache.md` | `E01-REQ-0401`..`0402` | `pytest tests/test_service.py` (relógio falso: 60/30/15 min) |
| **E01-S5** | `epic-individual/tickets/story-capacidade.md` | `E01-REQ-0501`..`0504` | `pytest tests/test_service.py` (fila 16/25 s + janela 8/600 s) |
| **E01-S6** | `epic-individual/tickets/story-sessao.md` | `E01-REQ-0601`..`0603` | `pytest tests/test_portal.py` (adaptador simulado offline) |
| **E01-S7** | `epic-individual/tickets/story-rota-single.md` | `E01-REQ-0701`..`0703` | `pytest tests/test_api.py` (`GET /v1/rastreio/{codigo}`) |
| **E02-S1** | `epic-lote/tickets/story-parser-multi.md` | `E02-REQ-0101`..`0102` | `pytest tests/test_parser.py` (fixture multi 3 grupos) |
| **E02-S2** | `epic-lote/tickets/story-rota-lote.md` | `E02-REQ-0201`..`0204` | `pytest tests/test_api.py` (`POST /v1/rastreio`) |
| **E03-S1** | `epic-operacao/tickets/story-health-imagem.md` | `E03-REQ-0101`..`0103` | `pytest tests/test_health.py` + `docker build` + smoke `/health` |
| **E03-S2** | `epic-operacao/tickets/story-documentacao-deploy.md` | `E03-REQ-0201`..`0203` | `pytest tests/test_openapi.py` + validação operacional (`UJ-3`) |

---

## Épico E01 — Consulta individual para o atendimento (7 stories)

### E01-S1 — Base executável e configuração
**Ref:** `1.1` (`story-fundacao.md`) · **Requisitos:** `E01-REQ-0101`, `E01-REQ-0102`, `E01-REQ-0103` · **Invariantes:** `INV-9`

**Checklist de aceite UX/DX:**
- [ ] `app/config.py` carrega defaults sem exigir `.env` manual: `PORT=8000`, `API_TOKEN=""`, `CACHE_TTL_MIN=60`, `CACHE_NEG_TTL_MIN=15`, `PACE_MAX=8`, `PACE_WINDOW_MIN=10`, `QUEUE_MAX_SIZE=16`, `QUEUE_TIMEOUT_SEC=25`, `TURNSTILE_TIMEOUT_SEC=12`, `CHROME_CDP_URL="http://127.0.0.1:9333"`, `CHROME_NO_SANDBOX=true`, `LOG_LEVEL="INFO"`, `TZ="America/Sao_Paulo"`.
- [ ] Variáveis inválidas (ex.: `PACE_MAX=0` ou `PORT="abc"`) falham no boot com mensagem legível indicando o nome da variável.
- [ ] `API_TOKEN` usa mascaramento (`SecretStr` ou exclusão explícita de serialização/log) e **nunca** aparece em `repr(settings)`, `str(settings)`, tracebacks ou logs (`INV-9`).
- [ ] Estrutura de pastas segue `app/`, `app/worker/`, `tests/fixtures/`.

**Onde validar:** `uv sync && uv run pytest` com `monkeypatch.setenv` / `monkeypatch.delenv` em ambiente isolado sem rede.

---

### E01-S2 — Schemas e erros comuns
**Ref:** `1.2` (`story-contratos.md`) · **Requisitos:** `E01-REQ-0201`, `E01-REQ-0202`, `E01-REQ-0203` · **Invariantes:** `INV-6`, `INV-8`

**Checklist de aceite UX/DX:**
- [ ] `ObjetoRastreio` expõe exatamente: `codigo`, `tipo`, `categoria`, `situacao`, `atrasado`, `previsao_entrega`, `consultado_em`, `cache`, `eventos`.
- [ ] `EventoRastreio` expõe exatamente: `data`, `hora`, `codigo`, `tipo`, `descricao`, `detalhe`, `local`, `uf`, `unidade`.
- [ ] Campos opcionais (`previsao_entrega`, `detalhe`, `local`, `uf`, `unidade`, `detalhes`) são sempre serializados com `null` explícito (nunca omitidos por `exclude_none=True`).
- [ ] `situacao` é `str` aberta: aceita `"T"`, `"E"` ou uma sigla inédita como `"Z9"` sem lançar `ValidationError`.
- [ ] `ErroResponse` usa exclusivamente `{erro, mensagem, detalhes, request_id}` em `pt-BR` para todos os erros `401`, `404`, `422`, `429`, `502`, `503`.
- [ ] Exception handler de `RequestValidationError` substitui o `422` padrão em inglês do FastAPI por `ErroResponse` com `erro: "codigo_invalido"`.
- [ ] Middleware/handler garante `X-Request-ID` em **todas** as respostas (ecoando o header enviado pelo cliente quando presente, ou gerando novo) e coincide exatamente com `ErroResponse.request_id`.
- [ ] Respostas `401` incluem `WWW-Authenticate: Bearer realm="rastreio-correios"`; respostas `429`, `502` e `503` incluem `Retry-After: <int_segundos>`.

**Exemplo de contrato de erro (`ErroResponse`):**
```json
{
  "erro": "codigo_invalido",
  "mensagem": "Código SRO inválido: esperado formato AA123456789BR (2 letras, 9 dígitos e 2 letras).",
  "detalhes": {"codigo": "12345"},
  "request_id": "req_01jfp8k2m4"
}
```

**Onde validar:** `pytest tests/test_schemas.py` + `tests/test_api.py` (testar serialização com `situacao="NOVA"`, headers e chaves exatas).

---

### E01-S3 — Parser individual com fixtures
**Ref:** `1.3` (`story-parser-single.md`) · **Requisitos:** `E01-REQ-0301`, `E01-REQ-0302` · **Invariantes:** `INV-7`, `INV-10`

**Checklist de aceite UX/DX:**
- [ ] Converte JSON bruto de `resultado.php` em `ObjetoRastreio` preservando `eventos[]` em ordem cronológica reversa (`eventos[0]` = mais recente), `data` em `DD/MM/AAAA` e `hora` em `HH:MM`.
- [ ] `{"erro": true, "mensagem": "Período inválido"}` (HTTP 200 do portal) levanta `PeriodoInvalidoError` (nunca retorna `ObjetoRastreio` vazio).
- [ ] JSON malformado, campos obrigatórios ausentes ou resposta inesperada levantam `PortalIndisponivelError` (mapeada para `502 portal_indisponivel`, **nunca** `404 periodo_invalido`).
- [ ] Nenhuma chave interna dos Correios (`codObjeto`, `tipoPostal`, `dtPrevista`, `unidadeDestino`) vaza para os modelos ou mensagens públicas (`INV-10`).

**Exemplo de saída esperada (`ObjetoRastreio`):**
```json
{
  "codigo": "JN123456789BR",
  "tipo": "MALA DIRETA BASICA/IMPRESSO NAO URGENTE",
  "categoria": "MALA D BÁSICA/IMPRESS NÃO URG",
  "situacao": "T",
  "atrasado": false,
  "previsao_entrega": "22/12/2026",
  "consultado_em": "2026-12-22T13:36:48-03:00",
  "cache": false,
  "eventos": [
    {
      "data": "07/12/2026",
      "hora": "10:36",
      "codigo": "PO",
      "tipo": "09",
      "descricao": "Objeto postado após o horário limite da unidade",
      "detalhe": "Sujeito a encaminhamento no próximo dia útil",
      "local": "Salvador",
      "uf": "BA",
      "unidade": "Agência dos Correios"
    }
  ]
}
```

**Onde validar:** `pytest tests/test_parser.py` usando fixtures identificadas em `tests/fixtures/` (sucesso em trânsito, entregue, saiu para entrega, `Período inválido`, JSON corrompido).

---

### E01-S4 — Cache positivo e negativo
**Ref:** `1.4` (`story-cache.md`) · **Requisitos:** `E01-REQ-0401`, `E01-REQ-0402` · **Invariantes:** `INV-5`, `INV-7`

**Checklist de aceite UX/DX:**
- [ ] Chave do cache é sempre o código SRO normalizado (`strip().upper()`): consulta de `" jn123456789br "` acerta cache gravado por `"JN123456789BR"`.
- [ ] TTL positivo padrão = `60 min`; quando `eventos[0]` indica saída para entrega (`codigo == "OEC"` ou `"saiu para entrega"` em `descricao`, case-insensitive), TTL = `min(CACHE_TTL_MIN, 30)` (`30 min`).
- [ ] TTL negativo para `periodo_invalido` = `15 min` (`CACHE_NEG_TTL_MIN`).
- [ ] Em acerto positivo, retorna `cache: true` e **preserva o `consultado_em` original** da consulta ao portal (não sobrescreve com o horário atual).
- [ ] Em acerto negativo, reaproveita `PeriodoInvalidoError` sem chamar o adaptador/portal.
- [ ] Falhas transitórias (`429`, `502`, `503`) **nunca** entram no cache.

**Onde validar:** `pytest tests/test_service.py` com relógio falso injetado testando `t = TTL - 1s` (HIT, `0` chamadas ao adaptador) e `t = TTL` (MISS, `1` chamada) para os três prazos (`60m`, `30m`, `15m`).

---

### E01-S5 — Admissão FIFO e pacing
**Ref:** `1.5` (`story-capacidade.md`) · **Requisitos:** `E01-REQ-0501`..`0504` · **Invariantes:** `INV-2`, `INV-3`, `INV-11`, `INV-12`

**Checklist de aceite UX/DX:**
- [ ] No máximo `1` consulta ao adaptador em execução simultânea; requisições subsequentes entram em fila FIFO com capacidade máxima de `16` aguardando.
- [ ] A `17ª` requisição aguardando recebe imediatamente `429 rate_limit` com `Retry-After` inteiro positivo (`>= 1`).
- [ ] Requisição que atingir `25 s` aguardando na fila é cancelada sem executar no adaptador e recebe `429 rate_limit` com `Retry-After`.
- [ ] Janela móvel permite no máximo `8` envios em `600 s` (`PACE_MAX` / `PACE_WINDOW_MIN`), contabilizando todo envio efetivo (inclusive retry de `403`).
- [ ] O `9º` envio na janela falha rápido (`429 rate_limit`) com `Retry-After` igual aos segundos restantes até o 1º envio expirar da janela (arredondado para cima, mínimo `1`).
- [ ] Recusa `429` vinda do portal ativa cooldown preventivo (`120 s`) retornando `429 rate_limit` + `Retry-After: 120` e registrando origem distinta nos logs (`portal_429` vs `pacing_local` / `fila_saturada`).
- [ ] Acertos de cache e recusas `401`/`422` **não** consomem fila nem posição na janela `8/10 min`.

**Exemplo de resposta (`429 rate_limit`):**
```http
HTTP/1.1 429 Too Many Requests
Retry-After: 42
X-Request-ID: req_01jfp9b3d4
Content-Type: application/json

{
  "erro": "rate_limit",
  "mensagem": "Limite temporário de consultas atingido (máximo de 8 envios ao portal a cada 10 minutos). Aguarde o tempo indicado em Retry-After.",
  "detalhes": {"origem": "pacing_local", "retry_after_segundos": 42},
  "request_id": "req_01jfp9b3d4"
}
```

**Onde validar:** `pytest tests/test_service.py` com relógio e adaptador assíncronos falsos (ordem FIFO, `17º` rejeitado, timeout `25 s`, `9º` envio bloqueado, liberação após `600 s`).

---

### E01-S6 — Estados da sessão em testes offline
**Ref:** `1.6` (`story-sessao.md`) · **Requisitos:** `E01-REQ-0601`..`0603` · **Invariantes:** `INV-1`, `INV-4`, `INV-10`, `INV-13`

**Checklist de aceite UX/DX:**
- [ ] Sequência simulada `403 (CSRF expirado) -> renovação + novo token -> 200` resulta em `200 OK` transparente para o cliente, consumindo `2` envios na janela `8/10 min` e exatamente `1` renovação.
- [ ] Sequência `403 -> renovação -> 403` não entra em loop: encerra imediatamente com `502 portal_indisponivel` e `Retry-After: 30`.
- [ ] Se a cota `8/10 min` esgotar após o primeiro `403`, **não** dispara o retry e responde `429 rate_limit` com `Retry-After`.
- [ ] Timeout do desafio Turnstile (`> 12 s`) gera `503 desafio_falhou` com `Retry-After: 15` e mensagem em `pt-BR` sem vazar detalhes internos de porta CDP `:9333`.
- [ ] A porta do adaptador permanece desacoplada do parser e das rotas FastAPI (`INV-10`).

**Exemplo de erro (`503 desafio_falhou`):**
```http
HTTP/1.1 503 Service Unavailable
Retry-After: 15
X-Request-ID: req_01jfp9c5e6
Content-Type: application/json

{
  "erro": "desafio_falhou",
  "mensagem": "Não foi possível concluir o desafio de verificação do portal no tempo limite. Tente novamente em instantes.",
  "detalhes": null,
  "request_id": "req_01jfp9c5e6"
}
```

**Onde validar:** `pytest tests/test_portal.py` com adaptador simulado injetando `403/200`, `403/403`, `403` sem cota restante, timeout Turnstile e `5xx` upstream.

---

### E01-S7 — Rastreio individual autenticado
**Ref:** `1.7` (`story-rota-single.md`) · **Requisitos:** `E01-REQ-0701`..`0703` · **Invariantes:** `INV-5`, `INV-6`, `INV-7`, `INV-8`

**Checklist de aceite UX/DX:**
- [ ] Com `API_TOKEN` configurado: ausência de `Authorization`, esquema diferente de `Bearer` ou token incorreto retornam `401 nao_autorizado` + `WWW-Authenticate: Bearer` **antes** de consultar cache ou fila (`INV-8`).
- [ ] Com `API_TOKEN` vazio: rota funciona sem exigir cabeçalho `Authorization`.
- [ ] Entrada `"jn123456789br"` é aceita e normalizada para `"JN123456789BR"` na resposta; código fora do regex SRO retorna `422 codigo_invalido`.
- [ ] 1ª chamada válida retorna `200` com `cache: false`; 2ª chamada dentro do TTL retorna `200` com `cache: true`, mesmo `consultado_em` e `1` única chamada ao adaptador.
- [ ] Objeto fora dos 180 dias retorna `404 periodo_invalido` tanto na 1ª consulta quanto em acerto do cache negativo (`15 min`).
- [ ] Logs da rota registram `request_id`, `duration_ms` (incluindo espera na fila), `fila_ms`, `cache`, `status_http` e `erro` (`OKR-1`, `OKR-2`).

**Exemplos Request / Response (`401` e `404`):**
```http
GET /v1/rastreio/JN123456789BR HTTP/1.1
Authorization: Bearer token-errado

HTTP/1.1 401 Unauthorized
WWW-Authenticate: Bearer realm="rastreio-correios"
X-Request-ID: req_01jfp9d7f8

{
  "erro": "nao_autorizado",
  "mensagem": "Token de acesso ausente ou inválido. Informe o cabeçalho Authorization: Bearer <token>.",
  "detalhes": null,
  "request_id": "req_01jfp9d7f8"
}
```
```http
GET /v1/rastreio/AA000000000BR HTTP/1.1
Authorization: Bearer <API_TOKEN>

HTTP/1.1 404 Not Found
X-Request-ID: req_01jfp9e9g0

{
  "erro": "periodo_invalido",
  "mensagem": "Objeto fora do período de 180 dias disponível no portal dos Correios ou sem registro ativo.",
  "detalhes": {"codigo": "AA000000000BR"},
  "request_id": "req_01jfp9e9g0"
}
```

**Onde validar:** `pytest tests/test_api.py` com cliente ASGI (`httpx.AsyncClient` + `ASGITransport`) cobrindo auth ligada/desligada, `200` frio/quente, `401`, `404` frio/quente, `422`, `429`, `502` e `503`.

---

## Épico E02 — Lote para sistemas internos (2 stories)

### E02-S1 — Parser de lote com fixtures
**Ref:** `2.1` (`story-parser-multi.md`) · **Requisitos:** `E02-REQ-0101`, `E02-REQ-0102` · **Invariantes:** `INV-6`, `INV-7`, `INV-10`

**Checklist de aceite UX/DX:**
- [ ] Processa os três grupos do payload de `rastroMulti.php` (`transito[]`, `entregue[]`, `semRastro[]`) e indexa resultados por `codigo` SRO, sem depender da ordem em que o portal os agrupou.
- [ ] Cada item de `transito[]` e `entregue[]` (incluindo o campo `objeto` aninhado) produz exatamente os mesmos campos e formatos de `ObjetoRastreio` da story `E01-S3` (`INV-6`).
- [ ] Item em `semRastro[]` com `SRO-012: Período inválido` produz falha `periodo_invalido` apenas para aquele `codigo`, sem afetar os itens válidos do mesmo payload.

**Onde validar:** `pytest tests/test_parser.py` com fixture mista contendo simultaneamente objetos em `transito`, `entregue` e `semRastro`, comparando os campos gerados com `E01-S3`.

---

### E02-S2 — Lote deduplicado com resultado parcial
**Ref:** `2.2` (`story-rota-lote.md`) · **Requisitos:** `E02-REQ-0201`..`0204` · **Invariantes:** `INV-3`, `INV-5`, `INV-6`, `INV-7`, `INV-8`

**Checklist de aceite UX/DX:**
- [ ] Aplica exatamente a mesma autenticação do `GET` (`401 nao_autorizado` antes do cache e da validação).
- [ ] Pipeline de entrada: `trim + upper` -> deduplicação silenciosa preservando a 1ª ocorrência -> validação de formato SRO para todos os itens -> contagem de `2` a `20` códigos únicos.
- [ ] Casos de borda obrigatórios de `422 codigo_invalido`:
  - `0` ou `1` código único (incluindo `["JN123456789BR", "jn123456789br"]` que vira `1` único) -> `422`;
  - `21` códigos únicos -> `422`;
  - `21` entradas contendo `1` duplicata (`20` únicos válidos) -> **ACEITO (`200`)**;
  - `1` código malformado no meio de `19` válidos -> rejeita o lote inteiro com `422` antes do cache e da fila.
- [ ] Coalescência com cache: `0` pendências = `0` chamadas ao adaptador; `1` pendência = chama rota individual do adaptador; `2..20` pendências = chama rota multi do adaptador (`1` único envio na janela `8/10 min`).
- [ ] Resposta `HTTP 200` traz `{total, sucesso, falha, consultado_em, resultados}` onde `total == len(resultados) == sucesso + falha`, mantendo a ordem exata da 1ª ocorrência.
- [ ] Item válido tem `{codigo, ok: true, rastreio: ObjetoRastreio, erro: null, mensagem: null}`; item `periodo_invalido` tem `{codigo, ok: false, rastreio: null, erro: "periodo_invalido", mensagem: "..."}`.
- [ ] Falhas globais da requisição (`401`, `422`, `429`, `502`, `503`) usam `ErroResponse` (nunca `200` vazio).

**Exemplo Request / Response (lote misto com duplicata normalizada):**
```http
POST /v1/rastreio HTTP/1.1
Authorization: Bearer <API_TOKEN>
Content-Type: application/json

{
  "codigos": [" jn123456789br ", "AA000000000BR", "JN123456789BR"]
}

HTTP/1.1 200 OK
X-Request-ID: req_01jfp9f1h2

{
  "total": 2,
  "sucesso": 1,
  "falha": 1,
  "consultado_em": "2026-12-22T13:40:12-03:00",
  "resultados": [
    {
      "codigo": "JN123456789BR",
      "ok": true,
      "rastreio": {
        "codigo": "JN123456789BR",
        "tipo": "MALA DIRETA BASICA/IMPRESSO NAO URGENTE",
        "categoria": "MALA D BÁSICA/IMPRESS NÃO URG",
        "situacao": "T",
        "atrasado": false,
        "previsao_entrega": "22/12/2026",
        "consultado_em": "2026-12-22T13:36:48-03:00",
        "cache": true,
        "eventos": []
      },
      "erro": null,
      "mensagem": null
    },
    {
      "codigo": "AA000000000BR",
      "ok": false,
      "rastreio": null,
      "erro": "periodo_invalido",
      "mensagem": "Objeto fora do período de 180 dias disponível no portal dos Correios ou sem registro ativo."
    }
  ]
}
```

**Onde validar:** `pytest tests/test_api.py` (ASGI) cobrindo `1/2/20/21` únicos, `21` entradas com `20` únicos, `trim`/caixa, item inválido, `401`, lote misto e roteamento para `0`, `1` e `>=2` pendências.

---

## Épico E03 — Implantação autônoma e diagnóstico (2 stories)

### E03-S1 — Healthcheck e imagem Docker
**Ref:** `3.1` (`story-health-imagem.md`) · **Requisitos:** `E03-REQ-0101`..`0103` · **Invariantes:** `INV-2`, `INV-9`

**Checklist de aceite UX/DX:**
- [ ] `GET /health` acessível sem Bearer (mesmo com `API_TOKEN` definido) e **nunca** dispara consulta ao portal dos Correios.
- [ ] Quando CDP `:9333` responde: retorna `HTTP 200` com `HealthStatus` (`status: "ok"`, `versao`, `chrome_conectado: true`, `sessao_portal_pronta`, `fila_aguardando`, `pacing: {limite, janela_minutos, usadas_na_janela, restantes_na_janela}`).
- [ ] Quando CDP `:9333` não responde: retorna `HTTP 503` com `HealthStatus` (`status: "degradado"`, `chrome_conectado: false`, `sessao_portal_pronta: false`).
- [ ] `Dockerfile` empacota `python:3.12-slim`, Chrome, `Xvfb`, `tini`, `uvicorn --workers 1`, define `HEALTHCHECK` apontando para `GET /health`, respeita `CHROME_NO_SANDBOX` e documenta `--shm-size=512m`.

**Exemplo de resposta (`200 OK` vs `503 Service Unavailable`):**
```json
{
  "status": "ok",
  "versao": "0.1.0",
  "chrome_conectado": true,
  "sessao_portal_pronta": true,
  "fila_aguardando": 0,
  "pacing": {
    "limite": 8,
    "janela_minutos": 10,
    "usadas_na_janela": 3,
    "restantes_na_janela": 5
  }
}
```

**Onde validar:** `pytest tests/test_health.py` com sonda CDP falsa (`200` e `503`) + `docker build` e smoke local de `GET /health` sem tráfego ao portal.

---

### E03-S2 — OpenAPI, diagnóstico e deploy
**Ref:** `3.2` (`story-documentacao-deploy.md`) · **Requisitos:** `E03-REQ-0201`..`0203` · **Invariantes:** `INV-9`

**Checklist de aceite UX/DX:**
- [ ] `GET /docs` e `GET /openapi.json` respondem `200` sem exigir `Authorization`, expondo esquema de segurança `HTTPBearer` (botão **Authorize** funcional no Swagger UI).
- [ ] `/openapi.json` documenta em `pt-BR`: `GET /health`, `GET /v1/rastreio/{codigo}`, `POST /v1/rastreio`, todos os códigos (`200`, `401`, `404`, `422`, `429`, `502`, `503`), envelope `ErroResponse`, header `Retry-After`, regra de deduplicação `2..20` únicos e exemplos concretos de sucesso/erro.
- [ ] Logs JSON em `stdout` emitem `request_id`, `rota`, `duration_ms`, `fila_ms`, `cache`, resultado por objeto e origem explícita do `429` (`pacing_local`, `fila_saturada`, `portal_429`), sem jamais imprimir `API_TOKEN`, cookies ou tokens Turnstile.
- [ ] `README.md` e documentação de operação trazem build + `docker run` em 1 comando, `replicas: 1` no Swarm/Portainer, requisito de saída IPv6, `--shm-size=512m`, uso seguro de segredos e registro de `OQ-4` e `OQ-5` como decisões operacionais pendentes.

**Onde validar:** `pytest tests/test_openapi.py` (inspeção programática de `app.openapi()` / `GET /openapi.json` e `GET /docs` via ASGI) + validação operacional de `UJ-3` em réplica única com IPv6.

---

## Divergências

Cruzamento realizado entre `docs/UX-Design.md`, `docs/PRD.md`, `docs/Arquitetura.md` e as 11 stories em `_bmad-output/initiative-rastreio-correios-v1/tickets/` (nenhum arquivo em `_bmad-output/` foi alterado):

| # | Origem do desvio | Descrição da divergência | Diretriz para o implementador (como resolver na `v1`) |
|---|---|---|---|
| **D-1** | `E01-S6` (`story-sessao.md` / `epic-individual.md`) vs `Arquitetura.md` (`AD-1`, `AD-5`, `AD-7`) e `PRD.md` | As stories `E01-S6` e `E01` marcavam a integração real com o portal dos Correios como *Parked* ("adaptador simulado offline até haver acesso autorizado"), enquanto `Arquitetura.md` e `UX-Design.md` especificam `app/worker/portal.py` sobre Chrome/CDP `:9333` para a `v1`. | **Resolvida em 22/12/2026:** o ticket tree ganhou a story `1.8` (`story-adaptador-portal.md`, `E01-REQ-0801..0803`) com o adaptador real Chrome/CDP e as notas *Parked* foram removidas; o dublê fica restrito aos testes da story `1.6`. |
| **D-2** | `E01-S3` / `E02-S1` (`Notes`) vs `PRD.md` / `Arquitetura.md` | `E01-S3` e `E02-S1` anotam que ainda não há fixtures JSON reais commitadas no repositório e instruem usar fixtures sintéticas identificadas até chegarem amostras reais anonimizadas; `Arquitetura.md` assume fixtures reais capturadas em `tests/fixtures/`. | Iniciar os testes com fixtures sintéticas fiéis aos campos validados (`codObjeto`, `tipoPostal`, `dtPrevista`, `eventos[]`, `transito[]`, `entregue[]`, `semRastro[]`, `Período inválido`, `SRO-012`) marcadas como sintéticas, substituindo-as pelas capturas reais assim que disponíveis. |
| **D-3** | `E01-S2` (`story-contratos.md`) vs `UX-Design.md` (`classDiagram`) | `E01-REQ-0201` cita o nome curto `Evento` enquanto `UX-Design.md` e `Arquitetura.md` usam `EventoRastreio` como nome da classe Pydantic. | Usar `EventoRastreio` em `app/schemas.py` (alinhado ao `classDiagram` da UX e `Arquitetura.md`), podendo expor alias `Evento = EventoRastreio` se desejado; no JSON/OpenAPI os campos são idênticos. |
| **D-4** | `E01-S2` / `PRD.md` vs `UX-Design.md` (`Retry-After` em `502` e cold start `503`) | `PRD.md` e `E01-REQ-0203` associam `502` a `portal_indisponivel` e `503` a `desafio_falhou`, citando `Retry-After` principalmente em `429`. `UX-Design.md` também inclui `503 portal_indisponivel` durante cold start/CDP offline e envia `Retry-After` em `429`, `502` e `503`. | Manter `502 portal_indisponivel` para falhas upstream do portal e `503 desafio_falhou` para falha do Turnstile (alinhado ao PRD/story), permitindo `503 portal_indisponivel` apenas quando o Chrome/CDP local não estiver pronto no boot; incluir `Retry-After` em `429`, `502` e `503` (sempre aditivo e compatível). |
| **D-5** | `PRD.md` (`INV-11`..`INV-13`) vs `Arquitetura.md` (`INV-1`..`INV-10`) | `PRD.md` (atualizado na 2ª rodada) e `epic-individual.md` acrescentaram `INV-11` (fila 16/25 s), `INV-12` (cota esgotada 429 + `Retry-After`) e `INV-13` (retry único no 403 CSRF). Na `Arquitetura.md`, essas três regras já estão integralmente implementadas como `AD-2`, `AD-3` e `AD-5`, mas a tabela de invariantes herdados listava apenas `INV-1`..`INV-10`. | Não há conflito técnico de comportamento; considerar `INV-11`=`AD-2`, `INV-12`=`AD-3` e `INV-13`=`AD-5` ao rastrear requisitos das stories `E01-S5` e `E01-S6`. |

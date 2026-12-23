---
type: "task"
id: "TASK-API-ENDPOINTS"
title: "Documentação de todos os endpoints da API rastreio-correios"
status: "done"
parent: "epic-operacao"
okrs: ["OKR-3"]
invariants: ["INV-6", "INV-7", "INV-8", "INV-9"]
context: ["docs/PRD.md", "docs/Arquitetura.md", "docs/UX-Design.md", "docs/OPERACAO.md", "README.md"]
sources: ["app/main.py", "app/schemas.py", "app/exceptions.py", "https://rastreio.brlink.org/openapi.json"]
risk: "low"
created: "2026-12-23"
---

# Task — Documentação de todos os endpoints da API

## Description

Referência completa dos endpoints HTTP da API **rastreio-correios v0.1.0**
(OpenAPI 3.1.0), com autenticação, parâmetros, contratos, códigos de erro,
cache, capacidade e exemplos. A fonte executável é o OpenAPI publicado em
`GET /openapi.json`; este documento consolida também as rotas de documentação
que não aparecem na especificação.

**Base URLs:** produção `https://rastreio.brlink.org`; local `http://127.0.0.1:8000`
(porta definida por `PORT`; na stack BrLink, `18000`).

## Convenções transversais

- **Formato:** JSON (`application/json`) em todas as rotas `/health` e `/v1/*`;
  HTML em `/docs`, `/redoc` e `/docs/oauth2-redirect`.
- **Autenticação:** `Authorization: Bearer <API_TOKEN>` é obrigatório nas rotas
  `/v1/rastreio*` **quando `API_TOKEN` está definido** (produção atual). O token
  nunca aparece em logs ou respostas. Sem `Authorization` (ou com token inválido)
  a API responde `401` antes de consultar o cache. Se `API_TOKEN` estiver vazio, as
  rotas ficam abertas.
- **`X-Request-ID`:** enviado em toda resposta. Se o cliente mandar um valor válido
  (`[A-Za-z0-9._:-]{1,128}`), ele é ecoado; caso contrário a API gera `req_<12 hex>`.
  O mesmo valor aparece em `ErroResponse.request_id` e nos logs.
- **Erros:** seguem o envelope `ErroResponse`:

  ```json
  {"erro": "slug_estavel", "mensagem": "texto em pt-BR", "detalhes": null, "request_id": "req_..."}
  ```

  `WWW-Authenticate: Bearer realm="rastreio-correios"` acompanha `401`.
  `Retry-After` (segundos inteiros) acompanha `429`, `502` e `503` das rotas de
  rastreio.
- **Validação de código SRO:** `trim` + `upper` e depois
  `^[A-Z]{2}[0-9]{9}[A-Z]{2}$` (2 letras, 9 dígitos, 2 letras; ex.:
  `AA000000000BR`). Código fora desse formato → `422 codigo_invalido`.
- **Cache:** positivo de 60 min por código; 30 min quando o último evento é
  "saiu para entrega ao destinatário"; negativo de 15 min para `periodo_invalido`.
- **Capacidade:** uma consulta por vez no Chrome; fila FIFO de até 16 requisições
  aguardando (timeout de 25 s cada); janela deslizante de 8 envios ao portal por
  10 min por IP. A API responde `429 rate_limit` ao exceder a cota, com
  `detalhes.origem` = `pacing_local`, `fila_saturada` ou `portal_429`.

## Sumário de rotas

| Método | Rota | Autenticação | Resposta de sucesso | Finalidade |
|---|---|---|---|---|
| `GET` | `/health` | pública | `200` / `503` `HealthStatus` | Saúde da API e do Chrome/CDP |
| `GET` | `/docs` | pública | `200` HTML | Swagger UI com Authorize |
| `GET` | `/redoc` | pública | `200` HTML | ReDoc do OpenAPI |
| `GET` | `/docs/oauth2-redirect` | pública | `200` HTML | Retorno OAuth2 do Swagger UI (auxiliar) |
| `GET` | `/openapi.json` | pública | `200` OpenAPI 3.1.0 | Especificação da API |
| `GET` | `/v1/rastreio/{codigo}` | Bearer (se `API_TOKEN`) | `200` `ObjetoRastreio` | Rastreia um objeto |
| `POST` | `/v1/rastreio` | Bearer (se `API_TOKEN`) | `200` `LoteRastreio` | Rastreia 2–20 códigos únicos |

Rotas inexistentes → `404 nao_encontrado`; método errado → `405 metodo_nao_permitido`
(ambos no envelope `ErroResponse`).

---

## `GET /health`

**Autenticação:** pública (sem Bearer).  
**Descrição:** sonda apenas o Chrome/CDP local (`/json/version` e `/json/list` no
CDP); **não consulta o portal dos Correios** e não consome cota.

**Respostas:**

| HTTP | Descrição |
|---|---|
| `200` | API e Chrome operacionais (`status: "ok"`). |
| `503` | Chrome/CDP indisponível (`status: "degradado"`). O corpo continua sendo `HealthStatus`, não `ErroResponse`. |

**`HealthStatus`:**

| Campo | Tipo | Descrição |
|---|---|---|
| `status` | string | `"ok"` ou `"degradado"`. |
| `versao` | string | Versão da API (atual `0.1.0`). |
| `chrome_conectado` | boolean | CDP local respondeu. |
| `sessao_portal_pronta` | boolean | Sessão/index do portal está pronta no Chrome. |
| `fila_aguardando` | integer | Requisições aguardando na fila FIFO. |
| `pacing` | object | `PacingStatus`: `limite` (8), `janela_minutos` (10), `usadas_na_janela`, `restantes_na_janela`. |

Exemplo real (`200`):

```json
{
  "status": "ok",
  "versao": "0.1.0",
  "chrome_conectado": true,
  "sessao_portal_pronta": true,
  "fila_aguardando": 0,
  "pacing": {"limite": 8, "janela_minutos": 10, "usadas_na_janela": 0, "restantes_na_janela": 8}
}
```

```bash
curl -sS https://rastreio.brlink.org/health
```

---

## `GET /v1/rastreio/{codigo}`

**Autenticação:** Bearer obrigatório se `API_TOKEN` estiver definido.  
**Descrição:** consulta um objeto pelo código SRO e devolve o contrato
normalizado `ObjetoRastreio`.

**Parâmetro de caminho:**

| Nome | Local | Tipo | Obrigatório | Regra |
|---|---|---|---|---|
| `codigo` | path | string | sim | SRO após trim+upper: `^[A-Z]{2}[0-9]{9}[A-Z]{2}$`. |

**Comportamento:**

1. valida o SRO (`422` se inválido);
2. consulta o cache (positivo 60/30 min; negativo 15 min para `periodo_invalido`);
3. em cache miss, entra na fila/pacing e consulta o portal via Chrome;
4. devolve `200` com o objeto normalizado ou o erro correspondente.

**Respostas:**

| HTTP | `erro` | Quando |
|---|---|---|
| `200` | — | Sucesso; corpo `ObjetoRastreio`. `cache` indica se veio do cache. |
| `401` | `nao_autorizado` | Bearer ausente/inválido quando `API_TOKEN` definido; header `WWW-Authenticate`. |
| `404` | `periodo_invalido` | Objeto fora dos 180 dias do portal ou sem registro ativo; `detalhes.codigo`; cacheado negativamente por 15 min. |
| `422` | `codigo_invalido` | Código fora do formato SRO; `detalhes.codigo` com o valor recebido. |
| `429` | `rate_limit` | Cota de 8 envios/10 min esgotada, fila cheia (16/25 s) ou `429` do portal; `detalhes.origem` + `Retry-After`. |
| `502` | `portal_indisponivel` | Portal indisponível, resposta inválida ou `403` persistente após o retry único; `Retry-After`. |
| `503` | `desafio_falhou` / `portal_indisponivel` | Turnstile não concluiu no tempo limite ou Chrome/CDP local indisponível durante a consulta (inclusive falha de reconexão); `Retry-After`. |

**`ObjetoRastreio`:**

| Campo | Tipo | Obrigatório | Descrição |
|---|---|---|---|
| `codigo` | string | sim | Código SRO normalizado (maiúsculas). |
| `tipo` | string | sim | Descrição do tipo postal (ex.: `MALA DIRETA BASICA/IMPRESSO NAO URGENTE`). |
| `categoria` | string | sim | Categoria do tipo postal. |
| `situacao` | string | sim | Situação aberta do portal (ex.: `T`, `E`, `Z9`). `E` não distingue entregue ao destinatário de entregue ao remetente; ver último evento. |
| `atrasado` | boolean | sim | Indicador de atraso do portal. |
| `previsao_entrega` | string \| null | não | Data prevista (`dd/MM/yyyy`) quando disponível. |
| `consultado_em` | string | sim | Data/hora ISO 8601 com fuso (`-03:00`) da consulta original. |
| `cache` | boolean | não (padrão `false`; sempre presente na resposta) | `true` se a resposta foi servida pelo cache. |
| `eventos` | `EventoRastreio[]` | não (padrão `[]`; sempre presente na resposta) | Movimentações, **da mais recente para a mais antiga**. |

**`EventoRastreio`:**

| Campo | Tipo | Obrigatório | Descrição |
|---|---|---|---|
| `data` | string | sim | Data do evento (`dd/MM/yyyy`). |
| `hora` | string | sim | Hora do evento (`HH:MM`). |
| `codigo` | string | sim | Código do evento no portal (ex.: `PO`, `OEC`, `BDE`, `BDI`, `LDI`). |
| `tipo` | string | sim | Tipo do evento (ex.: `09`, `01`, `03`, `23`, `26`). |
| `descricao` | string | sim | Texto do evento (ex.: `Objeto entregue ao destinatário`). |
| `detalhe` | string \| null | não | Orientação adicional (ex.: instrução de retirada, pesquisa). |
| `local` | string \| null | não | Cidade do evento (a unidade fica em `unidade`). |
| `uf` | string \| null | não | UF do evento. |
| `unidade` | string \| null | não | Unidade dos Correios (ex.: `Agência dos Correios`, `Unidade de Distribuição`). |

Exemplo resumido (`200`):

```json
{
  "codigo": "JN699730962BR",
  "tipo": "MALA DIRETA BASICA/IMPRESSO NAO URGENTE",
  "categoria": "MALA D BÁSICA/IMPRESS NÃO URG",
  "situacao": "E",
  "atrasado": false,
  "previsao_entrega": "09/09/2026",
  "consultado_em": "2026-12-22T22:38:46-03:00",
  "cache": false,
  "eventos": [
    {
      "data": "09/09/2026", "hora": "13:46", "codigo": "BDE", "tipo": "01",
      "descricao": "Objeto entregue ao destinatário",
      "detalhe": "Queremos te ouvir! ...",
      "local": "Itaquaquecetuba", "uf": "SP", "unidade": "Unidade de Distribuição"
    }
  ]
}
```

```bash
curl -sS -H "Authorization: Bearer $API_TOKEN" \
  https://rastreio.brlink.org/v1/rastreio/JN699730962BR
```

---

## `POST /v1/rastreio`

**Autenticação:** Bearer obrigatório se `API_TOKEN` estiver definido.  
**Descrição:** consulta um lote de 2–20 códigos SRO únicos; deduplica antes de
validar e usa **um único token Turnstile** para o lote no portal.

**Corpo (`LoteRequest`, `application/json`):**

| Campo | Tipo | Obrigatório | Regra |
|---|---|---|---|
| `codigos` | array de strings | sim | 2 a 20 códigos **únicos** após `trim`+`upper` e deduplicação silenciosa (preserva a primeira ocorrência e a ordem). |

Pipeline: `trim`+`upper` → remoção de duplicatas (primeira ocorrência) → validação
SRO de todos os únicos → contagem entre 2 e 20. Se algum código fugir do SRO, o
lote inteiro retorna `422 codigo_invalido` com `detalhes.codigos_invalidos`. Se a
quantidade de únicos ficar fora de 2–20, retorna `422 codigo_invalido` com
`detalhes {recebidos, unicos, minimo, maximo}`.

**Resposta `200` (`LoteRastreio`)** — o lote retorna **HTTP 200 mesmo com falhas
parciais**; `periodo_invalido` aparece como item `ok: false`:

| Campo | Tipo | Descrição |
|---|---|---|
| `total` | integer | Total de códigos únicos processados. |
| `sucesso` | integer | Itens com `ok: true`. |
| `falha` | integer | Itens com `ok: false`. |
| `consultado_em` | string | ISO 8601 com fuso. |
| `resultados` | `ItemLoteResultado[]` | Na ordem da primeira ocorrência. |

**`ItemLoteResultado`:** `codigo` (string), `ok` (boolean), `rastreio`
(`ObjetoRastreio | null`), `erro` (`string | null`), `mensagem` (`string | null`).
Itens `ok: false` de período inválido trazem `erro: "periodo_invalido"` e uma
mensagem explicativa; não geram `404` HTTP no lote.

**Respostas de erro do lote:**

| HTTP | `erro` | Quando |
|---|---|---|
| `401` | `nao_autorizado` | Bearer ausente/inválido quando `API_TOKEN` definido; `WWW-Authenticate`. |
| `422` | `codigo_invalido` | Corpo inválido (`detalhes.erros`), código SRO inválido (`detalhes.codigos_invalidos`) ou quantidade fora de 2–20 únicos (`recebidos/unicos/minimo/maximo`). |
| `429` | `rate_limit` | Cota/fila/429 do portal; `detalhes.origem` + `Retry-After`. |
| `502` | `portal_indisponivel` | Portal indisponível/resposta inválida/403 persistente; `Retry-After`. |
| `503` | `desafio_falhou` / `portal_indisponivel` | Turnstile falhou no tempo limite ou Chrome/CDP indisponível; `Retry-After`. |

Exemplo de requisição e resposta com um item válido e um período inválido:

```json
POST /v1/rastreio
{"codigos": ["JN699730962BR", "AA000000000BR"]}
```

```json
{
  "total": 2,
  "sucesso": 1,
  "falha": 1,
  "consultado_em": "2026-12-22T13:40:12-03:00",
  "resultados": [
    {
      "codigo": "JN699730962BR",
      "ok": true,
      "rastreio": {
        "codigo": "JN699730962BR",
        "tipo": "MALA DIRETA BASICA/IMPRESSO NAO URGENTE",
        "categoria": "MALA D BÁSICA/IMPRESS NÃO URG",
        "situacao": "E",
        "atrasado": false,
        "previsao_entrega": "09/09/2026",
        "consultado_em": "2026-12-22T22:38:46-03:00",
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

```bash
curl -sS -X POST https://rastreio.brlink.org/v1/rastreio \
  -H "Authorization: Bearer $API_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"codigos":["JN699730962BR","JN699730980BR"]}'
```

---

## Rotas de documentação (públicas)

| Rota | Resposta | Observação |
|---|---|---|
| `GET /docs` | `200 text/html` | Swagger UI em pt-BR com botão **Authorize** para testar o Bearer. |
| `GET /redoc` | `200 text/html` | ReDoc renderizado a partir de `/openapi.json`. |
| `GET /openapi.json` | `200 application/json` | OpenAPI 3.1.0, título `rastreio-correios`, versão `0.1.0`, licença MIT; schemas `ErroResponse`, `EventoRastreio`, `HealthStatus`, `ItemLoteResultado`, `LoteRastreio`, `LoteRequest`, `ObjetoRastreio`, `PacingStatus`. |
| `GET /docs/oauth2-redirect` | `200 text/html` | Rota auxiliar do Swagger UI para retorno do fluxo OAuth2; não é uma API de negócio. |

`/docs`, `/redoc`, `/openapi.json` e `/docs/oauth2-redirect` não exigem Bearer,
mesmo com `API_TOKEN` configurado.

---

## Erros comuns e envelope

Todos os erros de negócio/validação usam `ErroResponse` com `erro` estável,
`mensagem` em pt-BR, `detalhes` opcional e `request_id`.

| HTTP | `erro` | Detalhes / observações |
|---|---|---|
| `401` | `nao_autorizado` | `WWW-Authenticate: Bearer realm="rastreio-correios"`. |
| `404` | `nao_encontrado` | Rota inexistente (ex.: `GET /`). |
| `404` | `periodo_invalido` | Somente `GET /v1/rastreio/{codigo}`; `detalhes.codigo`. |
| `405` | `metodo_nao_permitido` | Método HTTP não permitido na rota. |
| `422` | `codigo_invalido` | SRO inválido, lote fora de 2–20 únicos ou corpo inválido (`detalhes.erros`). |
| `429` | `rate_limit` | `detalhes.origem`: `pacing_local`, `fila_saturada` ou `portal_429`; `Retry-After`. |
| `500` | `erro_interno` | Falha inesperada; informar `request_id` ao suporte; header `X-Request-ID`. |
| `502` | `portal_indisponivel` | Portal dos Correios indisponível/resposta inválida/403 persistente; `Retry-After`. |
| `503` | `desafio_falhou` | Turnstile não concluiu no tempo limite; `Retry-After`. |
| `503` | `portal_indisponivel` | Chrome/CDP local indisponível durante a consulta (inclusive após falha de reconexão); `Retry-After`. |

Exemplo de erro:

```json
{
  "erro": "rate_limit",
  "mensagem": "Limite temporário de consultas atingido (máximo de 8 envios ao portal a cada 10 minutos). Aguarde o tempo indicado em Retry-After.",
  "detalhes": {"origem": "pacing_local", "retry_after_segundos": 42},
  "request_id": "req_01jfp9b3d4"
}
```

## Referências

- `app/main.py` — rotas, middleware de `X-Request-ID`, autenticação e handlers.
- `app/schemas.py` — contratos `HealthStatus`, `ObjetoRastreio`, `EventoRastreio`, `LoteRequest`, `ItemLoteResultado`, `LoteRastreio`, `ErroResponse`.
- `app/exceptions.py` — slugs, mensagens e status HTTP de domínio.
- `app/service.py` — validação SRO, deduplicação do lote, cache, fila e pacing.
- `docs/UX-Design.md` — mapa de rotas e contratos de resposta.
- `docs/Arquitetura.md` — decisões de arquitetura e operação.
- `docs/OPERACAO.md` — implantação, segredos e diagnóstico.
- `https://rastreio.brlink.org/openapi.json` — especificação OpenAPI 3.1.0 vigente.

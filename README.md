# rastreio-correios

API REST para rastrear objetos dos Correios pelo **portal oficial**
(`rastreamento.correios.com.br`), usando **Chrome real** (headed sob Xvfb, controlado via CDP)
para passar pelo Cloudflare Turnstile — sem serviço de terceiros e sem API paga.

> **Status:** em construção.
>
> Desenvolvido com auxílio do modelo DeepSeek V4.1 Flash.
>
> Projeto independente, sem vínculo com os Correios.

## Como funciona

```text
cliente ──HTTP──► API (FastAPI)
                    │
                    ├─ valida o código (2 letras + 9 dígitos + 2 letras)
                    ├─ cache (TTL) ──► resposta
                    └─ fila (1 consulta por vez, pacing 8/10 min)
                          │
                          ▼
                Chrome headed (Xvfb, CDP porta fixa 9333)
                          │  GET  /app/index.php        (sessão + csrf + Turnstile)
                          │  POST /app/resultado.php    (1 código)
                          │  POST /app/rastroMulti.php  (2..20 códigos)
                          ▼
                    JSON dos Correios
                          │
                  parser + normalização
                          ▼
                     resposta JSON
```

1. **Entrada** — `GET /v1/rastreio/{codigo}` (1 objeto) ou `POST /v1/rastreio` com
   `{"codigos": [...]}` (2 a 20 objetos → **um único token Turnstile**).
2. **Validação** — formato SRO (`AA123456789BR`) e limite de 20 códigos por lote.
3. **Cache** — resultado repetido dentro do TTL é devolvido sem consultar o portal
   (padrão 60 min; 30 min se o último evento é "saiu para entrega").
4. **Fila e pacing** — um Chrome, uma consulta por vez; janela deslizante limita a
   **8 consultas/10 min** por IP de saída (acima de ~10/10 min o portal passa a responder
   `429`). Em `429`, backoff.
5. **Sessão do portal** — o Chrome mantém um perfil persistente e a `index.php` carregada:
   - espera o campo `cf-turnstile-response` ficar não vazio (widget invisível; se aparecer
     checkbox, clica nele);
   - preenche `#objeto`, dispara a consulta e **captura a resposta** de `resultado.php`
     ou `rastroMulti.php`;
   - se o POST voltar `403 "Não foi possível validar a solicitação. Atualize a página."`
     (CSRF expirado — ~25 min), recarrega a página, espera token novo e repete;
   - depois de cada consulta o portal chama `renovarTurnstile()`; a fila aguarda o token novo.
6. **Parser** — normaliza os dois formatos do portal:
   - single: `codObjeto`, `tipoPostal`, `situacao`, `dtPrevista`, `atrasado`, `eventos[]`;
   - multi: `transito[]`, `entregue[]`, `semRastro[]` (cada item = resumo + `objeto` aninhado).
7. **Erros do portal** — `Período inválido` (no lote: `SRO-012: Período inválido`) significa
   objeto **fora dos 180 dias** de histórico do portal (FAQ dos Correios) → `404 periodo_invalido`,
   sem retry.

## API

| Método | Rota | Descrição |
|---|---|---|
| `GET` | `/health` | health check (API + Chrome; aberto) |
| `GET` | `/docs` | Swagger UI em pt-BR com botão **Authorize** (aberto) |
| `GET` | `/openapi.json` | especificação OpenAPI 3.1 (aberta) |
| `GET` | `/v1/rastreio/{codigo}` | rastreia um objeto |
| `POST` | `/v1/rastreio` | rastreia 2–20 objetos (1 token Turnstile) |

Com `API_TOKEN` definido, as duas rotas `/v1/rastreio*` exigem
`Authorization: Bearer <token>` (401 `nao_autorizado` antes do cache). Em `/docs`, use o
botão **Authorize** para testar. Erros seguem o envelope `ErroResponse`
(`erro`, `mensagem`, `detalhes`, `request_id`) e toda resposta traz `X-Request-ID`.
`429`/`502`/`503` trazem `Retry-After` em segundos.

### Exemplo

```bash
curl -s http://localhost:8000/v1/rastreio/JN123456789BR | jq
```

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

### Erros

| HTTP | `erro` | Significado |
|---|---|---|
| `401` | `nao_autorizado` | Bearer ausente/incorreto quando `API_TOKEN` está definido |
| `404` | `periodo_invalido` | objeto fora dos 180 dias do portal (só no `GET`) |
| `422` | `codigo_invalido` | formato fora do SRO, ou lote fora de 2–20 únicos |
| `429` | `rate_limit` | cota de saída (pacing 8/10 min), fila cheia ou 429 do portal |
| `502` | `portal_indisponivel` | portal fora / resposta inválida / 403 persistente |
| `503` | `desafio_falhou` | Turnstile não concluiu no tempo limite |

## Configuração

| Variável | Padrão | Descrição |
|---|---|---|
| `API_TOKEN` | *(vazio)* | Bearer token; se vazio, sem auth |
| `API_TOKEN_FILE` | *(vazio)* | arquivo alternativo ao `API_TOKEN` (Docker secret) |
| `PORT` | `8000` | porta da API |
| `CACHE_TTL_MIN` / `CACHE_NEG_TTL_MIN` | `60` / `15` | TTL do cache positivo (30 se "saiu para entrega") e negativo |
| `PACE_MAX` / `PACE_WINDOW_MIN` | `8` / `10` | teto de envios ao portal por janela |
| `QUEUE_MAX_SIZE` / `QUEUE_TIMEOUT_SEC` | `16` / `25` | fila FIFO máxima e espera máxima |
| `TURNSTILE_TIMEOUT_SEC` | `12` | tempo máximo para o token do Turnstile |
| `CHROME_CDP_URL` | `http://127.0.0.1:9333` | porta de debug do Chrome (fixa) |
| `CHROME_USER_DATA_DIR` | `/data/chrome-profile` | perfil persistente do Chrome |
| `CHROME_NO_SANDBOX` | `true` | adiciona `--no-sandbox` ao Chrome |
| `LOG_LEVEL` | `INFO` | nível dos logs JSON |
| `TZ` | `America/Sao_Paulo` | fuso dos horários exibidos |

## Requisitos

- **Saída IPv6** no host/container: o host do desafio Turnstile é IPv6-only.
- Docker (recomendado) ou Chrome/Chromium + Xvfb + Python 3.12.

## Docker

Build local (um comando):

```bash
docker build -t rastreio-correios:local .
```

Execução (uma réplica, `shm_size` de 512m, perfil do Chrome persistente,
host network — a API escuta direto na porta `PORT` do host):

```bash
docker run -d --name rastreio-correios \
  --network host \
  --restart unless-stopped \
  --shm-size=512m \
  -v rastreio-chrome:/data/chrome-profile \
  -e PORT=8000 \
  -e API_TOKEN=seu-token \
  rastreio-correios:local
```

- **`--shm-size=512m`** é obrigatório para o Chrome não cair por falta de `/dev/shm`.
- O container roda em **host network** (a API usa a porta de `PORT` no host e o CDP
  permanece em `127.0.0.1:9333`) e exige **saída IPv6** — o `run.sh` valida isso
  automaticamente.
- A imagem traz `python:3.12-slim` + Google Chrome + Xvfb + `tini`; o entrypoint sobe o Xvfb,
  o Chrome (`127.0.0.1:9333`, headed) e o uvicorn com supervisão (se Xvfb/Chrome/API cair, o
  container encerra e o Swarm/Portainer reinicia).
- `CHROME_NO_SANDBOX=true` é o padrão (adiciona `--no-sandbox`); pode desligar com
  `-e CHROME_NO_SANDBOX=false` quando o kernel permitir sandbox.
- `HEALTHCHECK` do Docker chama `GET /health` (HTTP 503 quando o CDP não responde).
- Em Swarm/Portainer: `replicas: 1` por IP de saída (a fila e a janela 8/10 min são em memória)
  e volume persistente em `/data/chrome-profile`.
- Publicação no `ghcr.io/cirinho/rastreio-correios` é decisão de implantação (OQ-4).
- **Operação completa** (Swarm/Portainer, IPv6, segredos, logs e OQ-4/OQ-5) em
  [docs/OPERACAO.md](docs/OPERACAO.md).

## Desenvolvimento

```bash
uv sync --python 3.12
uv run pytest
```

Estrutura:

```text
app/
  main.py          # FastAPI (rotas /health, /v1/rastreio) + auth + handlers
  config.py        # Settings (env, defaults da v1)
  schemas.py       # contratos Pydantic
  exceptions.py    # erros de domínio 1:1 com status HTTP
  service.py       # cache, fila FIFO, pacing, lote
  health.py        # sonda CDP local do /health
  worker/
    portal.py      # Chrome/CDP: Turnstile, CSRF, POST, 403->reload->retry
    cdp.py         # cliente WebSocket CDP
    parser.py      # resultado.php / rastroMulti.php -> JSON normalizado
docker/
  entrypoint.sh    # Xvfb + Chrome + uvicorn supervisionados
tests/
  fixtures/        # respostas capturadas do portal
```

## Uso responsável

Consulta apenas dados públicos do portal, em volume baixo (fila + cache + pacing).
Não use para varredura em massa. A responsabilidade pelo uso é de quem opera.

## Inicializando com `run.sh`

Modo mais simples para subir o sistema em Docker local:

1. Na raiz do repositório, execute:

   ```bash
   ./run.sh
   ```

2. Na primeira execução o script prepara tudo sozinho:
   - cria o `.env.example` (chave `API_TOKEN=`) se não existir;
   - copia o `.env.example` para `.env` se `.env` não existir;
   - gera o token automaticamente com `openssl rand -hex 32` e grava em `.env`
     **sem exibi-lo no terminal** (nada de token em histórico de shell).

3. O script pergunta se a API deve subir na porta padrão `8000` — responda `n`
   para escolher outra porta — e inicia o container `rastreio-correios`.

   O container roda em **host network**: a API escuta direto na porta escolhida
   no host e o CDP do Chrome permanece em `127.0.0.1:9333`. O script exige
   **saída IPv6** — valida `https://challenges.cloudflare.com` antes de anunciar
   "Sistema no ar" — e usa `--restart unless-stopped`.

   Flags: `./run.sh --build` força o rebuild da imagem; `./run.sh --help`
   mostra as opções. Reexecutar `./run.sh` (com ou sem `--build`) com o
   container rodando substitui o container anterior.

4. Para consumir a API sem expor o token no histórico:

   ```bash
   source .env
   curl -H "Authorization: Bearer $API_TOKEN" http://localhost:<porta-escolhida>/v1/rastreio/AA123456789BR
   ```

   Os docs interativos ficam em `http://localhost:<porta-escolhida>/docs`
   (botão **Authorize**).

Alternativa manual ao token automático:

```bash
openssl rand -hex 32   # cole o resultado em API_TOKEN= no .env
```

## Licença

[MIT](LICENSE) — use, copie, modifique, distribua e venda, mantendo o aviso de copyright.

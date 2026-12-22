# Operação — rastreio-correios (v1)

Guia de build, execução, verificação e operação em Docker/Swarm/Portainer.
Detalhes de contrato ficam em [PRD.md](PRD.md), [Arquitetura.md](Arquitetura.md) e
no OpenAPI em `http://<host>:8000/docs`.

## 1. Pré-requisitos

- Docker (ou Docker Swarm + Portainer na BrLink).
- **Saída IPv6 funcional** no host/container: o desafio Turnstile usa host IPv6-only.
- Volume para o perfil do Chrome (`/data/chrome-profile`) e `shm_size` de **512m**.
- `API_TOKEN` forte (recomendado) — sem ele a API fica aberta na rede.
- **Uma réplica por IP de saída** (`replicas: 1`): fila e janela `8/10 min` são em memória.

## 2. Build e execução em um comando

```bash
docker build -t rastreio-correios:local . \
  && docker run -d --name rastreio-correios --restart unless-stopped \
       -p 8000:8000 --shm-size=512m \
       -v rastreio-chrome:/data/chrome-profile \
       -e API_TOKEN='troque-este-token' \
       rastreio-correios:local
```

- `--shm-size=512m` evita crash do Chrome por `/dev/shm` pequeno (padrão 64m).
- A imagem roda `tini` → `docker/entrypoint.sh`, que supervisiona `Xvfb :99`,
  `google-chrome-stable` (headed, CDP `127.0.0.1:9333`) e `uvicorn --workers 1`.
  Se qualquer processo base cair, o container encerra e o `--restart`/Swarm reinicia.
- A porta CDP `9333` escuta só em `127.0.0.1` dentro do container; exponha apenas `8000`.
- `CHROME_NO_SANDBOX=true` (padrão) adiciona `--no-sandbox` ao Chrome; para desligar use
  `-e CHROME_NO_SANDBOX=false` (requer kernel com user namespaces).
- O container roda como usuário não-root `appuser`; em bind mount, garanta escrita em
  `/data/chrome-profile` para esse usuário (volume nomeado já herda a permissão da imagem).

## 3. Verificação (UJ-3)

```bash
# saúde (sem Bearer): 200 com chrome_conectado=true; 503 degradado se o CDP falhar
curl -fsS http://127.0.0.1:8000/health | jq

# documentação aberta (Authorize no Swagger UI)
curl -fsS -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8000/docs

# saída IPv6 do container (deve imprimir 200)
docker exec rastreio-correios curl -6 -sS -o /dev/null -w '%{http_code}\n' \
  https://challenges.cloudflare.com

# consulta autenticada de um objeto recente (<= 180 dias)
curl -fsS -H "Authorization: Bearer $API_TOKEN" \
  http://127.0.0.1:8000/v1/rastreio/JN123456789BR | jq
```

`GET /health` só consulta o CDP local (`/json/version` e `/json/list`); **não** consulta o
portal dos Correios. O `HEALTHCHECK` da imagem chama esse endpoint a cada 30 s.
No boot, o Chrome abre `about:blank`; por isso `sessao_portal_pronta` fica `false` até a
primeira consulta abrir `/app/index.php`. O critério de `200` é `chrome_conectado: true`
(CDP local respondendo).

## 4. Docker Swarm / Portainer (BrLink)

Stack sugerida (`shm_size: 512m`, segredo via arquivo, réplica única):

```yaml
version: "3.8"
services:
  rastreio-correios:
    image: rastreio-correios:local   # ou ghcr.io/cirinho/rastreio-correios:<tag> (OQ-4)
    ports:
      - "8000:8000"
    environment:
      API_TOKEN_FILE: /run/secrets/rastreio_api_token
      CHROME_NO_SANDBOX: "true"
      TZ: America/Sao_Paulo
    secrets:
      - rastreio_api_token
    volumes:
      - chrome-profile:/data/chrome-profile
    shm_size: 512m
    deploy:
      replicas: 1
      resources:
        limits:
          memory: 1024M
        reservations:
          memory: 512M
      restart_policy:
        condition: any
volumes:
  chrome-profile:
secrets:
  rastreio_api_token:
    external: true
```

Criar o segredo antes do deploy (nunca no repositório):

```bash
printf '%s' 'troque-este-token' | docker secret create rastreio_api_token -
```

Notas para o Swarm:

- **`replicas: 1` fixo** por IP de saída; nunca escale para `> 1` no mesmo NAT/IPv6, pois
  as instâncias não compartilham fila nem o contador `8/10 min`.
- **IPv6 no Swarm**: a rede `overlay` padrão pode não rotear IPv6 externo. Se o teste do
  item 3 falhar, publique o serviço em rede bridge dual-stack (`enable_ipv6: true`) ou
  `mode: host`/gateway IPv6 do nó — decisão de infraestrutura registrada em **OQ-4**.
- Se o orquestrador não aplicar `shm_size`, monte `tmpfs` de 512 MB em `/dev/shm`.
- `CHROME_USER_DATA_DIR=/data/chrome-profile` é persistido no volume para manter cookies
  e a reputação do Turnstile entre reinícios.
- Saúde em rede interna: o proxy reverso pode consumir `/health` (sem Bearer); restringir
  a exposição pública do healthcheck é parte da **OQ-4**.

## 5. Segredos e segurança

- **`API_TOKEN`**: só via variável de ambiente do container/Portainer ou Docker secret
  (`API_TOKEN_FILE` lido pelo entrypoint). Nunca versione o valor no repositório.
- Com `API_TOKEN` definido, `GET /v1/rastreio/{codigo}` e `POST /v1/rastreio` exigem
  `Authorization: Bearer <token>` e rejeitam com `401 nao_autorizado` **antes** do cache
  e da validação de entrada; `/health`, `/docs` e `/openapi.json` permanecem abertos.
- Logs sono JSON e nunca incluem `API_TOKEN`, cookies, `csrf_token` ou
  `cf-turnstile-response`.
- Mantenha o CDP (`9333`) restrito ao container; publique apenas a porta da API atrás do
  proxy reverso/TLS.

## 6. Observabilidade (logs JSON em stdout)

Cada requisição emite uma linha JSON em `stdout` com:

`ts`, `nivel`, `evento`, `request_id`, `rota`, `codigos_qtd`, `cache`, `cache_hits`,
`portal_post`, `fila_ms`, `duration_ms`, `status_http`, `erro`, `origem_429`,
`resultado` (individual) ou `resultados` (lote, com `codigo`/`ok`/`erro`/`cache`).

- `origem_429`: `pacing_local` (cota 8/10 min), `fila_saturada` (16/25 s), `portal_429`
  (portal respondeu 429 → cooldown de 120 s).
- Leitura dos OKRs (`docs/PRD.md`): p95 de `duration_ms` com `cache=false` e `fila_ms`
  separado (OKR-1); contagem por objeto (`ok` por código) e `cache_hits` (OKR-2);
  contagem de `origem_429` (OKR-3).

## 7. Decisões operacionais pendentes

| ID | Pendência | O que falta decidir |
|---|---|---|
| **OQ-4** | Implantação e limites | Publicação da imagem no GHCR (`ghcr.io/cirinho/rastreio-correios`), limite total de memória da instância e política de acesso ao `/health` na rede. |
| **OQ-5** | Critérios de liberação | Faixas, amostra mínima e janela de observação dos logs para declarar a v1 liberada frente a OKR-1..OKR-3. |

Até OQ-4 ser resolvida, use `rastreio-correios:local` construída no próprio host.

## 8. Solução de problemas rápidos

| Sintoma | Causa provável | Ação |
|---|---|---|
| `/health` 503 `chrome_conectado:false` | Chrome/Xvfb caído ou `shm_size` insuficiente | `docker logs`, garantir `--shm-size=512m`; o container reinicia sozinho |
| `503 desafio_falhou` recorrente | sem saída IPv6 ou widget Turnstile mudou | testar `curl -6` do item 3; conferir `/health` |
| `429 rate_limit` com `origem_429=pacing_local` | mais de 8 envios em 10 min | aguardar `Retry-After`; agrupar em lote (`POST`) |
| `502 portal_indisponivel` | portal lento/HTML mudou ou 403 persistente após retry | ver `request_id` nos logs; repetir após `Retry-After` |
| `404 periodo_invalido` | objeto fora dos 180 dias ou ainda sem registro | não repetir por 15 min (cache negativo) |

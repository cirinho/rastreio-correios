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

Crie o `.env` sem sobrescrever um existente e preencha `API_TOKEN` (ex.:
`openssl rand -hex 32`) ou `API_TOKEN_FILE`; com ambos vazios a API fica aberta
em `/v1/rastreio*`. O bootstrap `./docker/run.sh` gera o token automaticamente.

```bash
cp -n .env.example .env
# edite .env e defina API_TOKEN (ou API_TOKEN_FILE) antes de subir
```

```bash
if grep -Eq '^(API_TOKEN|API_TOKEN_FILE)=[^[:space:]]' .env; then
  docker build -f docker/Dockerfile -t rastreio-correios:local . \
    && docker run -d --name rastreio-correios --network host --restart unless-stopped \
         --shm-size=512m -v rastreio-chrome:/data/chrome-profile \
         --env-file .env rastreio-correios:local
else
  echo 'Preencha API_TOKEN ou API_TOKEN_FILE no .env antes de subir.' >&2
fi
```

Alternativa com bootstrap local (gera `.env`/token e valida IPv6): `./docker/run.sh`.

Alternativa declarativa (mesmo `.env` já preenchido, com guarda de autenticação):

```bash
if grep -Eq '^(API_TOKEN|API_TOKEN_FILE)=[^[:space:]]' .env; then
  docker compose -f docker/docker-compose.yml --env-file .env up -d --build
else
  echo 'Preencha API_TOKEN ou API_TOKEN_FILE no .env antes de subir.' >&2
fi
```

- `--shm-size=512m` evita crash do Chrome por `/dev/shm` pequeno (padrão 64m).
- O container roda como usuário não-root `appuser`; em bind mount, garanta escrita em
  `/data/chrome-profile` para esse usuário (volume nomeado já herda a permissão da imagem).
- A imagem roda `tini` → `entrypoint.sh`, que supervisiona `Xvfb :99`,
  `google-chrome-stable` (headed, CDP `127.0.0.1:9333` por padrão) e `uvicorn --workers 1`.
  Se qualquer processo base cair, o container encerra e o `--restart`/Swarm reinicia.
- Com `--network host`, a API escuta em `PORT` (padrão `8000`) direto no host; a porta CDP
  (`CHROME_CDP_PORT`, padrão `9333`) escuta só em `127.0.0.1` dentro do container.
  Não use `-p`: a rede host já expõe a API e preserva a saída IPv6.
- `CHROME_NO_SANDBOX=true` (padrão) adiciona `--no-sandbox` ao Chrome; para desligar use
  `CHROME_NO_SANDBOX=false` no `.env` (requer kernel com user namespaces).
- Se `CHROME_CDP_URL` não for definida, o entrypoint usa
  `http://127.0.0.1:${CHROME_CDP_PORT}`.
- O Chrome recebe `--disable-dev-shm-usage`; com isso a API funciona também com o
  `/dev/shm` padrão de 64 MB (caso em que `shm_size` não é aplicado, como no stack deploy).
  `--shm-size=512m` segue recomendado no `docker run` standalone.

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

Manifesto de referência (segredo via Docker secret, réplica única, rede `host` do Swarm
para saída IPv6, volume persistente, `PORT=18000`, `CHROME_CDP_PORT=19333` e placement
`hermes`) versionado em [`docker/rastreio-correios.yml`](../docker/rastreio-correios.yml).
O segredo externo esperado é `rastreio_correios_api_token`, apontado por `API_TOKEN_FILE`
em `/run/secrets/rastreio_correios_api_token`; ajuste imagem, nó e nomes ao ambiente.

Criar o segredo antes do deploy (nunca no repositório):

```bash
printf '%s' 'troque-este-token' | docker secret create rastreio_correios_api_token -
```

O `docker/deploy.sh` pode validar os pré-requisitos e verificar o serviço já implantado,
sem alterar a stack:

```bash
./docker/deploy.sh --preflight
./docker/deploy.sh --verify-only --image rastreio-correios:0.1.0
```

Notas para o Swarm (verificadas em 23/12/2026 no Portainer 2.45.5 / Swarm da BrLink):

- **`replicas: 1` fixo** por IP de saída; nunca escale para `> 1` no mesmo NAT/IPv6, pois
  as instâncias não compartilham fila nem o contador `8/10 min`.
- **`network_mode: host` é ignorado pelo stack deploy** (o serviço cai na rede default
  IPv4-only). Para a task usar a pilha de rede do nó — e ter IPv6 de saída para o
  Turnstile — referencie a rede externa `host` (driver `host`, scope `swarm`):
  `networks: {hostnet: {external: true, name: host}}` no topo e `networks: {hostnet: {}}`
  no serviço. Overlay com `enable_ipv6: true` não anexou neste Swarm
  (`context deadline exceeded`).
- **`shm_size` também é ignorado pelo stack deploy** (o container fica com 64 MB em
  `/dev/shm`). A imagem inicia o Chrome com `--disable-dev-shm-usage`; no `docker run`
  standalone, `--shm-size=512m` continua recomendado.
- **Porta no nó hermes**: 8000 já é publicada pelo `whisper`; use `PORT=18000` e aponte o
  túnel para `http://10.1.1.5:18000`. A CDP fica em `127.0.0.1:19333` (`DISPLAY=:98`)
  para não colidir com o Chrome residual de diagnóstico na 9333 do host.
- `CHROME_USER_DATA_DIR=/data/chrome-profile` é persistido no volume para manter cookies
  e a reputação do Turnstile entre reinícios.
- Saúde em rede interna: o proxy reverso pode consumir `/health` (sem Bearer); restringir
  a exposição pública do healthcheck é parte da **OQ-4**.

### 4.1 Implantação de teste na BrLink (23/12/2026)

| Item | Valor |
|---|---|
| Stack Portainer | **62** `rastreio-correios` (`Status=1`), 1/1 no nó `hermes` |
| URL pública | `https://rastreio.brlink.org` (rota do Cloudflare Tunnel `Docker_Swarm` → `http://10.1.1.5:18000`) |
| Imagem | `rastreio-correios:0.1.0` local no nó hermes (GHCR pendente — OQ-4) |
| Segredo | Docker secret `rastreio_correios_api_token` (reaproveita o Bearer da stack antiga) |
| Stack antiga | 60 `correios_rastreamento` **parada** (`Status=2`, sem serviço); registro e YAML preservados |
| IPv6 | `curl -6 https://challenges.cloudflare.com` dentro do container = 200 |
| Consulta real | `GET /v1/rastreio/AA000000000BR` = 200 em 9,8 s (1 evento, `cache=false`); 2ª chamada em 0,22 s com `cache=true` |

## 5. Segredos e segurança

- **`API_TOKEN`**: só via variável de ambiente do container/Portainer ou Docker secret
  (`API_TOKEN_FILE` lido pelo entrypoint). Nunca versione o valor no repositório.
- Com `API_TOKEN` definido, `GET /v1/rastreio/{codigo}` e `POST /v1/rastreio` exigem
  `Authorization: Bearer <token>` e rejeitam com `401 nao_autorizado` **antes** do cache
  e da validação de entrada; `/health`, `/docs` e `/openapi.json` permanecem abertos.
- Logs sono JSON e nunca incluem `API_TOKEN`, cookies, `csrf_token` ou
  `cf-turnstile-response`.
- Mantenha a CDP (`9333` por padrão; `19333` na stack BrLink) restrita ao host/container;
  publique apenas a porta da API atrás do proxy reverso/TLS.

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
| **OQ-4** | Implantação e limites | Publicação da imagem no GHCR (`ghcr.io/cirinho/rastreio-correios`; o token `gh` atual não tem `write:packages` — push negado em 23/12/2026), limite total de memória da instância e política de acesso ao `/health` na rede. |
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

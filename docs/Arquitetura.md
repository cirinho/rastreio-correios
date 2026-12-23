---
title: "Arquitetura — rastreio-correios (v1)"
template: arch-spine
version: 2.0.0
status: final
created: "2026-12-22"
updated: "2026-12-22"
sources:
  - ProductBrief.md
  - PRD.md
  - ../README.md
---

# Arquitetura — rastreio-correios (v1)

> **Escopo deste documento:** espinha dorsal de arquitetura (`arch-spine` para aplicação standalone de repositório único) da primeira versão (`v1`) do `rastreio-correios`, alinhada ao [ProductBrief.md](ProductBrief.md) (`status: final`) e ao [PRD.md](PRD.md) (`status: final`, com `OQ-1`, `OQ-2` e `OQ-3` resolvidas). Fixa paradigma, fronteiras de módulos, invariantes arquiteturais (`AD-1`..`AD-8`), fluxos de sessão/Turnstile/lote, matriz de falhas, matemática de capacidade e topologia Docker Swarm com saída IPv6.

## Sumário

- [Contexto, metas e invariantes herdados](#contexto-metas-e-invariantes-herdados) — visão C4-lite, `OKR-1`..`OKR-3`, `INV-1`..`INV-10` e substantivos canônicos
- [Paradigma de desenho e fronteiras de componentes](#paradigma-de-desenho-e-fronteiras-de-componentes) — monólito modular single-instance, componentes internos e telemetria
- [Fluxos dinâmicos e máquina de estados da sessão](#fluxos-dinâmicos-e-máquina-de-estados-da-sessão) — sequência individual (`403` retry), sequência de lote, ciclo de vida do token/CSRF e árvore de erros
- [Invariantes e decisões arquiteturais](#invariantes-e-decisões-arquiteturais) — sumário executivo e contratos `AD-1` a `AD-8` (`[ADOPTED]`)
- [Convenções de consistência e configuração](#convenções-de-consistência-e-configuração) — regras transversais e tabela completa de variáveis de ambiente
- [Capacidade, modos de falha e orçamento de recursos](#capacidade-modos-de-falha-e-orçamento-de-recursos) — matemática da janela `8/10 min`, matriz de falhas e orçamento de RAM/imagem
- [Stack tecnológico](#stack-tecnológico) — versões verificadas para runtime, CDP, testes e container
- [Semente estrutural e topologia de implantação](#semente-estrutural-e-topologia-de-implantação) — árvore de pastas, modelo em memória e deploy Docker Swarm/Portainer com IPv6
- [Índice de contratos e mapa de capacidades](#índice-de-contratos-e-mapa-de-capacidades) — rastreabilidade com `E01`..`E03` e `CAP-1`..`CAP-5` do PRD
- [Decisões explicitamente adiadas](#decisões-explicitamente-adiadas) — fronteira do que fica para próximas versões
- [Status das questões do PRD e pendências operacionais](#status-das-questões-do-prd-e-pendências-operacionais) — `OQ-1`..`OQ-3` resolvidas e `OQ-4`/`OQ-5` abertas

---

## Contexto, metas e invariantes herdados

O `rastreio-correios` é uma API REST self-hosted (licença MIT) que consulta objetos diretamente no portal oficial dos Correios (`rastreamento.correios.com.br`), substituindo integrações descontinuadas (`opastorello/correios-rastreamento`) que falharam quando o portal trocou o CAPTCHA de imagem pelo Cloudflare Turnstile em outubro de 2026.

### Diagrama 1 — Contexto do sistema (C4-lite)

```mermaid
flowchart LR
    subgraph BrLink["Ambiente Interno BrLink / Self-Hosted"]
        ATD["Sistemas de Atendimento e Bot"]
        ERP["Rotinas Internas / Lotes"]
        OPS["Operador DevOps / Portainer"]
        RC["rastreio-correios v1 (Container Unico)"]
    end

    subgraph Externo["Servicos Externos na Internet"]
        COR["Portal Oficial dos Correios (IPv4/IPv6)"]
        CFT["Desafio Cloudflare Turnstile (IPv6-only)"]
    end

    ATD -->|"GET /v1/rastreio/{codigo} (Bearer)"| RC
    ERP -->|"POST /v1/rastreio 2..20 codigos (Bearer)"| RC
    OPS -->|"GET /health e Logs JSON"| RC
    RC -->|"HTTPS index / resultado / rastroMulti"| COR
    RC -->|"HTTPS Widget e Token (Saida IPv6)"| CFT
```

### Metas operacionais e critérios de aceite (`PRD.md`)

| ID | Medida | Piso | Alvo (`v1`) | Excelente | Instrumentação arquitetural |
|---|---|---|---|---|---|
| **OKR-1** | Latência individual (`GET` sem cache, ponta a ponta) | `p95 < 20 s` | `p95 < 15 s` | `p95 < 10 s` | Campo `duration_ms` + `fila_ms` nos logs JSON (`cache=false`) |
| **OKR-2** | Sucesso por objeto elegível (últimos 180 dias) | `>= 90%` | `> 95%` | `>= 99%` | Contagem por item (`200` no `GET` e `ok:true` no `POST`), separando cache de portal |
| **OKR-3** | Ocorrências de `429` em operação normal | `<= 1 / semana` | `0 / semana` | `0 / 4 semanas` | Log estruturado diferenciando `429` preventivo local de `429` upstream do portal |
| **Aceite Docker** | Subida em 1 comando + `/health` íntegro | `<= 30 s` | `<= 15 s` | `<= 10 s` | `HEALTHCHECK` validando FastAPI + WebSocket CDP `:9333` |
| **Aceite Isolamento** | Impacto de mudança no HTML/JSON do portal | `app/worker/` + testes | `0` linhas fora de `worker/` | `0` linhas fora de `worker/` | Camada anticorrupção pura em `app/worker/parser.py` |

### Invariantes herdados do `PRD.md` (`INV-1`..`INV-10`)

| ID | Invariante | Como a arquitetura garante |
|---|---|---|
| **INV-1** | **Fonte única** (apenas portal oficial dos Correios) | Zero SDKs externos ou serviços pagos; tráfego restrito a `*.correios.com.br` e desafios Cloudflare. |
| **INV-2** | **Serialização** (1 consulta por vez em 1 Chrome) | `uvicorn --workers 1` + `asyncio.Lock` FIFO único em `app/service.py` (`AD-2`). |
| **INV-3** | **Cota de saída** (máx. `8` envios / `10 min` por IP) | Janela deslizante `deque` em memória registrando todo `POST` efetivo ao portal, incluindo retry (`AD-3`). |
| **INV-4** | **Token único** (1 token Turnstile novo por envio) | `portal.py` consome `cf-turnstile-response` uma vez e aguarda `renovarTurnstile()` gerar token distinto (`AD-2`). |
| **INV-5** | **Cache válido** (servir sem ir ao portal dentro do TTL) | Lookup em cache ocorre antes da fila e antes do limitador de pacing (`AD-3`, `AD-4`). |
| **INV-6** | **Contrato comum** (mesmos campos nas duas rotas) | `GET` retorna `ObjetoRastreio`; `POST` retorna `resultados[].rastreio` usando exatamente o mesmo schema `ObjetoRastreio` (`AD-6`). |
| **INV-7** | **Histórico expirado** (`periodo_invalido` sem retry) | Mapeado para `404` no `GET`, `ok:false` no `POST` e gravado em cache negativo por `15 min` (`AD-4`, `AD-6`). |
| **INV-8** | **Autorização** (recusar antes do cache se `API_TOKEN` ativo) | Dependência FastAPI `HTTPBearer` + `secrets.compare_digest` executada na borda da rota `/v1/*` (`AD-8`). |
| **INV-9** | **Segredos fora do repositório** | Configuração 12-factor via variáveis de ambiente / Docker Secrets (`app/config.py`). |
| **INV-10** | **Isolamento do portal** | `main.py` e `service.py` manipulam apenas objetos de domínio; seletores, CDP e chaves brutas vivem em `app/worker/`. |

---

## Paradigma de desenho e fronteiras de componentes

A `v1` adota um **monólito modular assíncrono em processo único (`Python 3.12` + `asyncio`) co-localizado no mesmo container com `Xvfb` e `Google Chrome`**. Como o gargalo físico é imposto pelo portal por IP público de saída (`8 consultas / 10 min`) e o perfil persistente do Chrome acumula cookies e reputação do Turnstile localmente, manter estado de cache, fila e navegador em uma única instância elimina complexidade distribuída (sem Redis, sem banco externo) e maximiza a taxa de aprovação do desafio.

### Diagrama 2 — Arquitetura interna de componentes e fronteiras

```mermaid
flowchart TB
    subgraph Container["Container Docker (tini PID 1)"]
        subgraph FastAPIProc["Processo Python (uvicorn --workers 1)"]
            MAIN["app/main.py (Rotas, Auth Bearer, Handlers)"]
            SCH["app/schemas.py (Contratos Pydantic v2)"]
            CFG["app/config.py (Env Settings)"]
            CACHE["Cache TTL em Memoria (60m / 30m / 15m neg)"]
            QUEUE["Fila Serial FIFO (Lock max=16, wait<=25s)"]
            PACE["Janela Deslizante (max 8 envios / 10 min)"]
            PORTAL["app/worker/portal.py (Sessao CDP, CSRF, Turnstile)"]
            PARSER["app/worker/parser.py (Normalizador Puro)"]
        end

        subgraph BrowserStack["Subsistema Grafico Isolado"]
            XVFB["Xvfb :99 (Display Virtual 1280x800x24)"]
            CHROME["Google Chrome Headed (CDP 127.0.0.1:9333)"]
            PROF[("Perfil Persistente /data/chrome-profile")]
        end

        MAIN --> CFG
        MAIN --> SCH
        MAIN --> CACHE
        CACHE -->|"Cache Miss"| QUEUE
        QUEUE --> PACE
        PACE --> PORTAL
        PORTAL -->|"JSON Bruto"| PARSER
        PARSER --> SCH
        PORTAL <-->|"WebSocket CDP :9333"| CHROME
        CHROME --- XVFB
        CHROME <--> PROF
    end
```

### Propriedade de responsabilidades por módulo

| Módulo | Responsabilidade exclusiva | Fronteira proibida (acoplamento banido) |
|---|---|---|
| `app/main.py` | Rotas `/health`, `/v1/rastreio/{codigo}`, `/v1/rastreio`, `/docs`, validação Bearer, `X-Request-ID` e conversão de exceções em `ErroResponse`. | Acessar CDP, manipular `deque` de pacing ou ler campos brutos dos Correios. |
| `app/config.py` | Leitura tipada e imutável das variáveis de ambiente com valores padrão da `v1`. | Armazenar estado mutável de sessão ou contadores em tempo de execução. |
| `app/schemas.py` | Schemas Pydantic (`ObjetoRastreio`, `EventoRastreio`, `LoteRequest`, `LoteRastreio`, `ItemLoteResultado`, `ErroResponse`, `HealthStatus`). | Conter regras de scraping ou tradução de códigos internos do portal. |
| `app/exceptions.py` | Hierarquia de exceções de domínio (`NaoAutorizadoError`, `CodigoInvalidoError`, `PeriodoInvalidoError`, `RateLimitError`, `PortalIndisponivelError`, `DesafioFalhouError`). | Importar objetos `Request`/`Response` específicos de transporte quando usada pelo worker. |
| `app/service.py` | Normalização + deduplicação do lote, cache positivo (`60/30 min`) e negativo (`15 min`), coalescência parcial de lote, fila FIFO (`max=16`, `25 s`) e pacing (`8/10 min`). | Abrir sockets WebSocket/HTTP externos ou fazer parse de `codObjeto`/`semRastro`. |
| `app/worker/portal.py` | Conexão CDP em `127.0.0.1:9333`, manutenção da aba `/app/index.php`, leitura/clique do Turnstile, `POST` para `resultado.php`/`rastroMulti.php` e reload + retry único em `403`. | Conhecer autenticação Bearer da API, regras de HTTP `404` vs `200` de lote ou TTL de cache. |
| `app/worker/parser.py` | Funções puras que transformam JSON de `resultado.php` e `rastroMulti.php` (`transito`, `entregue`, `semRastro`) em estruturas normalizadas. | Realizar qualquer I/O de rede, disco, relógio global sem injeção ou manter estado. |

> **Nota sobre IA/componentes probabilísticos:** Não há LLM, RAG ou agente embarcado na aplicação. A única latência variável externa é o desafio Cloudflare Turnstile, contida por timeouts determinísticos em `app/worker/portal.py`.

---

## Fluxos dinâmicos e máquina de estados da sessão

### Diagrama 3 — Sequência da consulta individual (incluindo expiração CSRF `403` e retry único)

```mermaid
sequenceDiagram
    autonumber
    actor Cli as Consumidor HTTP
    participant Main as app/main.py
    participant Svc as app/service.py
    participant Prt as worker/portal.py
    participant Chr as Chrome CDP :9333
    participant Cor as Portal Correios

    Cli->>Main: GET /v1/rastreio/jn123456789br (Bearer)
    Main->>Main: Valida Bearer (INV-8) + trim/upper + regex SRO
    Main->>Svc: consultar_individual("JN123456789BR")
    Svc->>Svc: Busca Cache (MISS) -> Entra Fila FIFO (<=25s)
    Svc->>Svc: Verifica Pacing (1 vaga disponivel em 8/10min)
    Svc->>Prt: buscar_portal(["JN123456789BR"])
    Prt->>Chr: Aguarda cf-turnstile-response != vazio (<=12s)
    Chr->>Cor: POST /app/resultado.php (csrf_token + turnstile)
    alt Sessao CSRF expirada (~25 min ocioso)
        Cor-->>Chr: HTTP 403 "Nao foi possivel validar a solicitacao"
        Prt->>Svc: Registra tentativa 1 na janela 8/10min
        Svc->>Svc: Confirma vaga para retry unico na janela
        Prt->>Chr: Reload /app/index.php -> novo CSRF + novo Turnstile
        Chr->>Cor: POST /app/resultado.php (retry unico)
        Cor-->>Chr: HTTP 200 JSON resultado.php
    else Sessao CSRF valida
        Cor-->>Chr: HTTP 200 JSON resultado.php
    end
    Chr->>Chr: Portal aciona renovarTurnstile() em background
    Prt-->>Svc: Payload JSON bruto
    Svc->>Svc: parser.parse_single() + Salva Cache (60m ou 30m)
    Svc-->>Main: ObjetoRastreio (cache=false)
    Main-->>Cli: HTTP 200 OK + X-Request-ID
```

### Diagrama 4 — Sequência da consulta em lote (deduplicação, coalescência de cache e roteamento adaptativo)

```mermaid
sequenceDiagram
    autonumber
    actor ERP as Sistema Interno
    participant Main as app/main.py
    participant Svc as app/service.py
    participant Cache as Cache Memoria
    participant Prt as worker/portal.py
    participant Cor as Portal Correios

    ERP->>Main: POST /v1/rastreio {"codigos": [22 itens com 4 duplicatas]}
    Main->>Main: Valida Bearer + trim/upper + deduplica preservando ordem
    Main->>Main: Valida formato SRO e cardinalidade unica (18 unicos in 2..20)
    Main->>Svc: consultar_lote(18 codigos unicos)
    Svc->>Cache: Consulta os 18 codigos
    Cache-->>Svc: 5 HITs (positivos/negativos) + 13 MISSes
    alt 0 MISSes (100% em cache)
        Svc->>Svc: Nao entra na fila e consome 0 da cota 8/10min
    else 1 MISS restante
        Svc->>Prt: Fila + Pacing (1 envio) -> POST /app/resultado.php
        Prt->>Cor: Consulta single (1 token Turnstile)
        Cor-->>Prt: JSON single
    else 2..20 MISSes restantes (ex.: 13 codigos)
        Svc->>Prt: Fila + Pacing (1 envio) -> POST /app/rastroMulti.php
        Prt->>Cor: Consulta multi com 13 codigos (1 unico token Turnstile)
        Cor-->>Prt: JSON {transito[], entregue[], semRastro[]}
    end
    Svc->>Svc: Normaliza misses + atualiza Cache (60m/30m ou 15m p/ SRO-012)
    Svc->>Svc: Remonta resultados[] na ordem exata dos 18 codigos unicos
    Svc-->>Main: LoteRastreio {total:18, sucesso:17, falha:1, resultados:[...]}
    Main-->>ERP: HTTP 200 OK (item SRO-012 vem com ok=false, erro="periodo_invalido")
```

### Diagrama 5 — Máquina de estados da sessão do portal e token Turnstile

```mermaid
stateDiagram-v2
    [*] --> Inicializando: Boot container (Xvfb + Chrome :9333)
    Inicializando --> CarregandoIndex: Abre GET /app/index.php
    CarregandoIndex --> AguardandoToken: Pagina e csrf_token carregados
    AguardandoToken --> TokenPronto: cf-turnstile-response preenchido (~773 chars)
    AguardandoToken --> InteracaoCheckbox: Widget exibe desafio clicavel
    InteracaoCheckbox --> TokenPronto: Clique via CDP concluido
    AguardandoToken --> FalhaDesafio: Timeout > 12s (ex. sem rota IPv6)
    InteracaoCheckbox --> FalhaDesafio: Timeout > 12s

    TokenPronto --> SubmetendoConsulta: Fila adquire lock e dispara POST
    SubmetendoConsulta --> RenovandoToken: HTTP 200 recebido (token consumido)
    RenovandoToken --> TokenPronto: renovarTurnstile() gera novo token

    SubmetendoConsulta --> SessaoExpirada: HTTP 403 (CSRF expirado ~25 min)
    SessaoExpirada --> CarregandoIndex: Reload forcado (1 retry permitido)
    FalhaDesafio --> CarregandoIndex: Reset limpo da aba para proxima requisicao
```

### Diagrama 6 — Fluxograma de decisão e classificação de erros HTTP

```mermaid
flowchart TD
    REQ["Requisicao HTTP em /v1/rastreio*"] --> AUTH{"API_TOKEN ativo e Bearer ausente/invalido?"}
    AUTH -->|"Sim"| E401["HTTP 401 nao_autorizado"]
    AUTH -->|"Nao"| VAL{"trim+upper+dedupe: regex SRO valido e qtd unica ok?"}
    VAL -->|"Nao (GET != 1 ou POST fora de 2..20)"| E422["HTTP 422 codigo_invalido"]
    VAL -->|"Sim"| CAC{"Todos os codigos no Cache (positivo ou neg 15m)?"}
    CAC -->|"Sim"| RESCACHE["Retorna do Cache (GET 200/404 ou POST 200)"]
    CAC -->|"Nao (ha misses)"| FILA{"Fila < 16, espera <= 25s e Pacing < 8/10min?"}
    FILA -->|"Nao"| E429A["HTTP 429 rate_limit + Retry-After"]
    FILA -->|"Sim"| TURN{"Turnstile gerou token em <= 12s?"}
    TURN -->|"Nao"| E503T["HTTP 503 desafio_falhou + Retry-After: 15"]
    TURN -->|"Sim"| POST["POST resultado.php ou rastroMulti.php"]
    POST --> ST{"Status / Resposta do Portal"}
    ST -->|"403 CSRF (1a vez)"| RETRY["Reload index.php + novo token + 1 retry"]
    RETRY --> POST
    ST -->|"403 no retry / 5xx / timeout / HTML invalido"| E502["HTTP 502/503 portal_indisponivel + Retry-After: 30"]
    ST -->|"429 do Portal"| E429B["Cooldown 120s + HTTP 429 rate_limit + Retry-After"]
    ST -->|"200 Periodo invalido / SRO-012"| PER{"Qual rota chamou?"}
    PER -->|"GET individual"| E404["Cache neg 15m + HTTP 404 periodo_invalido"]
    PER -->|"POST lote"| LOTE200["Cache neg 15m + HTTP 200 (item ok:false, erro:periodo_invalido)"]
    ST -->|"200 Objeto com eventos"| OK200["Cache 60m/30m + HTTP 200 OK"]
```

---

## Invariantes e decisões arquiteturais

### Sumário das decisões arquiteturais (`AD-n`)

| ID | Decisão arquitetural | Status | Épicos vinculados | Questão PRD resolvida |
|---|---|---|---|---|
| **AD-1** | Chrome headed sob Xvfb via CDP direto em porta fixa `9333` | `[ADOPTED]` | `E01`, `E03` | Base validada 22/12/2026 |
| **AD-2** | Fila serial FIFO (`max=16`, espera `<= 25 s`) e token Turnstile de uso único | `[ADOPTED]` | `E01`, `E02` | **OQ-1** (Resolvida) |
| **AD-3** | Pacing deslizante (`8/10 min`) com fail-fast `429` + `Retry-After` | `[ADOPTED]` | `E01`, `E02` | **OQ-1** (Resolvida) |
| **AD-4** | Cache adaptativo (`60 min` / `30 min` entrega / `15 min` negativo) e coalescência | `[ADOPTED]` | `E01`, `E02` | **OQ-3** (Resolvida) |
| **AD-5** | Recuperação transparente de `403` (CSRF ~25 min) com 1 reload + retry | `[ADOPTED]` | `E01` | **OQ-1** (Resolvida) |
| **AD-6** | Deduplicação silenciosa (`2..20` únicos) e envelope `200` com resultado por item no lote | `[ADOPTED]` | `E01`, `E02` | **OQ-2**, **OQ-3** (Resolvidas) |
| **AD-7** | Supervisão de processos no container e probe `/health` profundo (API + CDP) | `[ADOPTED]` | `E03` | Base para **OQ-4** |
| **AD-8** | Autenticação Bearer opcional (`401 nao_autorizado`) e `/docs` aberto com Authorize | `[ADOPTED]` | `E01`, `E03` | **OQ-2** (Resolvida) |

### Detalhamento normativo dos contratos `AD-n`

#### AD-1 — Chrome headed sob Xvfb via CDP direto em porta fixa `9333` `[ADOPTED]`
- **Binds:** `E01`, `E03` (`app/worker/portal.py`, `docker/Dockerfile`, `docker/entrypoint.sh`)
- **Prevents:** Rejeição do desafio Turnstile causada por modo `--headless` ou pela ativação de `navigator.webdriver` em portas dinâmicas.
- **Rule:** O container inicia `Xvfb :99` e `google-chrome-stable` headed com `--remote-debugging-address=127.0.0.1 --remote-debugging-port=9333` e `--user-data-dir=/data/chrome-profile` (flag `--no-sandbox` controlada por `CHROME_NO_SANDBOX`). `portal.py` comunica via CDP HTTP/WebSocket enxuto (`httpx` + `websockets`) sem injetar scripts de automação.
- **Why:** Validado em 22/12/2026 como única combinação estável que resolve o Turnstile invisível dentro de `OKR-1 (< 15 s)`.

#### AD-2 — Fila serial FIFO (`max=16`, espera `<= 25 s`) e token Turnstile de uso único `[ADOPTED]`
- **Binds:** `E01`, `E02` (`app/service.py`, `app/worker/portal.py`)
- **Prevents:** Colisão de submissões na mesma aba, reuso de token Turnstile invalidado (`INV-4`) e retenção indefinida de sockets sob pico.
- **Rule:** `service.py` serializa o acesso ao portal com `asyncio.Lock` FIFO, aceitando no máximo `16` requisições aguardando na fila e tempo máximo de espera na fila de `25 s` (excedeu capacidade ou tempo de fila -> fail-fast `429 rate_limit` com `Retry-After`). Para cada envio, `portal.py` exige `cf-turnstile-response` inédito (timeout `12 s`, clicando no checkbox caso o widget saia do modo invisível; falha -> `503 desafio_falhou`) e aguarda `renovarTurnstile()` após cada resposta.
- **Why:** Fecha **OQ-1** garantindo previsibilidade de latência e `INV-2`/`INV-4`.

#### AD-3 — Pacing por janela deslizante (`8/10 min`) com fail-fast `429` + `Retry-After` `[ADOPTED]`
- **Binds:** `E01`, `E02` (`app/service.py`)
- **Prevents:** Bloqueio de IP (`HTTP 429` dos Correios acima de ~10 consultas/10 min) e conexões HTTP penduradas por minutos.
- **Rule:** Apenas requisições com cache miss verificam a janela deslizante (`PACE_MAX=8` envios em `PACE_WINDOW_MIN=10` min). Todo `POST` efetivo ao portal (incluindo o retry de `403`) consome `1` posição na janela. Quando as 8 vagas estiverem ocupadas, `service.py` recusa imediatamente com `HTTP 429` (`erro: "rate_limit"`) e header `Retry-After` igual aos segundos restantes até a liberação do slot mais antigo. Se o portal ainda responder `429`, ativa cooldown preventivo de `120 s`.
- **Why:** Preserva `OKR-3` (zero `429` do portal em uso normal) e entrega sinal exato de reagendamento ao cliente.

#### AD-4 — Cache em memória com TTL adaptativo (`60/30 min`), cache negativo (`15 min`) e coalescência `[ADOPTED]`
- **Binds:** `E01`, `E02` (`app/service.py`)
- **Prevents:** Desperdício de tokens Turnstile em códigos repetidos ou comprovadamente fora dos 180 dias.
- **Rule:** Resultados válidos ficam em memória por `CACHE_TTL_MIN` (`60 min`), caindo automaticamente para `30 min` quando `eventos[0]` indicar `"saiu para entrega"` (ex.: código `OEC` ou texto equivalente). Objetos classificados como `periodo_invalido` recebem cache negativo de `15 min` (`INV-7`). Em lotes `POST /v1/rastreio`, acertos de cache (positivos e negativos) são resolvidos localmente e apenas os misses restantes vão ao portal (`0` misses = zero acesso ao portal; `1` miss = `resultado.php`; `2..20` misses = `rastroMulti.php`). Erros `401/422/429/502/503` nunca são cacheados.
- **Why:** Multiplica a capacidade efetiva da instância sem violar `INV-3`.

#### AD-5 — Recuperação transparente de expiração CSRF/sessão (`403`) com retry único `[ADOPTED]`
- **Binds:** `E01` (`app/worker/portal.py`)
- **Prevents:** Erro visível ao primeiro consumidor após ~25 minutos de inatividade da sessão PHP do portal.
- **Rule:** Ao receber `HTTP 403` (`"Não foi possível validar a solicitação. Atualize a página."`), `portal.py` recarrega `/app/index.php` uma única vez mantendo o lock da fila, obtém novo `csrf_token` e novo token Turnstile (verificando vaga na cota `8/10 min`) e repete o `POST`. Se o retry retornar `403` ou erro inesperado, encerra com `502 portal_indisponivel`.
- **Why:** Fecha a metade de recuperação de sessão de **OQ-1** sem risco de loop infinito.

#### AD-6 — Deduplicação silenciosa (`2..20` únicos) e contrato parcial por item no lote `[ADOPTED]`
- **Binds:** `E01`, `E02` (`app/schemas.py`, `app/service.py`, `app/worker/parser.py`, `app/main.py`)
- **Prevents:** Perda de até 19 objetos válidos num lote por causa de 1 código fora dos 180 dias ou duplicado, e vazamento do schema bruto dos Correios.
- **Rule:** Na entrada, todo código sofre `strip().upper()`. Em `POST /v1/rastreio`, duplicatas são removidas silenciosamente preservando a ordem da primeira ocorrência; a validação exige que todos os itens obedeçam ao regex SRO `^[A-Z]{2}[0-9]{9}[A-Z]{2}$` e que restem entre **2 e 20 códigos únicos** — qualquer violação rejeita a requisição inteira com `HTTP 422` (`erro: "codigo_invalido"`). Com entrada válida, `POST /v1/rastreio` responde `HTTP 200` com `{total, sucesso, falha, consultado_em, resultados: [{codigo, ok, rastreio, erro, mensagem}]}` na ordem deduplicada: itens `SRO-012: Período inválido` trazem `ok: false, rastreio: null, erro: "periodo_invalido"`. Em `GET /v1/rastreio/{codigo}`, `Período inválido` mantém `HTTP 404` com `ErroResponse`.
- **Why:** Fecha definitivamente **OQ-2** e **OQ-3** com ergonomia máxima para integrações em lote e `OKR-5` (`INV-6`, `INV-10`).

#### AD-7 — Supervisão de processos no container e contrato `/health` profundo `[ADOPTED]`
- **Binds:** `E03` (`docker/Dockerfile`, `docker/entrypoint.sh`, `app/main.py`, `app/worker/portal.py`)
- **Prevents:** Falso-positivo de saúde onde o FastAPI responde `200` enquanto o Chrome ou o Xvfb caíram.
- **Rule:** `tini` opera como PID 1 e `entrypoint.sh` monitora `Xvfb`, `google-chrome-stable` e `uvicorn` (encerrando o container para restart limpo pelo Swarm se qualquer processo base morrer, além de reconexão/reabertura de aba por `portal.py`). `GET /health` consulta ativamente `/json/version` no CDP `:9333` (timeout `<= 2 s`) e devolve `200` apenas com API + Chrome operacionais (`503` caso contrário).
- **Why:** Atende ao aceite operacional de container com 1 comando e auto-cura no Docker Swarm/Portainer.

#### AD-8 — Autenticação Bearer opcional (`401 nao_autorizado`) e `/docs` aberto `[ADOPTED]`
- **Binds:** `E01`, `E03` (`app/config.py`, `app/main.py`)
- **Prevents:** Consumo não autorizado da cota de `8/10 min` quando a API está exposta na rede, sem bloquear inspeção local da documentação OpenAPI.
- **Rule:** Se `API_TOKEN` estiver definido (não vazio), `GET /v1/rastreio/{codigo}` e `POST /v1/rastreio` validam `Authorization: Bearer <token>` em tempo constante (`secrets.compare_digest`) antes do cache (`INV-8`), retornando `HTTP 401` com `ErroResponse` (`erro: "nao_autorizado"`) e header `WWW-Authenticate: Bearer` quando ausente ou incorreto. As rotas `GET /health`, `GET /docs` e `GET /openapi.json` permanecem acessíveis sem Bearer (com botão *Authorize* habilitado no Swagger UI).
- **Why:** Fecha **OQ-2** para autenticação e simplifica homologação por desenvolvedores e probes do Docker.

---

## Convenções de consistência e configuração

### Convenções transversais obrigatórias

| Dimensão | Regra canônica na `v1` |
|---|---|
| **Idioma (`pt-BR`)** | Campos JSON, slugs de `erro`, textos de `mensagem`, descrições OpenAPI, logs e documentação integralmente em português do Brasil. |
| **Código SRO** | Normalizado via `strip().upper()` antes da validação `^[A-Z]{2}[0-9]{9}[A-Z]{2}$`. |
| **Campo `situacao`** | Tipado como `str` aberta (ex.: `"T"`, `"E"`), documentando valores conhecidos no OpenAPI sem `Enum` rígido que quebre em siglas novas dos Correios. |
| **Datas e fuso** | `consultado_em` em ISO-8601 com offset `TZ` (`2026-12-22T13:36:48-03:00`, preservando o timestamp original quando servido do cache); `previsao_entrega` e `eventos[].data` em `DD/MM/AAAA` (ou `null`); `eventos[].hora` em `HH:MM`. |
| **Ordenação de eventos** | `eventos[]` do mais recente (`eventos[0]`) para o mais antigo; `eventos[0]` governa a regra de redução do TTL para `30 min`. |
| **Nulos explícitos** | Campos opcionais nunca somem do JSON: retornam `null` (`previsao_entrega`, `detalhe`, `uf`, `rastreio`, `erro`, `mensagem`). |
| **Envelope único de erro** | `{"erro": "<slug>", "mensagem": "<pt-BR>", "detalhes": <null|obj>, "request_id": "<id>"}` para `401`, `404`, `422`, `429`, `502`, `503` (sobrescrevendo o `422` padrão do FastAPI). |
| **Logs estruturados** | JSON em linha única no `stdout` contendo `ts`, `nivel`, `evento`, `request_id`, `rota`, `codigos_qtd`, `cache_hits`, `portal_post`, `fila_ms`, `duration_ms`, `status_http`, `erro` — jamais logando `API_TOKEN`, cookies, `csrf_token` ou `cf-turnstile-response`. |

### Variáveis de ambiente (`app/config.py` e container)

| Variável | Padrão | Escopo | Descrição operacional |
|---|---|---|---|
| `API_TOKEN` | `""` *(vazio)* | `main.py` | Se definido, exige `Authorization: Bearer <API_TOKEN>` em `/v1/*` (`401 nao_autorizado`). |
| `PORT` | `8000` | `entrypoint` / `uvicorn` | Porta TCP de escuta HTTP da API dentro do container. |
| `CACHE_TTL_MIN` | `60` | `service.py` | TTL padrão do cache positivo em minutos (cai para `min(CACHE_TTL_MIN, 30)` após `"saiu para entrega"`). |
| `CACHE_NEG_TTL_MIN` | `15` | `service.py` | TTL do cache negativo para `periodo_invalido` em minutos. |
| `PACE_MAX` | `8` | `service.py` | Máximo de envios (`POST`) ao portal dentro da janela deslizante (`INV-3`). |
| `PACE_WINDOW_MIN` | `10` | `service.py` | Tamanho da janela deslizante de pacing em minutos. |
| `QUEUE_MAX_SIZE` | `16` | `service.py` | Máximo de requisições aguardando simultaneamente no lock FIFO antes de fail-fast `429`. |
| `QUEUE_TIMEOUT_SEC` | `25` | `service.py` | Tempo máximo (segundos) aguardando vez na fila antes de abortar com `429`. |
| `TURNSTILE_TIMEOUT_SEC` | `12` | `worker/portal.py` | Tempo máximo (segundos) para o Turnstile preencher token válido antes de `503 desafio_falhou`. |
| `CHROME_CDP_URL` | `http://127.0.0.1:9333` | `worker/portal.py` | Endpoint local do Chrome DevTools Protocol (porta fixa `9333` obrigatória por `AD-1`). |
| `CHROME_USER_DATA_DIR` | `/data/chrome-profile` | `entrypoint.sh` | Diretório persistente do perfil do Chrome. |
| `CHROME_NO_SANDBOX` | `true` | `entrypoint.sh` | Adiciona `--no-sandbox` ao Chrome quando o kernel/container não habilita user namespaces. |
| `LOG_LEVEL` | `INFO` | `main.py` | Nível dos logs estruturados (`DEBUG`, `INFO`, `WARNING`, `ERROR`). |
| `TZ` | `America/Sao_Paulo` | Container / Python | Fuso horário usado em `consultado_em` e timestamps operacionais. |

---

## Capacidade, modos de falha e orçamento de recursos

### Matemática de capacidade (janela de `8 consultas / 10 min` por IP)

| Perfil de tráfego | Rota utilizada | Taxa de acerto de cache | Objetos únicos / 10 min | Objetos únicos / hora | Objetos únicos / dia (24h) | Tempo médio na fila |
|---|---|---:|---:|---:|---:|---:|
| **Individual puro (frio)** | `100% GET` | `0%` | `8` | `48` | `1.152` | `< 1 s` (limitado pela cota) |
| **Individual atendimento** | `100% GET` | `75%` (reconsultas) | `32` atendidos (`8` novos) | `192` (`48` novos) | `4.608` | `< 50 ms` nos hits; `~5 s` nos misses |
| **Lote puro (frio, máx. 20)** | `100% POST` (`20` itens) | `0%` | `160` | `960` | `23.040` | `~6–10 s` por lote |
| **Misto BrLink (típico)** | `4 GET` + `4 POST` (`15` itens) / 10m | `50%` geral | `~128` atendidos (`64` novos) | `~768` | `~18.400` | folga ampla dentro de `OKR-1` e `OKR-3` |
| **Rajada simultânea (pico)** | `16` reqs concorrentes em cache miss | `0%` | `8` aceitas + `8` recebem `429 Retry-After` | — | — | Fila drena 8 misses em `~35–45 s` (espera individual `<= 25 s` p/ os primeiros slots) |

> **Conclusão de dimensionamento:** Enquanto consultas individuais avulsas limitam o IP a `48 objetos novos/hora`, o agrupamento em `POST /v1/rastreio` eleva a vazão para até **`960 objetos novos/hora`** consumindo os mesmos `8` tokens Turnstile a cada `10 minutos`.

### Matriz de modos de falha, detecção e mitigação

| Modo de falha | Causa raiz provável | Onde é detectado | Ação automática do sistema | Resposta HTTP ao cliente |
|---|---|---|---|---|
| **Bearer ausente/inválido** | Cliente sem token ou token rotacionado | `main.py` (antes do cache) | Recusa imediata sem tocar cache/fila | `401 nao_autorizado` |
| **Formato SRO inválido / lote `<2` ou `>20` únicos** | Erro de digitação ou paginação incorreta no cliente | `schemas.py` / `main.py` | Normaliza, deduplica e rejeita antes do cache/fila | `422 codigo_invalido` |
| **Objeto com > 180 dias ou sem postagem (`SRO-012`)** | Retenção oficial de 180 dias do portal | `worker/parser.py` | Grava cache negativo (`15 min`), zero retry | `GET`: `404 periodo_invalido` / `POST`: `200` com `ok:false` no item |
| **Sessão PHP / CSRF expirada (~25 min)** | Ociosidade entre consultas | `worker/portal.py` (`HTTP 403`) | `1` reload de `/app/index.php` + novo token + `1` retry contabilizado na janela | Transparente (`200` se retry ok; `502` se persistir) |
| **Turnstile preso / sem token (> 12 s)** | Falta de rota IPv6 no host/container ou mudança no widget | `worker/portal.py` | Tenta clique no checkbox se visível; após `12 s`, recarrega aba limpa | `503 desafio_falhou` + `Retry-After: 15` |
| **Cota `8/10 min` esgotada** | Volume acima da capacidade do IP | `service.py` (janela deslizante) | Fail-fast sem abrir POST ao portal | `429 rate_limit` + `Retry-After: <seg>` |
| **Fila saturada (`>16` ou espera `>25 s`)** | Lentidão do portal combinada com rajada concorrente | `service.py` (`asyncio.Lock`) | Cancela espera antes de estourar timeout do cliente | `429 rate_limit` + `Retry-After: 15` |
| **Portal respondeu `429` real** | Outro processo compartilhou o mesmo IP de saída | `worker/portal.py` -> `service.py` | Ativa cooldown preventivo de `120 s` na instância | `429 rate_limit` + `Retry-After: 120` |
| **Mudança no HTML/JSON dos Correios** | Atualização do portal oficial | `worker/parser.py` | Levanta `PortalIndisponivelError` + log estruturado com etapa falha | `502 portal_indisponivel` + `Retry-After: 30` |
| **Crash do processo Chrome ou Xvfb** | OOM de `/dev/shm` ou falha interna do navegador | `entrypoint.sh` + `GET /health` | `/health` passa a `503`; supervisor encerra container para restart limpo pelo Swarm | `503 portal_indisponivel` durante reinício (~10 s) |

### Orçamento de memória, `/dev/shm` e tamanho de imagem Docker (`linux/amd64`)

| Componente no container | RAM em repouso (Idle) | Pico em consulta ativa | Disco na imagem final | Observação de engenharia |
|---|---:|---:|---:|---|
| Base `python:3.12-slim` + libs X11/fontes + `Xvfb :99` | `~35 MiB` | `~45 MiB` | `~210 MB` | Display virtual único `1280x800x24`, sem gerenciador de janelas pesado. |
| `uvicorn` (1 worker) + FastAPI + Cache em memória | `~55 MiB` | `~75 MiB` | `~65 MB` | Mesmo 5.000 objetos em cache ocupam `< 15 MiB` em Python. |
| `google-chrome-stable` (1 aba `/app/index.php`) | `~220 MiB` | `~420 MiB` | `~360 MB` | Mantém apenas 1 aba aberta; bloqueia abertura de popups extras. |
| Memória compartilhada `/dev/shm` (`shm_size`) | `~40 MiB` | `~180 MiB` | — (RAM `tmpfs`) | **Configurar `shm_size: 512m`** no Docker/Swarm evita crash de renderer tab do Chrome. |
| **Total consolidado do container** | **`~350 MiB`** | **`~720 MiB`** | **`~635 MB`** (`~260 MB` comprimido no GHCR) | **Reserva Swarm recomendada: `512 MiB` · Limite (`limits.memory`): `1024 MiB` (1 GiB).** |

---

## Stack tecnológico

| Camada | Tecnologia | Versão / Linha (dez/2026) | Justificativa arquitetural |
|---|---|---|---|
| **Linguagem & Base** | Python em `python:3.12-slim` (Debian Bookworm) | `3.12.x` | `asyncio` maduro, baixo footprint e suporte total aos pacotes `.deb` do Google Chrome. |
| **Gerenciador Python** | `uv` | `>= 0.5` | Lockfile determinístico (`uv.lock`) e builds Docker rápidos sem cache inchado do `pip`. |
| **Framework HTTP** | `FastAPI` + `Uvicorn` | `>= 0.115` (`0.168.x`) / `>= 0.34` (`0.58.x`) | Validação tipada, exception handlers customizados e OpenAPI 3.1 nativo em `/docs`. |
| **Modelagem & Config** | `Pydantic` + `pydantic-settings` | `>= 2.10` (`2.14.x`) | Normalização declarativa (`trim`/`upper`/dedupe) e settings 12-factor. |
| **Cliente CDP** | `httpx` + `websockets` | `>= 0.28` / `>= 14.0` (`17.x`) | Controle direto da porta CDP `9333` sem artefatos detectáveis pelo Turnstile (`AD-1`). |
| **Navegador & Display** | `google-chrome-stable` (`amd64`) + `xvfb` + `tini` | Stable oficial Debian | Execução headed real em container headless + reaping correto de processos filhos (`AD-7`). |
| **Testes** | `pytest` + `pytest-asyncio` | `>= 8.3` / `>= 0.24` | Testes unitários e de contrato 100% offline sobre fixtures reais capturadas. |

---

## Semente estrutural e topologia de implantação

### Estrutura de pastas do projeto

| Caminho | Papel arquitetural | Épico dono |
|---|---|---|
| `app/main.py` | Instância FastAPI, lifespan do worker, segurança Bearer (`401`), handlers `ErroResponse` e rotas. | `E01`, `E02`, `E03` |
| `app/config.py` | Classe `Settings` com todas as variáveis de ambiente e defaults validados. | `E01`, `E03` |
| `app/schemas.py` | Contratos `ObjetoRastreio`, `EventoRastreio`, `LoteRequest`, `LoteRastreio`, `ErroResponse`, `HealthStatus`. | `E01`, `E02` |
| `app/exceptions.py` | Exceções semânticas mapeadas 1:1 para códigos HTTP e slugs `erro`. | `E01`, `E02` |
| `app/service.py` | Cache positivo/negativo, deduplicação e coalescência de lote, fila FIFO (`max=16`, `25 s`) e pacing (`8/10 min`). | `E01`, `E02` |
| `app/worker/portal.py` | Cliente CDP `:9333`, ciclo de vida de `/app/index.php`, espera/clique Turnstile e retry único de `403`. | `E01`, `E02` |
| `app/worker/parser.py` | Funções puras `parse_resultado_single()` e `parse_resultado_multi()` isolando o formato dos Correios. | `E01`, `E02` |
| `docker/entrypoint.sh` | Inicialização ordenada e supervisionada: `Xvfb :99` -> `Chrome :9333` -> `uvicorn --workers 1`. | `E03` |
| `docker/Dockerfile` | Imagem `linux/amd64` autocontida com healthcheck em `GET /health`. | `E03` |
| `tests/fixtures/` | Payloads JSON reais capturados (`single_transito.json`, `single_entregue.json`, `single_periodo_invalido.json`, `multi_misto.json`). | `E01`, `E02` |
| `tests/test_*.py` | `test_parser.py`, `test_service.py` (cache, dedupe, fila, pacing) e `test_api.py` (contratos HTTP e auth). | `E01`, `E02`, `E03` |
| `docs/` | `ProductBrief.md`, `PRD.md`, `Arquitetura.md` e `UX-Design.md`. | Planejamento / `E03` |

### Diagrama 7 — Topologia de implantação no Docker Swarm / Portainer (BrLink) com saída IPv6

```mermaid
flowchart TB
    subgraph RedeInterna["Rede Corporativa BrLink"]
        CONSUMIDORES["Bots Atendimento / ERP / Dev Browser"]
        PROXY["Proxy Reverso Interno TLS (Traefik / Nginx)"]
    end

    subgraph SwarmNode["No Linux amd64 (Docker Swarm / Portainer)"]
        subgraph ServiceStack["Servico rastreio-correios (replicas: 1)"]
            CONT["Container rastreio-correios:latest (RAM 512M..1G, /dev/shm 512M)"]
            VOL[("Volume /data/chrome-profile")]
            CONT <--> VOL
        end
        NET["Interface Dual-Stack do Host (Rota IPv4 + Rota IPv6 Global + DNS AAAA)"]
    end

    subgraph Internet["Internet Publica"]
        COR4["rastreamento.correios.com.br (IPv4 / IPv6)"]
        CF6["Challenges Cloudflare Turnstile (Hosts IPv6-only)"]
    end

    CONSUMIDORES -->|"HTTPS :443 (Bearer API_TOKEN)"| PROXY
    PROXY -->|"HTTP :8000"| CONT
    CONT -->|"Saida TCP :443"| NET
    NET -->|"IPv4 ou IPv6"| COR4
    NET -->|"IPv6 Obrigatorio"| CF6
```

### Regras críticas de implantação (`E03`)

1. **Cardinalidade fixa `replicas: 1` por IP de saída:** Nunca escalar `replicas > 1` no mesmo gateway NAT/IPv6 de saída, pois instâncias separadas não compartilham a fila nem o contador `8/10 min`.
2. **Validação de saída IPv6 no container:** No Swarm, caso a rede `overlay` padrão não roteie IPv6 externo, publicar o serviço usando rede bridge dual-stack (`enable_ipv6: true`) ou `mode: host` / gateway IPv6 do nó hospedeiro (detalhe operacional acompanhado em `OQ-4`).
3. **Isolamento do CDP:** A porta `9333` escuta exclusivamente em `127.0.0.1` no namespace do container; apenas a porta `8000` (`PORT`) é exposta ao proxy reverso.

---

## Índice de contratos e mapa de capacidades

### Índice de contratos

| Contrato | Status | Módulos donos | Referência canônica |
|---|---|---|---|
| **API REST `v1` (`GET` individual, `POST` lote, `ErroResponse`)** | Finalizado (`v1`) | `app/main.py`, `app/schemas.py` | [UX-Design.md#padrões-de-componentes-contratos-de-resposta-e-estados](UX-Design.md#padrões-de-componentes-contratos-de-resposta-e-estados) |
| **Contrato de Saúde (`GET /health`)** | Finalizado (`v1`) | `app/main.py`, `app/worker/portal.py` | [UX-Design.md#4-componente-healthstatus-get-health](UX-Design.md#4-componente-healthstatus-get-health) |
| **Fronteira interna `portal.py` -> `parser.py`** | Finalizado (`v1`) | `app/worker/` | Dicionários JSON brutos validados contra `tests/fixtures/*.json` |

### Mapa de capacidades (`PRD.md` -> Arquitetura)

| Capacidade (`PRD`) | Épicos (`PRD`) | Módulos de implementação | `AD-n` e `INV-n` aplicáveis |
|---|---|---|---|
| **CAP-1 — Rastreio individual** | `E01` | `main.py`, `service.py`, `worker/portal.py`, `worker/parser.py` | `AD-1`, `AD-2`, `AD-5`, `AD-8`, `INV-1`, `INV-6` |
| **CAP-2 — Proteção da capacidade** | `E01`, `E02` | `service.py`, `config.py` | `AD-2`, `AD-3`, `AD-4`, `INV-2`, `INV-3`, `INV-4`, `INV-5` |
| **CAP-3 — Normalização e erros** | `E01`, `E02` | `worker/parser.py`, `schemas.py`, `exceptions.py`, `main.py` | `AD-6`, `AD-8`, `INV-6`, `INV-7`, `INV-10` |
| **CAP-4 — Rastreio em lote** | `E02` | `main.py`, `schemas.py`, `service.py`, `worker/portal.py`, `worker/parser.py` | `AD-3`, `AD-4`, `AD-6`, `INV-3`, `INV-6` |
| **CAP-5 — Operação e diagnóstico** | `E03` | `docker/Dockerfile`, `docker/entrypoint.sh`, `main.py` (`/health`, logs) | `AD-1`, `AD-7`, `AD-8`, `INV-9` |

---

## Decisões explicitamente adiadas

| Decisão adiada | Horizonte | Gatilho objetivo para revisitar |
|---|---|---|
| Cache/histórico persistente em disco ou Redis | Próximas versões | Somente se restarts de manutenção gerarem rajada relevante ou se surgir requisito de retenção própria > 180 dias. |
| Escalabilidade multi-worker com múltiplos IPs de saída | Próximas versões | Demanda sustentada da BrLink acima de `960 objetos novos/hora` (limite físico de `8 lotes x 20 / 10 min` em 1 IP). |
| Notificações ativas via webhook | Próximas versões | Solicitação dos sistemas internos para substituir polling em lote por eventos push. |
| Endpoint `/metrics` Prometheus dedicado | Próximas versões | Necessidade de scraping OpenMetrics além dos logs JSON estruturados e do payload de `GET /health`. |
| Flag opcional `DOCS_ENABLED=false` | Próximas versões | Apenas se a instância vier a ser publicada diretamente na internet pública fora da rede/proxy da BrLink. |
| Build multi-arch `linux/arm64` | Próximas versões | Necessidade real de hospedar em servidores ARM (exigiria homologar Chromium `arm64` contra o Turnstile). |

---

## Status das questões do PRD e pendências operacionais

| ID (`PRD.md`) | Tema | Status atual | Resolução adotada / Próximo passo |
|---|---|---|---|
| **OQ-1** | Espera na fila e repetição após `403` | **RESOLVIDA** | Fila FIFO `max=16` com espera máxima de `25 s` (acima -> `429` fail-fast com `Retry-After`). No `403` de CSRF expirado: `1` reload + novo token + `1` retry contabilizado na janela (`AD-2`, `AD-3`, `AD-5`). |
| **OQ-2** | Respostas de validação e autenticação | **RESOLVIDA** | `401 nao_autorizado` para Bearer ausente/inválido quando `API_TOKEN` definido; `422 codigo_invalido` para formato SRO inválido ou lote fora de `2..20` códigos únicos após dedupe; envelope único `ErroResponse` (`AD-6`, `AD-8`). |
| **OQ-3** | Lote misto, duplicatas e ordem | **RESOLVIDA** | `trim+upper` + deduplicação silenciosa preservando a ordem da primeira ocorrência (`2..20` únicos); resposta `HTTP 200` com `{total, sucesso, falha, consultado_em, resultados[]}` onde `periodo_invalido` retorna `ok:false` no item (`AD-6`). |
| **OQ-4** | Ambiente de produção (Swarm/GHCR/healthcheck) | **ABERTA** (`E03`) | Recomendações técnicas fixadas (`512 MiB..1 GiB` RAM, `shm_size: 512m`, `/health` aberto na rede interna, `ghcr.io/cirinho/rastreio-correios`). Falta confirmar na infra BrLink o modo de rede IPv6 do Swarm e política do proxy reverso antes do deploy. |
| **OQ-5** | Critério formal de liberação da `v1` | **ABERTA** (Produto/Ops BrLink) | Definir tamanho mínimo da amostra de homologação e janela de observação dos logs na BrLink para declarar aceite frente às faixas de `OKR-1`..`OKR-3`. |

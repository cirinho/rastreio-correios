---
title: "UX & Developer Experience (DX) — rastreio-correios (v1)"
template: ux-system
version: 2.1.0
status: final
created: "2026-12-22"
updated: "2026-12-22"
sources:
  - ProductBrief.md
  - PRD.md
  - Arquitetura.md
  - ../README.md
  - ../_bmad-output/initiative-rastreio-correios-v1/tickets/tickets.toml
---

# UX & Developer Experience (DX) — rastreio-correios (v1)

> **Escopo deste documento:** contrato de experiência (`ux-system` adaptado para produto API-only / Developer & Operator Experience) da primeira versão (`v1`) do `rastreio-correios`, alinhado ao [ProductBrief.md](ProductBrief.md) (`status: final`), ao [PRD.md](PRD.md) (`status: final`) e à [Arquitetura.md](Arquitetura.md) (`status: final`). Não há interface gráfica web nesta versão; as superfícies de interação são os contratos REST JSON, o envelope uniforme de erros, os cabeçalhos HTTP, os logs estruturados, o `/health` e a documentação OpenAPI interativa em `/docs`.

## Sumário

- [Fundação, personas e princípios de DX](#fundação-personas-e-princípios-de-dx) — quem consome a API, dores eliminadas e diretrizes de ergonomia
- [Identidade semântica e tokens de contrato](#identidade-semântica-e-tokens-de-contrato) — vocabulário tipado, pipeline de normalização/deduplicação, cabeçalhos e tom de voz
- [Arquitetura da informação da API](#arquitetura-da-informação-da-api) — mapa de rotas, guia decisório `GET` vs `POST` e orçamento de latência
- [Padrões de componentes (contratos de resposta) e estados](#padrões-de-componentes-contratos-de-resposta-e-estados) — diagrama de classes, JSONs canônicos, envelope `ErroResponse` e árvore de decisão de erros
- [Regras de interação, ergonomia e anti-padrões](#regras-de-interação-ergonomia-e-anti-padrões) — idempotência prática, semântica de retry, anti-padrões banidos e legibilidade OpenAPI/logs
- [Jornadas principais (fluxos de ponta a ponta)](#jornadas-principais-fluxos-de-ponta-a-ponta) — diagramas e roteiros para `UJ-1` (atendimento), `UJ-2` (lote) e `UJ-3` (operação)
- [Critérios de aceite de UX/DX por story](#critérios-de-aceite-de-uxdx-por-story) — cobertura das 11 stories (`E01`..`E03`), mapa de entrega, critérios verificáveis e exemplos JSON de aceite
- [Documentação, checklist de integração e status de decisões](#documentação-checklist-de-integração-e-status-de-decisões) — superfície `/docs`, checklist do integrador e fechamento de `OQ-1`..`OQ-3`

---

## Fundação, personas e princípios de DX

O `rastreio-correios` transforma um portal público desenhado apenas para navegadores humanos (sessão PHP que expira em ~25 minutos, desafio Cloudflare Turnstile, requisito de rede IPv6, dois layouts JSON divergentes e mensagens crípticas como `SRO-012`) em **uma superfície REST limpa, previsível e 100% em português do Brasil**.

### Personas atendidas na `v1`

| Persona | Papel e contexto | Jornada PRD | Critério de sucesso percebido | Principal atrito eliminado |
|---|---|---|---|---|
| **P1 — Lucas (Dev Integrador BrLink)** | Conecta sistemas internos, bot de suporte (WhatsApp/chamados) e rotinas do ERP da BrLink. | `UJ-1`, `UJ-2` | Integrar em poucas horas usando um único modelo `ObjetoRastreio` tanto no `GET` quanto no `POST`. | Fazer parse de textos variáveis de erro, perder um lote inteiro de 20 itens por 1 código expirado ou lidar com duplicatas acidentais. |
| **P2 — Marina (Atendente BrLink, usuária indireta)** | Consulta a situação do equipamento do assinante pela tela do sistema interno alimentado pela API. | `UJ-1` | Saber em segundos onde o pacote está, se há atraso, quando os dados foram atualizados e se o código já passou de 180 dias. | Confundir "objeto antigo sem histórico (>180 dias)" com "sistema dos Correios fora do ar" durante o atendimento ao cliente. |
| **P3 — Renata (DevOps / Infra BrLink & Comunidade)** | Implanta o container no Docker Swarm/Portainer (ou `docker run` standalone via GitHub MIT). | `UJ-3` | Subir com um comando, validar API + Chrome + cota restante em `GET /health` e achar a causa exata de qualquer erro via `request_id`. | Container "falso saudável" (Python vivo com Chrome morto ou sem saída IPv6) e logs poluídos com HTML ou tokens gigantes. |

### Princípios de Developer Experience

1. **Liberal na entrada, rigoroso na saída (Lei de Postel aplicada a SRO):** espaços extras, letras minúsculas e códigos repetidos no mesmo lote são higienizados automaticamente antes da validação; a resposta devolve sempre `snake_case` fixo e campos opcionais explícitos com `null`.
2. **Simetria de domínio entre Individual e Lote (`INV-6`):** o objeto `rastreio` dentro de cada item de `POST /v1/rastreio` possui exatamente a mesma estrutura do corpo de `GET /v1/rastreio/{codigo}`.
3. **Falha rápida e instrutiva:** nada de conexões penduradas por minutos esperando janela de taxa; quando a cota `8/10 min` ou a fila (`max=16`, `25 s`) esgota, o cliente recebe `429` imediato com `Retry-After` exato em segundos.

---

## Identidade semântica e tokens de contrato

### Tokens de dados e formatos

| Token de contrato | Tipo / Regex | Exemplo canônico | Regra de formação e uso |
|---|---|---|---|
| `{codigo_sro}` | `string` (`^[A-Z]{2}[0-9]{9}[A-Z]{2}$`) | `"JN123456789BR"` | Resultado de `strip().upper()`. Qualquer valor fora do padrão gera `422 codigo_invalido`. |
| `{situacao}` | `string` aberta | `"T"`, `"E"` | Sigla oficial retornada pelo portal (`"T"` = trânsito, `"E"` = entregue); mantida como `string` aberta para não quebrar em siglas novas. |
| `{consultado_em}` | `string` ISO-8601 com offset `TZ` | `"2026-12-22T13:36:48-03:00"` | Momento real em que o dado foi obtido no portal; preservado intacto quando a resposta vem do cache (`cache: true`). |
| `{data_postal}` | `string \| null` (`DD/MM/AAAA`) | `"22/12/2026"` ou `null` | Usado em `previsao_entrega` e `eventos[].data`. |
| `{hora_postal}` | `string` (`HH:MM`) | `"10:36"` | Usado em `eventos[].hora`. |
| `{erro_slug}` | `string` enum fechado `snake_case` | `"nao_autorizado"` | Valores da `v1`: `nao_autorizado`, `codigo_invalido`, `periodo_invalido`, `rate_limit`, `portal_indisponivel`, `desafio_falhou`. |
| `{request_id}` | `string` | `"req_01jfp8k2m4"` | Ecoa `X-Request-ID` enviado pelo cliente (se válido) ou gera identificador curto único por chamada. |

### Pipeline de higienização e deduplicação da entrada (`POST /v1/rastreio`)

```mermaid
flowchart LR
    IN["Entrada bruta: [' jn111111111br ', 'AA222222222BR', 'JN111111111BR']"] --> NORM["1. Normaliza cada item: trim + UPPERCASE"]
    NORM --> FMT{"2. Todos batem regex SRO AA123456789BR?"}
    FMT -->|"Nao"| ERR1["422 codigo_invalido (detalhes indica item invalido)"]
    FMT -->|"Sim"| DED["3. Deduplica silenciosamente (preserva 1a ocorrencia)"]
    DED --> QTD{"4. Contagem unica entre 2 e 20?"}
    QTD -->|"Nao (<2 ou >20 unicos)"| ERR2["422 codigo_invalido (orienta usar GET p/ 1 ou fatiar <=20)"]
    QTD -->|"Sim (ex.: 2 unicos)"| EXEC["5. Executa Cache + Coalescencia + Portal"]
```

### Cabeçalhos HTTP do contrato

| Cabeçalho | Direção | Obrigatoriedade | Comportamento |
|---|---|---|---|
| `Authorization` | Requisição | Obrigatório em `/v1/*` se `API_TOKEN` definido | Formato `Bearer <token>`. Ausente ou divergente -> `401 nao_autorizado` + `WWW-Authenticate: Bearer`. |
| `X-Request-ID` | Req / Resp | Sempre retornado na resposta | Permite rastrear qualquer chamada do cliente diretamente nos logs JSON do container. |
| `Retry-After` | Resposta | Sempre presente em `429` e `503` (e `502`) | Inteiro em segundos indicando quando tentar novamente com segurança. |
| `WWW-Authenticate` | Resposta | Sempre presente em `401` | Valor `Bearer realm="rastreio-correios"`. |

### Tom de voz e microcopy das mensagens (`pt-BR`)

| Situação | Mensagem padrão adotada (`mensagem`) | Por que funciona para o dev/operador |
|---|---|---|
| `401 nao_autorizado` | `"Token de acesso ausente ou inválido. Informe o cabeçalho Authorization: Bearer <token>."` | Diz exatamente qual header e formato enviar. |
| `422 codigo_invalido` (formato) | `"Código SRO inválido: esperado formato AA123456789BR (2 letras, 9 dígitos e 2 letras)."` | Mostra a máscara esperada sem jargão interno do Pydantic. |
| `422 codigo_invalido` (tamanho lote) | `"A consulta em lote exige entre 2 e 20 códigos SRO únicos após remoção de duplicatas. Para 1 objeto, use GET /v1/rastreio/{codigo}."` | Explica a interação com a deduplicação e aponta a rota alternativa. |
| `404` / item `periodo_invalido` | `"Objeto fora do período de 180 dias disponível no portal dos Correios ou sem registro ativo."` | Traduz `SRO-012` para a regra de negócio real que o atendente pode explicar ao cliente. |
| `429 rate_limit` (cota/fila) | `"Limite temporário de consultas atingido (máximo de 8 envios ao portal a cada 10 minutos). Aguarde o tempo indicado em Retry-After."` | Informa a regra do jogo e aponta o header `Retry-After`. |
| `502 portal_indisponivel` | `"O portal dos Correios retornou uma resposta inválida ou está temporariamente indisponível."` | Separa claramente falha externa dos Correios de erro do código SRO. |
| `503 desafio_falhou` | `"Não foi possível concluir o desafio de verificação do portal no tempo limite. Tente novamente em instantes."` | Sinaliza falha transitória de desafio sem expor detalhes internos de porta CDP. |

---

## Arquitetura da informação da API

### Mapa completo de rotas da `v1`

| Método e Rota | Autenticação | Finalidade | Retorno de sucesso | Impacto na cota (`8/10 min`) |
|---|---|---|---|---|
| `GET /health` | Aberto (sem Bearer) | Probe do Docker/Swarm e painel rápido da fila/janela. | `200 HealthStatus` | `0` |
| `GET /v1/rastreio/{codigo}` | Bearer (se `API_TOKEN` definido) | Consulta unitária síncrona para atendimento em tempo real. | `200 ObjetoRastreio` | `0` (cache hit) ou `1` (cache miss) |
| `POST /v1/rastreio` | Bearer (se `API_TOKEN` definido) | Consulta coletiva de `2..20` códigos únicos após deduplicação. | `200 LoteRastreio` | `0` (tudo em cache) ou `1` (1..20 misses) |
| `GET /docs` | Aberto (botão *Authorize* na UI) | Documentação interativa Swagger UI em `pt-BR`. | `200 HTML` | `0` |
| `GET /openapi.json` | Aberto | Especificação OpenAPI 3.1 para geração de clientes/tipos. | `200 JSON` | `0` |

### Guia decisório: quando usar `GET` individual vs `POST` em lote

| Critério | `GET /v1/rastreio/{codigo}` (Individual) | `POST /v1/rastreio` (Lote) |
|---|---|---|
| **Quantidade aceita** | Exatamente **1** código SRO na URL. | **2 a 20** códigos SRO **únicos** (após `trim+upper+dedupe`). |
| **Caso de uso ideal** | Clique do atendente ou pergunta de cliente no chat/WhatsApp. | Cron/worker atualizando encomendas em aberto no ERP/banco interno. |
| **Eficiência de cota (`8/10 min`)** | Até `8` objetos novos a cada 10 min (`48/hora`). | Até **`160` objetos novos** a cada 10 min (`960/hora`) — **20x mais eficiente**. |
| **Tratamento de duplicatas** | N/A (1 código). | Duplicatas removidas silenciosamente; mantém ordem da 1ª ocorrência. |
| **Quando 1 código tem > 180 dias** | Retorna **`HTTP 404`** com corpo `ErroResponse` (`periodo_invalido`). | Retorna **`HTTP 200`** no lote; apenas aquele item vem com `ok: false, erro: "periodo_invalido"`. |
| **Quando 1 código tem formato inválido** | Retorna **`HTTP 422`** (`codigo_invalido`). | Retorna **`HTTP 422`** (`codigo_invalido`) rejeitando o payload todo antes da fila. |

### Orçamento de latência percebida pelo consumidor (`OKR-1`)

| Cenário de chamada | Validação + Cache | Espera em fila FIFO | Turnstile + POST Portal | Parser + Serialização | Latência total esperada | Timeout recomendado no cliente |
|---|---:|---:|---:|---:|---:|---:|
| **Cache HIT** (positivo ou negativo 15m) | `1–3 ms` | `0 ms` | `0 ms` | `< 2 ms` | **`< 15 ms`** | `>= 30 s` (padrão único) |
| **Cache MISS livre** (sessão quente, token pronto) | `2 ms` | `0 ms` | `2,5 s – 6,5 s` | `< 5 ms` | **`3 s – 7 s`** | `>= 30 s` |
| **Cache MISS após 25 min ocioso** (`403` + reload + retry) | `2 ms` | `0 ms` | `7,0 s – 13,5 s` | `< 5 ms` | **`7 s – 14 s`** (`< 15 s` `OKR-1`) | `>= 30 s` |
| **Cache MISS com fila moderada** (2–3 consultas na frente) | `2 ms` | `6 s – 18 s` | `3,5 s – 7,0 s` | `< 5 ms` | **`10 s – 25 s`** (teto fila `25 s`) | **`30 s – 40 s`** |

---

## Padrões de componentes (contratos de resposta) e estados

### Diagrama 1 — Modelo de classes dos contratos públicos (`app/schemas.py`)

```mermaid
classDiagram
    class ObjetoRastreio {
        +string codigo
        +string tipo
        +string categoria
        +string situacao
        +bool atrasado
        +string previsao_entrega
        +string consultado_em
        +bool cache
        +List~EventoRastreio~ eventos
    }

    class EventoRastreio {
        +string data
        +string hora
        +string codigo
        +string tipo
        +string descricao
        +string detalhe
        +string local
        +string uf
        +string unidade
    }

    class LoteRequest {
        +List~string~ codigos
    }

    class LoteRastreio {
        +int total
        +int sucesso
        +int falha
        +string consultado_em
        +List~ItemLoteResultado~ resultados
    }

    class ItemLoteResultado {
        +string codigo
        +bool ok
        +ObjetoRastreio rastreio
        +string erro
        +string mensagem
    }

    class ErroResponse {
        +string erro
        +string mensagem
        +object detalhes
        +string request_id
    }

    class HealthStatus {
        +string status
        +string versao
        +bool chrome_conectado
        +bool sessao_portal_pronta
        +int fila_aguardando
        +PacingStatus pacing
    }

    class PacingStatus {
        +int limite
        +int janela_minutos
        +int usadas_na_janela
        +int restantes_na_janela
    }

    ObjetoRastreio "1" *-- "0..*" EventoRastreio : eventos
    LoteRastreio "1" *-- "2..20" ItemLoteResultado : resultados
    ItemLoteResultado "1" o-- "0..1" ObjetoRastreio : rastreio
    HealthStatus "1" *-- "1" PacingStatus : pacing
```

### 1. Contrato `ObjetoRastreio` (`GET /v1/rastreio/{codigo}` -> `HTTP 200`)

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

### 2. Contrato `LoteRastreio` (`POST /v1/rastreio` -> `HTTP 200`)

Exemplo demonstrando normalização, remoção silenciosa de duplicata (`"jn123456789br"` repetido) e convivência pacífica entre item válido e item `periodo_invalido`:

Requisição enviada:
```json
{
  "codigos": [" jn123456789br ", "AA000000000BR", "JN123456789BR"]
}
```

Resposta (`HTTP 200 OK`, `total: 2` códigos únicos na ordem da 1ª ocorrência):
```json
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

### 3. Contrato `ErroResponse` e tabela completa de erros (`4xx` / `5xx`)

Envelope único retornado em qualquer status de erro HTTP:
```json
{
  "erro": "nao_autorizado",
  "mensagem": "Token de acesso ausente ou inválido. Informe o cabeçalho Authorization: Bearer <token>.",
  "detalhes": null,
  "request_id": "req_01jfp8k2m4"
}
```

| HTTP | `erro` | Quando ocorre | `Retry-After` | O cliente deve tentar novamente? |
|---:|---|---|---|---|
| **401** | `nao_autorizado` | `API_TOKEN` configurado no servidor e header `Authorization: Bearer <token>` ausente ou incorreto. | Não | **Não.** Corrigir credencial na configuração do cliente. |
| **404** | `periodo_invalido` | Em `GET /v1/rastreio/{codigo}`, objeto fora da janela de 180 dias do portal ou sem registro ativo. *(No `POST`, vem dentro de `resultados[]` com `HTTP 200` e `ok: false`).* | Não | **Não no curto prazo.** Cacheado negativamente por `15 min`. |
| **422** | `codigo_invalido` | Código fora do regex `AA123456789BR`, JSON malformado ou lote com `< 2` ou `> 20` códigos únicos após deduplicação (`detalhes` aponta os itens/contagem). | Não | **Não.** Corrigir validação/fatiamento antes de enviar. |
| **429** | `rate_limit` | Janela `8/10 min` esgotada, fila FIFO cheia (`16` itens / `> 25 s`) ou `429` recebido do portal. | **Sim** (segundos) | **Sim, somente após `Retry-After`**, preferencialmente agrupando em lote. |
| **502** | `portal_indisponivel` | Portal dos Correios retornou `5xx`, HTML/JSON irreconhecível ou `403` persistente mesmo após o retry automático. | **Sim** (`30`) | **Sim, com backoff.** Registrar `request_id` se persistir. |
| **503** | `desafio_falhou` | Widget Cloudflare Turnstile não entregou token válido dentro de `12 s` (ex.: falha transitória ou falta de IPv6). | **Sim** (`15`) | **Sim, com backoff.** Operador deve checar IPv6 e `/health` se recorrente. |
| **503** | `portal_indisponivel` | Container em aquecimento inicial (cold start) ou conexão CDP `:9333` indisponível. | **Sim** (`5` a `15`) | **Sim, após `/health` voltar a `200`.** |

### Diagrama 2 — Árvore de decisão de tratamento de erros para o desenvolvedor cliente

```mermaid
flowchart TD
    RESP["Resposta recebida do rastreio-correios"] --> ST{"Qual Status HTTP?"}

    ST -->|"200 OK (GET)"| G200["Ler ObjetoRastreio e exibir eventos[0]"]
    ST -->|"200 OK (POST)"| P200["Iterar resultados[]: separar ok==true de ok==false (periodo_invalido)"]

    ST -->|"401 nao_autorizado"| A401["Erro fatal de config: alertar equipe e corrigir Bearer API_TOKEN"]
    ST -->|"422 codigo_invalido"| A422["Erro de entrada: bloquear retry, validar regex SRO e fatiar lotes em 2..20 unicos"]
    ST -->|"404 periodo_invalido"| A404["Objeto >180 dias ou ainda nao postado: exibir aviso amigavel, nao repetir por >=15m"]

    ST -->|"429 rate_limit"| A429["Ler header Retry-After (seg) -> agendar nova tentativa em lote apos esse prazo"]
    ST -->|"502 / 503"| A5XX["Falha transitoria upstream/desafio: aguardar Retry-After com backoff exponencial (max 3x) e logar X-Request-ID"]
```

### 4. Componente `HealthStatus` (`GET /health`)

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
> Se `chrome_conectado == false`, a rota responde **`HTTP 503`** com `"status": "degradado"`, acionando alerta/reinício automático no Docker Swarm/Portainer.

---

## Regras de interação, ergonomia e anti-padrões

### Comportamentos ergonômicos garantidos

- **Deduplicação silenciosa determinística (`OQ-3` resolvida):** Se o ERP enviar `["jn123456789br", "AA987654321BR", "JN123456789BR"]`, a API normaliza, remove a cópia final, vê `2` códigos únicos válidos, consulta e devolve `total: 2` na ordem `["JN123456789BR", "AA987654321BR"]`. Se enviar `["JN123456789BR", "jn123456789br"]`, sobra apenas `1` único -> responde `422 codigo_invalido` orientando o uso de `GET /v1/rastreio/JN123456789BR`.
- **Frescor inteligente na reta final de entrega:** O consumidor não precisa forçar bypass de cache quando o carteiro sai para entregar; a própria API detecta `"saiu para entrega"` em `eventos[0]` e corta o TTL pela metade (`60 min` -> `30 min`), preservando `consultado_em` para que a tela mostre há quantos minutos a informação foi colhida.
- **Swagger UI (`/docs`) pronto para teste com 1 clique:** `/docs` e `/openapi.json` abrem direto no navegador sem exigir plugin de cabeçalhos; basta clicar no cadeado **Authorize**, colar o `API_TOKEN` e testar qualquer código SRO.

### Anti-padrões banidos na `v1`

| Anti-padrão proibido | Regra substituta adotada |
|---|---|
| `HTTP 200` com `{"erro": true}` na rota individual `GET` | `GET` usa códigos HTTP reais (`404`, `422`, `429`, `502`, `503`). |
| Falhar um lote inteiro de 20 objetos porque 1 código deu `SRO-012` | `POST` retorna `HTTP 200` com `ok: false, erro: "periodo_invalido"` apenas no item expirado. |
| Devolver o payload inglês padrão do FastAPI `{"detail": [{"loc": ...}]}` | Exception handler global converte toda falha de schema em `ErroResponse` em `pt-BR`. |
| Segurar request HTTP aberta por vários minutos aguardando cota `8/10 min` | Fail-fast `429 rate_limit` com `Retry-After` preciso em segundos. |
| Despejar HTML dos Correios ou tokens Turnstile nos logs | Logs JSON limpos por linha, correlacionados por `request_id`. |

---

## Jornadas principais (fluxos de ponta a ponta)

### Fluxo 1 (`UJ-1`) — Atendimento individual em tempo real (Marina no suporte via sistema do Lucas)

```mermaid
sequenceDiagram
    autonumber
    actor Assinante as Assinante BrLink
    participant Atendente as Tela Atendimento (Marina)
    participant Backend as Sistema BrLink (Lucas)
    participant API as rastreio-correios

    Assinante->>Atendente: Informa codigo "jn123456789br"
    Atendente->>Backend: Clicar em "Consultar Entrega"
    Backend->>API: GET /v1/rastreio/jn123456789br (Bearer API_TOKEN, timeout 35s)
    alt Objeto recente (ultimos 180 dias)
        API-->>Backend: 200 OK ObjetoRastreio (eventos[0], previsao_entrega, cache)
        Backend-->>Atendente: Exibe linha do tempo + "Atualizado em 13:36"
        Atendente-->>Assinante: Informa local atual e data prevista
    else Objeto antigo (> 180 dias / SRO-012)
        API-->>Backend: 404 ErroResponse {erro: "periodo_invalido", mensagem: "..."}
        Backend-->>Atendente: Aviso claro: "Fora da janela de 180 dias dos Correios"
        Atendente-->>Assinante: Orienta cliente sem abrir chamado tecnico falso
    end
```

### Fluxo 2 (`UJ-2`) — Rotina coletiva de atualização no ERP interno (Lucas)

```mermaid
flowchart LR
    JOB["Cron ERP a cada 30 min (lista envios pendentes)"] --> DED["Agrupa em lotes de ate 20 codigos unicos"]
    DED --> CALL["POST /v1/rastreio (Bearer)"]
    CALL --> RES{"Status HTTP?"}
    RES -->|"200 OK"| LOOP["Processa resultados[]"]
    LOOP --> OKITEM["ok == true: atualiza eventos e marca entregue se situacao == 'E'"]
    LOOP --> NOKITEM["ok == false (periodo_invalido): arquiva rastreio automatico do pedido"]
    RES -->|"429 rate_limit"| WAIT["Le Retry-After e agenda proximo lote apos os segundos informados"]
    RES -->|"502 / 503"| BACK["Aguarda Retry-After e reprocessa no ciclo seguinte"]
```

### Fluxo 3 (`UJ-3`) — Implantação, validação de IPv6 e operação no Portainer (Renata)

```mermaid
sequenceDiagram
    autonumber
    actor Renata as Renata (DevOps BrLink)
    participant Portainer as Docker Swarm / Portainer
    participant Cont as Container rastreio-correios
    participant Docs as Swagger UI (/docs)

    Renata->>Portainer: Deploy stack (replicas=1, shm_size=512m, rede IPv6, API_TOKEN)
    Portainer->>Cont: Inicia tini -> Xvfb :99 -> Chrome :9333 -> uvicorn :8000
    Portainer->>Cont: HEALTHCHECK GET /health
    Cont-->>Portainer: 200 OK {status:"ok", chrome_conectado:true, restantes_na_janela:8}
    Renata->>Docs: Abre /docs no navegador -> clica Authorize -> informa API_TOKEN
    Docs->>Cont: Executa GET /v1/rastreio/{codigo_teste}
    alt Saida IPv6 funcional
        Cont-->>Docs: 200 OK em ~5s (restantes_na_janela passa para 7)
        Renata->>Renata: Libera URL interna para os sistemas do Lucas
    else Host sem rota IPv6
        Cont-->>Docs: 503 {erro:"desafio_falhou"} + log JSON alerta timeout Turnstile
        Renata->>Portainer: Habilita rede dual-stack IPv6 no host/servico e revalida
    end
```

---

## Critérios de aceite de UX/DX por story

Esta seção vincula cada uma das **11 stories** do ticket tree (`_bmad-output/initiative-rastreio-correios-v1/tickets/`) aos critérios verificáveis de experiência do desenvolvedor e do operador (envelopes, headers, mensagens em `pt-BR`, códigos HTTP, OpenAPI e diagnósticos). O roteiro operacional detalhado por story para execução pelo implementador está em [UX-Aceite-Por-Story.md](UX-Aceite-Por-Story.md).

### Fluxo de cobertura de UX/DX por épico e story

```mermaid
flowchart LR
    subgraph E01["E01 — Consulta individual (7 stories)"]
        S11["E01-S1 Fundacao/Config"] --> S12["E01-S2 Schemas/Erros"]
        S12 --> S13["E01-S3 Parser Single"]
        S12 --> S14["E01-S4 Cache 60/30/15m"]
        S14 --> S15["E01-S5 Fila FIFO + Pacing"]
        S13 --> S16["E01-S6 Sessao Offline"]
        S15 --> S16
        S16 --> S17["E01-S7 GET /v1/rastreio"]
    end

    subgraph E02["E02 — Lote interno (2 stories)"]
        S21["E02-S1 Parser Multi"] --> S22["E02-S2 POST /v1/rastreio"]
    end

    subgraph E03["E03 — Operacao e deploy (2 stories)"]
        S31["E03-S1 /health + Docker"] --> S32["E03-S2 OpenAPI + Logs + Deploy"]
    end

    S13 --> S21
    S17 --> S22
    S17 --> S31
    S22 --> S31
```

### Matriz de critérios de aceite de UX/DX (11 stories)

| Ref / Story | Título | Superfície UX/DX impactada | Critérios verificáveis de aceite (mensagens, headers, envelopes e códigos) | Validação principal |
|---|---|---|---|---|
| **E01-S1** (`1.1`, `story-fundacao`) | Base executável e configuração | Ergonomia de configuração 12-factor e segurança de segredos | Defaults carregados sem setup manual (`CACHE_TTL_MIN=60`, `CACHE_NEG_TTL_MIN=15`, `PACE_MAX=8`, `PACE_WINDOW_MIN=10`, `QUEUE_MAX_SIZE=16`, `QUEUE_TIMEOUT_SEC=25`, `TZ=America/Sao_Paulo`). `API_TOKEN` nunca aparece em `repr`, exceções ou logs (`INV-9`). | `uv run pytest` (config isolada offline) |
| **E01-S2** (`1.2`, `story-contratos`) | Schemas e erros comuns | `ObjetoRastreio`, `EventoRastreio`, `ErroResponse`, headers `X-Request-ID` / `Retry-After` / `WWW-Authenticate` | Chaves `snake_case` fixas e nulos explícitos (`previsao_entrega`, `detalhe`, `uf`, `unidade`). `situacao` aceita string inédita sem falhar serialização. Todo `4xx`/`5xx` usa `ErroResponse` (`erro`, `mensagem` pt-BR, `detalhes`, `request_id`), substituindo o `422` padrão do FastAPI. Slugs mapeados: `401 nao_autorizado`, `422 codigo_invalido`, `404 periodo_invalido`, `429 rate_limit`, `502 portal_indisponivel`, `503 desafio_falhou` (e `503 portal_indisponivel` no cold start/CDP offline). | Testes de serialização Pydantic + exception handlers |
| **E01-S3** (`1.3`, `story-parser-single`) | Parser individual com fixtures | Normalização de `resultado.php` -> `ObjetoRastreio` e distinção `periodo_invalido` vs falha técnica | `eventos[]` ordenados do mais recente (`eventos[0]`) ao mais antigo; `data` em `DD/MM/AAAA` e `hora` em `HH:MM`. `{"erro": true, "mensagem": "Período inválido"}` vira erro semântico `periodo_invalido`; JSON truncado/malformado/HTML vira falha técnica `502 portal_indisponivel` (nunca `404`). | `pytest` com fixtures individuais |
| **E01-S4** (`1.4`, `story-cache`) | Cache positivo e negativo | Transparência de frescor (`cache`, `consultado_em`) e economia de cota | Indexado por `codigo` SRO normalizado (`trim+upper`). TTLs exatos: `60 min` padrão, `30 min` se `eventos[0]` indicar `"saiu para entrega"`, `15 min` negativo para `periodo_invalido`. Acerto preserva `consultado_em` original e marca `cache: true`; erros transitórios (`429/502/503`) nunca são cacheados. | `pytest` com relógio falso nos limites dos 3 TTLs |
| **E01-S5** (`1.5`, `story-capacidade`) | Admissão FIFO e pacing | Fail-fast previsível (`429 rate_limit` + `Retry-After`) sob pico ou cota esgotada | Execução unitária (`1` por vez), fila FIFO com teto `16` aguardando e espera máxima `25 s`. 17º aguardando, espera vencida em `25 s` ou 9º envio em `600 s` retornam `429 rate_limit` com `ErroResponse` em `pt-BR` e `Retry-After` inteiro positivo em segundos. `429` do portal aciona cooldown (`120 s`). Cache hits e `401/422` não consomem fila nem cota. | `pytest` assíncrono com relógio e adaptador falsos |
| **E01-S6** (`1.6`, `story-sessao`) | Estados da sessão em testes offline | Recuperação transparente de `403` CSRF e mapeamento limpo de falhas do desafio | 1º `403` de CSRF dispara renovação simulada + `1` retry contabilizado na cota `8/10 min` -> se ok, consumidor vê apenas `200`. 2º `403` consecutivo -> `502 portal_indisponivel` (`Retry-After: 30`); timeout Turnstile (`>12 s`) -> `503 desafio_falhou` (`Retry-After: 15`); sem cota para o retry -> `429 rate_limit` com `Retry-After`. | `pytest` offline com sequência `403->200`, `403->403`, timeout |
| **E01-S7** (`1.7`, `story-rota-single`) | Rastreio individual autenticado | Experiência ponta a ponta de `GET /v1/rastreio/{codigo}` (`UJ-1`) | Se `API_TOKEN` definido, Bearer ausente/inválido -> `401 nao_autorizado` + `WWW-Authenticate: Bearer` **antes** do cache. Entrada tolerante (`trim+upper`); formato inválido -> `422 codigo_invalido` com `detalhes`. Objeto válido -> `200 ObjetoRastreio` (`cache: false` frio, `cache: true` quente). Fora dos 180 dias -> `404 periodo_invalido` (inclusive em acerto do cache negativo de `15 min`). Todas as respostas trazem `X-Request-ID`. | Testes ASGI (`httpx.AsyncClient`) cobrindo `200/401/404/422/429/502/503` |
| **E02-S1** (`2.1`, `story-parser-multi`) | Parser de lote com fixtures | Simetria absoluta entre item do lote e `ObjetoRastreio` (`INV-6`) | Lê `transito[]`, `entregue[]` e `semRastro[]` independentemente da ordem dos grupos. Cada objeto aninhado gera exatamente o mesmo `ObjetoRastreio` do parser individual. `SRO-012: Período inválido` em `semRastro` marca apenas o código afetado como `periodo_invalido`, sem contaminar os demais itens do lote. | `pytest` com fixture mista dos 3 grupos |
| **E02-S2** (`2.2`, `story-rota-lote`) | Lote deduplicado com resultado parcial | Experiência ponta a ponta de `POST /v1/rastreio` (`UJ-2`) | Auth idêntica ao `GET` (`401 nao_autorizado` antes do cache). Pipeline: `trim+upper` -> deduplicação silenciosa (1ª ocorrência) -> `2..20` únicos e regex SRO válido (caso contrário `422 codigo_invalido` rejeitando o lote todo). Coalesce cache com pendências (`0` misses = 0 portal; `1` miss = single; `2..20` = multi). Retorna `HTTP 200` com `{total, sucesso, falha, consultado_em, resultados[{codigo, ok, rastreio, erro, mensagem}]}` na ordem original deduplicada (`periodo_invalido` com `ok: false`). | Testes ASGI cobrindo `1/2/20/21` únicos, `21` entradas com `20` únicos, lote misto e `401/422` |
| **E03-S1** (`3.1`, `story-health-imagem`) | Healthcheck e imagem Docker | Experiência do operador em `GET /health` e subida com 1 comando (`UJ-3`) | `GET /health` aberto (sem Bearer), nunca consulta o portal dos Correios. Retorna `200` com `HealthStatus` (`status: "ok"`, `chrome_conectado: true`, `sessao_portal_pronta`, `fila_aguardando`, `pacing`) quando CDP `:9333` responde, ou `503` com `status: "degradado"` e `chrome_conectado: false` quando falha. `Dockerfile` configura `HEALTHCHECK`, suporta `CHROME_NO_SANDBOX` e documenta `shm_size: 512m`. | Teste ASGI offline com sonda falsa (`200`/`503`) + smoke Docker |
| **E03-S2** (`3.2`, `story-documentacao-deploy`) | OpenAPI, diagnóstico e deploy | Autodescoberta em `/docs`, logs JSON diagnósticos e guia de produção (`UJ-3`) | `/docs` e `/openapi.json` acessíveis sem Bearer com botão **Authorize** (`HTTPBearer`) funcional. OpenAPI traz descrições em `pt-BR` e exemplos reais de `200` (single e lote misto), `401`, `404`, `422`, `429` (`Retry-After`), `502` e `503`. Logs JSON em `stdout` registram `request_id`, `duration_ms`, `fila_ms`, `cache`, resultado por objeto e origem do `429` (local vs portal) sem vazar `API_TOKEN`. README/docs trazem deploy 1 comando, Swarm/Portainer `replicas: 1`, IPv6, `shm_size: 512m` e registro aberto de `OQ-4`/`OQ-5`. | Validação automatizada de `/openapi.json` via ASGI + revisão operacional |

### Exemplos JSON de referência para aceite das validações críticas

#### Exemplo A — Erro `422 codigo_invalido` por lote reduzido a 1 único após deduplicação (`E02-S2`)
```json
{
  "erro": "codigo_invalido",
  "mensagem": "A consulta em lote exige entre 2 e 20 códigos SRO únicos após remoção de duplicatas. Para 1 objeto, use GET /v1/rastreio/{codigo}.",
  "detalhes": {
    "recebidos": 2,
    "unicos": 1,
    "minimo": 2,
    "maximo": 20
  },
  "request_id": "req_01jfp9a1c2"
}
```

#### Exemplo B — Erro `429 rate_limit` com header `Retry-After: 42` (`E01-S5` / `E01-S7` / `E02-S2`)
```json
{
  "erro": "rate_limit",
  "mensagem": "Limite temporário de consultas atingido (máximo de 8 envios ao portal a cada 10 minutos). Aguarde o tempo indicado em Retry-After.",
  "detalhes": {
    "origem": "pacing_local",
    "retry_after_segundos": 42
  },
  "request_id": "req_01jfp9b3d4"
}
```

#### Exemplo C — `GET /health` degradado (`HTTP 503`, `E03-S1`)
```json
{
  "status": "degradado",
  "versao": "0.1.0",
  "chrome_conectado": false,
  "sessao_portal_pronta": false,
  "fila_aguardando": 0,
  "pacing": {
    "limite": 8,
    "janela_minutos": 10,
    "usadas_na_janela": 2,
    "restantes_na_janela": 6
  }
}
```

---

## Documentação, checklist de integração e status de decisões

### Checklist prático para o desenvolvedor integrador (`v1`)

| # | Item de verificação no cliente HTTP | Valor / Regra obrigatória |
|---:|---|---|
| **1** | **Timeout de leitura HTTP** | Configurar para **`30 s` a `40 s`** (acomoda fila serial de até `25 s` + resolução Turnstile). |
| **2** | **Autenticação** | Enviar `Authorization: Bearer <API_TOKEN>` em todas as chamadas `/v1/*`; tratar `401` como erro de configuração sem retry. |
| **3** | **Escolha da rota** | `1` código -> `GET /v1/rastreio/{codigo}`; `2 a 20` códigos únicos -> `POST /v1/rastreio`; `> 20` -> fatiar em páginas de `20`. |
| **4** | **Leitura do lote (`POST`)** | Checar sempre `item.ok`: quando `true`, ler `item.rastreio`; quando `false`, tratar `item.erro == "periodo_invalido"`. |
| **5** | **Política de Retry** | **Nunca** repetir automaticamente `401`, `404` ou `422`. Em `429`, `502` e `503`, respeitar estritamente o cabeçalho `Retry-After`. |
| **6** | **Rastreabilidade** | Enviar `X-Request-ID` próprio (ex.: ID do chamado/job) ou gravar o `request_id` retornado em `ErroResponse` nos logs de erro. |

### Registro de decisões fechadas e pendências do PRD refletidas na DX

| Questão (`PRD.md`) | Status | Reflexo direto no contrato de UX/DX |
|---|---|---|
| **OQ-1 — Espera na fila e retry `403`** | **RESOLVIDA** | Espera máxima de fila fixada em `25 s` (`max=16`) com fail-fast `429` + `Retry-After`; retry único de `403` é 100% invisível ao consumidor. |
| **OQ-2 — Erros de auth e validação** | **RESOLVIDA** | Incluído `401 nao_autorizado` nas tabelas e OpenAPI; `422 codigo_invalido` cobre regex inválido e cardinalidade fora de `2..20` únicos; envelope único `ErroResponse`. |
| **OQ-3 — Contrato do lote misto e duplicatas** | **RESOLVIDA** | Deduplicação silenciosa após `trim+upper` preservando ordem da 1ª ocorrência; `HTTP 200` com `{total, sucesso, falha, consultado_em, resultados:[{codigo, ok, rastreio, erro, mensagem}]}`. |
| **OQ-4 — Limites e acesso em produção** | **ABERTA** (`E03`) | `/health`, `/docs` e `/openapi.json` abertos na instância; proxy reverso e topologia IPv6 do Swarm da BrLink serão cravados na implantação (`E03`). |
| **OQ-5 — Critério de aceite e janela de medição** | **ABERTA** (BrLink) | Logs JSON já entregam os campos exatos (`duration_ms`, `fila_ms`, `cache`, `status_http`, `erro`) necessários para aferir `OKR-1`..`OKR-3` na janela que a operação definir. |

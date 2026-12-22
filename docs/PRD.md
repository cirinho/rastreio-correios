---
title: "rastreio-correios — Requisitos de produto da v1"
template: prd
label: "PRD da iniciativa"
version: 1.5.0
status: final
created: "2026-12-22"
updated: "2026-12-22"
sources: ["ProductBrief.md", "../README.md", "Decisões e validações técnicas fornecidas em 22/12/2026", "Decisões de Ciro na segunda rodada"]
---

# rastreio-correios — Requisitos de produto da v1

## Sumário

- [Problema e usuários](#problema-e-usuários)
- [Objetivos e resultados-chave](#objetivos-e-resultados-chave)
- [Escopo e exclusões](#escopo-e-exclusões)
- [Invariantes](#invariantes)
- [Conceitos e interfaces](#conceitos-e-interfaces)
- [Jornadas](#jornadas)
- [Matriz de capacidades](#matriz-de-capacidades)
- [Mapa de épicos](#mapa-de-épicos)
- [Decisões e riscos](#decisões-e-riscos)
- [Premissas](#premissas)

## Problema e usuários

Este PRD orienta produto, desenvolvimento e operação. Parte da [visão do produto](ProductBrief.md), do [README](../README.md) e das validações de 22/12/2026. O repositório contém a estrutura inicial. Os comportamentos descritos são critérios para a implementação.

Em outubro de 2026, o Turnstile substituiu o CAPTCHA de imagem no portal. A integração anterior, sem manutenção, deixou de funcionar. O atendimento da BrLink precisa informar o andamento de uma entrega sem interpretar respostas diferentes para consultas individuais e coletivas.

Os sistemas internos consomem a API. O atendente usa esses sistemas. A BrLink e outros operadores administram suas próprias instâncias. O projeto público é independente dos Correios.

## Objetivos e resultados-chave

**Objetivo 1 — Dar uma resposta útil durante o atendimento.** Medir o tempo percebido pelo consumidor e a proporção de objetos com rastreio disponível.

**Objetivo 2 — Sustentar o serviço dentro da capacidade do portal.** Detectar limitação de tráfego antes que comprometa o atendimento.

Ainda não há linha de base em produção. A coluna Alvo contém as metas da v1. As demais faixas e o método de medição são propostas detalhadas em [Premissas](#premissas).

| ID e medida | Piso proposto | Alvo | Excelente proposto | Fonte em produção | Épicos |
|---|---:|---:|---:|---|---|
| **OKR-1 — Latência individual** | p95 < 20 s | p95 < 15 s | p95 < 10 s | Duração do GET sem cache, da entrada à resposta, incluindo fila | E01, E02 |
| **OKR-2 — Sucesso por objeto** | ≥ 90% | > 95% | ≥ 99% | Objetos elegíveis com resultado normalizado / objetos elegíveis solicitados | E01, E02 |
| **OKR-3 — Limitação em uso normal** | ≤ 1 ocorrência semanal | Zero na semana | Zero por quatro semanas seguidas | Logs de 429 da API e do portal, separados por origem | E01, E02, E03 |

**Leitura das métricas.** Aplicar a faixa mais alta atingida. Uma janela sem amostras fica sem classificação. O piso sinaliza quando reavaliar a implantação. A v1 continua tendo como meta zero 429.

- **Latência individual (OKR-1).** Acompanhar também o tempo na fila e as falhas. Erros rápidos podem reduzir artificialmente o p95.
- **Sucesso por objeto (OKR-2).** Contar cada código único do lote. Excluir entradas inválidas e objetos comprovadamente fora dos 180 dias. Separar acertos de cache para revelar falhas do portal.
- **Limitação (OKR-3).** Conferir também o volume admitido e as recusas locais. Uso normal respeita oito tentativas por janela móvel de dez minutos por IP, incluindo repetições.

**Aceite operacional.** Em ambiente com IPv6, um comando inicia a imagem e o healthcheck confirma API e Chrome. A suíte offline comprova a normalização dos dois formatos. Uma mudança simulada de formato deve exigir ajustes apenas no worker ou parser e nos respectivos testes.

## Escopo e exclusões

| Horizonte | Limite |
|---|---|
| v1 | REST individual e em lote, eventos normalizados, erros em pt-BR, cache, fila, controle de frequência e Bearer opcional. |
| Operação da v1 | Uma instância Docker, healthcheck, testes unitários offline, README, documentação em docs/ e OpenAPI. Destino da BrLink em Swarm/Portainer. |
| Fora da v1 | Interface web, aplicativo móvel, CLI, usuários e perfis, histórico persistente, notificações, webhooks, ERP, outras transportadoras, API oficial dos Correios e servidor de ferramentas para agentes. |
| Limites do produto | Sem APIs de rastreamento de terceiros, serviços pagos, proxy rotativo ou varredura em massa. Distribuição sob [licença MIT](../LICENSE). |

Nenhuma exclusão representa compromisso para próximas versões. O projeto usa o portal público como fonte de rastreio.

## Invariantes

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

O teto de 25 s limita apenas a espera na fila. A meta de 15 s considera o tempo total da consulta individual sem cache.

## Conceitos e interfaces

| Conceito | Significado e estados | Fonte responsável |
|---|---|---|
| Código SRO | Duas letras, nove dígitos e duas letras. Válido ou inválido quanto ao formato. | API, validação Pydantic |
| Objeto | Encomenda identificada pelo código. Pode estar em trânsito, entregue ou sem rastreio disponível. | Correios |
| Evento | Movimentação associada a um objeto, com data, hora e unidade. | Correios, normalização pelo parser |
| Consulta | Pedido individual ou lote. Pode aguardar, executar, concluir ou falhar. | API e fila |
| Tentativa | Um envio ao portal, inclusive após falha de sessão. Consome uma posição na janela. | Worker |
| Resultado | Dados normalizados por código ou erro identificado. | Serviço de rastreio |
| Entrada de cache | Resultado temporário, válido ou expirado. TTL de 60 min, reduzido para 30 min após “saiu para entrega”. Cache negativo de 15 min para `periodo_invalido`. | Cache da instância |
| Sessão | Contexto do navegador com perfil persistente e CSRF válido ou expirado. | Portal e Chrome |

### Contrato HTTP

| Rota | Entrada | Resultado esperado |
|---|---|---|
| `GET /health` | Sem código | Estado da API e do Chrome |
| `GET /docs` | Sem Bearer | Interface OpenAPI com botão **Authorize** para testar rotas protegidas |
| `GET /openapi.json` | Sem Bearer | Especificação OpenAPI |
| `GET /v1/rastreio/{codigo}` | Um código SRO | 200 com objeto normalizado ou 404 para histórico expirado |
| `POST /v1/rastreio` | `{"codigos":["AA123456789BR","BB123456789BR"]}`, 2 a 20 códigos únicos | 200 com resumo e resultados por código, inclusive com histórico expirado |

Com `API_TOKEN` definido, as duas rotas de rastreio exigem `Authorization: Bearer <token>`. Sem configuração, a autenticação é opcional.

### Validação do lote

| Ordem | Regra | Efeito observável |
|---|---|---|
| 1 | Aplicar `trim` e depois `upper` a cada código | `" aa123456789br "` vira `AA123456789BR`. |
| 2 | Eliminar duplicatas silenciosamente | Manter apenas a primeira ocorrência de cada código normalizado. |
| 3 | Contar de 2 a 20 códigos únicos, inclusive | Duas entradas iguais resultam em 422. Com 21 entradas e 20 códigos únicos válidos, aceitar o lote. |
| 4 | Validar todos os códigos no formato SRO | Um código inválido rejeita o pedido inteiro com 422, antes do cache e do portal. |

### Resposta do lote

O POST concluído retorna HTTP 200 com o contrato `{total, sucesso, falha, consultado_em, resultados:[{codigo, ok, rastreio, erro, mensagem}]}`.

| Campo | Regra |
|---|---|
| `total` | Número de códigos únicos, igual ao tamanho de `resultados` e a `sucesso + falha`. |
| `sucesso` e `falha` | Contagens dos itens com `ok: true` e `ok: false`, respectivamente. |
| `consultado_em` | Data e hora da consulta do lote. |
| `resultados` | Um item por código na ordem da primeira ocorrência, independentemente da origem dos dados. |
| `codigo`, `ok`, `rastreio` | Código normalizado, indicador de sucesso e objeto normalizado quando a consulta tem sucesso. |
| `erro`, `mensagem` | Identificador e explicação em pt-BR da falha do item. Histórico expirado gera `ok: false` e `erro: "periodo_invalido"`. |

Por exemplo, `[" aa123456789br ", "BB123456789BR", "AA123456789BR"]` produz dois itens. Se apenas o segundo estiver fora do período, o resumo registra `total: 2`, `sucesso: 1` e `falha: 1`.

### Objeto normalizado

O resultado contém `codigo`, `tipo`, `categoria`, `situacao`, `atrasado`, `previsao_entrega`, `consultado_em`, `cache` e `eventos[]`.
Cada evento contém `data`, `hora`, `codigo`, `tipo`, `descricao`, `detalhe`, `local`, `uf` e `unidade`.
O campo `cache` identifica o reaproveitamento. A data da consulta permite avaliar a atualidade dos dados.

| HTTP | Campo `erro` | Condição e tratamento |
|---|---|---|
| 401 | `nao_autorizado` | Bearer ausente ou incorreto quando `API_TOKEN` está definido. |
| 422 | `codigo_invalido` | Formato inválido ou lote fora de 2 a 20 códigos únicos após deduplicação. |
| 404 | `periodo_invalido` | Apenas no GET individual, para histórico fora dos 180 dias. |
| 200 no lote | `periodo_invalido` | Somente no item afetado, com `ok: false`. |
| 429 | `rate_limit` | Recusa imediata com `Retry-After` em segundos. Aplicar espera progressiva a novos envios após recusa do portal. |
| 502 | `portal_indisponivel` | Portal indisponível. Preservar a distinção entre falha técnica e ausência de histórico. |
| 503 | `desafio_falhou` | Turnstile não concluiu o desafio. |

O fluxo abaixo distingue erros da requisição de um resultado expirado por código.

```mermaid
flowchart TD
  A{Acesso permitido?} -->|Não| B[401]
  A -->|Sim| C{Entrada válida?}
  C -->|Não| D[422]
  C -->|Sim| E{Resultado da consulta}
  E -->|Limite| F[429]
  E -->|Portal indisponível| G[502]
  E -->|Desafio falhou| H[503]
  E -->|Rastreio válido| I[200]
  E -->|Período inválido| J{Lote?}
  J -->|Sim| K[200 com falha no item]
  J -->|Não| L[404]
```

### Sequência de uma consulta individual

```mermaid
sequenceDiagram
  participant C as Cliente
  participant A as API
  participant W as Worker
  participant P as Portal
  C->>A: GET de rastreio
  A->>A: Autorizar e validar
  A->>A: Verificar cache
  alt Resultado válido no cache
    A-->>C: Resultado armazenado
  else Sem cache e com capacidade
    A->>W: Atender em ordem FIFO
    W->>P: Consultar com token novo
    P-->>W: Resposta do portal
    opt 403 por CSRF expirado e cota disponível
      W->>P: Recarregar página
      P-->>W: Nova sessão
      W->>P: Repetir uma vez com novo token
      P-->>W: Resposta final
    end
    W-->>A: Dados ou erro
    A->>A: Normalizar e aplicar TTL
    A-->>C: Resposta HTTP
  end
```

### Ciclo de vida da consulta

```mermaid
stateDiagram-v2
  [*] --> Cache
  Cache --> Resposta: Todos em cache
  Cache --> Admissao: Há pendências
  Admissao --> Resposta: Sem cota ou fila cheia
  Admissao --> Fila: Vaga disponível
  Fila --> Resposta: Espera atingiu 25 s
  Fila --> Worker: Chegou a vez
  Worker --> Renovacao: Primeiro 403 de CSRF
  Renovacao --> Worker: Novo token e cota
  Renovacao --> Resposta: Falha ou falta de cota
  Worker --> Resposta: Resultado ou erro final
  Resposta --> [*]
```

### Fronteiras de operação

```mermaid
flowchart LR
  A[Sistemas da BrLink] -->|HTTP e Bearer opcional| B[API da instância]
  B -->|Busca por código| C[Cache]
  B -->|Pendências| D[Fila e worker]
  D -->|Sessão e consulta| E[Portal dos Correios]
  E -->|JSON individual ou lote| F[Parser]
  F -->|Resultado normalizado| B
  G[Operador] -->|GET /health| B
```

O operador controla a rede, o proxy e os segredos. Os Correios controlam o formato e a retenção. A conclusão do desafio depende da conectividade IPv6 com a Cloudflare.

## Jornadas

| ID e pessoa | Ponto de partida | Percurso e desfecho |
|---|---|---|
| **UJ-1 — Atendimento individual** | Atendente recebe um código | O sistema solicita o rastreio (E01). O atendente informa a última movimentação e a previsão disponível ou explica o fim do período consultável (E01). |
| **UJ-2 — Consulta coletiva** | Integrador reúne de 2 a 20 códigos únicos | O sistema envia um lote (E02). O serviço reaproveita dados válidos (E01) e associa o resultado de cada pendência ao código correspondente (E02). |
| **UJ-3 — Entrada em operação** | Operador prepara um host com IPv6 | O operador inicia a imagem e verifica a saúde (E03). Depois valida uma consulta autenticada com um objeto recente (E01). |

## Matriz de capacidades

| ID | Capacidade | Épicos responsáveis | Resultados |
|---|---|---|---|
| CAP-1 | **Rastreio individual** | E01 | OKR-1, OKR-2 |
| CAP-2 | **Proteção da capacidade** | E01, E02 | OKR-1, OKR-3 |
| CAP-3 | **Normalização e erros** | E01, E02 | OKR-2 |
| CAP-4 | **Rastreio em lote** | E02 | OKR-2, OKR-3 |
| CAP-5 | **Operação e diagnóstico** | E03 | OKR-3 |

## Mapa de épicos

A sequência proposta começa pela consulta individual. Ela testa a dependência mais incerta, o acesso ao portal, antes de ampliar o volume.

```mermaid
flowchart LR
  A[E01 Individual] --> B[E02 Lote]
  A --> C[E03 Operação]
  B --> C
  A --> D[CAP-1 Rastreio]
  A --> E[CAP-2 Capacidade]
  A --> F[CAP-3 Normalização]
  B --> E
  B --> F
  B --> G[CAP-4 Lotes]
  C --> H[CAP-5 Diagnóstico]
```

### E01: Consulta individual para o atendimento

**CAP-1, CAP-2, CAP-3 · OKR-1, OKR-2, OKR-3.** Sem dependência de outro épico.
O atendente obtém uma resposta normalizada. Uma segunda consulta dentro do TTL usa o cache e não consome cota.

**Detalhes reservados ao épico**

- Usar Python 3.12, FastAPI, Pydantic e uv. Validar o Bearer opcional nas rotas de rastreio.
- Executar Chrome com interface gráfica sob Xvfb, CDP fixo em `127.0.0.1:9333` e perfil persistente em `--user-data-dir`. Os testes descartaram modo sem interface e porta dinâmica.
- Abrir `/app/index.php`. Enviar um objeto por POST a `/app/resultado.php` com `csrf_token` e `cf-turnstile-response`.
- Aguardar a renovação por `renovarTurnstile()` após cada envio. O widget usa `data-appearance=interaction-only`. O comprimento observado do token, cerca de 773 caracteres, é apenas diagnóstico.
- Ao receber 403 com “Não foi possível validar a solicitação. Atualize a página.”, recarregar a página, aguardar novo token e repetir uma única vez sob a mesma cota.
- Testar offline a resposta real de sucesso e o HTTP 200 com `{"erro":true,"mensagem":"Período inválido"}`. Verificar a conversão para 404.

### E02: Lote para sistemas internos

**CAP-2, CAP-3, CAP-4 · OKR-1, OKR-2, OKR-3.** Depende do contrato e da fila de E01.
Um lote com 20 códigos sem cache consome uma tentativa e um token em caso de sucesso. Um histórico expirado permanece identificável pelo código.

**Detalhes reservados ao épico**

- Usar POST `/app/rastroMulti.php` para 2 a 20 objetos com os mesmos campos de sessão da consulta individual.
- Testar os limites após normalização e deduplicação. Aceitar 2 e 20 códigos únicos. Rejeitar 1 e 21 com 422.
- Cobrir com fixtures JSON reais os grupos `transito[]`, `entregue[]` e `semRastro[]`, o campo `objeto` aninhado e a mensagem `SRO-012: Período inválido`.

### E03: Implantação autônoma e diagnóstico

**CAP-5 · OKR-3.** Usa a API de E01 e documenta o lote de E02.
O operador inicia uma instância com um comando, verifica a saúde e identifica nos logs a origem de um 429.

**Detalhes reservados ao épico**

- Documentar a construção e a execução com um comando, incluindo a opção de iniciar a imagem pronta. Publicação planejada no GHCR.
- Empacotar `python:3.12-slim`, Google Chrome, Xvfb e uvicorn. Usar `GET /health` no healthcheck Docker.
- Definir `shm_size: 512m` e tornar `CHROME_NO_SANDBOX` configurável.
- Documentar em pt-BR a configuração, os exemplos, os erros e a operação via Swarm/Portainer no README, em docs/ e no OpenAPI.

## Decisões e riscos

| Decisão | Estado | Resultado ou pendência | Responsável e momento |
|---|---|---|---|
| **OQ-1 — Espera e repetição** | **RESOLVIDA** | FIFO com até 16 aguardando, espera máxima de 25 s e uma única repetição para 403 de CSRF. | E01, testes de saturação e sessão |
| **OQ-2 — Respostas de validação** | **RESOLVIDA** | 401 para autenticação inválida, 422 para formato ou contagem inválida e 200 para lote processado. | E01 e E02, contrato OpenAPI |
| **OQ-3 — Lote misto** | **RESOLVIDA** | [Resumo e resultados](#resposta-do-lote) por código único, em ordem de primeira ocorrência. Período inválido afeta só o item. | E02, testes de integração |
| **OQ-4 — Implantação e limites** | **ABERTA** | Definir limite total de memória, política de acesso ao healthcheck e disponibilidade da imagem no GHCR. | E03, antes da implantação na BrLink |
| **OQ-5 — Critérios de liberação** | **ABERTA** | Confirmar faixas, amostra mínima e janela de avaliação. | Produto e operação da BrLink, antes de avaliar a v1 |

| Risco | Sinal | Mitigação e verificação |
|---|---|---|
| Mudança no portal | Erro de leitura, campos ausentes ou desafio inconclusivo | Registrar a etapa, atualizar worker ou parser e repetir os testes offline com fixtures reais. |
| Bloqueio do IP | 429 após rajadas | Serializar, usar cache e aplicar espera progressiva. Verificar se outros serviços compartilham o IP. |
| Sessão expirada | 403 de validação após cerca de 25 min | Testar recarga, novo token e repetição contabilizada na janela. |
| Falta de IPv6 | Chrome ativo, mas desafio não conclui | Verificar a saída IPv6 dentro do contêiner e executar uma consulta de controle. |
| Custo do navegador | Imagem grande ou reinícios por memória | Medir tamanho e consumo no Swarm com uma réplica antes da liberação. |
| Exposição da API | Consultas sem autorização consomem cota | Implantar atrás de proxy, configurar Bearer e manter o CDP restrito à instância. |

O teto operacional de oito consultas segue a referência informada de [plhery/universal-parcel-scraper](https://github.com/plhery/universal-parcel-scraper). A partir de dez consultas em dez minutos, a referência indica cerca de 20% de respostas 429. O portal pode alterar esse comportamento.

## Premissas

- [ASSUMPTION: Para os três OKRs, usar leitura semanal dos logs da BrLink. Os pisos, faixas excelentes e a escolha do p95 são propostas para validação em OQ-5.]
- [ASSUMPTION: Para OKR-2, incluir falhas técnicas de códigos válidos cuja idade seja desconhecida. Contabilizar separadamente acertos de cache e consultas ao portal.]
- [ASSUMPTION: Em E01, preservar consultado_em do objeto nos acertos de cache.]
- [ASSUMPTION: Em E02, consultar apenas pendências. Se restar uma, usar a rota individual do portal. Se nenhuma restar, responder integralmente pelo cache.]
- [ASSUMPTION: A divisão em três épicos, a sequência e os responsáveis pelas pendências são propostas de planejamento.]

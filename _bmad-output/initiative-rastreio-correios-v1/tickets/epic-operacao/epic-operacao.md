---
id: "E03"
type: "epic"
title: "Implantação autônoma e diagnóstico"
parent: "initiative-rastreio-correios-v1"
covers: ["CAP-5"]
okrs: ["OKR-3"]
invariants: ["INV-2", "INV-9"]
sources: ["_bmad-output/initiative-rastreio-correios-v1/initiative-rastreio-correios-v1.md", "docs/PRD.md", "docs/ProductBrief.md", "docs/Arquitetura.md", "docs/UX-Design.md", "README.md"]
refined: true
---

# E03 — Implantação autônoma e diagnóstico

## Description

O operador sobe uma instância com um comando e verifica saúde e diagnóstico.

## Outcome

O operador sobe uma instância com um comando e verifica saúde e diagnóstico.

## OKRs

| ID e medida | Piso proposto | Alvo | Excelente proposto | Fonte em produção | Épicos |
|---|---:|---:|---:|---|---|
| **OKR-3 — Limitação em uso normal** | ≤ 1 ocorrência semanal | Zero na semana | Zero por quatro semanas seguidas | Logs de 429 da API e do portal, separados por origem | E01, E02, E03 |

## Invariants

- **INV-2 — Serialização.** A instância deve executar no máximo uma consulta ao portal por vez em um único Chrome.
- **INV-9 — Segredos.** O projeto deve manter credenciais fora do repositório.

## Requirements

- **E03-REQ-0101 — Healthcheck e imagem Docker.** Empacotar python:3.12-slim, Chrome, Xvfb e uvicorn. Supervisionar os processos e permitir configurar CHROME_NO_SANDBOX.
- **E03-REQ-0102 — Healthcheck e imagem Docker.** Expor GET /health conforme HealthStatus. Responder 200 com navegador conectado e 503 degradado se a conexão falhar. Não consultar o portal para a sonda.
- **E03-REQ-0103 — Healthcheck e imagem Docker.** Configurar o healthcheck Docker e documentar shm_size de 512m para execução.
- **E03-REQ-0201 — OpenAPI, diagnóstico e deploy.** Manter /docs e /openapi.json acessíveis sem Bearer e disponibilizar Authorize. Documentar 401, erro único, lote misto, dedupe e Retry-After com exemplos.
- **E03-REQ-0202 — OpenAPI, diagnóstico e deploy.** Atualizar README e documentação de operação com build e execução em um comando, uma réplica no Swarm/Portainer, saída IPv6, segredos e shm_size 512m.
- **E03-REQ-0203 (OKR-3) — OpenAPI, diagnóstico e deploy.** Registrar latência, resultado por objeto e origem do 429 sem expor segredos. Registrar GHCR e critérios de liberação como decisões pendentes conforme OQ-4 e OQ-5.
- **E03-REQ-0301 — Layout Docker.** Centralizar os ativos Docker em `docker/`, removendo duplicatas da raiz.
- **E03-REQ-0302 — Build e contexto.** Preservar `docker build -f docker/Dockerfile .`, ajustar `.dockerignore` e manter imagem não-root com entrypoint, Chrome, Xvfb e healthcheck.
- **E03-REQ-0303 — Exemplos declarativos.** Fornecer `docker/docker-compose.yml` (host network, shm 512m, volume, env_file) e `docker/rastreio-correios.yml` (stack Swarm de referência com uma réplica, segredo externo, volume, healthcheck e placement).
- **E03-REQ-0304 — Coerência do CDP.** Derivar `CHROME_CDP_URL` de `CHROME_CDP_PORT` no entrypoint quando a URL não vier definida.
- **E03-REQ-0401 — Cobertura de variáveis.** Listar no `.env.example` todas as variáveis de `app/config.py`, entrypoint, Dockerfile e teste opcional, agrupadas e comentadas em PT-BR com valores e padrão.
- **E03-REQ-0402 — Fonte única.** Remover a cópia duplicada do `.env.example` do `docker/run.sh`, exigindo o exemplo da raiz e mantendo geração automática de `API_TOKEN` vazio.
- **E03-REQ-0403 — Verificação automatizada.** Adicionar teste de contrato do `.env.example` comparando variáveis, defaults e segredos vazios.
- **E03-REQ-0501 — Sem mutação.** `docker/deploy.sh` não executa deploy, update, rollback, remoção ou prune de stack/serviço/container; a stack é atualizada pelo gerenciador da stack.
- **E03-REQ-0502 — Build e validação.** `deploy.sh` usa tag imutável, `docker build -f docker/Dockerfile`, validação offline da imagem e imprime o próximo passo.
- **E03-REQ-0503 — Preflight e verificação.** `--preflight` valida manager Swarm, rede host, secret e stack; `--verify-only` exige serviço existente, 1 réplica, task saudável, `/health`, `/openapi.json` 200 e IPv6 200, sem consultar o portal.
- **E03-REQ-0504 — Testes offline.** Cobrir deploy.sh com mocks de Docker e assert de ausência de chamadas mutantes.
- **E03-REQ-0601 — README.** Atualizar comandos, árvore `docker/`, `.env.example` e opções de run/deploy.
- **E03-REQ-0602 — Documentação operacional.** Atualizar OPERACAO/Arquitetura para `docker/Dockerfile`, host network e link ao manifesto de referência, sem segredos.
- **E03-REQ-0603 — Aceite final.** Rodar suíte completa, `bash -n`, validações Compose/stack, checagem de segredos e revisão independente antes do commit/push.

## Story Coverage Matrix

| Story | Título | Requisitos | Invariantes | OKRs |
|---|---|---|---|---|
| 1 | Healthcheck e imagem Docker | E03-REQ-0101, E03-REQ-0102, E03-REQ-0103 | INV-2, INV-9 | OKR-3 |
| 2 | OpenAPI, diagnóstico e deploy | E03-REQ-0201, E03-REQ-0202, E03-REQ-0203 | INV-9 | OKR-3 |
| 3 | Layout Docker em docker/ | E03-REQ-0301, E03-REQ-0302, E03-REQ-0303, E03-REQ-0304 | INV-2, INV-9 | OKR-3 |
| 4 | Contrato completo de .env.example | E03-REQ-0401, E03-REQ-0402, E03-REQ-0403 | INV-2, INV-9 | OKR-3 |
| 5 | deploy.sh seguro para stack gerenciada | E03-REQ-0501, E03-REQ-0502, E03-REQ-0503, E03-REQ-0504 | INV-2, INV-9 | OKR-3 |
| 6 | Documentação Docker/env e aceite final | E03-REQ-0601, E03-REQ-0602, E03-REQ-0603 | INV-2, INV-9 | OKR-3 |

## Done when

- Executar as verificações das stories e os testes de integração offline.
- Conferir sinais dos OKRs na janela de avaliação definida em OQ-5.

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

- Decision: 2026-12-22 — Preservar o nome e a cobertura do PRD para E03.
- Decision: 2026-12-23 — Extensão da E03: ativos Docker em `docker/`, `.env.example` como contrato completo e `docker/deploy.sh` sem mutação; a atualização da stack permanece no gerenciador da stack.

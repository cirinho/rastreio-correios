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

## Story Coverage Matrix

| Story | Título | Requisitos | Invariantes | OKRs |
|---|---|---|---|---|
| 1 | Healthcheck e imagem Docker | E03-REQ-0101, E03-REQ-0102, E03-REQ-0103 | INV-2, INV-9 | OKR-3 |
| 2 | OpenAPI, diagnóstico e deploy | E03-REQ-0201, E03-REQ-0202, E03-REQ-0203 | INV-9 | OKR-3 |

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

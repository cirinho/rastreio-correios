---
id: 2
type: "story"
title: "OpenAPI, diagnóstico e deploy"
covers: ["E03-REQ-0201", "E03-REQ-0202", "E03-REQ-0203"]
okrs: ["OKR-3"]
invariants: ["INV-9"]
context: ["docs/PRD.md"]
after: [1]
hitl: true
risk: "medium"
parent: "epic-operacao"
refined: true
---

# OpenAPI, diagnóstico e deploy

## Description

O operador sobe uma instância com um comando e verifica saúde e diagnóstico. Esta story entrega openAPI, diagnóstico e deploy.

## Requirements

- **E03-REQ-0201 — OpenAPI, diagnóstico e deploy.** Manter /docs e /openapi.json acessíveis sem Bearer e disponibilizar Authorize. Documentar 401, erro único, lote misto, dedupe e Retry-After com exemplos.
- **E03-REQ-0202 — OpenAPI, diagnóstico e deploy.** Atualizar README e documentação de operação com build e execução em um comando, uma réplica no Swarm/Portainer, saída IPv6, segredos e shm_size 512m.
- **E03-REQ-0203 (OKR-3) — OpenAPI, diagnóstico e deploy.** Registrar latência, resultado por objeto e origem do 429 sem expor segredos. Registrar GHCR e critérios de liberação como decisões pendentes conforme OQ-4 e OQ-5.

## Invariants & Boundaries

- Invariantes vinculadas: INV-9.
- Dependências de implementação: 1.

## Verification

Verify: Validar OpenAPI com cliente ASGI. Operador confere healthcheck, saída IPv6 e diagnóstico em uma réplica. Usar fixtures na suíte integrada e registrar resultados.

## References

- parent — _bmad-output/initiative-rastreio-correios-v1/tickets/epic-operacao/epic-operacao.md, Requirements
- docs/PRD.md — E03 e Decisões e riscos; UX-Design.md — Checklist e jornada UJ-3
- docs/PRD.md — Mapa de épicos, E03

---
id: 1
type: "story"
title: "Healthcheck e imagem Docker"
covers: ["E03-REQ-0101", "E03-REQ-0102", "E03-REQ-0103"]
okrs: ["OKR-3"]
invariants: ["INV-2", "INV-9"]
context: ["docs/Arquitetura.md", "docs/PRD.md"]
after: ["1.7", "2.2"]
hitl: false
risk: "medium"
parent: "epic-operacao"
refined: true
---

# Healthcheck e imagem Docker

## Description

O operador sobe uma instância com um comando e verifica saúde e diagnóstico. Esta story entrega healthcheck e imagem Docker.

## Requirements

- **E03-REQ-0101 — Healthcheck e imagem Docker.** Empacotar python:3.12-slim, Chrome, Xvfb e uvicorn. Supervisionar os processos e permitir configurar CHROME_NO_SANDBOX.
- **E03-REQ-0102 — Healthcheck e imagem Docker.** Expor GET /health conforme HealthStatus. Responder 200 com navegador conectado e 503 degradado se a conexão falhar. Não consultar o portal para a sonda.
- **E03-REQ-0103 — Healthcheck e imagem Docker.** Configurar o healthcheck Docker e documentar shm_size de 512m para execução.

## Invariants & Boundaries

- Invariantes vinculadas: INV-2, INV-9.
- Dependências de implementação: 1.7, 2.2.

## Verification

Verify: Com sonda falsa, testar 200 e 503 offline. Construir a imagem com um comando e executar smoke local do healthcheck sem tráfego ao portal.

## References

- parent — _bmad-output/initiative-rastreio-correios-v1/tickets/epic-operacao/epic-operacao.md, Requirements
- docs/Arquitetura.md — AD-7, Stack tecnológico e orçamento de memória; UX-Design.md — HealthStatus
- docs/PRD.md — Mapa de épicos, E03

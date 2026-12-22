---
id: 1
type: "story"
title: "Base executável e configuração"
covers: ["E01-REQ-0101", "E01-REQ-0102", "E01-REQ-0103"]
okrs: ["OKR-1", "OKR-2", "OKR-3"]
invariants: ["INV-9"]
context: ["docs/Arquitetura.md", "docs/PRD.md"]
after: []
hitl: false
risk: "medium"
parent: "epic-individual"
refined: true
---

# Base executável e configuração

## Description

O atendente obtém uma resposta normalizada e reutiliza resultados válidos. Esta story entrega base executável e configuração.

## Requirements

- **E01-REQ-0101 — Base executável e configuração.** Usar Python 3.12, uv, FastAPI, Pydantic e pytest offline.
- **E01-REQ-0102 — Base executável e configuração.** Preparar app, worker e tests/fixtures conforme Estrutura de pastas. Carregar configuração tipada e nunca registrar API_TOKEN.
- **E01-REQ-0103 — Base executável e configuração.** Adotar defaults de TTL positivo 60/30 min, negativo 15 min, pacing 8/10 min e fila 16/25 s.

## Invariants & Boundaries

- Invariantes vinculadas: INV-9.
- Dependências de implementação: nenhuma.

## Verification

Verify: Executar uv sync e uv run pytest. Validar defaults e sobrescritas com ambiente isolado, sem rede.

## References

- parent — _bmad-output/initiative-rastreio-correios-v1/tickets/epic-individual/epic-individual.md, Requirements
- docs/Arquitetura.md — Stack tecnológico e Variáveis de ambiente
- docs/PRD.md — Mapa de épicos, E01

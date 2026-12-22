---
id: 1
type: "story"
title: "Parser de lote com fixtures"
covers: ["E02-REQ-0101", "E02-REQ-0102"]
okrs: ["OKR-1", "OKR-2", "OKR-3"]
invariants: ["INV-6", "INV-7", "INV-10"]
context: ["docs/PRD.md"]
after: ["1.3"]
hitl: false
risk: "medium"
parent: "epic-lote"
refined: true
---

# Parser de lote com fixtures

## Description

O sistema interno lê resultados por código em lotes com até 20 objetos distintos. Esta story entrega parser de lote com fixtures.

## Requirements

- **E02-REQ-0101 — Parser de lote com fixtures.** Ler transito, entregue e semRastro. Normalizar o objeto aninhado com o mesmo contrato individual.
- **E02-REQ-0102 — Parser de lote com fixtures.** Mapear SRO-012: Período inválido só para o código correspondente. Indexar por código, independentemente da ordem dos grupos.

## Invariants & Boundaries

- Invariantes vinculadas: INV-6, INV-7, INV-10.
- Dependências de implementação: 1.3.

## Verification

Verify: Usar fixture capturada com os três grupos. Conferir equivalência de campos com o parser individual e erro por código.

## References

- parent — _bmad-output/initiative-rastreio-correios-v1/tickets/epic-lote/epic-lote.md, Requirements
- docs/PRD.md — E02 e Objeto normalizado
- docs/PRD.md — Mapa de épicos, E02

## Notes

- Assumption: Usar fixtures sintéticas identificadas enquanto aguarda amostras reais autorizadas e anonimizadas.

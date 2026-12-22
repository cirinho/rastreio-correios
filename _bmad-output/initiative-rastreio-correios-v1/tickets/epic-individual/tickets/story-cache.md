---
id: 4
type: "story"
title: "Cache positivo e negativo"
covers: ["E01-REQ-0401", "E01-REQ-0402"]
okrs: ["OKR-1", "OKR-2", "OKR-3"]
invariants: ["INV-5", "INV-7"]
context: ["docs/Arquitetura.md", "docs/PRD.md"]
after: [2]
hitl: false
risk: "medium"
parent: "epic-individual"
refined: true
---

# Cache positivo e negativo

## Description

O atendente obtém uma resposta normalizada e reutiliza resultados válidos. Esta story entrega cache positivo e negativo.

## Requirements

- **E01-REQ-0401 — Cache positivo e negativo.** Indexar resultados por código SRO normalizado. Usar TTL de 60 min, 30 min se o último evento indicar saída para entrega e 15 min para periodo_invalido.
- **E01-REQ-0402 — Cache positivo e negativo.** Preservar consultado_em do objeto em acertos e marcar cache verdadeiro. Não armazenar falhas transitórias.

## Invariants & Boundaries

- Invariantes vinculadas: INV-5, INV-7.
- Dependências de implementação: 2.

## Verification

Verify: Com relógio falso, testar um instante antes do TTL e no vencimento para os três prazos. Confirmar zero chamadas ao adaptador em acertos.

## References

- parent — _bmad-output/initiative-rastreio-correios-v1/tickets/epic-individual/epic-individual.md, Requirements
- docs/Arquitetura.md — AD-4
- docs/PRD.md — Mapa de épicos, E01

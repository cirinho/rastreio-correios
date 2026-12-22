---
id: 2
type: "story"
title: "Lote deduplicado com resultado parcial"
covers: ["E02-REQ-0201", "E02-REQ-0202", "E02-REQ-0203", "E02-REQ-0204"]
okrs: ["OKR-1", "OKR-2", "OKR-3"]
invariants: ["INV-3", "INV-5", "INV-6", "INV-7", "INV-8"]
context: ["docs/PRD.md"]
after: [1, "1.7"]
hitl: false
risk: "medium"
parent: "epic-lote"
refined: true
---

# Lote deduplicado com resultado parcial

## Description

O sistema interno lê resultados por código em lotes com até 20 objetos distintos. Esta story entrega lote deduplicado com resultado parcial.

## Requirements

- **E02-REQ-0201 — Lote deduplicado com resultado parcial.** Aplicar trim e upper, deduplicar pela primeira ocorrência e validar formato SRO e contagem de 2 a 20 únicos. Retornar 422 codigo_invalido para qualquer violação.
- **E02-REQ-0202 — Lote deduplicado com resultado parcial.** Aplicar a mesma autorização do GET. Combinar cache com pendências, encaminhando zero, um ou vários códigos ao adaptador conforme a quantidade restante.
- **E02-REQ-0203 — Lote deduplicado com resultado parcial.** Responder 200 com total, sucesso, falha, consultado_em e resultados de codigo, ok, rastreio, erro e mensagem. Cada código único ocupa uma posição na ordem original.
- **E02-REQ-0204 (OKR-1) (OKR-2) (OKR-3) — Lote deduplicado com resultado parcial.** Representar periodo_invalido com ok falso no item. Manter falhas globais no ErroResponse. Medir sucesso por código único e separar acertos de cache.

## Invariants & Boundaries

- Invariantes vinculadas: INV-3, INV-5, INV-6, INV-7, INV-8.
- Dependências de implementação: 1, 1.7.

## Verification

Verify: Com cliente ASGI, testar 1/2/20/21 únicos, 21 entradas com 20 únicos, trim, caixa, código inválido, 401 e lote misto. Conferir ordem, contadores, envelope e chamadas para 0/1/2 pendências.

## References

- parent — _bmad-output/initiative-rastreio-correios-v1/tickets/epic-lote/epic-lote.md, Requirements
- docs/PRD.md — Validação do lote e Resposta do lote; Arquitetura.md — AD-6
- docs/PRD.md — Mapa de épicos, E02

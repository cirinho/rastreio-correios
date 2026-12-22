---
id: 3
type: "story"
title: "Parser individual com fixtures"
covers: ["E01-REQ-0301", "E01-REQ-0302"]
okrs: ["OKR-1", "OKR-2", "OKR-3"]
invariants: ["INV-7", "INV-10"]
context: ["docs/PRD.md"]
after: [2]
hitl: false
risk: "medium"
parent: "epic-individual"
refined: true
---

# Parser individual com fixtures

## Description

O atendente obtém uma resposta normalizada e reutiliza resultados válidos. Esta story entrega parser individual com fixtures.

## Requirements

- **E01-REQ-0301 — Parser individual com fixtures.** Normalizar os campos do JSON individual em ObjetoRastreio. Distinguir Período inválido de formato inesperado.
- **E01-REQ-0302 — Parser individual com fixtures.** Preservar data e hora dos eventos conforme UX. Manter detalhes do formato restritos ao parser.

## Invariants & Boundaries

- Invariantes vinculadas: INV-7, INV-10.
- Dependências de implementação: 2.

## Verification

Verify: Rodar testes com fixture capturada de sucesso e de HTTP 200 com erro verdadeiro e mensagem Período inválido. Entrada malformada gera falha técnica, nunca 404.

## References

- parent — _bmad-output/initiative-rastreio-correios-v1/tickets/epic-individual/epic-individual.md, Requirements
- docs/PRD.md — Objeto normalizado e E01
- docs/PRD.md — Mapa de épicos, E01

## Notes

- Assumption: O material fornecido não inclui fixtures capturadas. Usar exemplos sintéticos identificados enquanto aguarda amostras reais autorizadas e anonimizadas.

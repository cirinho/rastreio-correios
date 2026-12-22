---
id: 6
type: "story"
title: "Estados da sessão em testes offline"
covers: ["E01-REQ-0601", "E01-REQ-0602", "E01-REQ-0603"]
okrs: ["OKR-1", "OKR-2", "OKR-3"]
invariants: ["INV-1", "INV-4", "INV-10", "INV-13"]
context: ["docs/PRD.md"]
after: [3, 5]
hitl: false
risk: "medium"
parent: "epic-individual"
refined: true
---

# Estados da sessão em testes offline

## Description

O atendente obtém uma resposta normalizada e reutiliza resultados válidos. Esta story entrega estados da sessão em testes offline.

## Requirements

- **E01-REQ-0601 — Estados da sessão em testes offline.** Modelar em adaptador simulado os resultados válidos, indisponibilidade, desafio inconclusivo e expiração de sessão.
- **E01-REQ-0602 — Estados da sessão em testes offline.** Se a primeira tentativa simulada retornar 403 de sessão, permitir uma única repetição após renovação simulada e nova reserva de cota.
- **E01-REQ-0603 — Estados da sessão em testes offline.** Separar a porta do adaptador do parser e da API. Reservar a integração real para acesso autorizado.

## Invariants & Boundaries

- Invariantes vinculadas: INV-1, INV-4, INV-10, INV-13.
- Dependências de implementação: 3, 5.

## Verification

Verify: Injetar respostas simuladas 403/sucesso e 403/403. Verificar no máximo dois envios, uma renovação e nenhum envio adicional se a cota acabar.

## References

- parent — _bmad-output/initiative-rastreio-correios-v1/tickets/epic-individual/epic-individual.md, Requirements
- docs/PRD.md — Ciclo de vida da consulta
- docs/PRD.md — Mapa de épicos, E01

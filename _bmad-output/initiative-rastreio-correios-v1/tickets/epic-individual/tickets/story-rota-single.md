---
id: 7
type: "story"
title: "Rastreio individual autenticado"
covers: ["E01-REQ-0701", "E01-REQ-0702", "E01-REQ-0703"]
okrs: ["OKR-1", "OKR-2", "OKR-3"]
invariants: ["INV-5", "INV-6", "INV-7", "INV-8"]
context: ["docs/PRD.md"]
after: [6]
hitl: false
risk: "medium"
parent: "epic-individual"
refined: true
---

# Rastreio individual autenticado

## Description

O atendente obtém uma resposta normalizada e reutiliza resultados válidos. Esta story entrega rastreio individual autenticado.

## Requirements

- **E01-REQ-0701 — Rastreio individual autenticado.** Integrar GET /v1/rastreio/{codigo} com validação SRO, cache e serviço individual.
- **E01-REQ-0702 — Rastreio individual autenticado.** Se API_TOKEN estiver definido, rejeitar Bearer ausente ou incorreto com 401 nao_autorizado antes de consultar cache. Usar comparação segura da biblioteca padrão.
- **E01-REQ-0703 (OKR-1) (OKR-2) — Rastreio individual autenticado.** Retornar 200 com objeto, 404 para periodo_invalido e envelope único para erros. Medir duração total sem cache, inclusive espera, e resultado por objeto.

## Invariants & Boundaries

- Invariantes vinculadas: INV-5, INV-6, INV-7, INV-8.
- Dependências de implementação: 6.

## Verification

Verify: Com cliente ASGI e fixtures offline, verificar autenticação ligada/desligada, erro 422, 404 em acerto negativo, 200 frio/quente e uma chamada ao adaptador para dois GETs válidos.

## References

- parent — _bmad-output/initiative-rastreio-correios-v1/tickets/epic-individual/epic-individual.md, Requirements
- docs/PRD.md — Contrato HTTP e Matriz de erros
- docs/PRD.md — Mapa de épicos, E01

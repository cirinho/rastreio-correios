---
id: 2
type: "story"
title: "Schemas e erros comuns"
covers: ["E01-REQ-0201", "E01-REQ-0202", "E01-REQ-0203"]
okrs: ["OKR-1", "OKR-2", "OKR-3"]
invariants: ["INV-6", "INV-8"]
context: ["docs/UX-Design.md", "docs/PRD.md"]
after: [1]
hitl: false
risk: "medium"
parent: "epic-individual"
refined: true
---

# Schemas e erros comuns

## Description

O atendente obtém uma resposta normalizada e reutiliza resultados válidos. Esta story entrega schemas e erros comuns.

## Requirements

- **E01-REQ-0201 — Schemas e erros comuns.** Definir ObjetoRastreio, Evento e ErroResponse conforme o contrato da UX. Manter situacao como string aberta.
- **E01-REQ-0202 — Schemas e erros comuns.** Serializar erros HTTP com erro, mensagem, detalhes e request_id. Usar X-Request-ID para correlação.
- **E01-REQ-0203 — Schemas e erros comuns.** Mapear 401 nao_autorizado, 422 codigo_invalido, 404 periodo_invalido, 429 rate_limit, 502 portal_indisponivel e 503 desafio_falhou. Receber Retry-After em segundos do controle de capacidade.

## Invariants & Boundaries

- Invariantes vinculadas: INV-6, INV-8.
- Dependências de implementação: 1.

## Verification

Verify: Serializar amostras da UX e comparar chaves, formatos, mensagem em pt-BR e correlação. Testar situacao inédita.

## References

- parent — _bmad-output/initiative-rastreio-correios-v1/tickets/epic-individual/epic-individual.md, Requirements
- docs/UX-Design.md — Modelo de classes, ErroResponse e Cabeçalhos HTTP
- docs/PRD.md — Mapa de épicos, E01

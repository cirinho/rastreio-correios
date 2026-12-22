---
id: 5
type: "story"
title: "Admissão FIFO e pacing"
covers: ["E01-REQ-0501", "E01-REQ-0502", "E01-REQ-0503", "E01-REQ-0504"]
okrs: ["OKR-1", "OKR-2", "OKR-3"]
invariants: ["INV-2", "INV-3", "INV-11", "INV-12"]
context: ["docs/Arquitetura.md", "docs/PRD.md"]
after: [4]
hitl: false
risk: "medium"
parent: "epic-individual"
refined: true
---

# Admissão FIFO e pacing

## Description

O atendente obtém uma resposta normalizada e reutiliza resultados válidos. Esta story entrega admissão FIFO e pacing.

## Requirements

- **E01-REQ-0501 — Admissão FIFO e pacing.** Executar uma consulta por vez. Admitir até 16 requisições aguardando na fila FIFO e limitar cada espera a 25 s.
- **E01-REQ-0502 — Admissão FIFO e pacing.** Contar cada envio na janela móvel de oito por 600 s, inclusive repetições. Cache e rejeições locais não consomem posição.
- **E01-REQ-0503 (OKR-3) — Admissão FIFO e pacing.** Se faltar cota, retornar 429 imediatamente com Retry-After até o primeiro envio sair da janela. Aplicar backoff a novos envios após 429 do portal.
- **E01-REQ-0504 — Admissão FIFO e pacing.** Remover espera vencida sem executar consulta. Usar 429 com Retry-After para saturação da fila.

## Invariants & Boundaries

- Invariantes vinculadas: INV-2, INV-3, INV-11, INV-12.
- Dependências de implementação: 4.

## Verification

Verify: Com relógio e adaptador falsos, verificar ordem, uma execução simultânea, 17º aguardando rejeitado, expiração em 25 s e nono envio bloqueado até liberar cota.

## References

- parent — _bmad-output/initiative-rastreio-correios-v1/tickets/epic-individual/epic-individual.md, Requirements
- docs/Arquitetura.md — AD-2 e AD-3
- docs/PRD.md — Mapa de épicos, E01

## Notes

- Assumption: Tratar fila cheia ou espera vencida como saturação 429. Retry-After local reflete o tempo até nova admissão.

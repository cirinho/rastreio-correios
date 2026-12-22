---
id: "E02"
type: "epic"
title: "Lote para sistemas internos"
parent: "initiative-rastreio-correios-v1"
covers: ["CAP-2", "CAP-3", "CAP-4"]
okrs: ["OKR-1", "OKR-2", "OKR-3"]
invariants: ["INV-3", "INV-5", "INV-6", "INV-7", "INV-8", "INV-10"]
sources: ["_bmad-output/initiative-rastreio-correios-v1/initiative-rastreio-correios-v1.md", "docs/PRD.md", "docs/ProductBrief.md", "docs/Arquitetura.md", "docs/UX-Design.md", "README.md"]
refined: true
---

# E02 — Lote para sistemas internos

## Description

O sistema interno lê resultados por código em lotes com até 20 objetos distintos.

## Outcome

O sistema interno lê resultados por código em lotes com até 20 objetos distintos.

## OKRs

| ID e medida | Piso proposto | Alvo | Excelente proposto | Fonte em produção | Épicos |
|---|---:|---:|---:|---|---|
| **OKR-1 — Latência individual** | p95 < 20 s | p95 < 15 s | p95 < 10 s | Duração do GET sem cache, da entrada à resposta, incluindo fila | E01, E02 |
| **OKR-2 — Sucesso por objeto** | ≥ 90% | > 95% | ≥ 99% | Objetos elegíveis com resultado normalizado / objetos elegíveis solicitados | E01, E02 |
| **OKR-3 — Limitação em uso normal** | ≤ 1 ocorrência semanal | Zero na semana | Zero por quatro semanas seguidas | Logs de 429 da API e do portal, separados por origem | E01, E02, E03 |

## Invariants

- **INV-3 — Cota de saída.** O worker deve limitar os envios a oito por IP em qualquer janela móvel de dez minutos.
- **INV-5 — Cache válido.** A API deve servir cada resultado em cache sem novo acesso ao portal durante seu prazo de validade.
- **INV-6 — Contrato comum.** A API deve representar cada objeto bem-sucedido com os mesmos campos nas duas rotas.
- **INV-7 — Histórico expirado.** Se o portal indicar período inválido, a API deve classificar o objeto como `periodo_invalido` sem repetir a consulta.
- **INV-8 — Autorização.** Se `API_TOKEN` estiver configurado e o Bearer for ausente ou inválido, a API deve recusar o rastreio antes do cache.
- **INV-10 — Isolamento.** O worker e o parser devem encapsular as particularidades do portal para preservar o contrato público.

## Requirements

- **E02-REQ-0101 — Parser de lote com fixtures.** Ler transito, entregue e semRastro. Normalizar o objeto aninhado com o mesmo contrato individual.
- **E02-REQ-0102 — Parser de lote com fixtures.** Mapear SRO-012: Período inválido só para o código correspondente. Indexar por código, independentemente da ordem dos grupos.
- **E02-REQ-0201 — Lote deduplicado com resultado parcial.** Aplicar trim e upper, deduplicar pela primeira ocorrência e validar formato SRO e contagem de 2 a 20 únicos. Retornar 422 codigo_invalido para qualquer violação.
- **E02-REQ-0202 — Lote deduplicado com resultado parcial.** Aplicar a mesma autorização do GET. Combinar cache com pendências, encaminhando zero, um ou vários códigos ao adaptador conforme a quantidade restante.
- **E02-REQ-0203 — Lote deduplicado com resultado parcial.** Responder 200 com total, sucesso, falha, consultado_em e resultados de codigo, ok, rastreio, erro e mensagem. Cada código único ocupa uma posição na ordem original.
- **E02-REQ-0204 (OKR-1) (OKR-2) (OKR-3) — Lote deduplicado com resultado parcial.** Representar periodo_invalido com ok falso no item. Manter falhas globais no ErroResponse. Medir sucesso por código único e separar acertos de cache.

## Story Coverage Matrix

| Story | Título | Requisitos | Invariantes | OKRs |
|---|---|---|---|---|
| 1 | Parser de lote com fixtures | E02-REQ-0101, E02-REQ-0102 | INV-6, INV-7, INV-10 | OKR-1, OKR-2, OKR-3 |
| 2 | Lote deduplicado com resultado parcial | E02-REQ-0201, E02-REQ-0202, E02-REQ-0203, E02-REQ-0204 | INV-3, INV-5, INV-6, INV-7, INV-8 | OKR-1, OKR-2, OKR-3 |

## Done when

- Executar as verificações das stories e os testes de integração offline.
- Conferir sinais dos OKRs na janela de avaliação definida em OQ-5.

## Boundaries

- Aplicar as exclusões da iniciativa.

## References

- parent — _bmad-output/initiative-rastreio-correios-v1/initiative-rastreio-correios-v1.md
- docs/PRD.md
- docs/ProductBrief.md
- docs/Arquitetura.md
- docs/UX-Design.md
- README.md

## Notes

- Decision: 2026-12-22 — Preservar o nome e a cobertura do PRD para E02.

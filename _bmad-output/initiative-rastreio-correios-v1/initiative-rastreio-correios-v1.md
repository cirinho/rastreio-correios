---
type: "initiative"
title: "rastreio-correios v1"
sources: ["docs/PRD.md", "docs/ProductBrief.md", "docs/Arquitetura.md", "docs/UX-Design.md", "README.md"]
okrs: ["OKR-1", "OKR-2", "OKR-3"]
---

# rastreio-correios v1

## Description

API self-hosted para o atendimento e sistemas internos da BrLink.

## Outcome

O atendimento consulta um objeto e sistemas internos consultam lotes com um contrato comum.

## OKRs

**Objetivo 1 — Dar uma resposta útil durante o atendimento.** Medir o tempo percebido pelo consumidor e a proporção de objetos com rastreio disponível.

**Objetivo 2 — Sustentar o serviço dentro da capacidade do portal.** Detectar limitação de tráfego antes que comprometa o atendimento.

Ainda não há linha de base em produção. A coluna Alvo contém as metas da v1. As demais faixas e o método de medição são propostas detalhadas em [Premissas](#premissas).

| ID e medida | Piso proposto | Alvo | Excelente proposto | Fonte em produção | Épicos |
|---|---:|---:|---:|---|---|
| **OKR-1 — Latência individual** | p95 < 20 s | p95 < 15 s | p95 < 10 s | Duração do GET sem cache, da entrada à resposta, incluindo fila | E01, E02 |
| **OKR-2 — Sucesso por objeto** | ≥ 90% | > 95% | ≥ 99% | Objetos elegíveis com resultado normalizado / objetos elegíveis solicitados | E01, E02 |
| **OKR-3 — Limitação em uso normal** | ≤ 1 ocorrência semanal | Zero na semana | Zero por quatro semanas seguidas | Logs de 429 da API e do portal, separados por origem | E01, E02, E03 |

**Leitura das métricas.** Aplicar a faixa mais alta atingida. Uma janela sem amostras fica sem classificação. O piso sinaliza quando reavaliar a implantação. A v1 continua tendo como meta zero 429.

- **Latência individual (OKR-1).** Acompanhar também o tempo na fila e as falhas. Erros rápidos podem reduzir artificialmente o p95.
- **Sucesso por objeto (OKR-2).** Contar cada código único do lote. Excluir entradas inválidas e objetos comprovadamente fora dos 180 dias. Separar acertos de cache para revelar falhas do portal.
- **Limitação (OKR-3).** Conferir também o volume admitido e as recusas locais. Uso normal respeita oito tentativas por janela móvel de dez minutos por IP, incluindo repetições.

**Aceite operacional.** Em ambiente com IPv6, um comando inicia a imagem e o healthcheck confirma API e Chrome. A suíte offline comprova a normalização dos dois formatos. Uma mudança simulada de formato deve exigir ajustes apenas no worker ou parser e nos respectivos testes.

## Capabilities

| ID | Capacidade | Épicos responsáveis | Resultados |
|---|---|---|---|
| CAP-1 | **Rastreio individual** | E01 | OKR-1, OKR-2 |
| CAP-2 | **Proteção da capacidade** | E01, E02 | OKR-1, OKR-3 |
| CAP-3 | **Normalização e erros** | E01, E02 | OKR-2 |
| CAP-4 | **Rastreio em lote** | E02 | OKR-2, OKR-3 |
| CAP-5 | **Operação e diagnóstico** | E03 | OKR-3 |

## Invariants

- **INV-1 — Fonte única.** A aplicação deve obter os dados de rastreio exclusivamente do portal oficial dos Correios.
- **INV-2 — Serialização.** A instância deve executar no máximo uma consulta ao portal por vez em um único Chrome.
- **INV-3 — Cota de saída.** O worker deve limitar os envios a oito por IP em qualquer janela móvel de dez minutos.
- **INV-4 — Token único.** O worker deve usar um novo token Turnstile para cada envio, inclusive em repetições.
- **INV-5 — Cache válido.** A API deve servir cada resultado em cache sem novo acesso ao portal durante seu prazo de validade.
- **INV-6 — Contrato comum.** A API deve representar cada objeto bem-sucedido com os mesmos campos nas duas rotas.
- **INV-7 — Histórico expirado.** Se o portal indicar período inválido, a API deve classificar o objeto como `periodo_invalido` sem repetir a consulta.
- **INV-8 — Autorização.** Se `API_TOKEN` estiver configurado e o Bearer for ausente ou inválido, a API deve recusar o rastreio antes do cache.
- **INV-9 — Segredos.** O projeto deve manter credenciais fora do repositório.
- **INV-10 — Isolamento.** O worker e o parser devem encapsular as particularidades do portal para preservar o contrato público.
- **INV-11 — Fila limitada.** A fila FIFO deve admitir até 16 requisições em espera por no máximo 25 s cada.
- **INV-12 — Cota esgotada.** Se faltar cota para um envio, a API deve responder imediatamente com 429 e `Retry-After`.
- **INV-13 — Recuperação de sessão.** Se o portal recusar o CSRF com 403, o worker deve repetir a consulta uma única vez após renovar a sessão.

## Done when

- Verificar rastreio individual, cache, lote misto e diagnóstico conforme critérios dos épicos.
- Medir latência, sucesso por objeto e limitação conforme OKR-1, OKR-2 e OKR-3.
- Verificar implantação com uma réplica e saída IPv6.

## Boundaries

| Horizonte | Limite |
|---|---|
| v1 | REST individual e em lote, eventos normalizados, erros em pt-BR, cache, fila, controle de frequência e Bearer opcional. |
| Operação da v1 | Uma instância Docker, healthcheck, testes unitários offline, README, documentação em docs/ e OpenAPI. Destino da BrLink em Swarm/Portainer. |
| Fora da v1 | Interface web, aplicativo móvel, CLI, usuários e perfis, histórico persistente, notificações, webhooks, ERP, outras transportadoras, API oficial dos Correios e servidor de ferramentas para agentes. |
| Limites do produto | Sem APIs de rastreamento de terceiros, serviços pagos, proxy rotativo ou varredura em massa. Distribuição sob [licença MIT](../LICENSE). |

Nenhuma exclusão representa compromisso para próximas versões. O projeto usa o portal público como fonte de rastreio.

## References

- docs/PRD.md
- docs/ProductBrief.md
- docs/Arquitetura.md
- docs/UX-Design.md
- README.md

## Notes

- Decision: 2026-12-22 — Adotar E01, E02 e E03 do PRD e dividir o trabalho por fronteiras testáveis, conforme pedido.
- Open question: OQ-4 — Operação valida limites, healthcheck e publicação antes da implantação.
- Open question: OQ-5 — Produto e operação confirmam faixas e janela antes da liberação.
- Assumption: O PRD governa o contrato público. Exemplos anteriores de README, UX ou arquitetura que divergirem devem ser tratados como conflito de fonte.

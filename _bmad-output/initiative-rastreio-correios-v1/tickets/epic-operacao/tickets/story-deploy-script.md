---
id: 5
type: "story"
title: "deploy.sh seguro para stack gerenciada"
covers: ["E03-REQ-0501", "E03-REQ-0502", "E03-REQ-0503", "E03-REQ-0504"]
okrs: ["OKR-3"]
invariants: ["INV-2", "INV-9"]
context: ["docs/Arquitetura.md", "docs/OPERACAO.md", "README.md"]
after: [3, 4]
hitl: true
risk: "high"
parent: "epic-operacao"
refined: true
---

# deploy.sh seguro para stack gerenciada

## Description

Entregar `docker/deploy.sh` no padrão dos repositórios de referência (preflight, build com tag imutável, validação offline, verificação de saúde e IPv6, testes com mock), porém sem executar `docker stack deploy` nem `docker service update`: a stack continua sendo alterada apenas pelo gerenciador da stack (Portainer), fonte da verdade em produção.

## Requirements

- **E03-REQ-0501 — Sem mutação.** O script não pode executar `docker stack deploy`, `docker service update`, rollback de serviço, remoção de container/stack ou prune; a atualização da stack é aplicada fora dele, no gerenciador da stack.
- **E03-REQ-0502 — Build e validação.** O modo padrão/`--build` valida Docker/stack, gera tag imutável sem `:latest` (`nogit` ou short SHA + timestamp + pid), executa `docker build -f docker/Dockerfile`, valida a imagem offline (`import app.main, app.config`, Google Chrome, entrypoint executável, usuário `appuser` e ausência de `.env*` em `/app`) e imprime a referência pronta para a stack.
- **E03-REQ-0503 — Preflight e verificação.** `--preflight` exige manager Swarm, rede externa `host` com driver `host`, segredo externo e stack YAML válido; `--verify-only [--image REF]` exige serviço existente, exatamente 1 réplica (INV-2), imagem sem `:latest`, task `healthy`, `/health` com `status=ok` e `chrome_conectado=true`, `/openapi.json` HTTP 200 e `curl -6 https://challenges.cloudflare.com` HTTP 200, sem consultar o portal dos Correios.
- **E03-REQ-0504 — Testes offline.** Adicionar `tests/test_docker_scripts.py` com mocks de Docker/ss/curl cobrindo build, falha de validação de imagem, preflight feliz e pré-requisitos ausentes, verificação feliz, réplicas diferentes de 1, falha de saúde/OpenAPI/IPv6/logs, imagem divergente/`:latest`, e ausência de chamadas mutantes.

## Invariants & Boundaries

- Invariantes vinculadas: INV-2 (exatamente uma réplica e uma consulta ao portal), INV-9 (sem leitura/exposição de segredos).
- O script pode inspecionar segredos apenas por existência (`docker secret inspect`), nunca ler seu valor.
- Não consultar o portal dos Correios em build, preflight ou verificação; apenas endpoints locais e `challenges.cloudflare.com`.
- Dependências de implementação: 3, 4.

## Verification

- `bash -n docker/deploy.sh`.
- `uv run pytest tests/test_docker_scripts.py -q` com todos os cenários e asserts de não mutação.
- Executar `./docker/deploy.sh --help` e conferir que os modos não incluem deploy mutante.

## References

- parent — _bmad-output/initiative-rastreio-correios-v1/tickets/epic-operacao/epic-operacao.md, Requirements
- docs/OPERACAO.md — stack, segredo, saúde e IPv6
- `jocastro/docker/deploy.sh` e `monizdearagao/docker/deploy.sh` — padrões de preflight, tag imutável, validação e testes

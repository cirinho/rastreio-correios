---
id: 3
type: "story"
title: "Layout Docker em docker/"
covers: ["E03-REQ-0301", "E03-REQ-0302", "E03-REQ-0303", "E03-REQ-0304"]
okrs: ["OKR-3"]
invariants: ["INV-2", "INV-9"]
context: ["docs/Arquitetura.md", "docs/OPERACAO.md", "README.md"]
after: [1, 2]
hitl: false
risk: "medium"
parent: "epic-operacao"
refined: true
---

# Layout Docker em docker/

## Description

Centralizar todos os ativos Docker na pasta `docker/`, preservando o build a partir da raiz do repositório e tornando explícitos os exemplos de Compose e de stack Swarm no padrão dos repositórios de referência `jocastro` e `monizdearagao`.

## Requirements

- **E03-REQ-0301 — Layout Docker.** Mover `Dockerfile` e `run.sh` para `docker/` e manter lá `entrypoint.sh`, `docker-compose.yml`, `rastreio-correios.yml` e `deploy.sh`; remover os arquivos duplicados da raiz.
- **E03-REQ-0302 — Build e contexto.** Preservar o build com contexto na raiz usando `docker build -f docker/Dockerfile .`; ajustar `.dockerignore` para ignorar `.env.*`, arquivos de infra Docker e testes sem excluir `docker/entrypoint.sh`; manter `USER appuser`, `tini`, Chrome, Xvfb e `HEALTHCHECK`.
- **E03-REQ-0303 — Exemplos declarativos.** Fornecer `docker/docker-compose.yml` com `network_mode: host`, `shm_size: 512m`, volume `rastreio-chrome`, `env_file: ../.env` e sem mapeamento de portas; fornecer `docker/rastreio-correios.yml` com rede externa `host`, uma réplica (INV-2), `stop-first`, segredo externo `rastreio_correios_api_token`, `API_TOKEN_FILE`, volume do perfil do Chrome, `PORT`, `CHROME_CDP_*`, `DISPLAY`, healthcheck e placement.
- **E03-REQ-0304 — Coerência do CDP.** Quando `CHROME_CDP_URL` não vier definida no ambiente do container, o entrypoint deve derivá-la de `CHROME_CDP_PORT`; remover o padrão fixo conflitante do `Dockerfile`.

## Invariants & Boundaries

- Invariantes vinculadas: INV-2 (uma réplica/consulta por vez), INV-9 (segredos fora do repositório).
- O contexto de build continua sendo a raiz do repositório; o `.dockerignore` continua na raiz.
- Não incluir segredos, `.env` real ou discussão de classificação de ambientes no repositório.
- Dependências de implementação: 1, 2.

## Verification

- `bash -n docker/run.sh docker/entrypoint.sh docker/deploy.sh`.
- `docker build -f docker/Dockerfile -t rastreio-correios:teste .` (ou build real equivalente) e validação offline de imports, Chrome, usuário e ausência de `.env*` em `/app`.
- `docker compose -f docker/docker-compose.yml config` e `docker stack config -c docker/rastreio-correios.yml` sem erros.
- Participação nos testes `tests/test_docker_scripts.py` e `tests/test_env_example.py`.

## References

- parent — _bmad-output/initiative-rastreio-correios-v1/tickets/epic-operacao/epic-operacao.md, Requirements
- docs/Arquitetura.md — AD-7, stack tecnológico e orçamento de memória
- docs/OPERACAO.md — execução, stack e volumes
- README.md — comandos de build e execução

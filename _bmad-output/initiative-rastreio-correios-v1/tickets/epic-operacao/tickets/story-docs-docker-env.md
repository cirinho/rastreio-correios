---
id: 6
type: "story"
title: "Documentação Docker/env e aceite final"
covers: ["E03-REQ-0601", "E03-REQ-0602", "E03-REQ-0603"]
okrs: ["OKR-3"]
invariants: ["INV-2", "INV-9"]
context: ["README.md", "docs/OPERACAO.md", "docs/Arquitetura.md"]
after: [3, 4, 5]
hitl: false
risk: "low"
parent: "epic-operacao"
refined: true
---

# Documentação Docker/env e aceite final

## Description

Atualizar README e documentação operacional para os caminhos em `docker/`, o contrato do `.env.example`, o uso de Compose e o papel não mutante do `deploy.sh`; executar os testes finais e a validação BMAD antes do commit e push.

## Requirements

- **E03-REQ-0601 — README.** Atualizar build/execução para `docker/Dockerfile`, `docker/run.sh`, `docker/docker-compose.yml`, `docker/rastreio-correios.yml` e `docker/deploy.sh`; apontar `.env.example` como fonte das variáveis; documentar opções `--port`, `--yes` e os modos do deploy sem criar seções de classificação de ambientes.
- **E03-REQ-0602 — Documentação operacional.** Atualizar `docs/OPERACAO.md` (comando sem `-p 8000:8000`, usando `--network host`/`--env-file .env`), `docs/Arquitetura.md` e referências de caminho para `docker/Dockerfile`; o manifesto de referência deve apontar para `docker/rastreio-correios.yml`, sem segredos reais e sem duplicar o YAML.
- **E03-REQ-0603 — Aceite final.** Executar suíte completa (`uv run pytest`), `bash -n`, validações de Compose/stack (quando Docker disponível), conferir que nenhum segredo/`.env` foi versionado, validar a árvore BMAD (TOML/frontmatter) e revisar o diff final antes do commit/push como `@cirinho`.

## Invariants & Boundaries

- Invariantes vinculadas: INV-2, INV-9.
- Não adicionar ao repositório discussão de classificação local/dev/Portainer/Swarm.
- Não alterar o comportamento funcional da API fora do escopo Docker/env/deploy.
- Dependências de implementação: 3, 4, 5.

## Verification

- `uv run pytest -q`.
- `bash -n docker/run.sh docker/entrypoint.sh docker/deploy.sh`.
- `docker compose -f docker/docker-compose.yml config` e `docker stack config -c docker/rastreio-correios.yml`.
- `git diff --check`, busca por segredos e revisão independente em paralelo (Codex e agy) antes do commit.

## References

- parent — _bmad-output/initiative-rastreio-correios-v1/tickets/epic-operacao/epic-operacao.md, Requirements
- README.md — Docker, execução e configuração
- docs/OPERACAO.md — operação, stack e segredos
- docs/Arquitetura.md — stack tecnológico e deployment

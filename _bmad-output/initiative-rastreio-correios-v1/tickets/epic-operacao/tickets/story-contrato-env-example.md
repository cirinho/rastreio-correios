---
id: 4
type: "story"
title: "Contrato completo de .env.example"
covers: ["E03-REQ-0401", "E03-REQ-0402", "E03-REQ-0403"]
okrs: ["OKR-3"]
invariants: ["INV-2", "INV-9"]
context: ["docs/Arquitetura.md", "docs/OPERACAO.md", "README.md"]
after: [1, 2]
hitl: false
risk: "low"
parent: "epic-operacao"
refined: true
---

# Contrato completo de .env.example

## Description

Transformar o `.env.example` em contrato completo e legível de todas as variáveis lidas pela API, pelo entrypoint e pelo `Dockerfile`, com comentários em PT-BR e defaults alinhados ao código; eliminar a cópia duplicada do template dentro do `run.sh`.

## Requirements

- **E03-REQ-0401 — Cobertura de variáveis.** O `.env.example` deve listar todas as variáveis de `app/config.py` (API, porta, cache, pacing, fila, Turnstile, Chrome, logs e fuso), as variáveis exclusivas do entrypoint (`API_TOKEN_FILE`, `CHROME_CDP_PORT`, `DISPLAY`), as internas da imagem e a variável opcional de teste, agrupadas e comentadas em PT-BR com significado, valores possíveis e padrão.
- **E03-REQ-0402 — Fonte única.** Remover a geração/heredoc duplicado do `.env.example` em `docker/run.sh`; o script deve exigir o `.env.example` da raiz e copiá-lo para `.env`, mantendo a geração automática de `API_TOKEN` quando vazio.
- **E03-REQ-0403 — Verificação automatizada.** Adicionar `tests/test_env_example.py` conferindo que todas as variáveis esperadas existem, que apenas as de runtime/entrypoint ficam ativas, que os defaults documentados batem com os esperados e que `API_TOKEN`/`API_TOKEN_FILE` estão vazios.

## Invariants & Boundaries

- Invariantes vinculadas: INV-2, INV-9.
- Nenhum token real no arquivo; `API_TOKEN` e `API_TOKEN_FILE` permanecem vazios no exemplo.
- Não alterar o comportamento de autenticação nem defaults de `app/config.py`.
- Dependências de implementação: 1, 2.

## Verification

- `uv run pytest tests/test_env_example.py tests/test_docker_scripts.py -q`.
- Conferir que `./docker/run.sh --yes` cria `.env` a partir do exemplo, aplica permissão `600` e gera token de 64 hex sem exibi-lo.

## References

- parent — _bmad-output/initiative-rastreio-correios-v1/tickets/epic-operacao/epic-operacao.md, Requirements
- app/config.py — Settings e defaults
- docker/entrypoint.sh — variáveis de bootstrap
- README.md — configuração

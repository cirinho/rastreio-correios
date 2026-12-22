---
id: 8
type: "story"
title: "Adaptador do portal via navegador (Chrome/CDP)"
covers: ["E01-REQ-0801", "E01-REQ-0802", "E01-REQ-0803"]
okrs: ["OKR-1", "OKR-2", "OKR-3"]
invariants: ["INV-1", "INV-2", "INV-4", "INV-10", "INV-13"]
context: ["docs/Arquitetura.md", "docs/PRD.md"]
after: [6]
hitl: false
risk: "high"
parent: "epic-individual"
refined: true
---

# Adaptador do portal via navegador (Chrome/CDP)

## Description

O atendente obtém uma resposta normalizada e reutiliza resultados válidos. Esta story entrega o adaptador real do portal dos Correios via navegador Chrome headed sob Xvfb controlado por CDP (`app/worker/portal.py`), conectando a porta do adaptador da story 6 ao portal oficial.

## Requirements

- **E01-REQ-0801 — Adaptador do portal via navegador (Chrome/CDP).** Operar Google Chrome em modo headed sob Xvfb conectado via CDP na porta fixa `127.0.0.1:9333` (`--remote-debugging-port=9333`), com `--user-data-dir` persistente, `--no-sandbox` configurável (`CHROME_NO_SANDBOX`) e `--enable-unsafe-swiftshader`, exigindo saída IPv6 funcional para o desafio Turnstile.
- **E01-REQ-0802 — Adaptador do portal via navegador (Chrome/CDP).** Abrir `/app/index.php`, aguardar o campo `cf-turnstile-response` preenchido, preencher `#objeto`, clicar em `#b-pesquisar` e capturar a resposta do `POST` de `/app/resultado.php` (1 código) ou `/app/rastroMulti.php` (2..20 códigos), aguardando a renovação do token (`renovarTurnstile()`) após cada consulta.
- **E01-REQ-0803 — Adaptador do portal via navegador (Chrome/CDP).** Ao receber HTTP 403 (`"Atualize a página"` / CSRF expirado), recarregar `/app/index.php`, aguardar novo token Turnstile e executar retry único; mapear HTTP 429 do portal para `rate_limit` (acionando cooldown) e timeout/falha do desafio para `503 desafio_falhou`.

## Invariants & Boundaries

- Invariantes vinculadas: INV-1, INV-2, INV-4, INV-10, INV-13.
- Dependências de implementação: 6.

## Verification

Verify: Executar testes unitários offline com dublê de transporte CDP cobrindo envio single/multi, renovação de token, 403->reload->retry único, 429 e timeout do desafio; executar smoke test opcional gated por variável de ambiente (em ambiente com saída IPv6) com 1 código SRO recente.

## References

- parent — _bmad-output/initiative-rastreio-correios-v1/tickets/epic-individual/epic-individual.md, Requirements
- docs/Arquitetura.md — AD-1, AD-2, AD-5 e AD-7
- docs/PRD.md — Mapa de épicos, E01 e Ciclo de vida da consulta

---
title: "rastreio-correios — Visão do produto"
template: brief
label: "Product Brief"
version: 1.4.0
status: final
created: "2026-12-22"
updated: "2026-12-22"
sources: ["Contexto do projeto fornecido em 22/12/2026", "../README.md", "Decisões de Ciro na segunda rodada"]
---

# rastreio-correios — Visão do produto

## Resumo executivo

A BrLink precisa restabelecer a consulta de encomendas pelos sistemas que apoiam o atendimento. Em outubro de 2026, uma mudança no portal dos Correios interrompeu a integração anterior. A v1 oferece uma API REST que a própria BrLink opera e mantém, sem contratar serviços de rastreamento.

O atendimento poderá consultar um objeto e informar a última movimentação, a previsão de entrega e quando os dados foram obtidos. Sistemas internos poderão consultar de 2 a 20 objetos distintos por lote. A API padroniza os eventos e distingue um objeto fora do período de consulta de uma falha temporária do portal.

## Problema

O projeto [opastorello/correios-rastreamento](https://github.com/opastorello/correios-rastreamento), sem manutenção, dependia de um CAPTCHA de imagem. A adoção do Cloudflare Turnstile pelo [portal dos Correios](https://rastreamento.correios.com.br/) interrompeu esse fluxo. A consulta manual continua possível, mas exige que o atendente abra o portal a cada verificação.

```mermaid
flowchart LR
  A[Portal mudou] --> B[Integração interrompida]
  B --> C[API própria]
  C --> D[Consulta no atendimento]
  C --> E[Lotes internos]
```

## Solução

Ao receber um código, a API devolve a situação e os eventos do objeto. A resposta indica se veio do cache. O cache vale por 60 minutos, ou 30 quando o último evento é “saiu para entrega”. Esse prazo reduz consultas repetidas, mas pode adiar a exibição de uma nova movimentação.

No lote, o serviço remove espaços nas extremidades, converte letras para maiúsculas e elimina repetições sem aviso. Cada código aparece uma vez, na ordem em que surgiu. Um objeto fora do período recebe uma indicação própria, sem impedir a leitura dos demais.

```mermaid
flowchart TD
  A[Consulta válida] --> B{Resultado em cache?}
  B -->|Sim| C[Usar resultado]
  B -->|Não| D[Resposta do portal]
  D --> E{Resultado}
  E -->|Período inválido| F[Guardar por 15 min]
  E -->|Rastreio disponível| G[Guardar por 30 ou 60 min]
  E -->|Falha técnica| I[Informar falha]
  C --> H[Resposta por código]
  F --> H
  G --> H
```

## Diferencial

A BrLink controla a implantação e pode corrigir o acesso ao portal sem alterar os sistemas consumidores. O projeto é independente dos Correios, público no [GitHub](https://github.com/cirinho/rastreio-correios) e distribuído sob [licença MIT](../LICENSE). A operação exige saída IPv6 e atende volumes baixos.

| Alternativa | Benefício | Limitação |
|---|---|---|
| Portal manual | Acesso direto pelo navegador | O atendente precisa alternar entre sistemas. |
| Integração anterior | Já atendia ao fluxo interno | Parou de funcionar com a mudança do desafio. |
| API própria | Consulta integrada e correção centralizada | A BrLink opera o navegador e acompanha mudanças no portal. |

## Público

| Público | Resultado esperado |
|---|---|
| Atendimento da BrLink | Explicar onde o objeto passou e distinguir histórico expirado de indisponibilidade. |
| Equipe de integração | Processar consultas individuais e lotes com os mesmos campos por objeto. |
| Operadores da BrLink e da comunidade | Subir uma instância Docker e verificar a saúde da API e do navegador. |

## Critérios de sucesso

| Indicador | Meta da v1 |
|---|---|
| Consulta individual sem cache | Menos de aproximadamente 15 s, incluindo a fila |
| Sucesso por objeto | Mais de 95% para objetos dos últimos 180 dias |
| Respostas 429 | Zero em uso normal, até oito envios por IP a cada dez minutos |
| Implantação | Um comando inicia a imagem e `/health` confirma API e Chrome |
| Manutenção | Testes offline com respostas reais dos dois formatos e adaptações isoladas no worker e no parser |

## Escopo

| Área | Dentro da v1 | Fora da v1 |
|---|---|---|
| Consulta | API REST individual e em lote, eventos e erros em pt-BR | Interface web de rastreio, aplicativo móvel e CLI |
| Operação | Docker, uma instância, fila FIFO, cache e limite de frequência | Histórico persistente e proxy rotativo |
| Acesso | Bearer opcional e documentação OpenAPI pública | Usuários e perfis |
| Integração | Portal dos Correios e testes offline | Notificações, webhooks, ERP, outras transportadoras, API oficial dos Correios e servidor de ferramentas para agentes |

O [PRD](PRD.md) detalha os contratos e os critérios de aceite.

## Visão

Manter um contrato de rastreamento estável para que cada mudança no portal exija uma única correção compartilhada pelos consumidores da API.

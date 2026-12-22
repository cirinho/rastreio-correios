"""Contratos públicos (Pydantic v2) da API rastreio-correios."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class EventoRastreio(BaseModel):
    """Uma movimentação do objeto no portal dos Correios."""

    data: str
    hora: str
    codigo: str
    tipo: str
    descricao: str
    detalhe: str | None = None
    local: str | None = None
    uf: str | None = None
    unidade: str | None = None


class ObjetoRastreio(BaseModel):
    """Objeto normalizado; `situacao` é string aberta (ex.: T, E, Z9)."""

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "codigo": "JN123456789BR",
                    "tipo": "MALA DIRETA BASICA/IMPRESSO NAO URGENTE",
                    "categoria": "MALA D BÁSICA/IMPRESS NÃO URG",
                    "situacao": "T",
                    "atrasado": False,
                    "previsao_entrega": "22/12/2026",
                    "consultado_em": "2026-12-22T13:36:48-03:00",
                    "cache": False,
                    "eventos": [
                        {
                            "data": "07/12/2026",
                            "hora": "10:36",
                            "codigo": "PO",
                            "tipo": "09",
                            "descricao": "Objeto postado após o horário limite da unidade",
                            "detalhe": "Sujeito a encaminhamento no próximo dia útil",
                            "local": "Salvador",
                            "uf": "BA",
                            "unidade": "Agência dos Correios",
                        }
                    ],
                }
            ]
        }
    )

    codigo: str
    tipo: str
    categoria: str
    situacao: str
    atrasado: bool
    previsao_entrega: str | None = None
    consultado_em: str
    cache: bool = False
    eventos: list[EventoRastreio] = Field(default_factory=list)


class LoteRequest(BaseModel):
    """Corpo de `POST /v1/rastreio` (normalização/validação ficam no serviço)."""

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {"codigos": [" jn123456789br ", "AA000000000BR", "JN123456789BR"]}
            ]
        }
    )

    codigos: list[str] = Field(
        description=(
            "Lista de 2 a 20 códigos SRO únicos após trim+upper e deduplicação "
            "silenciosa (primeira ocorrência preservada)."
        )
    )


class ItemLoteResultado(BaseModel):
    """Resultado de um código único do lote."""

    codigo: str
    ok: bool
    rastreio: ObjetoRastreio | None = None
    erro: str | None = None
    mensagem: str | None = None


class LoteRastreio(BaseModel):
    """Envelope de resposta de `POST /v1/rastreio`."""

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "total": 2,
                    "sucesso": 1,
                    "falha": 1,
                    "consultado_em": "2026-12-22T13:40:12-03:00",
                    "resultados": [
                        {
                            "codigo": "JN123456789BR",
                            "ok": True,
                            "rastreio": {
                                "codigo": "JN123456789BR",
                                "tipo": "MALA DIRETA BASICA/IMPRESSO NAO URGENTE",
                                "categoria": "MALA D BÁSICA/IMPRESS NÃO URG",
                                "situacao": "T",
                                "atrasado": False,
                                "previsao_entrega": "22/12/2026",
                                "consultado_em": "2026-12-22T13:36:48-03:00",
                                "cache": True,
                                "eventos": [],
                            },
                            "erro": None,
                            "mensagem": None,
                        },
                        {
                            "codigo": "AA000000000BR",
                            "ok": False,
                            "rastreio": None,
                            "erro": "periodo_invalido",
                            "mensagem": "Objeto fora do período de 180 dias disponível no portal dos Correios ou sem registro ativo.",
                        },
                    ],
                }
            ]
        }
    )

    total: int
    sucesso: int
    falha: int
    consultado_em: str
    resultados: list[ItemLoteResultado]


class ErroResponse(BaseModel):
    """Envelope único de erro HTTP."""

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "erro": "nao_autorizado",
                    "mensagem": "Token de acesso ausente ou inválido. Informe o cabeçalho Authorization: Bearer ***",
                    "detalhes": None,
                    "request_id": "req_01jfp8k2m4",
                },
                {
                    "erro": "codigo_invalido",
                    "mensagem": "A consulta em lote exige entre 2 e 20 códigos SRO únicos após remoção de duplicatas. Para 1 objeto, use GET /v1/rastreio/{codigo}.",
                    "detalhes": {"recebidos": 2, "unicos": 1, "minimo": 2, "maximo": 20},
                    "request_id": "req_01jfp9a1c2",
                },
                {
                    "erro": "periodo_invalido",
                    "mensagem": "Objeto fora do período de 180 dias disponível no portal dos Correios ou sem registro ativo.",
                    "detalhes": {"codigo": "AA000000000BR"},
                    "request_id": "req_01jfp9e9g0",
                },
                {
                    "erro": "rate_limit",
                    "mensagem": "Limite temporário de consultas atingido (máximo de 8 envios ao portal a cada 10 minutos). Aguarde o tempo indicado em Retry-After.",
                    "detalhes": {"origem": "pacing_local", "retry_after_segundos": 42},
                    "request_id": "req_01jfp9b3d4",
                },
                {
                    "erro": "portal_indisponivel",
                    "mensagem": "O portal dos Correios retornou uma resposta inválida ou está temporariamente indisponível.",
                    "detalhes": None,
                    "request_id": "req_01jfp9c5e6",
                },
                {
                    "erro": "desafio_falhou",
                    "mensagem": "Não foi possível concluir o desafio de verificação do portal no tempo limite. Tente novamente em instantes.",
                    "detalhes": None,
                    "request_id": "req_01jfp9c5e6",
                },
            ]
        }
    )

    erro: str
    mensagem: str
    detalhes: Any | None = None
    request_id: str


class PacingStatus(BaseModel):
    """Estado da janela deslizante de envios ao portal."""

    limite: int
    janela_minutos: int
    usadas_na_janela: int
    restantes_na_janela: int


class HealthStatus(BaseModel):
    """Payload de `GET /health`."""

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "status": "ok",
                    "versao": "0.1.0",
                    "chrome_conectado": True,
                    "sessao_portal_pronta": True,
                    "fila_aguardando": 0,
                    "pacing": {
                        "limite": 8,
                        "janela_minutos": 10,
                        "usadas_na_janela": 3,
                        "restantes_na_janela": 5,
                    },
                }
            ]
        }
    )

    status: str
    versao: str
    chrome_conectado: bool
    sessao_portal_pronta: bool
    fila_aguardando: int
    pacing: PacingStatus

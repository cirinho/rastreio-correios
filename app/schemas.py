"""Contratos públicos (Pydantic v2) da API rastreio-correios."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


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

    codigos: list[str]


class ItemLoteResultado(BaseModel):
    """Resultado de um código único do lote."""

    codigo: str
    ok: bool
    rastreio: ObjetoRastreio | None = None
    erro: str | None = None
    mensagem: str | None = None


class LoteRastreio(BaseModel):
    """Envelope de resposta de `POST /v1/rastreio`."""

    total: int
    sucesso: int
    falha: int
    consultado_em: str
    resultados: list[ItemLoteResultado]


class ErroResponse(BaseModel):
    """Envelope único de erro HTTP."""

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

    status: str
    versao: str
    chrome_conectado: bool
    sessao_portal_pronta: bool
    fila_aguardando: int
    pacing: PacingStatus

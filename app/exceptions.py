"""Exceções de domínio mapeadas 1:1 para status HTTP e slugs de erro."""

from __future__ import annotations

from typing import Any


MENSAGENS: dict[str, str] = {
    "nao_autorizado": (
        "Token de acesso ausente ou inválido. "
        "Informe o cabeçalho Authorization: Bearer ***"
    ),
    "codigo_invalido": (
        "Código SRO inválido: esperado formato AA123456789BR "
        "(2 letras, 9 dígitos e 2 letras)."
    ),
    "periodo_invalido": (
        "Objeto fora do período de 180 dias disponível no portal dos Correios "
        "ou sem registro ativo."
    ),
    "rate_limit": (
        "Limite temporário de consultas atingido (máximo de 8 envios ao portal "
        "a cada 10 minutos). Aguarde o tempo indicado em Retry-After."
    ),
    "portal_indisponivel": (
        "O portal dos Correios retornou uma resposta inválida ou está "
        "temporariamente indisponível."
    ),
    "desafio_falhou": (
        "Não foi possível concluir o desafio de verificação do portal no tempo "
        "limite. Tente novamente em instantes."
    ),
}

MENSAGEM_LOTE_INVALIDO = (
    "A consulta em lote exige entre 2 e 20 códigos SRO únicos após remoção de "
    "duplicatas. Para 1 objeto, use GET /v1/rastreio/{codigo}."
)


class RastreioError(Exception):
    """Base das falhas de domínio com contrato de erro público."""

    status_code: int = 502
    erro: str = "portal_indisponivel"
    retry_after: int | None = None

    def __init__(
        self,
        mensagem: str | None = None,
        *,
        detalhes: Any | None = None,
        retry_after: int | None = None,
        status_code: int | None = None,
    ) -> None:
        self.erro = type(self).erro
        self.status_code = status_code if status_code is not None else type(self).status_code
        self.mensagem = mensagem or MENSAGENS.get(self.erro, "Erro ao processar a requisição.")
        self.detalhes = detalhes
        self.retry_after = retry_after if retry_after is not None else type(self).retry_after
        super().__init__(self.mensagem)


class NaoAutorizadoError(RastreioError):
    status_code = 401
    erro = "nao_autorizado"


class CodigoInvalidoError(RastreioError):
    status_code = 422
    erro = "codigo_invalido"


class PeriodoInvalidoError(RastreioError):
    status_code = 404
    erro = "periodo_invalido"


class RateLimitError(RastreioError):
    status_code = 429
    erro = "rate_limit"


class RateLimitPortalError(RateLimitError):
    """O portal respondeu HTTP 429: aciona o cooldown preventivo de 120 s."""

    retry_after = 120

    def __init__(self) -> None:
        super().__init__(
            retry_after=120,
            detalhes={"origem": "portal_429", "retry_after_segundos": 120},
        )


class PortalIndisponivelError(RastreioError):
    status_code = 502
    erro = "portal_indisponivel"
    retry_after = 30


class DesafioFalhouError(RastreioError):
    status_code = 503
    erro = "desafio_falhou"
    retry_after = 15

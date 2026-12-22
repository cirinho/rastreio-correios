"""Cache TTL em memória do rastreio (positivo 60/30 min, negativo 15 min)."""

from __future__ import annotations

import unicodedata
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Literal

from app.schemas import ObjetoRastreio

EstadoCache = Literal["miss", "positivo", "negativo"]

TTL_SAIU_ENTREGA_MIN = 30


@dataclass(frozen=True)
class RespostaCache:
    """Resultado de uma consulta ao cache."""

    estado: EstadoCache
    objeto: ObjetoRastreio | None = None


@dataclass
class _Entrada:
    expira_em: datetime
    objeto: ObjetoRastreio | None
    negativo: bool


def _normalizar_codigo(codigo: str) -> str:
    return codigo.strip().upper()


def _sem_acento(texto: str) -> str:
    return "".join(
        c for c in unicodedata.normalize("NFKD", texto) if not unicodedata.combining(c)
    )


def _saiu_para_entrega(objeto: ObjetoRastreio) -> bool:
    """True se o evento mais recente indicar saída para entrega."""

    if not objeto.eventos:
        return False
    return "saiu para entrega" in _sem_acento(objeto.eventos[0].descricao).lower()


class CacheRastreio:
    """Cache em memória indexado pelo código SRO normalizado.

    - Positivo: TTL padrão (60 min) ou 30 min quando o último evento é
      "saiu para entrega".
    - Negativo (`periodo_invalido`): TTL de 15 min.
    - Acertos positivos devolvem cópia com `cache=True` e preservam
      `consultado_em`; nunca armazenam falhas transitórias.
    """

    def __init__(
        self,
        *,
        ttl_min: int = 60,
        ttl_neg_min: int = 15,
        relogio: Callable[[], datetime] | None = None,
    ) -> None:
        self._ttl = timedelta(minutes=ttl_min)
        self._ttl_negativo = timedelta(minutes=ttl_neg_min)
        self._relogio = relogio or (lambda: datetime.now(timezone.utc))
        self._itens: dict[str, _Entrada] = {}

    def obter(self, codigo: str) -> RespostaCache:
        chave = _normalizar_codigo(codigo)
        entrada = self._itens.get(chave)
        if entrada is None:
            return RespostaCache("miss")
        if self._relogio() >= entrada.expira_em:
            del self._itens[chave]
            return RespostaCache("miss")
        if entrada.negativo:
            return RespostaCache("negativo")
        assert entrada.objeto is not None
        return RespostaCache("positivo", entrada.objeto.model_copy(update={"cache": True}))

    def armazenar(self, codigo: str, objeto: ObjetoRastreio) -> None:
        ttl = self._ttl
        if _saiu_para_entrega(objeto):
            ttl = min(ttl, timedelta(minutes=TTL_SAIU_ENTREGA_MIN))
        self._itens[_normalizar_codigo(codigo)] = _Entrada(
            expira_em=self._relogio() + ttl,
            objeto=objeto.model_copy(update={"cache": False}),
            negativo=False,
        )

    def armazenar_negativo(self, codigo: str) -> None:
        self._itens[_normalizar_codigo(codigo)] = _Entrada(
            expira_em=self._relogio() + self._ttl_negativo,
            objeto=None,
            negativo=True,
        )

    def __len__(self) -> int:
        return len(self._itens)

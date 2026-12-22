"""Porta do adaptador do portal e dublê simulado para testes offline.

A porta `AdaptadorPortal` separa o serviço/API dos detalhes do portal.
O adaptador real (Chrome/CDP) e o parser ficam atrás dela; a API só conhece
`buscar(codigos, reservar_envio=...)`.
"""

from __future__ import annotations

import asyncio
import copy
from collections.abc import Callable, Iterable, Sequence
from typing import Any, Protocol, runtime_checkable

from app.exceptions import PortalIndisponivelError

# Sentinela de roteiro: simula HTTP 403 de sessão/CSRF expirada.
SESSAO_EXPIRADA = object()


@runtime_checkable
class AdaptadorPortal(Protocol):
    """Porta única de consulta ao portal (individual ou lote)."""

    async def buscar(
        self,
        codigos: Sequence[str],
        *,
        reservar_envio: Callable[[], None],
    ) -> Any:
        """Reserva cota e devolve o JSON bruto do portal (ou levanta erro)."""
        ...


class AdaptadorSimulado:
    """Dublê do adaptador para testes offline.

    `roteiro` é uma sequência de passos consumidos um a um:
      - `SESSAO_EXPIRADA`: HTTP 403 de CSRF; renova a sessão e repete uma vez;
      - exceção (`DesafioFalhouError`, `PortalIndisponivelError`, ...): levantada
        antes de qualquer envio;
      - qualquer outro valor: payload bruto de sucesso (devolvido em cópia).
    """

    def __init__(self, roteiro: Iterable[Any]) -> None:
        self._roteiro = list(roteiro)
        self._pos = 0
        self.chamadas = 0
        self.envios = 0
        self.renovacoes = 0

    def _proximo(self) -> Any:
        if self._pos >= len(self._roteiro):
            raise AssertionError("roteiro do adaptador simulado esgotado")
        passo = self._roteiro[self._pos]
        self._pos += 1
        return passo

    async def renovar_sessao(self) -> None:
        """Renovação simulada (reload da página + novo token)."""

        self.renovacoes += 1
        await asyncio.sleep(0)

    async def buscar(
        self,
        codigos: Sequence[str],
        *,
        reservar_envio: Callable[[], None],
    ) -> Any:
        self.chamadas += 1
        tentativas_csrf = 0

        while True:
            passo = self._proximo()
            if isinstance(passo, Exception):
                raise passo
            if passo is SESSAO_EXPIRADA:
                reservar_envio()
                self.envios += 1
                tentativas_csrf += 1
                if tentativas_csrf >= 2:
                    raise PortalIndisponivelError()
                await self.renovar_sessao()
                continue

            reservar_envio()
            self.envios += 1
            return copy.deepcopy(passo)

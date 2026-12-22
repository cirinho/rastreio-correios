"""Testes dos estados simulados de sessão do adaptador (offline)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from app.exceptions import (
    DesafioFalhouError,
    PortalIndisponivelError,
    RateLimitError,
)
from app.service import ControleCapacidade
from app.worker.portal import (
    SESSAO_EXPIRADA,
    AdaptadorPortal,
    AdaptadorSimulado,
)

T0 = datetime(2026, 12, 22, 12, 0, 0, tzinfo=timezone.utc)


class RelogioFalso:
    def __init__(self, inicio: datetime = T0) -> None:
        self.agora = inicio

    def __call__(self) -> datetime:
        return self.agora

    def avancar(self, **kwargs) -> None:
        self.agora += timedelta(**kwargs)


def test_adaptador_simulado_cumpre_a_porta() -> None:
    assert isinstance(AdaptadorSimulado([]), AdaptadorPortal)


async def test_resultado_valido_consome_um_envio() -> None:
    payload = {"codObjeto": "AA000000000BR", "eventos": []}
    ctrl = ControleCapacidade()
    adaptador = AdaptadorSimulado([payload])

    async with ctrl.adquirir():
        dados = await adaptador.buscar(["AA000000000BR"], reservar_envio=ctrl.registrar_envio)

    assert dados == payload
    assert dados is not payload  # cópia
    assert adaptador.envios == 1
    assert adaptador.renovacoes == 0
    assert ctrl.usadas_na_janela == 1


async def test_indisponibilidade_e_desafio_nao_consomem_cota() -> None:
    ctrl = ControleCapacidade()
    adaptador = AdaptadorSimulado([DesafioFalhouError()])

    with pytest.raises(DesafioFalhouError):
        async with ctrl.adquirir():
            await adaptador.buscar(["AA000000000BR"], reservar_envio=ctrl.registrar_envio)
    assert adaptador.envios == 0
    assert ctrl.usadas_na_janela == 0

    adaptador2 = AdaptadorSimulado([PortalIndisponivelError()])
    with pytest.raises(PortalIndisponivelError):
        async with ctrl.adquirir():
            await adaptador2.buscar(["AA000000000BR"], reservar_envio=ctrl.registrar_envio)
    assert adaptador2.envios == 0
    assert ctrl.usadas_na_janela == 0


async def test_403_com_renovacao_repete_uma_vez() -> None:
    payload = {"codObjeto": "AA000000000BR", "eventos": []}
    ctrl = ControleCapacidade()
    adaptador = AdaptadorSimulado([SESSAO_EXPIRADA, payload])

    async with ctrl.adquirir():
        dados = await adaptador.buscar(["AA000000000BR"], reservar_envio=ctrl.registrar_envio)

    assert dados == payload
    assert adaptador.chamadas == 1
    assert adaptador.envios == 2  # 403 + retry
    assert adaptador.renovacoes == 1
    assert ctrl.usadas_na_janela == 2


async def test_403_duplo_vira_portal_indisponivel_sem_terceira_tentativa() -> None:
    ctrl = ControleCapacidade()
    adaptador = AdaptadorSimulado([SESSAO_EXPIRADA, SESSAO_EXPIRADA])

    with pytest.raises(PortalIndisponivelError):
        async with ctrl.adquirir():
            await adaptador.buscar(["AA000000000BR"], reservar_envio=ctrl.registrar_envio)

    assert adaptador.envios == 2
    assert adaptador.renovacoes == 1
    assert ctrl.usadas_na_janela == 2


async def test_retry_sem_cota_nao_envia_nada_a_mais() -> None:
    rel = RelogioFalso()
    ctrl = ControleCapacidade(relogio=rel)
    for _ in range(7):
        ctrl.registrar_envio()  # resta só 1 posição na janela

    adaptador = AdaptadorSimulado([SESSAO_EXPIRADA, {"ok": True}])

    with pytest.raises(RateLimitError) as exc:
        async with ctrl.adquirir():
            await adaptador.buscar(["AA000000000BR"], reservar_envio=ctrl.registrar_envio)

    assert exc.value.erro == "rate_limit"
    assert adaptador.envios == 1  # só o primeiro 403 efetivou POST
    assert adaptador.renovacoes == 1
    assert ctrl.usadas_na_janela == 8

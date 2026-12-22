"""Testes da admissão FIFO e do pacing (relógio falso)."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone

import pytest

from app.exceptions import RateLimitError
from app.service import ControleCapacidade

T0 = datetime(2026, 12, 22, 12, 0, 0, tzinfo=timezone.utc)


class RelogioFalso:
    def __init__(self, inicio: datetime = T0) -> None:
        self.agora = inicio

    def __call__(self) -> datetime:
        return self.agora

    def avancar(self, **kwargs) -> None:
        self.agora += timedelta(**kwargs)


async def test_execucao_unica_e_ordem_fifo() -> None:
    ctrl = ControleCapacidade()
    eventos: list[int] = []
    ativo = 0
    max_ativo = 0
    liberar = asyncio.Event()

    async def worker(i: int) -> None:
        nonlocal ativo, max_ativo
        async with ctrl.adquirir():
            ativo += 1
            max_ativo = max(max_ativo, ativo)
            eventos.append(i)
            await asyncio.sleep(0)
            ativo -= 1

    async def primeiro() -> None:
        async with ctrl.adquirir():
            await liberar.wait()

    p0 = asyncio.create_task(primeiro())
    await asyncio.sleep(0)
    assert ctrl.fila_aguardando == 0

    tarefas = [asyncio.create_task(worker(i)) for i in range(1, 6)]
    while ctrl.fila_aguardando < 5:
        await asyncio.sleep(0)

    liberar.set()
    await p0
    await asyncio.gather(*tarefas)

    assert eventos == [1, 2, 3, 4, 5]
    assert max_ativo == 1


async def test_decimo_setimo_aguardando_rejeitado() -> None:
    ctrl = ControleCapacidade(queue_max_size=16)
    liberar = asyncio.Event()

    async def segura() -> None:
        async with ctrl.adquirir():
            await liberar.wait()

    dono = asyncio.create_task(segura())
    await asyncio.sleep(0)

    esperando = [asyncio.create_task(segura()) for _ in range(16)]
    while ctrl.fila_aguardando < 16:
        await asyncio.sleep(0)

    with pytest.raises(RateLimitError) as exc:
        async with ctrl.adquirir():
            pass
    assert exc.value.status_code == 429
    assert exc.value.retry_after == 15
    assert ctrl.usadas_na_janela == 0  # rejeição local não consome cota

    liberar.set()
    await asyncio.gather(dono, *esperando)
    assert ctrl.fila_aguardando == 0


async def test_espera_vencida_em_timeout_rejeita_sem_executar() -> None:
    ctrl = ControleCapacidade(queue_timeout_sec=0.05)
    liberar = asyncio.Event()
    executou = False

    async def segura() -> None:
        async with ctrl.adquirir():
            await liberar.wait()

    dono = asyncio.create_task(segura())
    await asyncio.sleep(0)

    async def esperta() -> None:
        nonlocal executou
        async with ctrl.adquirir():
            executou = True

    with pytest.raises(RateLimitError) as exc:
        await esperta()
    assert exc.value.retry_after == 15
    assert executou is False
    assert ctrl.fila_aguardando == 0

    liberar.set()
    await dono


def test_janela_deslizante_oito_por_dez_minutos() -> None:
    rel = RelogioFalso()
    ctrl = ControleCapacidade(relogio=rel)

    for _ in range(8):
        ctrl.registrar_envio()

    assert ctrl.usadas_na_janela == 8
    st = ctrl.pacing_status()
    assert (st.limite, st.janela_minutos, st.usadas_na_janela, st.restantes_na_janela) == (8, 10, 8, 0)

    with pytest.raises(RateLimitError) as exc:
        ctrl.registrar_envio()
    assert exc.value.retry_after == 600
    assert exc.value.detalhes == {"origem": "pacing_local", "retry_after_segundos": 600}

    rel.avancar(seconds=101)
    with pytest.raises(RateLimitError) as exc:
        ctrl.registrar_envio()
    assert exc.value.retry_after == 499

    rel.avancar(seconds=498)  # T0+599: ainda falta 1 s para o primeiro sair
    with pytest.raises(RateLimitError) as exc:
        ctrl.registrar_envio()
    assert exc.value.retry_after == 1

    rel.avancar(seconds=1)  # T0+600: primeiro envio saiu da janela
    ctrl.registrar_envio()
    assert ctrl.usadas_na_janela == 1


async def test_quota_esgotada_falha_imediatamente_no_adquirir() -> None:
    rel = RelogioFalso()
    ctrl = ControleCapacidade(relogio=rel)
    for _ in range(8):
        ctrl.registrar_envio()

    with pytest.raises(RateLimitError) as exc:
        async with ctrl.adquirir():
            pass
    assert exc.value.retry_after == 600


async def test_cooldown_apos_429_do_portal() -> None:
    rel = RelogioFalso()
    ctrl = ControleCapacidade(relogio=rel)
    ctrl.registrar_429_portal()

    with pytest.raises(RateLimitError) as exc:
        async with ctrl.adquirir():
            pass
    assert exc.value.retry_after == 120
    assert exc.value.detalhes["origem"] == "portal_429"
    assert ctrl.usadas_na_janela == 0

    with pytest.raises(RateLimitError) as exc2:
        ctrl.registrar_envio()
    assert exc2.value.retry_after == 120

    rel.avancar(seconds=119)
    with pytest.raises(RateLimitError) as exc3:
        ctrl.registrar_envio()
    assert exc3.value.retry_after == 1

    rel.avancar(seconds=1)
    ctrl.registrar_envio()
    assert ctrl.usadas_na_janela == 1

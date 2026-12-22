"""Regressões dos achados da revisão independente (Codex + agy)."""

from __future__ import annotations

import asyncio
import copy
import json
import logging
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import pytest

from app.config import Settings
from app.exceptions import RateLimitError
from app.main import criar_app
from app.service import ControleCapacidade, ServicoRastreio
from app.worker.parser import parse_resultado_single
from app.worker.portal import AdaptadorSimulado

FIXTURES = Path(__file__).parent / "fixtures"
T0 = datetime(2026, 12, 22, 12, 0, 0, tzinfo=timezone.utc)


class RelogioFalso:
    def __init__(self) -> None:
        self.agora = T0

    def __call__(self) -> datetime:
        return self.agora

    def avancar(self, **kwargs) -> None:
        self.agora += timedelta(**kwargs)


def _single(codigo: str) -> dict:
    base = json.loads((FIXTURES / "single_transito.json").read_text(encoding="utf-8"))
    base["codObjeto"] = codigo
    return copy.deepcopy(base)


def _obj(codigo: str):
    return parse_resultado_single(_single(codigo), consultado_em="2026-12-22T09:00:00-03:00")


def _cliente(app, **kwargs):
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app, **kwargs), base_url="http://teste"
    )


async def test_get_codigo_retornado_diferente_nao_responde_nem_cacheia() -> None:
    errado = _single("BB000000000BR")
    servico = ServicoRastreio(
        adaptador=AdaptadorSimulado([errado, errado]),
        settings=Settings(),
        relogio=RelogioFalso(),
    )
    app = criar_app(servico)
    async with _cliente(app) as client:
        r1 = await client.get("/v1/rastreio/AA000000000BR")
        r2 = await client.get("/v1/rastreio/AA000000000BR")

    assert r1.status_code == 502
    assert r1.json()["erro"] == "portal_indisponivel"
    assert r2.status_code == 502
    assert servico.cache.obter("AA000000000BR").estado == "miss"
    assert servico.controle.usadas_na_janela == 2


async def test_lote_com_pendencia_unica_verifica_codigo_retornado() -> None:
    servico = ServicoRastreio(
        adaptador=AdaptadorSimulado([_single("DD000000000BR")]),
        settings=Settings(),
        relogio=RelogioFalso(),
    )
    servico.cache.armazenar("AA000000000BR", _obj("AA000000000BR"))
    servico.cache.armazenar("BB000000000BR", _obj("BB000000000BR"))
    app = criar_app(servico)

    async with _cliente(app) as client:
        r = await client.post(
            "/v1/rastreio",
            json={"codigos": ["AA000000000BR", "BB000000000BR", "CC000000000BR"]},
        )
    assert r.status_code == 502
    assert r.json()["erro"] == "portal_indisponivel"
    assert servico.cache.obter("CC000000000BR").estado == "miss"


async def test_requisicoes_concorrentes_do_mesmo_codigo_consultam_uma_vez() -> None:
    payload = _single("AA000000000BR")

    class AdaptadorLento:
        def __init__(self) -> None:
            self.chamadas = 0
            self.entrou = asyncio.Event()
            self.liberar = asyncio.Event()

        async def buscar(self, codigos, *, reservar_envio):
            self.chamadas += 1
            reservar_envio()
            self.entrou.set()
            await self.liberar.wait()
            return payload

    adaptador = AdaptadorLento()
    servico = ServicoRastreio(
        adaptador=adaptador, settings=Settings(), relogio=RelogioFalso()
    )

    t1 = asyncio.create_task(servico.consultar_individual("AA000000000BR"))
    await adaptador.entrou.wait()
    t2 = asyncio.create_task(servico.consultar_individual("AA000000000BR"))
    while servico.controle.fila_aguardando < 1:
        await asyncio.sleep(0)
    adaptador.liberar.set()
    r1, r2 = await asyncio.gather(t1, t2)

    assert adaptador.chamadas == 1
    assert r1.cache is False
    assert r2.cache is True
    assert servico.controle.usadas_na_janela == 1


async def test_logs_de_rejeicao_401_e_422(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.INFO, logger="rastreio")
    servico = ServicoRastreio(
        adaptador=AdaptadorSimulado([]), settings=Settings(api_token="segredo_123")
    )
    app = criar_app(servico)
    async with _cliente(app) as client:
        r401 = await client.get(
            "/v1/rastreio/AA000000000BR", headers={"X-Request-ID": "req_rej_401"}
        )
        assert r401.status_code == 401

        r422 = await client.post(
            "/v1/rastreio",
            content=b"{isto nao e json",
            headers={
                "Authorization": "Bearer segredo_123",
                "Content-Type": "application/json",
                "X-Request-ID": "req_rej_422",
            },
        )
        assert r422.status_code == 422
        corpo = r422.json()
        assert corpo["erro"] == "codigo_invalido"
        assert "Requisição inválida" in corpo["mensagem"]

    logs = {
        log["request_id"]: log
        for log in (
            json.loads(rec.getMessage())
            for rec in caplog.records
            if rec.name == "rastreio"
        )
        if log.get("evento") == "requisicao_rejeitada"
    }
    assert logs["req_rej_401"]["status_http"] == 401
    assert logs["req_rej_401"]["erro"] == "nao_autorizado"
    assert logs["req_rej_401"]["rota"] == "/v1/rastreio/{codigo}"
    assert logs["req_rej_401"]["duration_ms"] >= 0
    assert logs["req_rej_422"]["status_http"] == 422
    assert logs["req_rej_422"]["erro"] == "codigo_invalido"
    assert "segredo_123" not in caplog.text


async def test_erro_inesperado_500_devolve_envelope_e_request_id() -> None:
    servico = ServicoRastreio(adaptador=AdaptadorSimulado([]), settings=Settings())
    app = criar_app(servico)

    @app.get("/_boom")
    async def boom():
        raise RuntimeError("falha inesperada")

    async with _cliente(app, raise_app_exceptions=False) as client:
        r = await client.get("/_boom", headers={"X-Request-ID": "req_boom_1"})

    assert r.status_code == 500
    corpo = r.json()
    assert set(corpo) == {"erro", "mensagem", "detalhes", "request_id"}
    assert corpo["erro"] == "erro_interno"
    assert corpo["request_id"] == "req_boom_1"
    assert r.headers["X-Request-ID"] == "req_boom_1"


async def test_retry_after_usa_maior_prazo_entre_cooldown_e_janela() -> None:
    rel = RelogioFalso()
    ctrl = ControleCapacidade(relogio=rel)
    for _ in range(8):
        ctrl.registrar_envio()
    ctrl.registrar_429_portal()  # cooldown 120 s; janela só libera em 600 s

    with pytest.raises(RateLimitError) as exc:
        ctrl.registrar_envio()
    assert exc.value.retry_after == 600
    assert exc.value.detalhes["origem"] == "pacing_local"

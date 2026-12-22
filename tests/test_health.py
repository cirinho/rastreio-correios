"""Testes do GET /health e da sonda CDP (sem consultar o portal)."""

from __future__ import annotations

import httpx
import pytest

from app.config import Settings
from app.health import EstadoNavegador, sondar_navegador
from app.main import criar_app
from app.service import ServicoRastreio
from app.worker.portal import AdaptadorSimulado


class _AdaptadorProibido(AdaptadorSimulado):
    async def buscar(self, codigos, *, reservar_envio):  # pragma: no cover
        raise AssertionError("/health não pode consultar o portal")


def _app(estado: EstadoNavegador):
    servico = ServicoRastreio(adaptador=_AdaptadorProibido([]), settings=Settings())

    async def sonda(cdp_url: str) -> EstadoNavegador:
        assert cdp_url == "http://127.0.0.1:9333"
        return estado

    return criar_app(servico, sonda_chrome=sonda)


async def test_health_200_com_chrome_conectado() -> None:
    app = _app(EstadoNavegador(True, True))
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://teste"
    ) as client:
        r = await client.get("/health")
    assert r.status_code == 200
    assert r.json() == {
        "status": "ok",
        "versao": "0.1.0",
        "chrome_conectado": True,
        "sessao_portal_pronta": True,
        "fila_aguardando": 0,
        "pacing": {
            "limite": 8,
            "janela_minutos": 10,
            "usadas_na_janela": 0,
            "restantes_na_janela": 8,
        },
    }


async def test_health_503_degradado_quando_cdp_falha() -> None:
    app = _app(EstadoNavegador(False, False))
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://teste"
    ) as client:
        r = await client.get("/health")
    assert r.status_code == 503
    corpo = r.json()
    assert corpo["status"] == "degradado"
    assert corpo["chrome_conectado"] is False
    assert corpo["sessao_portal_pronta"] is False
    assert corpo["pacing"]["limite"] == 8


async def test_health_aberto_sem_bearer() -> None:
    servico = ServicoRastreio(
        adaptador=_AdaptadorProibido([]), settings=Settings(api_token="segredo")
    )

    async def sonda(cdp_url: str) -> EstadoNavegador:
        return EstadoNavegador(True, False)

    app = criar_app(servico, sonda_chrome=sonda)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://teste"
    ) as client:
        r = await client.get("/health")
    assert r.status_code == 200
    assert r.json()["sessao_portal_pronta"] is False


def _mock_transport(handler):
    return httpx.MockTransport(handler)


async def test_sonda_usa_cdp_local_e_detecta_index() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/json/version":
            return httpx.Response(200, json={"Browser": "Chrome/123"})
        if request.url.path == "/json/list":
            return httpx.Response(
                200,
                json=[
                    {
                        "type": "page",
                        "url": "https://rastreamento.correios.com.br/app/index.php",
                    }
                ],
            )
        return httpx.Response(404)

    async with httpx.AsyncClient(transport=_mock_transport(handler)) as client:
        estado = await sondar_navegador("http://127.0.0.1:9333", cliente=client)
    assert estado == EstadoNavegador(True, True)


async def test_sonda_falha_quando_cdp_indisponivel() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("recusado")

    async with httpx.AsyncClient(transport=_mock_transport(handler)) as client:
        estado = await sondar_navegador("http://127.0.0.1:9333", cliente=client)
    assert estado == EstadoNavegador(False, False)

"""Testes dos handlers de erro comuns e X-Request-ID."""

from __future__ import annotations

import httpx
import pytest
from pydantic import BaseModel

from app.exceptions import (
    CodigoInvalidoError,
    DesafioFalhouError,
    NaoAutorizadoError,
    PeriodoInvalidoError,
    PortalIndisponivelError,
    RateLimitError,
)
from app.main import criar_app


class _Corpo(BaseModel):
    n: int


@pytest.fixture
def app_teste():
    app = criar_app()

    @app.get("/_ok")
    async def ok():
        return {"ok": True}

    @app.get("/_erro/{tipo}")
    async def erro(tipo: str):
        if tipo == "401":
            raise NaoAutorizadoError()
        if tipo == "404":
            raise PeriodoInvalidoError()
        if tipo == "422":
            raise CodigoInvalidoError(detalhes={"codigo": "12345"})
        if tipo == "429":
            raise RateLimitError(retry_after=42)
        if tipo == "502":
            raise PortalIndisponivelError()
        raise DesafioFalhouError()

    @app.post("/_valida")
    async def valida(corpo: _Corpo):
        return {"n": corpo.n}

    return app


@pytest.fixture
async def client(app_teste):
    transport = httpx.ASGITransport(app=app_teste)
    async with httpx.AsyncClient(transport=transport, base_url="http://teste") as c:
        yield c


async def test_x_request_id_ecoado_em_sucesso(client: httpx.AsyncClient) -> None:
    r = await client.get("/_ok", headers={"X-Request-ID": "req_cliente_123"})
    assert r.status_code == 200
    assert r.headers["X-Request-ID"] == "req_cliente_123"


async def test_x_request_id_gerado_quando_ausente(client: httpx.AsyncClient) -> None:
    r = await client.get("/_ok")
    rid = r.headers["X-Request-ID"]
    assert rid.startswith("req_")
    assert len(rid) > 8


@pytest.mark.parametrize(
    "tipo,status,slug",
    [
        ("401", 401, "nao_autorizado"),
        ("404", 404, "periodo_invalido"),
        ("422", 422, "codigo_invalido"),
        ("429", 429, "rate_limit"),
        ("502", 502, "portal_indisponivel"),
        ("503", 503, "desafio_falhou"),
    ],
)
async def test_envelope_de_erro(client: httpx.AsyncClient, tipo: str, status: int, slug: str) -> None:
    r = await client.get(f"/_erro/{tipo}", headers={"X-Request-ID": "req_erro_1"})
    assert r.status_code == status
    corpo = r.json()
    assert list(corpo) == ["erro", "mensagem", "detalhes", "request_id"]
    assert corpo["erro"] == slug
    assert corpo["request_id"] == "req_erro_1"
    assert r.headers["X-Request-ID"] == "req_erro_1"
    assert corpo["mensagem"]


async def test_headers_especificos(client: httpx.AsyncClient) -> None:
    r401 = await client.get("/_erro/401")
    assert r401.headers["WWW-Authenticate"] == 'Bearer realm="rastreio-correios"'

    for tipo, esperado in (("429", "42"), ("502", "30"), ("503", "15")):
        r = await client.get(f"/_erro/{tipo}")
        assert r.headers["Retry-After"] == esperado


async def test_422_de_validacao_vira_envelope_ptbr(client: httpx.AsyncClient) -> None:
    r = await client.post("/_valida", json={"n": "não é número"}, headers={"X-Request-ID": "req_v_1"})
    assert r.status_code == 422
    corpo = r.json()
    assert corpo["erro"] == "codigo_invalido"
    assert corpo["request_id"] == "req_v_1"
    assert "erros" in corpo["detalhes"]
    assert "detail" not in corpo


async def test_rota_inexistente_usa_envelope(client: httpx.AsyncClient) -> None:
    r = await client.get("/_nao_existe")
    assert r.status_code == 404
    corpo = r.json()
    assert corpo["erro"] == "nao_encontrado"
    assert set(corpo) == {"erro", "mensagem", "detalhes", "request_id"}

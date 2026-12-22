"""Testes ASGI do GET /v1/rastreio/{codigo} com adaptador simulado offline."""

from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import pytest

from app.config import Settings
from app.exceptions import DesafioFalhouError, PortalIndisponivelError
from app.main import criar_app
from app.service import ServicoRastreio
from app.worker.portal import AdaptadorSimulado

FIXTURES = Path(__file__).parent / "fixtures"
T0 = datetime(2026, 12, 22, 12, 0, 0, tzinfo=timezone.utc)
CONSULTADO_EM_ESPERADO = "2026-12-22T09:00:00-03:00"


class RelogioFalso:
    def __init__(self, inicio: datetime = T0) -> None:
        self.agora = inicio

    def __call__(self) -> datetime:
        return self.agora

    def avancar(self, **kwargs) -> None:
        self.agora += timedelta(**kwargs)


def _json(nome: str):
    return json.loads((FIXTURES / nome).read_text(encoding="utf-8"))


def _montar(*, roteiro, settings: Settings | None = None, relogio=None):
    adaptador = AdaptadorSimulado(roteiro)
    servico = ServicoRastreio(
        adaptador=adaptador,
        settings=settings or Settings(),
        relogio=relogio or RelogioFalso(),
    )
    return servico, adaptador, criar_app(servico)


def _cliente(app):
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://teste")


async def test_sem_token_funciona_sem_authorization() -> None:
    servico, adaptador, app = _montar(
        roteiro=[_json("single_transito.json")], settings=Settings(api_token="")
    )
    async with _cliente(app) as client:
        r = await client.get("/v1/rastreio/AA000000000BR")

    assert r.status_code == 200
    corpo = r.json()
    assert corpo["codigo"] == "AA000000000BR"
    assert corpo["cache"] is False
    assert corpo["consultado_em"] == CONSULTADO_EM_ESPERADO
    assert adaptador.chamadas == 1
    assert adaptador.envios == 1


async def test_com_token_rejeita_401_antes_do_cache() -> None:
    servico, adaptador, app = _montar(
        roteiro=[_json("single_transito.json")], settings=Settings(api_token="segredo")
    )
    async with _cliente(app) as client:
        r_sem = await client.get("/v1/rastreio/AA000000000BR", headers={"X-Request-ID": "req_auth_1"})
        assert r_sem.status_code == 401
        assert r_sem.headers["WWW-Authenticate"] == 'Bearer realm="rastreio-correios"'
        corpo = r_sem.json()
        assert corpo["erro"] == "nao_autorizado"
        assert corpo["request_id"] == "req_auth_1"
        assert adaptador.chamadas == 0

        r_esquema = await client.get(
            "/v1/rastreio/AA000000000BR", headers={"Authorization": "Basic segredo"}
        )
        assert r_esquema.status_code == 401

        r_errado = await client.get(
            "/v1/rastreio/AA000000000BR", headers={"Authorization": "Bearer outro"}
        )
        assert r_errado.status_code == 401

        r_ok = await client.get(
            "/v1/rastreio/AA000000000BR", headers={"Authorization": "Bearer segredo"}
        )
        assert r_ok.status_code == 200
        assert r_ok.json()["cache"] is False

        # agora existe cache; sem Bearer continua 401 (auth antes do cache)
        r_cache_negado = await client.get("/v1/rastreio/AA000000000BR")
        assert r_cache_negado.status_code == 401

        r_quente = await client.get(
            "/v1/rastreio/AA000000000BR", headers={"Authorization": "Bearer segredo"}
        )
        assert r_quente.status_code == 200
        assert r_quente.json()["cache"] is True

    assert adaptador.chamadas == 1


async def test_codigo_normalizado_e_422() -> None:
    servico, adaptador, app = _montar(roteiro=[_json("single_entregue.json")])
    async with _cliente(app) as client:
        r = await client.get("/v1/rastreio/%20jn123456789br%20")
        assert r.status_code == 200
        assert r.json()["codigo"] == "JN123456789BR"

        r_inv = await client.get("/v1/rastreio/12345", headers={"X-Request-ID": "req_inv"})
        assert r_inv.status_code == 422
        corpo = r_inv.json()
        assert corpo["erro"] == "codigo_invalido"
        assert corpo["detalhes"] == {"codigo": "12345"}
        assert corpo["request_id"] == "req_inv"

    assert adaptador.chamadas == 1


async def test_200_frio_e_quente_com_uma_chamada_ao_adaptador() -> None:
    rel = RelogioFalso()
    servico, adaptador, app = _montar(roteiro=[_json("single_transito.json")], relogio=rel)

    async with _cliente(app) as client:
        r1 = await client.get("/v1/rastreio/AA000000000BR")
        assert r1.status_code == 200
        assert r1.json()["cache"] is False
        consultado = r1.json()["consultado_em"]

        rel.avancar(minutes=5)
        r2 = await client.get("/v1/rastreio/AA000000000BR")
        assert r2.status_code == 200
        assert r2.json()["cache"] is True
        assert r2.json()["consultado_em"] == consultado

    assert adaptador.chamadas == 1
    assert adaptador.envios == 1
    assert servico.controle.usadas_na_janela == 1


async def test_404_periodo_invalido_e_cache_negativo_15_min() -> None:
    rel = RelogioFalso()
    periodo = {"erro": True, "mensagem": "Período inválido"}
    servico, adaptador, app = _montar(roteiro=[periodo, periodo], relogio=rel)

    async with _cliente(app) as client:
        r1 = await client.get("/v1/rastreio/AA000000000BR")
        assert r1.status_code == 404
        assert r1.json()["erro"] == "periodo_invalido"
        assert r1.json()["detalhes"] == {"codigo": "AA000000000BR"}

        rel.avancar(minutes=14, seconds=59)
        r2 = await client.get("/v1/rastreio/AA000000000BR")
        assert r2.status_code == 404
        assert adaptador.chamadas == 1

        rel.avancar(seconds=1)  # 15 min exatos: cache negativo venceu
        r3 = await client.get("/v1/rastreio/AA000000000BR")
        assert r3.status_code == 404
        assert adaptador.chamadas == 2


async def test_erros_503_502_e_429_usam_envelope_e_headers() -> None:
    servico, adaptador, app = _montar(
        roteiro=[DesafioFalhouError(), PortalIndisponivelError()]
    )
    async with _cliente(app) as client:
        r503 = await client.get("/v1/rastreio/AA000000000BR")
        assert r503.status_code == 503
        assert r503.json()["erro"] == "desafio_falhou"
        assert r503.headers["Retry-After"] == "15"

        r502 = await client.get("/v1/rastreio/BB000000000BR")
        assert r502.status_code == 502
        assert r502.json()["erro"] == "portal_indisponivel"
        assert r502.headers["Retry-After"] == "30"

        servico.controle.registrar_429_portal()
        r429 = await client.get("/v1/rastreio/CC000000000BR")
        assert r429.status_code == 429
        corpo = r429.json()
        assert corpo["erro"] == "rate_limit"
        assert corpo["detalhes"]["origem"] == "portal_429"
        assert r429.headers["Retry-After"] == "120"


async def test_logs_estruturados_da_rota(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.INFO, logger="rastreio")
    servico, adaptador, app = _montar(roteiro=[_json("single_transito.json")])

    async with _cliente(app) as client:
        r = await client.get(
            "/v1/rastreio/AA000000000BR", headers={"X-Request-ID": "req_log_1"}
        )
    assert r.status_code == 200

    registros = [
        json.loads(rec.getMessage())
        for rec in caplog.records
        if rec.name == "rastreio" and "consulta_individual" in rec.getMessage()
    ]
    assert registros, "esperava log estruturado da consulta"
    log = registros[-1]
    assert log["evento"] == "consulta_individual"
    assert log["request_id"] == "req_log_1"
    assert log["status_http"] == 200
    assert log["erro"] is None
    assert log["cache"] is False
    assert log["portal_post"] == 1
    assert log["codigos_qtd"] == 1
    assert log["fila_ms"] >= 0
    assert log["duration_ms"] >= 0
    assert "rota" in log

"""Testes do contrato OpenAPI, docs abertas e logs de diagnóstico."""

from __future__ import annotations

import json
import logging

import httpx
import pytest

from app.config import Settings
from app.exceptions import RateLimitPortalError
from app.main import criar_app
from app.service import ServicoRastreio
from app.worker.portal import AdaptadorSimulado

FIXTURE_MULTI = json.loads(
    (__import__("pathlib").Path(__file__).parent / "fixtures" / "multi_misto.json").read_text(
        encoding="utf-8"
    )
)


def _cliente(app):
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://teste")


async def test_docs_e_openapi_abertos_mesmo_com_token_configurado() -> None:
    servico = ServicoRastreio(
        adaptador=AdaptadorSimulado([]), settings=Settings(api_token="segredo")
    )
    app = criar_app(servico)
    async with _cliente(app) as client:
        r_docs = await client.get("/docs")
        r_openapi = await client.get("/openapi.json")
    assert r_docs.status_code == 200
    assert "text/html" in r_docs.headers["content-type"]
    assert "swagger" in r_docs.text.lower()
    assert r_openapi.status_code == 200
    assert "openapi" in r_openapi.json()


def test_openapi_estrutura_em_ptbr_com_exemplos_e_seguranca() -> None:
    app = criar_app(ServicoRastreio(adaptador=AdaptadorSimulado([]), settings=Settings()))
    schema = app.openapi()

    assert schema["info"]["title"] == "rastreio-correios"
    assert schema["info"]["version"] == "0.1.0"
    descricao = schema["info"]["description"]
    assert "API_TOKEN" in descricao
    assert "2 a 20" in descricao
    assert "Retry-After" in descricao
    assert "ErroResponse" in descricao

    assert set(schema["paths"]) >= {"/health", "/v1/rastreio", "/v1/rastreio/{codigo}"}

    seg = schema["components"]["securitySchemes"]["HTTPBearer"]
    assert seg["type"] == "http"
    assert seg["scheme"] == "bearer"

    get_op = schema["paths"]["/v1/rastreio/{codigo}"]["get"]
    post_op = schema["paths"]["/v1/rastreio"]["post"]
    health_op = schema["paths"]["/health"]["get"]

    assert get_op["security"] == [{"HTTPBearer": []}]
    assert post_op["security"] == [{"HTTPBearer": []}]
    assert health_op.get("security") is None

    for op in (get_op, post_op, health_op):
        assert op["summary"]
        assert op["description"]
        assert any(ch in op["description"] for ch in "áéíóúâêôãõç")

    assert set(get_op["responses"]) == {"200", "401", "404", "422", "429", "502", "503"}
    assert set(post_op["responses"]) == {"200", "401", "422", "429", "502", "503"}
    assert "404" not in post_op["responses"]
    assert set(health_op["responses"]) >= {"200", "503"}

    # headers de contrato documentados
    for codigo in ("429", "502", "503"):
        assert "Retry-After" in get_op["responses"][codigo].get("headers", {})
        assert "Retry-After" in post_op["responses"][codigo].get("headers", {})
    assert "WWW-Authenticate" in get_op["responses"]["401"]["headers"]
    assert "WWW-Authenticate" in post_op["responses"]["401"]["headers"]

    # exemplos concretos de erro e de sucesso
    exemplo_429 = post_op["responses"]["429"]["content"]["application/json"]["example"]
    assert exemplo_429["erro"] == "rate_limit"
    assert exemplo_429["detalhes"]["origem"] == "pacing_local"

    componentes = schema["components"]["schemas"]
    assert len(componentes["ErroResponse"]["examples"]) >= 6
    assert componentes["ObjetoRastreio"]["examples"]
    assert componentes["LoteRastreio"]["examples"]
    assert componentes["HealthStatus"]["examples"]
    assert "2 a 20" in componentes["LoteRequest"]["properties"]["codigos"]["description"]
    assert "2 a 20" in post_op["description"]
    assert "primeira ocorrência" in post_op["description"]


async def test_logs_de_lote_com_resultado_por_objeto_e_sem_segredo(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO, logger="rastreio")
    servico = ServicoRastreio(
        adaptador=AdaptadorSimulado([FIXTURE_MULTI]),
        settings=Settings(api_token="segredo_super_secreto"),
    )
    app = criar_app(servico)
    async with _cliente(app) as client:
        r = await client.post(
            "/v1/rastreio",
            json={
                "codigos": ["JN699732892BR", "AA000000000BR", "JN267527695BR"]
            },
            headers={
                "Authorization": "Bearer segredo_super_secreto",
                "X-Request-ID": "req_log_lote",
            },
        )
    assert r.status_code == 200

    logs = [
        json.loads(rec.getMessage())
        for rec in caplog.records
        if rec.name == "rastreio" and "consulta_lote" in rec.getMessage()
    ]
    assert logs
    log = logs[-1]
    assert log["request_id"] == "req_log_lote"
    assert log["rota"] == "/v1/rastreio"
    assert log["status_http"] == 200
    assert log["duration_ms"] >= 0
    assert log["fila_ms"] >= 0
    assert log["cache"] is False
    assert len(log["resultados"]) == 3
    por_codigo = {item["codigo"]: item for item in log["resultados"]}
    assert por_codigo["AA000000000BR"]["ok"] is True
    assert por_codigo["JN267527695BR"] == {
        "codigo": "JN267527695BR",
        "ok": False,
        "erro": "periodo_invalido",
        "cache": None,
    }
    assert "segredo_super_secreto" not in caplog.text
    assert "cf-turnstile-response" not in caplog.text


async def test_logs_origem_429_do_portal(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.INFO, logger="rastreio")

    class _Adaptador429:
        async def buscar(self, codigos, *, reservar_envio):
            reservar_envio()
            raise RateLimitPortalError()

    servico = ServicoRastreio(adaptador=_Adaptador429(), settings=Settings())
    app = criar_app(servico)
    async with _cliente(app) as client:
        r = await client.get("/v1/rastreio/AA000000000BR")
    assert r.status_code == 429

    logs = [
        json.loads(rec.getMessage())
        for rec in caplog.records
        if rec.name == "rastreio" and "consulta_individual" in rec.getMessage()
    ]
    assert logs
    log = logs[-1]
    assert log["status_http"] == 429
    assert log["erro"] == "rate_limit"
    assert log["origem_429"] == "portal_429"
    assert log["resultado"]["ok"] is False
    assert log["resultado"]["erro"] == "rate_limit"

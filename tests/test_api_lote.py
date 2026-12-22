"""Testes ASGI do POST /v1/rastreio (lote deduplicado e resultado parcial)."""

from __future__ import annotations

import copy
import json
import logging
from datetime import datetime, timezone
from pathlib import Path

import httpx
import pytest

from app.config import Settings
from app.exceptions import MENSAGEM_LOTE_INVALIDO, MENSAGENS
from app.main import criar_app
from app.service import ServicoRastreio
from app.worker.parser import parse_resultado_single

FIXTURES = Path(__file__).parent / "fixtures"
TEMPLATE_SINGLE = json.loads((FIXTURES / "single_transito.json").read_text(encoding="utf-8"))
TEMPLATE_ITEM = json.loads((FIXTURES / "multi_misto.json").read_text(encoding="utf-8"))[
    "transito"
][0]
T0 = datetime(2026, 12, 22, 12, 0, 0, tzinfo=timezone.utc)


class RelogioFalso:
    def __init__(self) -> None:
        self.agora = T0

    def __call__(self) -> datetime:
        return self.agora


def _single_para(codigo: str) -> dict:
    obj = copy.deepcopy(TEMPLATE_SINGLE)
    obj["codObjeto"] = codigo
    return obj


def _item_para(codigo: str) -> dict:
    item = copy.deepcopy(TEMPLATE_ITEM)
    item["cod_objeto_"] = codigo
    item["cod_objeto"] = codigo
    item["objeto"] = _single_para(codigo)
    return item


class AdaptadorLoteFake:
    def __init__(self, *, periodo_invalidos=()) -> None:
        self.periodo_invalidos = set(periodo_invalidos)
        self.chamadas: list[list[str]] = []

    async def buscar(self, codigos, *, reservar_envio):
        lista = list(codigos)
        self.chamadas.append(lista)
        reservar_envio()
        if len(lista) == 1:
            codigo = lista[0]
            if codigo in self.periodo_invalidos:
                return {"erro": True, "mensagem": "Período inválido"}
            return _single_para(codigo)
        transito, sem_rastro = [], []
        for codigo in lista:
            if codigo in self.periodo_invalidos:
                sem_rastro.append({"codigo": codigo, "mensagem": "SRO-012: Período inválido"})
            else:
                transito.append(_item_para(codigo))
        return {"transito": transito, "entregue": [], "semRastro": sem_rastro}


def _montar(adaptador, *, settings: Settings | None = None):
    servico = ServicoRastreio(
        adaptador=adaptador,
        settings=settings or Settings(),
        relogio=RelogioFalso(),
    )
    return servico, criar_app(servico)


def _cliente(app):
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://teste")


async def test_lote_misto_dedupe_ordem_e_cache() -> None:
    adaptador = AdaptadorLoteFake(periodo_invalidos={"BB000000000BR"})
    servico, app = _montar(adaptador)
    payload = {
        "codigos": [
            " aa000000000br ",
            "BB000000000BR",
            "AA000000000BR",
            "cc000000000br",
        ]
    }
    async with _cliente(app) as client:
        r = await client.post("/v1/rastreio", json=payload)
        assert r.status_code == 200
        corpo = r.json()
        assert corpo["total"] == 3
        assert corpo["sucesso"] == 2
        assert corpo["falha"] == 1
        assert [item["codigo"] for item in corpo["resultados"]] == [
            "AA000000000BR",
            "BB000000000BR",
            "CC000000000BR",
        ]
        assert corpo["resultados"][0]["ok"] is True
        assert corpo["resultados"][0]["rastreio"]["codigo"] == "AA000000000BR"
        assert corpo["resultados"][0]["rastreio"]["cache"] is False
        assert corpo["resultados"][0]["erro"] is None
        assert corpo["resultados"][0]["mensagem"] is None
        assert corpo["resultados"][1] == {
            "codigo": "BB000000000BR",
            "ok": False,
            "rastreio": None,
            "erro": "periodo_invalido",
            "mensagem": MENSAGENS["periodo_invalido"],
        }
        assert adaptador.chamadas == [["AA000000000BR", "BB000000000BR", "CC000000000BR"]]
        assert servico.controle.usadas_na_janela == 1

        # segunda vez: tudo em cache (nenhum novo envio ao adaptador)
        r2 = await client.post("/v1/rastreio", json=payload)
        assert r2.status_code == 200
        corpo2 = r2.json()
        assert corpo2["total"] == 3 and corpo2["sucesso"] == 2 and corpo2["falha"] == 1
        assert corpo2["resultados"][0]["rastreio"]["cache"] is True
        assert corpo2["resultados"][2]["rastreio"]["cache"] is True
        assert corpo2["resultados"][1]["ok"] is False
        assert adaptador.chamadas == [["AA000000000BR", "BB000000000BR", "CC000000000BR"]]
        assert servico.controle.usadas_na_janela == 1


async def test_lote_com_uma_pendencia_chama_rota_individual_e_zero_nao_chama() -> None:
    adaptador = AdaptadorLoteFake()
    servico, app = _montar(adaptador)
    obj_aa = parse_resultado_single(_single_para("AA000000000BR"), consultado_em="2026-12-22T09:00:00-03:00")
    servico.cache.armazenar("AA000000000BR", obj_aa)
    servico.cache.armazenar_negativo("BB000000000BR")

    async with _cliente(app) as client:
        r = await client.post(
            "/v1/rastreio",
            json={"codigos": ["AA000000000BR", "BB000000000BR", "CC000000000BR"]},
        )
        assert r.status_code == 200
        corpo = r.json()
        assert [item["ok"] for item in corpo["resultados"]] == [True, False, True]
        assert corpo["resultados"][0]["rastreio"]["cache"] is True
        assert adaptador.chamadas == [["CC000000000BR"]]
        assert servico.controle.usadas_na_janela == 1

        # agora CC também entra no cache => próxima consulta não chama o adaptador
        r2 = await client.post(
            "/v1/rastreio",
            json={"codigos": ["AA000000000BR", "BB000000000BR", "CC000000000BR"]},
        )
        assert r2.status_code == 200
        assert adaptador.chamadas == [["CC000000000BR"]]
        assert servico.controle.usadas_na_janela == 1


async def test_21_entradas_com_20_unicos_e_aceito() -> None:
    codigos = [f"AA{i:09d}BR" for i in range(1, 21)]
    adaptador = AdaptadorLoteFake()
    servico, app = _montar(adaptador)

    async with _cliente(app) as client:
        r = await client.post(
            "/v1/rastreio", json={"codigos": codigos + [f" {codigos[0].lower()} "]}
        )
    assert r.status_code == 200
    corpo = r.json()
    assert corpo["total"] == 20
    assert corpo["sucesso"] == 20
    assert corpo["falha"] == 0
    assert adaptador.chamadas == [codigos]
    assert servico.controle.usadas_na_janela == 1


@pytest.mark.parametrize(
    ("codigos", "detalhes_esperados"),
    [
        ([], {"recebidos": 0, "unicos": 0, "minimo": 2, "maximo": 20}),
        (["AA123456789BR"], {"recebidos": 1, "unicos": 1, "minimo": 2, "maximo": 20}),
        (
            ["JN123456789BR", "jn123456789br"],
            {"recebidos": 2, "unicos": 1, "minimo": 2, "maximo": 20},
        ),
        (
            [f"AA{i:09d}BR" for i in range(21)],
            {"recebidos": 21, "unicos": 21, "minimo": 2, "maximo": 20},
        ),
    ],
)
async def test_lote_invalido_por_contagem_retorna_422(codigos, detalhes_esperados) -> None:
    adaptador = AdaptadorLoteFake()
    _, app = _montar(adaptador)
    async with _cliente(app) as client:
        r = await client.post("/v1/rastreio", json={"codigos": codigos})
    assert r.status_code == 422
    corpo = r.json()
    assert corpo["erro"] == "codigo_invalido"
    assert corpo["mensagem"] == MENSAGEM_LOTE_INVALIDO
    assert corpo["detalhes"] == detalhes_esperados
    assert adaptador.chamadas == []


async def test_codigo_malformado_no_meio_rejeita_lote_inteiro() -> None:
    adaptador = AdaptadorLoteFake()
    _, app = _montar(adaptador)
    validos = [f"AA{i:09d}BR" for i in range(1, 20)]
    codigos = validos[:10] + ["12345"] + validos[10:]
    async with _cliente(app) as client:
        r = await client.post("/v1/rastreio", json={"codigos": codigos})
    assert r.status_code == 422
    corpo = r.json()
    assert corpo["erro"] == "codigo_invalido"
    assert corpo["detalhes"] == {"codigos_invalidos": ["12345"]}
    assert corpo["mensagem"].startswith("Código SRO inválido")
    assert adaptador.chamadas == []


async def test_lote_401_antes_de_validar_ou_consultar_cache() -> None:
    adaptador = AdaptadorLoteFake()
    _, app = _montar(adaptador, settings=Settings(api_token="segredo"))
    async with _cliente(app) as client:
        r = await client.post("/v1/rastreio", json={"codigos": []})
        assert r.status_code == 401
        assert r.json()["erro"] == "nao_autorizado"

        r2 = await client.post(
            "/v1/rastreio",
            json={"codigos": ["AA000000000BR", "BB000000000BR"]},
            headers={"Authorization": "Bearer errado"},
        )
        assert r2.status_code == 401

        r3 = await client.post(
            "/v1/rastreio",
            json={"codigos": ["AA000000000BR", "BB000000000BR"]},
            headers={"Authorization": "Bearer segredo"},
        )
        assert r3.status_code == 200
    assert len(adaptador.chamadas) == 1


async def test_logs_do_lote(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.INFO, logger="rastreio")
    adaptador = AdaptadorLoteFake()
    _, app = _montar(adaptador)
    async with _cliente(app) as client:
        await client.post(
            "/v1/rastreio",
            json={"codigos": ["AA000000000BR", "BB000000000BR"]},
            headers={"X-Request-ID": "req_lote_1"},
        )
    logs = [
        json.loads(rec.getMessage())
        for rec in caplog.records
        if rec.name == "rastreio" and "consulta_lote" in rec.getMessage()
    ]
    assert logs
    log = logs[-1]
    assert log["request_id"] == "req_lote_1"
    assert log["status_http"] == 200
    assert log["codigos_qtd"] == 2
    assert log["cache_hits"] == 0
    assert log["portal_post"] == 1
    assert log["erro"] is None

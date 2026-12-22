"""Testes dos contratos Pydantic."""

from __future__ import annotations

from app.schemas import (
    ErroResponse,
    EventoRastreio,
    HealthStatus,
    ItemLoteResultado,
    LoteRastreio,
    LoteRequest,
    ObjetoRastreio,
    PacingStatus,
)


def _evento() -> EventoRastreio:
    return EventoRastreio(
        data="07/12/2026",
        hora="10:36",
        codigo="PO",
        tipo="09",
        descricao="Objeto postado",
    )


def test_objeto_chaves_exatas_e_nulos_explicitos() -> None:
    obj = ObjetoRastreio(
        codigo="JN123456789BR",
        tipo="MALA DIRETA",
        categoria="MALA D BÁSICA",
        situacao="T",
        atrasado=False,
        consultado_em="2026-12-22T13:36:48-03:00",
        cache=False,
        eventos=[_evento()],
    )

    dados = obj.model_dump()
    assert list(dados) == [
        "codigo",
        "tipo",
        "categoria",
        "situacao",
        "atrasado",
        "previsao_entrega",
        "consultado_em",
        "cache",
        "eventos",
    ]
    assert dados["previsao_entrega"] is None
    assert "previsao_entrega" in obj.model_dump_json()


def test_evento_chaves_exatas_e_nulos_explicitos() -> None:
    ev = _evento()
    dados = ev.model_dump()
    assert list(dados) == [
        "data",
        "hora",
        "codigo",
        "tipo",
        "descricao",
        "detalhe",
        "local",
        "uf",
        "unidade",
    ]
    assert dados["detalhe"] is None
    assert dados["local"] is None
    assert dados["uf"] is None
    assert dados["unidade"] is None


def test_situacao_string_aberta() -> None:
    obj = ObjetoRastreio(
        codigo="JN123456789BR",
        tipo="t",
        categoria="c",
        situacao="Z9",
        atrasado=False,
        consultado_em="2026-12-22T13:36:48-03:00",
        eventos=[],
    )
    assert obj.situacao == "Z9"


def test_erro_response_chaves_exatas() -> None:
    erro = ErroResponse(erro="nao_autorizado", mensagem="m", request_id="req_1")
    dados = erro.model_dump()
    assert list(dados) == ["erro", "mensagem", "detalhes", "request_id"]
    assert dados["detalhes"] is None
    assert "detalhes" in erro.model_dump_json()


def test_lote_e_health_schemas() -> None:
    req = LoteRequest(codigos=["AA123456789BR", "BB123456789BR"])
    assert req.codigos == ["AA123456789BR", "BB123456789BR"]

    item = ItemLoteResultado(codigo="AA123456789BR", ok=False, erro="periodo_invalido", mensagem="m")
    lote = LoteRastreio(total=1, sucesso=0, falha=1, consultado_em="x", resultados=[item])
    assert lote.model_dump()["resultados"][0]["rastreio"] is None

    health = HealthStatus(
        status="ok",
        versao="0.1.0",
        chrome_conectado=True,
        sessao_portal_pronta=True,
        fila_aguardando=0,
        pacing=PacingStatus(limite=8, janela_minutos=10, usadas_na_janela=0, restantes_na_janela=8),
    )
    assert health.pacing.restantes_na_janela == 8

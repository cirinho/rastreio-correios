"""Testes do parser individual com fixtures reais e casos malformados."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.exceptions import PeriodoInvalidoError, PortalIndisponivelError
from app.worker.parser import parse_resultado_single

FIXTURES = Path(__file__).parent / "fixtures"
AGORA = "2026-12-22T13:36:48-03:00"


def _carregar(nome: str):
    return json.loads((FIXTURES / nome).read_text(encoding="utf-8"))


def test_normaliza_single_transito() -> None:
    obj = parse_resultado_single(_carregar("single_transito.json"), consultado_em=AGORA)

    assert obj.codigo == "AA000000000BR"
    assert obj.tipo == "ETIQUETA LOGICA SEDEX"
    assert obj.categoria == "SEDEX"
    assert obj.situacao == "T"
    assert obj.atrasado is True
    assert obj.previsao_entrega is None
    assert obj.consultado_em == AGORA
    assert obj.cache is False
    assert len(obj.eventos) == 1

    ev = obj.eventos[0]
    assert ev.data == "10/12/2026"
    assert ev.hora == "21:02"
    assert ev.codigo == "EST"
    assert ev.tipo == "01"
    assert ev.descricao == "Favor desconsiderar a informação anterior"
    assert ev.detalhe == "Gentileza aguardar a próxima atualização"
    assert ev.local is None
    assert ev.uf == "BR"
    assert ev.unidade == "Unidade Administrativa"


def test_normaliza_single_entregue_e_ordena_eventos() -> None:
    obj = parse_resultado_single(_carregar("single_entregue.json"), consultado_em=AGORA)

    assert obj.situacao == "E"
    assert obj.atrasado is False
    assert obj.previsao_entrega == "22/12/2026"
    # fixture tem o evento antigo primeiro; o parser ordena do mais recente ao mais antigo
    assert [ev.data for ev in obj.eventos] == ["08/12/2026", "07/12/2026"]
    assert obj.eventos[0].descricao == "Objeto entregue ao destinatário"
    assert obj.eventos[0].detalhe is None
    assert obj.eventos[0].local == "Salvador"
    assert obj.eventos[0].uf == "BA"
    assert obj.eventos[0].unidade == "Unidade de Distribuição"
    assert obj.eventos[1].detalhe == "Sujeito a encaminhamento no próximo dia útil"


def test_periodo_invalido_vira_erro_de_negocio() -> None:
    with pytest.raises(PeriodoInvalidoError) as exc:
        parse_resultado_single(_carregar("single_periodo_invalido.json"), consultado_em=AGORA)
    assert exc.value.status_code == 404


def test_periodo_invalido_aceita_prefixo_sro() -> None:
    with pytest.raises(PeriodoInvalidoError):
        parse_resultado_single(
            {"erro": True, "mensagem": "SRO-012: Período inválido"}, consultado_em=AGORA
        )


@pytest.mark.parametrize(
    "payload",
    [
        b"",
        b"<html>portal fora</html>",
        "{json truncado",
        '{"erro": true, "mensagem": "Outro erro qualquer"}',
        {"codObjeto": "AA000000000BR"},
        [],
        None,
        {
            "codObjeto": "AA000000000BR",
            "tipoPostal": {"descricao": "x", "categoria": "y"},
            "situacao": "T",
            "eventos": [{"foo": "bar"}],
        },
    ],
)
def test_formato_inesperado_vira_falha_tecnica(payload) -> None:
    with pytest.raises(PortalIndisponivelError) as exc:
        parse_resultado_single(payload, consultado_em=AGORA)
    assert exc.value.status_code == 502


def test_aceita_json_como_texto() -> None:
    texto = (FIXTURES / "single_transito.json").read_text(encoding="utf-8")
    obj = parse_resultado_single(texto, consultado_em=AGORA)
    assert obj.codigo == "AA000000000BR"

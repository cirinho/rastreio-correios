"""Testes do parser de lote (rastroMulti.php) com fixture mista."""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from app.exceptions import PeriodoInvalidoError, PortalIndisponivelError
from app.worker.parser import parse_resultado_multi, parse_resultado_single

FIXTURES = Path(__file__).parent / "fixtures"
AGORA = "2026-12-22T13:36:48-03:00"


def _carregar(nome: str):
    return json.loads((FIXTURES / nome).read_text(encoding="utf-8"))


def test_parseia_tres_grupos_e_indexa_por_codigo() -> None:
    payload = _carregar("multi_misto.json")
    resultados = parse_resultado_multi(payload, consultado_em=AGORA)

    assert set(resultados) == {
        "JN699732892BR",
        "AA000000000BR",
        "JN123456789BR",
        "JN267527695BR",
        "RE197646027BR",
    }

    # transito: mesmo contrato do parser individual
    item = payload["transito"][0]
    esperado = parse_resultado_single(item["objeto"], consultado_em=AGORA).model_dump()
    assert resultados["JN699732892BR"].objeto is not None
    assert resultados["JN699732892BR"].objeto.model_dump() == esperado
    assert resultados["JN699732892BR"].periodo_invalido is False

    # entregue: também normalizado pelo contrato individual
    entregue_payload = payload["entregue"][0]["objeto"]
    esperado_ent = parse_resultado_single(entregue_payload, consultado_em=AGORA).model_dump()
    ent = resultados["JN123456789BR"].objeto
    assert ent is not None
    assert ent.model_dump() == esperado_ent
    assert ent.situacao == "E"

    # semRastro: período inválido só para o próprio código
    for codigo in ("JN267527695BR", "RE197646027BR"):
        r = resultados[codigo]
        assert r.periodo_invalido is True
        assert r.objeto is None


def test_independente_da_ordem_dos_grupos_e_itens() -> None:
    original = _carregar("multi_misto.json")
    base = parse_resultado_multi(original, consultado_em=AGORA)

    embaralhado = {
        "semRastro": list(reversed(original["semRastro"])),
        "entregue": list(reversed(original["entregue"])),
        "transito": list(reversed(original["transito"])),
    }
    outro = parse_resultado_multi(embaralhado, consultado_em=AGORA)

    assert set(outro) == set(base)
    for codigo in base:
        assert outro[codigo] == base[codigo]


def test_sem_rastro_apenas_para_codigo_afetado_nao_afeta_os_validos() -> None:
    payload = copy.deepcopy(_carregar("multi_misto.json"))
    resultados = parse_resultado_multi(payload, consultado_em=AGORA)

    assert resultados["AA000000000BR"].objeto is not None
    assert resultados["JN267527695BR"].periodo_invalido is True


@pytest.mark.parametrize(
    "payload",
    [
        {"transito": "nao-e-lista"},
        {"semRastro": [{"codigo": "AA000000000BR", "mensagem": "Outro erro"}]},
        {"transito": [{"objeto": {"incompleto": True}}]},
        {"entregue": [{"sem_objeto": 1}]},
        "html quebrado",
        [],
    ],
)
def test_payload_malformado_vira_falha_tecnica(payload) -> None:
    with pytest.raises(PortalIndisponivelError):
        parse_resultado_multi(payload, consultado_em=AGORA)


def test_erro_de_periodo_no_topo_vira_periodo_invalido() -> None:
    with pytest.raises(PeriodoInvalidoError):
        parse_resultado_multi(
            {"erro": True, "mensagem": "Período inválido"}, consultado_em=AGORA
        )


def test_erro_generico_no_topo_vira_falha_tecnica() -> None:
    with pytest.raises(PortalIndisponivelError):
        parse_resultado_multi({"erro": True, "mensagem": "Outro erro"}, consultado_em=AGORA)

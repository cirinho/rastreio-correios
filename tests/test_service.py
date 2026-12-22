"""Testes do cache TTL com relógio falso."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from app.schemas import EventoRastreio, ObjetoRastreio
from app.service import CacheRastreio

T0 = datetime(2026, 12, 22, 12, 0, 0, tzinfo=timezone.utc)


class RelogioFalso:
    def __init__(self, inicio: datetime) -> None:
        self.agora = inicio

    def __call__(self) -> datetime:
        return self.agora

    def avancar(self, **kwargs) -> None:
        self.agora += timedelta(**kwargs)


def _objeto(descricao: str = "Objeto postado") -> ObjetoRastreio:
    return ObjetoRastreio(
        codigo="JN123456789BR",
        tipo="MALA DIRETA",
        categoria="MALA D BÁSICA",
        situacao="T",
        atrasado=False,
        consultado_em="2026-12-22T09:00:00-03:00",
        cache=False,
        eventos=[
            EventoRastreio(
                data="22/12/2026",
                hora="09:00",
                codigo="PO",
                tipo="01",
                descricao=descricao,
            )
        ],
    )


def test_ttl_positivo_60_min() -> None:
    rel = RelogioFalso(T0)
    cache = CacheRastreio(ttl_min=60, ttl_neg_min=15, relogio=rel)
    cache.armazenar("jn123456789br", _objeto())

    rel.avancar(minutes=59, seconds=59)
    r = cache.obter(" JN123456789BR ")
    assert r.estado == "positivo"
    assert r.objeto is not None
    assert r.objeto.cache is True
    assert r.objeto.consultado_em == "2026-12-22T09:00:00-03:00"

    rel.avancar(seconds=1)  # exatamente no vencimento
    assert cache.obter("JN123456789BR").estado == "miss"
    assert len(cache) == 0


def test_ttl_positivo_30_min_quando_saiu_para_entrega() -> None:
    rel = RelogioFalso(T0)
    cache = CacheRastreio(ttl_min=60, ttl_neg_min=15, relogio=rel)
    cache.armazenar("JN123456789BR", _objeto("Objeto saiu para entrega ao destinatário"))

    rel.avancar(minutes=29, seconds=59)
    assert cache.obter("JN123456789BR").estado == "positivo"

    rel.avancar(seconds=1)
    assert cache.obter("JN123456789BR").estado == "miss"


def test_ttl_negativo_15_min() -> None:
    rel = RelogioFalso(T0)
    cache = CacheRastreio(ttl_min=60, ttl_neg_min=15, relogio=rel)
    cache.armazenar_negativo("AA000000000BR")

    rel.avancar(minutes=14, seconds=59)
    r = cache.obter("AA000000000BR")
    assert r.estado == "negativo"
    assert r.objeto is None

    rel.avancar(seconds=1)
    assert cache.obter("AA000000000BR").estado == "miss"


def test_nao_polui_objeto_armazenado() -> None:
    rel = RelogioFalso(T0)
    cache = CacheRastreio(relogio=rel)
    original = _objeto()
    cache.armazenar("JN123456789BR", original)

    assert original.cache is False
    primeiro = cache.obter("JN123456789BR").objeto
    segundo = cache.obter("JN123456789BR").objeto
    assert primeiro is not None and primeiro.cache is True
    assert segundo is not None and segundo.cache is True
    assert primeiro is not original


def test_miss_nao_cria_entrada() -> None:
    cache = CacheRastreio(relogio=RelogioFalso(T0))
    assert cache.obter("AA000000000BR").estado == "miss"
    assert len(cache) == 0


def test_ttl_30_min_quando_codigo_oec() -> None:
    rel = RelogioFalso(T0)
    cache = CacheRastreio(ttl_min=60, ttl_neg_min=15, relogio=rel)
    obj = _objeto()
    obj.eventos[0] = obj.eventos[0].model_copy(update={"codigo": "OEC", "descricao": "Outro texto"})
    cache.armazenar("JN123456789BR", obj)

    rel.avancar(minutes=29, seconds=59)
    assert cache.obter("JN123456789BR").estado == "positivo"
    rel.avancar(seconds=1)
    assert cache.obter("JN123456789BR").estado == "miss"

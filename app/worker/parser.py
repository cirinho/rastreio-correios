"""Interpretação dos payloads brutos do portal (camada anticorrupção).

Somente este módulo conhece os nomes de campos do portal (`codObjeto`,
`dtHrCriado`, `unidade.endereco` etc.). O restante da aplicação manipula
apenas `ObjetoRastreio` / `EventoRastreio`.
"""

from __future__ import annotations

import json
import unicodedata
from datetime import datetime
from typing import Any

from app.exceptions import PeriodoInvalidoError, PortalIndisponivelError
from app.schemas import EventoRastreio, ObjetoRastreio


def _sem_acento(texto: str) -> str:
    return "".join(
        c for c in unicodedata.normalize("NFKD", texto) if not unicodedata.combining(c)
    )


def _eh_periodo_invalido(mensagem: str) -> bool:
    return "periodo invalido" in _sem_acento(mensagem).lower()


def _decodificar(payload: Any) -> dict[str, Any]:
    if isinstance(payload, (bytes, bytearray)):
        try:
            payload = payload.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise PortalIndisponivelError() from exc
    if isinstance(payload, str):
        try:
            payload = json.loads(payload)
        except (json.JSONDecodeError, ValueError) as exc:
            raise PortalIndisponivelError() from exc
    if not isinstance(payload, dict):
        raise PortalIndisponivelError()
    return payload


def _texto_ou_none(valor: Any) -> str | None:
    if valor is None:
        return None
    texto = str(valor).strip()
    return texto or None


def _data_hora(valor: Any) -> datetime:
    """Converte `dtHrCriado` ({date: 'YYYY-MM-DD HH:MM:SS.ffffff'}) em datetime."""

    if isinstance(valor, dict):
        bruto = valor.get("date")
    else:
        bruto = valor
    if not isinstance(bruto, str) or not bruto.strip():
        raise ValueError("dtHrCriado ausente")
    bruto = bruto.strip()
    for formato in ("%Y-%m-%d %H:%M:%S.%f", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(bruto, formato)
        except ValueError:
            continue
    return datetime.fromisoformat(bruto)


def _parse_evento(bruto: Any) -> tuple[datetime, EventoRastreio]:
    if not isinstance(bruto, dict):
        raise TypeError("evento deve ser objeto")
    data_hora = _data_hora(bruto["dtHrCriado"])
    unidade = bruto.get("unidade") or {}
    endereco = unidade.get("endereco") or {}

    evento = EventoRastreio(
        data=data_hora.strftime("%d/%m/%Y"),
        hora=data_hora.strftime("%H:%M"),
        codigo=str(bruto["codigo"]).strip(),
        tipo=str(bruto["tipo"]).strip(),
        descricao=str(bruto["descricao"]).strip(),
        detalhe=_texto_ou_none(bruto.get("detalhe")),
        local=_texto_ou_none(endereco.get("cidade")),
        uf=_texto_ou_none(endereco.get("uf")),
        unidade=_texto_ou_none(unidade.get("nome")) or _texto_ou_none(unidade.get("tipo")),
    )
    return data_hora, evento


def parse_resultado_single(payload: Any, *, consultado_em: str) -> ObjetoRastreio:
    """Normaliza a resposta de `resultado.php` (1 objeto) em `ObjetoRastreio`.

    - `{"erro": true, "mensagem": "Período inválido"}` -> `PeriodoInvalidoError`
    - qualquer estrutura inesperada -> `PortalIndisponivelError` (falha técnica)
    """

    dados = _decodificar(payload)

    if dados.get("erro") is True:
        mensagem = dados.get("mensagem")
        if isinstance(mensagem, str) and _eh_periodo_invalido(mensagem):
            raise PeriodoInvalidoError()
        raise PortalIndisponivelError()

    try:
        tipo_postal = dados["tipoPostal"]
        if not isinstance(tipo_postal, dict):
            raise TypeError("tipoPostal inválido")
        eventos_brutos = dados.get("eventos")
        if not isinstance(eventos_brutos, list):
            raise TypeError("eventos inválido")

        pares = [_parse_evento(ev) for ev in eventos_brutos]
        # eventos[] do mais recente para o mais antigo
        pares.sort(key=lambda par: par[0], reverse=True)

        return ObjetoRastreio(
            codigo=str(dados["codObjeto"]).strip().upper(),
            tipo=str(tipo_postal["descricao"]),
            categoria=str(tipo_postal["categoria"]),
            situacao=str(dados["situacao"]),
            atrasado=bool(dados.get("atrasado", False)),
            previsao_entrega=_texto_ou_none(dados.get("dtPrevista")),
            consultado_em=consultado_em,
            cache=False,
            eventos=[evento for _, evento in pares],
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise PortalIndisponivelError() from exc

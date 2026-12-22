"""Testes offline do adaptador Chrome/CDP com dublê de transporte CDP."""

from __future__ import annotations

import asyncio
import json
import os
import re
from pathlib import Path
from typing import Any

import pytest

from app.config import Settings
from app.exceptions import (
    DesafioFalhouError,
    PortalIndisponivelError,
    RateLimitError,
    RateLimitPortalError,
)
from app.service import ControleCapacidade, ServicoRastreio
from app.worker.portal import AdaptadorPortalCDP

FIXTURES = Path(__file__).parent / "fixtures"
_RE_FILL = re.compile(r'el\.value = ("(?:[^"\\]|\\.)*")')


class FakeTransporteCDP:
    """Dublê do transporte CDP com página index simulada e respostas roteirizadas."""

    def __init__(
        self,
        respostas: list[tuple[int, Any]],
        *,
        token_nunca: bool = False,
        falha_rede: bool = False,
    ) -> None:
        self.respostas = list(respostas)
        self.token_nunca = token_nunca
        self.falha_rede = falha_rede
        self.eventos: list[dict[str, Any]] = []
        self.comandos: list[tuple[str, dict[str, Any]]] = []
        self._cond = asyncio.Condition()
        self._seq_token = 0
        self._token = "" if token_nunca else self._gerar_token()
        self._caminho = "/app/index.php"
        self._corpos: dict[str, Any] = {}
        self.ultimo_objeto = ""
        self.ultimo_endpoint = ""
        self.cliques = 0
        self.navegacoes = 0
        self.tokens_usados: list[str] = []

    def _gerar_token(self) -> str:
        self._seq_token += 1
        if self.token_nunca:
            return ""
        return f"tok-{self._seq_token}"

    def _novo_evento(self, metodo: str, params: dict[str, Any]) -> None:
        self.eventos.append({"metodo": metodo, "params": params})

    def marcar_eventos(self) -> int:
        return len(self.eventos)

    async def aguardar_evento(
        self, metodo: str, *, desde: int, timeout: float
    ) -> tuple[int, dict[str, Any]]:
        loop = asyncio.get_running_loop()
        limite = loop.time() + timeout
        async with self._cond:
            while True:
                for indice in range(desde, len(self.eventos)):
                    evento = self.eventos[indice]
                    if evento["metodo"] == metodo:
                        return indice, evento["params"]
                resta = limite - loop.time()
                if resta <= 0:
                    raise TimeoutError(f"sem evento {metodo}")
                try:
                    await asyncio.wait_for(self._cond.wait(), timeout=resta)
                except TimeoutError as exc:
                    raise TimeoutError(f"sem evento {metodo}") from exc

    async def _clicar(self) -> None:
        self.cliques += 1
        codigos = self.ultimo_objeto.split()
        endpoint = "resultado.php" if len(codigos) == 1 else "rastroMulti.php"
        self.ultimo_endpoint = endpoint
        assert self.respostas, "roteiro de respostas do fake esgotado"
        status, corpo = self.respostas.pop(0)
        request_id = f"r{self.cliques}"
        self._corpos[request_id] = corpo
        self.tokens_usados.append(self._token)
        self._novo_evento(
            "Network.responseReceived",
            {
                "requestId": request_id,
                "response": {
                    "url": f"https://rastreamento.correios.com.br/app/{endpoint}",
                    "status": status,
                },
                "type": "Fetch",
            },
        )
        if self.falha_rede:
            self._novo_evento("Network.loadingFailed", {"requestId": request_id})
        else:
            self._novo_evento("Network.loadingFinished", {"requestId": request_id})
        self._token = self._gerar_token()  # renovarTurnstile() do portal
        async with self._cond:
            self._cond.notify_all()

    async def enviar(self, metodo: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        params = dict(params or {})
        self.comandos.append((metodo, params))

        if metodo == "Page.navigate":
            self.navegacoes += 1
            self._caminho = "/app/index.php"
            self._token = self._gerar_token()
            self.ultimo_objeto = ""
            return {"frameId": "frame-1"}

        if metodo == "Network.getResponseBody":
            corpo = self._corpos.get(params.get("requestId", ""), {})
            return {"body": json.dumps(corpo), "base64Encoded": False}

        if metodo == "Runtime.evaluate":
            expressao = params.get("expression", "")
            if "cf-turnstile-response" in expressao:
                return {"result": {"value": self._token}}
            if "getBoundingClientRect" in expressao:
                return {"result": {"value": None}}
            achou = _RE_FILL.search(expressao)
            if achou:
                self.ultimo_objeto = json.loads(achou.group(1))
                return {"result": {"value": True}}
            if "b-pesquisar" in expressao and ".click()" in expressao:
                await self._clicar()
                return {"result": {"value": True}}
            if "readyState" in expressao:
                return {
                    "result": {
                        "value": {
                            "ready": True,
                            "caminho": self._caminho,
                            "objeto": True,
                            "botao": True,
                        }
                    }
                }
            return {"result": {"value": None}}

        return {}

    async def fechar(self) -> None:
        return None


def _payload(nome: str):
    return json.loads((FIXTURES / nome).read_text(encoding="utf-8"))


def _adaptador(fake: FakeTransporteCDP) -> AdaptadorPortalCDP:
    return AdaptadorPortalCDP(
        settings=Settings(),
        transporte=fake,
        intervalo_poll=0.001,
        timeout_turnstile=0.05,
    )


async def test_envio_single_e_multi_usando_endpoints_corretos() -> None:
    payload_single = _payload("single_transito.json")
    fake = FakeTransporteCDP([(200, payload_single)])
    ctrl = ControleCapacidade()
    adaptador = _adaptador(fake)

    dados = await adaptador.buscar(["AA000000000BR"], reservar_envio=ctrl.registrar_envio)
    assert dados == payload_single
    assert fake.ultimo_endpoint == "resultado.php"
    assert fake.ultimo_objeto == "AA000000000BR"
    assert ctrl.usadas_na_janela == 1
    # token foi renovado após a consulta
    assert fake._token != fake.tokens_usados[0]

    payload_multi = _payload("multi_misto.json")
    fake2 = FakeTransporteCDP([(200, payload_multi)])
    ctrl2 = ControleCapacidade()
    adaptador2 = _adaptador(fake2)
    dados2 = await adaptador2.buscar(
        ["AA000000000BR", "BB000000000BR"], reservar_envio=ctrl2.registrar_envio
    )
    assert dados2 == payload_multi
    assert fake2.ultimo_endpoint == "rastroMulti.php"
    assert fake2.ultimo_objeto == "AA000000000BR BB000000000BR"
    assert ctrl2.usadas_na_janela == 1


async def test_renovacao_de_token_entre_consultas() -> None:
    fake = FakeTransporteCDP(
        [
            (200, _payload("single_transito.json")),
            (200, {"codObjeto": "BB000000000BR", "eventos": []}),
        ]
    )
    ctrl = ControleCapacidade()
    adaptador = _adaptador(fake)

    await adaptador.buscar(["AA000000000BR"], reservar_envio=ctrl.registrar_envio)
    await adaptador.buscar(["BB000000000BR"], reservar_envio=ctrl.registrar_envio)

    assert fake.cliques == 2
    assert len(set(fake.tokens_usados)) == 2
    assert ctrl.usadas_na_janela == 2


async def test_403_renova_e_repete_uma_unica_vez() -> None:
    fake = FakeTransporteCDP(
        [(403, {"erro": True, "mensagem": "Atualize a página"}), (200, _payload("single_transito.json"))]
    )
    ctrl = ControleCapacidade()
    adaptador = _adaptador(fake)

    dados = await adaptador.buscar(["AA000000000BR"], reservar_envio=ctrl.registrar_envio)

    assert dados["codObjeto"] == "AA000000000BR"
    assert fake.cliques == 2
    assert fake.navegacoes == 1
    assert fake.ultimo_endpoint == "resultado.php"
    assert len(set(fake.tokens_usados)) == 2
    assert ctrl.usadas_na_janela == 2


async def test_403_duplo_encerra_com_portal_indisponivel() -> None:
    fake = FakeTransporteCDP([(403, {"erro": True}), (403, {"erro": True})])
    ctrl = ControleCapacidade()
    adaptador = _adaptador(fake)

    with pytest.raises(PortalIndisponivelError):
        await adaptador.buscar(["AA000000000BR"], reservar_envio=ctrl.registrar_envio)

    assert fake.cliques == 2
    assert fake.navegacoes == 1
    assert ctrl.usadas_na_janela == 2


async def test_429_do_portal_vira_rate_limit_portal() -> None:
    fake = FakeTransporteCDP([(429, {"erro": True, "mensagem": "too many requests"})])
    ctrl = ControleCapacidade()
    adaptador = _adaptador(fake)

    with pytest.raises(RateLimitPortalError) as exc:
        await adaptador.buscar(["AA000000000BR"], reservar_envio=ctrl.registrar_envio)

    assert exc.value.status_code == 429
    assert exc.value.retry_after == 120
    assert exc.value.detalhes == {"origem": "portal_429", "retry_after_segundos": 120}
    assert ctrl.usadas_na_janela == 1


async def test_timeout_do_turnstile_vira_desafio_falhou_sem_consumir_cota() -> None:
    fake = FakeTransporteCDP([], token_nunca=True)
    ctrl = ControleCapacidade()
    adaptador = AdaptadorPortalCDP(
        settings=Settings(),
        transporte=fake,
        intervalo_poll=0.001,
        timeout_turnstile=0.03,
    )

    with pytest.raises(DesafioFalhouError) as exc:
        await adaptador.buscar(["AA000000000BR"], reservar_envio=ctrl.registrar_envio)

    assert exc.value.status_code == 503
    assert exc.value.retry_after == 15
    assert fake.cliques == 0
    assert ctrl.usadas_na_janela == 0


async def test_5xx_do_portal_vira_portal_indisponivel() -> None:
    fake = FakeTransporteCDP([(502, "upstream caiu")])
    ctrl = ControleCapacidade()
    adaptador = _adaptador(fake)

    with pytest.raises(PortalIndisponivelError):
        await adaptador.buscar(["AA000000000BR"], reservar_envio=ctrl.registrar_envio)

    assert ctrl.usadas_na_janela == 1


async def test_servico_aciona_cooldown_quando_portal_responde_429() -> None:
    fake = FakeTransporteCDP([(429, {"erro": True})])
    adaptador = _adaptador(fake)
    servico = ServicoRastreio(adaptador=adaptador, settings=Settings())

    with pytest.raises(RateLimitError) as exc:
        await servico.consultar_individual("AA000000000BR")
    assert exc.value.detalhes["origem"] == "portal_429"

    # próxima consulta (outro código) falha rápido pelo cooldown, sem novo clique
    with pytest.raises(RateLimitError) as exc2:
        await servico.consultar_individual("BB000000000BR")
    assert exc2.value.retry_after >= 1
    assert fake.cliques == 1


async def test_loading_failed_falha_rapido_com_portal_indisponivel() -> None:
    fake = FakeTransporteCDP([(200, {"codObjeto": "AA000000000BR", "eventos": []})], falha_rede=True)
    ctrl = ControleCapacidade()
    adaptador = AdaptadorPortalCDP(
        settings=Settings(), transporte=fake, intervalo_poll=0.001, timeout_resposta=5.0
    )
    import time as _time

    inicio = _time.perf_counter()
    with pytest.raises(PortalIndisponivelError):
        await adaptador.buscar(["AA000000000BR"], reservar_envio=ctrl.registrar_envio)
    assert _time.perf_counter() - inicio < 1.0


async def test_buffer_de_eventos_cdp_tem_limite() -> None:
    from app.worker.cdp import CDPWebSocket, MAX_EVENTOS_CDP

    cdp = CDPWebSocket("ws://local")
    for i in range(MAX_EVENTOS_CDP + 300):
        cdp._armazenar_evento({"metodo": "Network.dataReceived", "params": {"i": i}})

    assert len(cdp._eventos) == MAX_EVENTOS_CDP
    assert cdp.marcar_eventos() == MAX_EVENTOS_CDP + 300
    indice, params = await cdp.aguardar_evento(
        "Network.dataReceived", desde=MAX_EVENTOS_CDP + 250, timeout=0.05
    )
    assert indice == MAX_EVENTOS_CDP + 250
    assert params["i"] == MAX_EVENTOS_CDP + 250


@pytest.mark.skipif(
    not os.getenv("CORREIOS_SMOKE_CODIGO"),
    reason="smoke ao vivo desativado (defina CORREIOS_SMOKE_CODIGO=AA000000000BR com Chrome CDP :9333 e IPv6)",
)
async def test_smoke_ao_vivo_opcional() -> None:
    codigo = os.environ["CORREIOS_SMOKE_CODIGO"]
    adaptador = AdaptadorPortalCDP(settings=Settings(), timeout_turnstile=20)
    ctrl = ControleCapacidade()
    try:
        dados = await adaptador.buscar([codigo], reservar_envio=ctrl.registrar_envio)
    finally:
        await adaptador.fechar()
    assert isinstance(dados, dict)

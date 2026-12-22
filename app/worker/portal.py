"""Adaptadores do portal dos Correios: porta comum, dublê e Chrome/CDP."""

from __future__ import annotations

import asyncio
import base64
import copy
import json
from collections.abc import Callable, Iterable, Sequence
from typing import Any, Protocol, runtime_checkable

from app.config import Settings, get_settings
from app.exceptions import (
    DesafioFalhouError,
    PortalIndisponivelError,
    RateLimitPortalError,
)
from app.worker.cdp import CDPWebSocket, ErroCDP, TransporteCDP, obter_websocket_url

# Sentinela de roteiro: simula HTTP 403 de sessão/CSRF expirada.
SESSAO_EXPIRADA = object()

BASE_URL = "https://rastreamento.correios.com.br"
TIMEOUT_CARREGAMENTO_SEG = 15.0
TIMEOUT_RESPOSTA_SEG = 30.0

_JS_READY = (
    "(() => ({ready: document.readyState === 'complete', "
    "caminho: location.pathname, "
    "objeto: !!document.getElementById('objeto'), "
    "botao: !!document.getElementById('b-pesquisar')}))()"
)
_JS_TOKEN = (
    "(() => { const el = document.querySelector('input[name=\"cf-turnstile-response\"]'); "
    "return el ? el.value : ''; })()"
)
_JS_CLICK = (
    "(() => { const b = document.getElementById('b-pesquisar'); "
    "if (!b) return false; b.click(); return true; })()"
)
_JS_RECT = (
    "(() => { const el = document.querySelector('.cf-turnstile') "
    "|| document.getElementById('captcha'); if (!el) return null; "
    "const r = el.getBoundingClientRect(); "
    "return {x: r.x + r.width / 2, y: r.y + r.height / 2, w: r.width, h: r.height}; })()"
)


@runtime_checkable
class AdaptadorPortal(Protocol):
    """Porta única de consulta ao portal (individual ou lote)."""

    async def buscar(
        self,
        codigos: Sequence[str],
        *,
        reservar_envio: Callable[[], None],
    ) -> Any:
        """Reserva cota e devolve o JSON bruto do portal (ou levanta erro)."""
        ...


class AdaptadorSimulado:
    """Dublê do adaptador para testes offline.

    `roteiro` é uma sequência de passos consumidos um a um:
      - `SESSAO_EXPIRADA`: HTTP 403 de CSRF; renova a sessão e repete uma vez;
      - exceção (`DesafioFalhouError`, `PortalIndisponivelError`, ...): levantada
        antes de qualquer envio;
      - qualquer outro valor: payload bruto de sucesso (devolvido em cópia).
    """

    def __init__(self, roteiro: Iterable[Any]) -> None:
        self._roteiro = list(roteiro)
        self._pos = 0
        self.chamadas = 0
        self.envios = 0
        self.renovacoes = 0

    def _proximo(self) -> Any:
        if self._pos >= len(self._roteiro):
            raise AssertionError("roteiro do adaptador simulado esgotado")
        passo = self._roteiro[self._pos]
        self._pos += 1
        return passo

    async def renovar_sessao(self) -> None:
        """Renovação simulada (reload da página + novo token)."""

        self.renovacoes += 1
        await asyncio.sleep(0)

    async def buscar(
        self,
        codigos: Sequence[str],
        *,
        reservar_envio: Callable[[], None],
    ) -> Any:
        self.chamadas += 1
        tentativas_csrf = 0

        while True:
            passo = self._proximo()
            if isinstance(passo, Exception):
                raise passo
            if passo is SESSAO_EXPIRADA:
                reservar_envio()
                self.envios += 1
                tentativas_csrf += 1
                if tentativas_csrf >= 2:
                    raise PortalIndisponivelError()
                await self.renovar_sessao()
                continue

            reservar_envio()
            self.envios += 1
            return copy.deepcopy(passo)


class AdaptadorPortalCDP:
    """Adaptador real: opera o Chrome headed via CDP (`127.0.0.1:9333`)."""

    def __init__(
        self,
        *,
        settings: Settings | None = None,
        transporte: TransporteCDP | None = None,
        base_url: str = BASE_URL,
        intervalo_poll: float = 0.2,
        timeout_turnstile: float | None = None,
        timeout_resposta: float = TIMEOUT_RESPOSTA_SEG,
    ) -> None:
        self.settings = settings or get_settings()
        self._base_url = base_url.rstrip("/")
        self._transporte = transporte
        self._intervalo_poll = intervalo_poll
        self._timeout_turnstile = float(
            timeout_turnstile
            if timeout_turnstile is not None
            else self.settings.turnstile_timeout_sec
        )
        self._timeout_resposta = timeout_resposta
        self._cliente: TransporteCDP | None = None

    # -- conexão ---------------------------------------------------------
    async def _garantir_cliente(self) -> TransporteCDP:
        if self._cliente is not None:
            return self._cliente

        if self._transporte is not None:
            self._cliente = self._transporte
        else:
            try:
                ws_url = await obter_websocket_url(self.settings.chrome_cdp_url)
            except Exception as exc:
                raise PortalIndisponivelError(status_code=503, retry_after=5) from exc
            cliente = CDPWebSocket(ws_url)
            try:
                await cliente.conectar()
            except Exception as exc:
                raise PortalIndisponivelError(status_code=503, retry_after=5) from exc
            self._cliente = cliente

        try:
            await self._cliente.enviar("Page.enable")
            await self._cliente.enviar("Runtime.enable")
            await self._cliente.enviar("Network.enable")
        except ErroCDP as exc:
            await self._descartar_cliente()
            raise PortalIndisponivelError(status_code=503, retry_after=5) from exc
        return self._cliente

    async def _descartar_cliente(self) -> None:
        cliente, self._cliente = self._cliente, None
        if cliente is not None and cliente is not self._transporte:
            try:
                await cliente.fechar()
            except Exception:
                pass

    async def fechar(self) -> None:
        await self._descartar_cliente()

    # -- operações de página --------------------------------------------
    async def _avaliar(self, cliente: TransporteCDP, expressao: str) -> Any:
        resultado = await cliente.enviar(
            "Runtime.evaluate",
            {"expression": expressao, "returnByValue": True, "awaitPromise": True},
        )
        if resultado.get("exceptionDetails"):
            raise PortalIndisponivelError()
        return (resultado.get("result") or {}).get("value")

    async def _navegar_index(self, cliente: TransporteCDP) -> None:
        await cliente.enviar(
            "Page.navigate", {"url": f"{self._base_url}/app/index.php"}
        )
        await self._aguardar_carregamento(cliente)

    async def _recarregar_index(self, cliente: TransporteCDP) -> None:
        await self._navegar_index(cliente)

    async def _aguardar_carregamento(self, cliente: TransporteCDP) -> None:
        loop = asyncio.get_running_loop()
        limite = loop.time() + TIMEOUT_CARREGAMENTO_SEG
        while True:
            info = await self._avaliar(cliente, _JS_READY)
            if (
                isinstance(info, dict)
                and info.get("ready")
                and str(info.get("caminho", "")).endswith("/app/index.php")
                and info.get("objeto")
                and info.get("botao")
            ):
                return
            if loop.time() >= limite:
                raise PortalIndisponivelError()
            await asyncio.sleep(self._intervalo_poll)

    async def _preparar_index(self, cliente: TransporteCDP) -> None:
        info = await self._avaliar(cliente, _JS_READY)
        if not (
            isinstance(info, dict)
            and info.get("ready")
            and str(info.get("caminho", "")).endswith("/app/index.php")
            and info.get("objeto")
            and info.get("botao")
        ):
            await self._navegar_index(cliente)

    async def _tentar_clique_checkbox(self, cliente: TransporteCDP) -> None:
        """Best-effort: clique no widget Turnstile se ele sair do modo invisível."""

        try:
            retangulo = await self._avaliar(cliente, _JS_RECT)
            if not isinstance(retangulo, dict):
                return
            if float(retangulo.get("w", 0)) <= 0 or float(retangulo.get("h", 0)) <= 0:
                return
            x = float(retangulo["x"])
            y = float(retangulo["y"])
            for tipo in ("mousePressed", "mouseReleased"):
                await cliente.enviar(
                    "Input.dispatchMouseEvent",
                    {"type": tipo, "x": x, "y": y, "button": "left", "clickCount": 1},
                )
        except (ErroCDP, PortalIndisponivelError, KeyError, TypeError, ValueError):
            return

    async def _aguardar_token(
        self, cliente: TransporteCDP, *, diferente_de: str | None
    ) -> str:
        loop = asyncio.get_running_loop()
        inicio = loop.time()
        limite = inicio + self._timeout_turnstile
        tentou_clique = False
        while True:
            valor = await self._avaliar(cliente, _JS_TOKEN)
            if isinstance(valor, str) and valor and valor != diferente_de:
                return valor
            agora = loop.time()
            if agora >= limite:
                raise DesafioFalhouError()
            if not tentou_clique and agora - inicio >= self._timeout_turnstile * 0.5:
                tentou_clique = True
                await self._tentar_clique_checkbox(cliente)
            await asyncio.sleep(self._intervalo_poll)

    async def _preencher_objeto(self, cliente: TransporteCDP, codigos: list[str]) -> None:
        texto = " ".join(codigos)
        expressao = (
            "(() => { const el = document.getElementById('objeto'); "
            "if (!el) return false; "
            f"el.value = {json.dumps(texto)}; "
            "el.dispatchEvent(new Event('input', {bubbles: true})); "
            "el.dispatchEvent(new Event('change', {bubbles: true})); "
            "return true; })()"
        )
        if await self._avaliar(cliente, expressao) is not True:
            raise PortalIndisponivelError()

    async def _clicar_consultar(self, cliente: TransporteCDP) -> None:
        if await self._avaliar(cliente, _JS_CLICK) is not True:
            raise PortalIndisponivelError()

    async def _aguardar_fim_rede(
        self, cliente: TransporteCDP, *, desde: int, timeout: float
    ) -> tuple[int, str, dict[str, Any]]:
        """Espera pelo primeiro `loadingFinished` ou `loadingFailed` a partir de `desde`."""

        tarefas = {
            asyncio.create_task(
                cliente.aguardar_evento("Network.loadingFinished", desde=desde, timeout=timeout)
            ): "Network.loadingFinished",
            asyncio.create_task(
                cliente.aguardar_evento("Network.loadingFailed", desde=desde, timeout=timeout)
            ): "Network.loadingFailed",
        }
        try:
            done, _ = await asyncio.wait(
                list(tarefas), timeout=timeout, return_when=asyncio.FIRST_COMPLETED
            )
            resultados: list[tuple[int, str, dict[str, Any]]] = []
            for tarefa, metodo in tarefas.items():
                if tarefa in done:
                    try:
                        indice, params = tarefa.result()
                    except Exception:
                        continue
                    resultados.append((indice, metodo, params))
            if not resultados:
                raise TimeoutError("sem evento de fim de rede")
            return min(resultados, key=lambda item: item[0])
        finally:
            for tarefa in tarefas:
                if not tarefa.done():
                    tarefa.cancel()
            await asyncio.gather(*tarefas, return_exceptions=True)

    async def _aguardar_resultado(
        self, cliente: TransporteCDP, codigos: list[str], marca: int
    ) -> tuple[int, Any]:
        caminho = "/app/resultado.php" if len(codigos) == 1 else "/app/rastroMulti.php"
        loop = asyncio.get_running_loop()
        limite = loop.time() + self._timeout_resposta
        indice = marca

        while True:
            resta = limite - loop.time()
            if resta <= 0:
                raise PortalIndisponivelError()
            try:
                indice_evento, params = await cliente.aguardar_evento(
                    "Network.responseReceived", desde=indice, timeout=resta
                )
            except TimeoutError as exc:
                raise PortalIndisponivelError() from exc
            url = str((params.get("response") or {}).get("url", ""))
            if url.split("?")[0].endswith(caminho):
                break
            indice = indice_evento + 1

        status = int((params.get("response") or {}).get("status", 0))
        request_id = params.get("requestId")
        if not request_id:
            raise PortalIndisponivelError()

        # Aguarda o corpo terminar (loadingFinished) ou falhar (loadingFailed).
        desde = indice_evento + 1
        while True:
            resta = limite - loop.time()
            if resta <= 0:
                raise PortalIndisponivelError()
            try:
                indice_fim, metodo_fim, params_fim = await self._aguardar_fim_rede(
                    cliente, desde=desde, timeout=resta
                )
            except TimeoutError as exc:
                raise PortalIndisponivelError() from exc
            desde = indice_fim + 1
            if params_fim.get("requestId") != request_id:
                continue
            if metodo_fim == "Network.loadingFailed":
                raise PortalIndisponivelError()
            break

        try:
            corpo = await cliente.enviar(
                "Network.getResponseBody", {"requestId": request_id}
            )
        except ErroCDP as exc:
            raise PortalIndisponivelError() from exc

        texto = corpo.get("body", "")
        if corpo.get("base64Encoded"):
            texto = base64.b64decode(texto).decode("utf-8", errors="replace")
        if status != 200:
            return status, None
        try:
            return status, json.loads(texto)
        except (ValueError, TypeError) as exc:
            raise PortalIndisponivelError() from exc

    # -- consulta --------------------------------------------------------
    async def _executar_busca(
        self,
        cliente: TransporteCDP,
        codigos: list[str],
        reservar_envio: Callable[[], None],
    ) -> Any:
        for tentativa in range(2):
            if tentativa > 0:
                await self._recarregar_index(cliente)
            await self._preparar_index(cliente)
            token_anterior = await self._aguardar_token(cliente, diferente_de=None)
            await self._preencher_objeto(cliente, codigos)
            marca = cliente.marcar_eventos()
            reservar_envio()
            await self._clicar_consultar(cliente)
            status, dados = await self._aguardar_resultado(cliente, codigos, marca)

            if status == 429:
                raise RateLimitPortalError()
            if status == 403:
                if tentativa == 0:
                    continue
                raise PortalIndisponivelError()
            if status != 200:
                raise PortalIndisponivelError()

            try:
                await self._aguardar_token(cliente, diferente_de=token_anterior)
            except DesafioFalhouError:
                await self._recarregar_index(cliente)
            return dados

        raise PortalIndisponivelError()

    async def buscar(
        self,
        codigos: Sequence[str],
        *,
        reservar_envio: Callable[[], None],
    ) -> Any:
        lista = [str(c).strip().upper() for c in codigos]
        if not lista:
            raise ValueError("codigos vazio")
        try:
            cliente = await self._garantir_cliente()
            return await self._executar_busca(cliente, lista, reservar_envio)
        except (DesafioFalhouError, PortalIndisponivelError, RateLimitPortalError):
            raise
        except ErroCDP as exc:
            await self._descartar_cliente()
            raise PortalIndisponivelError() from exc
        except (OSError, ConnectionError) as exc:
            await self._descartar_cliente()
            raise PortalIndisponivelError() from exc

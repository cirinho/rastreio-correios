"""Cliente CDP enxuto (WebSocket) usado pelo adaptador do portal."""

from __future__ import annotations

import asyncio
import json
from collections import deque
from collections.abc import Mapping
from typing import Any, Protocol

import httpx

MAX_EVENTOS_CDP = 2000


class ErroCDP(RuntimeError):
    """Falha de protocolo/conexão CDP."""


class TransporteCDP(Protocol):
    """Transporte de comandos/eventos CDP (injetável em testes)."""

    async def enviar(self, metodo: str, params: Mapping[str, Any] | None = None) -> dict[str, Any]: ...

    def marcar_eventos(self) -> int: ...

    async def aguardar_evento(
        self, metodo: str, *, desde: int, timeout: float
    ) -> tuple[int, dict[str, Any]]: ...

    async def fechar(self) -> None: ...


class CDPWebSocket:
    """Transporte real: fala CDP por WebSocket com uma aba do Chrome."""

    def __init__(self, ws_url: str, *, timeout_padrao: float = 30.0) -> None:
        self._ws_url = ws_url
        self._timeout_padrao = timeout_padrao
        self._ws = None
        self._leitor: asyncio.Task | None = None
        self._prox_id = 0
        self._pendentes: dict[int, asyncio.Future] = {}
        self._eventos: deque[dict[str, Any]] = deque()
        self._primeiro_indice = 0
        self._proximo_indice = 0
        self._cond = asyncio.Condition()
        self._fechado = False

    async def conectar(self) -> None:
        from websockets.asyncio.client import connect

        self._ws = await connect(self._ws_url, max_size=None, open_timeout=10)
        self._leitor = asyncio.create_task(self._ler())

    async def _ler(self) -> None:
        try:
            async for bruto in self._ws:
                mensagem = json.loads(bruto)
                if "id" in mensagem:
                    fut = self._pendentes.pop(mensagem["id"], None)
                    if fut is None or fut.done():
                        continue
                    if "error" in mensagem:
                        fut.set_exception(ErroCDP(f"CDP erro: {mensagem['error']}"))
                    else:
                        fut.set_result(mensagem.get("result") or {})
                else:
                    evento = {
                        "metodo": mensagem.get("method"),
                        "params": mensagem.get("params") or {},
                    }
                    async with self._cond:
                        self._armazenar_evento(evento)
                        self._cond.notify_all()
        except Exception as exc:  # conexão fechada/erro de leitura
            for fut in self._pendentes.values():
                if not fut.done():
                    fut.set_exception(ErroCDP(f"conexão CDP encerrada: {exc}"))
            self._pendentes.clear()
        finally:
            self._fechado = True

    async def enviar(self, metodo: str, params: Mapping[str, Any] | None = None) -> dict[str, Any]:
        if self._ws is None or self._fechado:
            raise ErroCDP("CDP não conectado")
        self._prox_id += 1
        ident = self._prox_id
        fut: asyncio.Future = asyncio.get_running_loop().create_future()
        self._pendentes[ident] = fut
        payload: dict[str, Any] = {"id": ident, "method": metodo}
        if params:
            payload["params"] = dict(params)
        try:
            await self._ws.send(json.dumps(payload))
            return await asyncio.wait_for(fut, timeout=self._timeout_padrao)
        except TimeoutError as exc:
            raise ErroCDP(f"timeout no comando CDP {metodo}") from exc
        finally:
            self._pendentes.pop(ident, None)

    def _armazenar_evento(self, evento: dict[str, Any]) -> None:
        """Guarda o evento em buffer limitado, mantendo índices monotônicos."""

        if len(self._eventos) >= MAX_EVENTOS_CDP:
            self._eventos.popleft()
            self._primeiro_indice += 1
        self._eventos.append(evento)
        self._proximo_indice += 1

    def marcar_eventos(self) -> int:
        return self._proximo_indice

    async def aguardar_evento(
        self, metodo: str, *, desde: int, timeout: float
    ) -> tuple[int, dict[str, Any]]:
        loop = asyncio.get_running_loop()
        limite = loop.time() + timeout
        async with self._cond:
            while True:
                inicio = max(desde, self._primeiro_indice)
                for indice in range(inicio, self._proximo_indice):
                    evento = self._eventos[indice - self._primeiro_indice]
                    if evento["metodo"] == metodo:
                        return indice, evento["params"]
                resta = limite - loop.time()
                if resta <= 0:
                    raise TimeoutError(f"sem evento CDP {metodo} em {timeout}s")
                try:
                    await asyncio.wait_for(self._cond.wait(), timeout=resta)
                except TimeoutError as exc:
                    raise TimeoutError(f"sem evento CDP {metodo} em {timeout}s") from exc

    async def fechar(self) -> None:
        self._fechado = True
        if self._leitor is not None:
            self._leitor.cancel()
            try:
                await self._leitor
            except (asyncio.CancelledError, Exception):
                pass
        if self._ws is not None:
            try:
                await self._ws.close()
            except Exception:
                pass


async def obter_websocket_url(cdp_url: str, *, timeout: float = 5.0) -> str:
    """Descobre a aba `page` do Chrome e devolve seu `webSocketDebuggerUrl`."""

    base = cdp_url.rstrip("/")
    async with httpx.AsyncClient(timeout=timeout) as cliente:
        resp = await cliente.get(f"{base}/json/list")
        resp.raise_for_status()
        alvos = resp.json()
        for alvo in alvos:
            if alvo.get("type") == "page" and alvo.get("webSocketDebuggerUrl"):
                return alvo["webSocketDebuggerUrl"]

        # Nenhuma aba existente: cria uma nova (Chrome >= 111 exige PUT).
        resp_new = await cliente.put(f"{base}/json/new?about:blank")
        if resp_new.status_code == 405:
            resp_new = await cliente.get(f"{base}/json/new?about:blank")
        resp_new.raise_for_status()
        novo = resp_new.json()
        url = novo.get("webSocketDebuggerUrl")
        if not url:
            raise ErroCDP("Chrome não retornou webSocketDebuggerUrl")
        return url

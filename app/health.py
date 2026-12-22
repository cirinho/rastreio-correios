"""Sonda de saúde do navegador via CDP local (nunca consulta o portal)."""

from __future__ import annotations

from dataclasses import dataclass

import httpx


@dataclass(frozen=True)
class EstadoNavegador:
    chrome_conectado: bool
    sessao_portal_pronta: bool


async def sondar_navegador(
    cdp_url: str,
    *,
    timeout: float = 2.0,
    cliente: httpx.AsyncClient | None = None,
) -> EstadoNavegador:
    """Checa `/json/version` e `/json/list` no CDP local (`127.0.0.1:9333`)."""

    base = cdp_url.rstrip("/")
    proprio = cliente is None
    if cliente is None:
        cliente = httpx.AsyncClient(timeout=timeout)
    try:
        resp = await cliente.get(f"{base}/json/version", timeout=timeout)
        if resp.status_code != 200:
            return EstadoNavegador(False, False)
        pronta = False
        try:
            resp_lista = await cliente.get(f"{base}/json/list", timeout=timeout)
            if resp_lista.status_code == 200:
                alvos = resp_lista.json()
                if isinstance(alvos, list):
                    pronta = any(
                        isinstance(alvo, dict)
                        and alvo.get("type") == "page"
                        and "/app/index.php" in str(alvo.get("url", ""))
                        for alvo in alvos
                    )
        except Exception:
            pronta = False
        return EstadoNavegador(True, pronta)
    except Exception:
        return EstadoNavegador(False, False)
    finally:
        if proprio:
            await cliente.aclose()

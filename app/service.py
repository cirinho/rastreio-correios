"""Serviço de rastreio: cache TTL, admissão FIFO e pacing de envios."""

from __future__ import annotations

import asyncio
import math
import re
import time
import unicodedata
from collections.abc import Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Literal
from zoneinfo import ZoneInfo

from app.config import Settings, get_settings
from app.exceptions import (
    MENSAGEM_LOTE_INVALIDO,
    MENSAGENS,
    CodigoInvalidoError,
    PeriodoInvalidoError,
    PortalIndisponivelError,
    RateLimitError,
    RateLimitPortalError,
)
from app.schemas import ItemLoteResultado, LoteRastreio, ObjetoRastreio, PacingStatus
from app.worker.parser import parse_resultado_multi, parse_resultado_single
from app.worker.portal import AdaptadorPortal

EstadoCache = Literal["miss", "positivo", "negativo"]

TTL_SAIU_ENTREGA_MIN = 30


@dataclass(frozen=True)
class RespostaCache:
    """Resultado de uma consulta ao cache."""

    estado: EstadoCache
    objeto: ObjetoRastreio | None = None


@dataclass
class _Entrada:
    expira_em: datetime
    objeto: ObjetoRastreio | None
    negativo: bool


def _normalizar_codigo(codigo: str) -> str:
    return codigo.strip().upper()


def _sem_acento(texto: str) -> str:
    return "".join(
        c for c in unicodedata.normalize("NFKD", texto) if not unicodedata.combining(c)
    )


def _saiu_para_entrega(objeto: ObjetoRastreio) -> bool:
    """True se o evento mais recente indicar saída para entrega."""

    if not objeto.eventos:
        return False
    ultimo = objeto.eventos[0]
    if ultimo.codigo.strip().upper() == "OEC":
        return True
    return "saiu para entrega" in _sem_acento(ultimo.descricao).lower()


class CacheRastreio:
    """Cache em memória indexado pelo código SRO normalizado.

    - Positivo: TTL padrão (60 min) ou 30 min quando o último evento é
      "saiu para entrega".
    - Negativo (`periodo_invalido`): TTL de 15 min.
    - Acertos positivos devolvem cópia com `cache=True` e preservam
      `consultado_em`; nunca armazenam falhas transitórias.
    """

    def __init__(
        self,
        *,
        ttl_min: int = 60,
        ttl_neg_min: int = 15,
        relogio: Callable[[], datetime] | None = None,
    ) -> None:
        self._ttl = timedelta(minutes=ttl_min)
        self._ttl_negativo = timedelta(minutes=ttl_neg_min)
        self._relogio = relogio or (lambda: datetime.now(timezone.utc))
        self._itens: dict[str, _Entrada] = {}

    def obter(self, codigo: str) -> RespostaCache:
        chave = _normalizar_codigo(codigo)
        entrada = self._itens.get(chave)
        if entrada is None:
            return RespostaCache("miss")
        if self._relogio() >= entrada.expira_em:
            del self._itens[chave]
            return RespostaCache("miss")
        if entrada.negativo:
            return RespostaCache("negativo")
        assert entrada.objeto is not None
        return RespostaCache("positivo", entrada.objeto.model_copy(update={"cache": True}))

    def armazenar(self, codigo: str, objeto: ObjetoRastreio) -> None:
        ttl = self._ttl
        if _saiu_para_entrega(objeto):
            ttl = min(ttl, timedelta(minutes=TTL_SAIU_ENTREGA_MIN))
        self._itens[_normalizar_codigo(codigo)] = _Entrada(
            expira_em=self._relogio() + ttl,
            objeto=objeto.model_copy(update={"cache": False}),
            negativo=False,
        )

    def armazenar_negativo(self, codigo: str) -> None:
        self._itens[_normalizar_codigo(codigo)] = _Entrada(
            expira_em=self._relogio() + self._ttl_negativo,
            objeto=None,
            negativo=True,
        )

    def __len__(self) -> int:
        return len(self._itens)


# ---------------------------------------------------------------------------
# Admissão FIFO e pacing (story 1.5)
# ---------------------------------------------------------------------------

RETRY_AFTER_SATURACAO_SEG = 15
COOLDOWN_429_PORTAL_SEG = 120


class ControleCapacidade:
    """Fila FIFO de execução única + janela deslizante de envios ao portal.

    - No máximo 1 consulta executando (`asyncio.Lock` FIFO).
    - Até 16 requisições aguardando; espera máxima de 25 s.
    - Janela móvel de 8 envios a cada 10 min, contando cada `registrar_envio`.
    - Se cota/cooldown bloqueiam: `RateLimitError` imediato com `retry_after`.
    - Após 429 do portal: cooldown preventivo de 120 s.
    """

    def __init__(
        self,
        *,
        queue_max_size: int = 16,
        queue_timeout_sec: float = 25.0,
        pace_max: int = 8,
        pace_window_min: int = 10,
        cooldown_sec: int = COOLDOWN_429_PORTAL_SEG,
        relogio: Callable[[], datetime] | None = None,
    ) -> None:
        self._queue_max_size = queue_max_size
        self._queue_timeout_sec = float(queue_timeout_sec)
        self._pace_max = pace_max
        self._pace_window = timedelta(minutes=pace_window_min)
        self._pace_window_min = pace_window_min
        self._cooldown = timedelta(seconds=cooldown_sec)
        self._relogio = relogio or (lambda: datetime.now(timezone.utc))
        self._lock = asyncio.Lock()
        self._aguardando = 0
        self._envios: list[datetime] = []
        self._cooldown_ate: datetime | None = None

    # -- leituras ---------------------------------------------------------
    @property
    def fila_aguardando(self) -> int:
        return self._aguardando

    @property
    def usadas_na_janela(self) -> int:
        self._podar()
        return len(self._envios)

    def pacing_status(self) -> PacingStatus:
        self._podar()
        usadas = len(self._envios)
        return PacingStatus(
            limite=self._pace_max,
            janela_minutos=self._pace_window_min,
            usadas_na_janela=usadas,
            restantes_na_janela=max(0, self._pace_max - usadas),
        )

    # -- pacing -----------------------------------------------------------
    def _podar(self) -> None:
        agora = self._relogio()
        limite = agora - self._pace_window
        self._envios = [t for t in self._envios if t > limite]

    def _em_cooldown(self) -> bool:
        return self._cooldown_ate is not None and self._relogio() < self._cooldown_ate

    def _segundos_ate(self, alvo: datetime) -> int:
        return max(1, math.ceil((alvo - self._relogio()).total_seconds()))

    def _rate_limit(self, retry_after: int, origem: str) -> RateLimitError:
        return RateLimitError(
            retry_after=retry_after,
            detalhes={"origem": origem, "retry_after_segundos": retry_after},
        )

    def _verificar_cota(self) -> None:
        if self._em_cooldown():
            assert self._cooldown_ate is not None
            raise self._rate_limit(self._segundos_ate(self._cooldown_ate), "portal_429")
        self._podar()
        if len(self._envios) >= self._pace_max:
            libera = self._envios[0] + self._pace_window
            raise self._rate_limit(self._segundos_ate(libera), "pacing_local")

    def registrar_envio(self) -> None:
        """Reserva uma posição na janela para um POST efetivo ao portal.

        Deve ser chamado antes de cada envio (inclusive retry após 403).
        """

        self._verificar_cota()
        self._envios.append(self._relogio())

    def registrar_429_portal(self) -> None:
        """Ativa o cooldown preventivo após o portal responder HTTP 429."""

        self._cooldown_ate = self._relogio() + self._cooldown

    # -- fila FIFO --------------------------------------------------------
    @asynccontextmanager
    async def adquirir(self):
        """Adquire a vez na fila (uma execução por vez, FIFO, com timeout)."""

        self._verificar_cota()

        if self._lock.locked():
            if self._aguardando >= self._queue_max_size:
                raise self._rate_limit(RETRY_AFTER_SATURACAO_SEG, "fila_saturada")
            self._aguardando += 1
            try:
                await asyncio.wait_for(self._lock.acquire(), timeout=self._queue_timeout_sec)
            except TimeoutError as exc:
                raise self._rate_limit(RETRY_AFTER_SATURACAO_SEG, "fila_saturada") from exc
            finally:
                self._aguardando -= 1
        else:
            await self._lock.acquire()

        try:
            yield
        finally:
            self._lock.release()


# ---------------------------------------------------------------------------
# Serviço de rastreio (story 1.7)
# ---------------------------------------------------------------------------

_RE_SRO = re.compile(r"^[A-Z]{2}[0-9]{9}[A-Z]{2}$")


def normalizar_codigo_sro(codigo: str) -> str:
    """Aplica trim+upper e valida o formato SRO (`CodigoInvalidoError`)."""

    normalizado = (codigo or "").strip().upper()
    if not _RE_SRO.match(normalizado):
        raise CodigoInvalidoError(detalhes={"codigo": codigo})
    return normalizado


@dataclass
class MedicaoConsulta:
    """Medições para os logs/OKRs de uma consulta."""

    fila_ms: float = 0.0
    cache: bool = False
    cache_hits: int = 0
    codigos_qtd: int = 1
    portal_post: int = 0


def normalizar_lote(codigos: list[str]) -> list[str]:
    """Pipeline do lote: trim+upper -> dedupe (1ª ocorrência) -> SRO -> 2..20."""

    recebidos = len(codigos)
    normalizados = [str(c).strip().upper() for c in codigos]

    unicos: list[str] = []
    vistos: set[str] = set()
    for codigo in normalizados:
        if codigo not in vistos:
            vistos.add(codigo)
            unicos.append(codigo)

    invalidos = [c for c in unicos if not _RE_SRO.match(c)]
    if invalidos:
        raise CodigoInvalidoError(detalhes={"codigos_invalidos": invalidos})

    if not 2 <= len(unicos) <= 20:
        raise CodigoInvalidoError(
            mensagem=MENSAGEM_LOTE_INVALIDO,
            detalhes={
                "recebidos": recebidos,
                "unicos": len(unicos),
                "minimo": 2,
                "maximo": 20,
            },
        )
    return unicos


class ServicoRastreio:
    """Orquestra cache, fila/pacing, adaptador e parser."""

    def __init__(
        self,
        *,
        adaptador: AdaptadorPortal,
        settings: Settings | None = None,
        cache: CacheRastreio | None = None,
        controle: ControleCapacidade | None = None,
        relogio: Callable[[], datetime] | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.adaptador = adaptador
        self._relogio = relogio or (lambda: datetime.now(timezone.utc))
        self.cache = cache or CacheRastreio(
            ttl_min=self.settings.cache_ttl_min,
            ttl_neg_min=self.settings.cache_neg_ttl_min,
            relogio=self._relogio,
        )
        self.controle = controle or ControleCapacidade(
            queue_max_size=self.settings.queue_max_size,
            queue_timeout_sec=self.settings.queue_timeout_sec,
            pace_max=self.settings.pace_max,
            pace_window_min=self.settings.pace_window_min,
            relogio=self._relogio,
        )

    def consultado_em(self) -> str:
        fuso = ZoneInfo(self.settings.tz)
        return self._relogio().astimezone(fuso).isoformat(timespec="seconds")

    async def consultar_individual(
        self,
        codigo: str,
        *,
        medicao: MedicaoConsulta | None = None,
    ) -> ObjetoRastreio:
        medicao = medicao if medicao is not None else MedicaoConsulta()
        codigo_norm = normalizar_codigo_sro(codigo)

        resposta = self.cache.obter(codigo_norm)
        if resposta.estado == "positivo":
            medicao.cache = True
            medicao.cache_hits = 1
            assert resposta.objeto is not None
            return resposta.objeto
        if resposta.estado == "negativo":
            medicao.cache = True
            medicao.cache_hits = 1
            raise PeriodoInvalidoError(detalhes={"codigo": codigo_norm})

        inicio_fila = time.perf_counter()
        async with self.controle.adquirir():
            medicao.fila_ms = (time.perf_counter() - inicio_fila) * 1000

            def reservar_envio() -> None:
                self.controle.registrar_envio()
                medicao.portal_post += 1

            try:
                dados = await self.adaptador.buscar(
                    [codigo_norm], reservar_envio=reservar_envio
                )
            except RateLimitPortalError:
                self.controle.registrar_429_portal()
                raise
            try:
                objeto = parse_resultado_single(dados, consultado_em=self.consultado_em())
            except PeriodoInvalidoError as exc:
                self.cache.armazenar_negativo(codigo_norm)
                raise PeriodoInvalidoError(detalhes={"codigo": codigo_norm}) from exc
            self.cache.armazenar(codigo_norm, objeto)
            return objeto

    async def consultar_lote(
        self,
        codigos: list[str],
        *,
        medicao: MedicaoConsulta | None = None,
    ) -> LoteRastreio:
        medicao = medicao if medicao is not None else MedicaoConsulta()
        unicos = normalizar_lote(codigos)
        medicao.codigos_qtd = len(unicos)

        por_codigo: dict[str, ObjetoRastreio | None] = {}
        pendentes: list[str] = []
        for codigo in unicos:
            resposta = self.cache.obter(codigo)
            if resposta.estado == "positivo":
                assert resposta.objeto is not None
                por_codigo[codigo] = resposta.objeto
                medicao.cache_hits += 1
            elif resposta.estado == "negativo":
                por_codigo[codigo] = None
                medicao.cache_hits += 1
            else:
                pendentes.append(codigo)
        medicao.cache = not pendentes

        if pendentes:
            inicio_fila = time.perf_counter()
            async with self.controle.adquirir():
                medicao.fila_ms = (time.perf_counter() - inicio_fila) * 1000

                def reservar_envio() -> None:
                    self.controle.registrar_envio()
                    medicao.portal_post += 1

                try:
                    dados = await self.adaptador.buscar(pendentes, reservar_envio=reservar_envio)
                except RateLimitPortalError:
                    self.controle.registrar_429_portal()
                    raise

                consultado_em = self.consultado_em()
                if len(pendentes) == 1:
                    codigo = pendentes[0]
                    try:
                        objeto = parse_resultado_single(dados, consultado_em=consultado_em)
                    except PeriodoInvalidoError:
                        self.cache.armazenar_negativo(codigo)
                        por_codigo[codigo] = None
                    else:
                        self.cache.armazenar(codigo, objeto)
                        por_codigo[codigo] = objeto
                else:
                    try:
                        resultados = parse_resultado_multi(dados, consultado_em=consultado_em)
                    except PeriodoInvalidoError:
                        for codigo in pendentes:
                            self.cache.armazenar_negativo(codigo)
                            por_codigo[codigo] = None
                    else:
                        for codigo in pendentes:
                            resultado = resultados.get(codigo)
                            if resultado is None:
                                raise PortalIndisponivelError()
                            if resultado.periodo_invalido:
                                self.cache.armazenar_negativo(codigo)
                                por_codigo[codigo] = None
                            elif resultado.objeto is not None:
                                self.cache.armazenar(codigo, resultado.objeto)
                                por_codigo[codigo] = resultado.objeto
                            else:
                                raise PortalIndisponivelError()

        itens: list[ItemLoteResultado] = []
        sucesso = 0
        falha = 0
        for codigo in unicos:
            valor = por_codigo[codigo]
            if valor is None:
                itens.append(
                    ItemLoteResultado(
                        codigo=codigo,
                        ok=False,
                        rastreio=None,
                        erro="periodo_invalido",
                        mensagem=MENSAGENS["periodo_invalido"],
                    )
                )
                falha += 1
            else:
                itens.append(ItemLoteResultado(codigo=codigo, ok=True, rastreio=valor))
                sucesso += 1

        return LoteRastreio(
            total=len(unicos),
            sucesso=sucesso,
            falha=falha,
            consultado_em=self.consultado_em(),
            resultados=itens,
        )

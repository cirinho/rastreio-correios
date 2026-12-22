"""Aplicação FastAPI do rastreio-correios."""

from __future__ import annotations

import logging
import re
import secrets
import time
import uuid
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app import __version__
from app.config import Settings, get_settings
from app.exceptions import (
    NaoAutorizadoError,
    RastreioError,
)
from app.health import sondar_navegador
from app.logs import configurar_logs, log_evento
from app.schemas import (
    ErroResponse,
    HealthStatus,
    LoteRastreio,
    LoteRequest,
    ObjetoRastreio,
)
from app.service import MedicaoConsulta, ServicoRastreio

REQUEST_ID_HEADER = "X-Request-ID"
_RE_REQUEST_ID = re.compile(r"^[A-Za-z0-9._:-]{1,128}$")

_HTTP_SLUGS = {
    404: ("nao_encontrado", "Rota ou recurso não encontrado."),
    405: ("metodo_nao_permitido", "Método HTTP não permitido para esta rota."),
}


def novo_request_id() -> str:
    """Gera um identificador curto de correlação."""

    return f"req_{uuid.uuid4().hex[:12]}"


def _request_id(request: Request) -> str:
    rid = getattr(request.state, "request_id", None)
    if not rid:
        rid = novo_request_id()
        request.state.request_id = rid
    return rid


async def request_id_middleware(request: Request, call_next):
    """Ecoa `X-Request-ID` válido do cliente ou gera um; sempre devolve no header."""

    incoming = request.headers.get(REQUEST_ID_HEADER, "").strip()
    request.state.request_id = incoming if _RE_REQUEST_ID.match(incoming) else novo_request_id()
    response = await call_next(request)
    response.headers[REQUEST_ID_HEADER] = request.state.request_id
    return response


async def _handler_rastreio_error(request: Request, exc: RastreioError) -> JSONResponse:
    headers: dict[str, str] = {}
    if exc.status_code == 401:
        headers["WWW-Authenticate"] = 'Bearer realm="rastreio-correios"'
    if exc.retry_after is not None:
        headers["Retry-After"] = str(int(exc.retry_after))

    corpo = ErroResponse(
        erro=exc.erro,
        mensagem=exc.mensagem,
        detalhes=exc.detalhes,
        request_id=_request_id(request),
    )
    return JSONResponse(status_code=exc.status_code, content=corpo.model_dump(), headers=headers)


async def _handler_validacao(request: Request, exc: RequestValidationError) -> JSONResponse:
    erros = []
    for item in exc.errors():
        local = ".".join(str(p) for p in item.get("loc", ()) if p != "body")
        erros.append({"campo": local, "motivo": item.get("msg", "valor inválido")})

    from app.exceptions import MENSAGENS

    corpo = ErroResponse(
        erro="codigo_invalido",
        mensagem=MENSAGENS["codigo_invalido"],
        detalhes={"erros": erros},
        request_id=_request_id(request),
    )
    return JSONResponse(status_code=422, content=corpo.model_dump())


async def _handler_http(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    erro, mensagem = _HTTP_SLUGS.get(exc.status_code, ("erro_http", str(exc.detail)))
    corpo = ErroResponse(
        erro=erro,
        mensagem=mensagem,
        detalhes=None,
        request_id=_request_id(request),
    )
    headers = {"WWW-Authenticate": 'Bearer realm="rastreio-correios"'} if exc.status_code == 401 else None
    return JSONResponse(status_code=exc.status_code, content=corpo.model_dump(), headers=headers)


def criar_servico_padrao(settings: Settings | None = None) -> ServicoRastreio:
    """Serviço real da instância: adaptador Chrome/CDP + cache + fila/pacing."""

    from app.worker.portal import AdaptadorPortalCDP

    settings_local = settings or get_settings()
    return ServicoRastreio(
        adaptador=AdaptadorPortalCDP(settings=settings_local),
        settings=settings_local,
    )


@asynccontextmanager
async def _lifespan(app: FastAPI):
    configurar_logs(get_settings().log_level)
    yield
    servico = getattr(app.state, "servico", None)
    adaptador = getattr(servico, "adaptador", None) if servico is not None else None
    if adaptador is not None and hasattr(adaptador, "fechar"):
        await adaptador.fechar()


def _obter_servico(request: Request) -> ServicoRastreio:
    servico = getattr(request.app.state, "servico", None)
    if servico is None:
        servico = criar_servico_padrao()
        request.app.state.servico = servico
    return servico


def verificar_autorizacao(request: Request) -> None:
    """Bearer opcional: se API_TOKEN está definido, valida antes de qualquer cache."""

    servico = _obter_servico(request)
    esperado = servico.settings.api_token.get_secret_value()
    if not esperado:
        return

    header = request.headers.get("authorization", "")
    partes = header.split(maxsplit=1)
    if len(partes) != 2 or partes[0].lower() != "bearer":
        raise NaoAutorizadoError()
    apresentado = partes[1].strip()
    if not secrets.compare_digest(apresentado.encode("utf-8"), esperado.encode("utf-8")):
        raise NaoAutorizadoError()


def criar_app(servico: ServicoRastreio | None = None, sonda_chrome=None) -> FastAPI:
    """Cria a instância FastAPI com rotas, auth, middleware e handlers."""

    app = FastAPI(
        title="rastreio-correios",
        version=__version__,
        description="API self-hosted para rastreio de objetos dos Correios.",
        lifespan=_lifespan,
    )
    app.state.servico = servico
    app.state.sonda_chrome = sonda_chrome or sondar_navegador
    app.middleware("http")(request_id_middleware)
    app.add_exception_handler(RastreioError, _handler_rastreio_error)
    app.add_exception_handler(RequestValidationError, _handler_validacao)
    app.add_exception_handler(StarletteHTTPException, _handler_http)

    @app.get("/health", response_model=HealthStatus)
    async def health(request: Request, response: Response) -> HealthStatus:
        servico_local = _obter_servico(request)
        estado = await request.app.state.sonda_chrome(servico_local.settings.chrome_cdp_url)
        payload = HealthStatus(
            status="ok" if estado.chrome_conectado else "degradado",
            versao=__version__,
            chrome_conectado=estado.chrome_conectado,
            sessao_portal_pronta=estado.sessao_portal_pronta,
            fila_aguardando=servico_local.controle.fila_aguardando,
            pacing=servico_local.controle.pacing_status(),
        )
        if not estado.chrome_conectado:
            response.status_code = 503
        return payload

    @app.get(
        "/v1/rastreio/{codigo}",
        response_model=ObjetoRastreio,
        dependencies=[Depends(verificar_autorizacao)],
    )
    async def rastrear_individual(codigo: str, request: Request) -> ObjetoRastreio:
        servico_local = _obter_servico(request)
        medicao = MedicaoConsulta()
        inicio = time.perf_counter()
        status = 200
        erro: str | None = None
        try:
            objeto = await servico_local.consultar_individual(codigo, medicao=medicao)
        except RastreioError as exc:
            status = exc.status_code
            erro = exc.erro
            raise
        except Exception:
            status = 500
            erro = "erro_interno"
            raise
        finally:
            log_evento(
                "consulta_individual",
                nivel=logging.INFO,
                request_id=getattr(request.state, "request_id", None),
                rota="/v1/rastreio/{codigo}",
                codigos_qtd=medicao.codigos_qtd,
                cache=medicao.cache,
                cache_hits=medicao.cache_hits,
                portal_post=medicao.portal_post,
                fila_ms=round(medicao.fila_ms, 1),
                duration_ms=round((time.perf_counter() - inicio) * 1000, 1),
                status_http=status,
                erro=erro,
            )
        return objeto

    @app.post(
        "/v1/rastreio",
        response_model=LoteRastreio,
        dependencies=[Depends(verificar_autorizacao)],
    )
    async def rastrear_lote(corpo: LoteRequest, request: Request) -> LoteRastreio:
        servico_local = _obter_servico(request)
        medicao = MedicaoConsulta()
        inicio = time.perf_counter()
        status = 200
        erro: str | None = None
        try:
            lote = await servico_local.consultar_lote(corpo.codigos, medicao=medicao)
        except RastreioError as exc:
            status = exc.status_code
            erro = exc.erro
            medicao.codigos_qtd = len(corpo.codigos)
            raise
        except Exception:
            status = 500
            erro = "erro_interno"
            raise
        finally:
            log_evento(
                "consulta_lote",
                nivel=logging.INFO,
                request_id=getattr(request.state, "request_id", None),
                rota="/v1/rastreio",
                codigos_qtd=medicao.codigos_qtd,
                cache=medicao.cache,
                cache_hits=medicao.cache_hits,
                portal_post=medicao.portal_post,
                fila_ms=round(medicao.fila_ms, 1),
                duration_ms=round((time.perf_counter() - inicio) * 1000, 1),
                status_http=status,
                erro=erro,
            )
        return lote

    return app


app = criar_app()

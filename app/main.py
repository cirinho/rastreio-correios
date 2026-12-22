"""Aplicação FastAPI do rastreio-correios: correlação e erros comuns."""

from __future__ import annotations

import re
import uuid

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app import __version__
from app.exceptions import RastreioError
from app.schemas import ErroResponse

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


def criar_app() -> FastAPI:
    """Cria a instância FastAPI com middleware e handlers de erro comuns."""

    app = FastAPI(
        title="rastreio-correios",
        version=__version__,
        description="API self-hosted para rastreio de objetos dos Correios.",
    )
    app.middleware("http")(request_id_middleware)
    app.add_exception_handler(RastreioError, _handler_rastreio_error)
    app.add_exception_handler(RequestValidationError, _handler_validacao)
    app.add_exception_handler(StarletteHTTPException, _handler_http)
    return app


app = criar_app()

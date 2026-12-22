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
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from starlette.exceptions import HTTPException as StarletteHTTPException

from app import __version__
from app.config import Settings, get_settings
from app.exceptions import (
    MENSAGEM_LOTE_INVALIDO,
    MENSAGENS,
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

_MENSAGEM_REQUISICAO_INVALIDA = (
    "Requisição inválida: verifique o corpo JSON e os campos obrigatórios "
    "(ex.: lista 'codigos' com códigos SRO em texto)."
)

_bearer = HTTPBearer(
    auto_error=False,
    scheme_name="HTTPBearer",
    description=(
        "Token Bearer opcional. Obrigatório apenas quando a variável de ambiente "
        "API_TOKEN está definida; nesse caso envie Authorization: Bearer <token>."
    ),
)

_RETRY_AFTER_HEADER = {
    "description": "Segundos até nova tentativa segura (inteiro positivo).",
    "schema": {"type": "integer", "minimum": 1},
}
_WWW_AUTH_HEADER = {
    "description": 'Valor `Bearer realm="rastreio-correios"`.',
    "schema": {"type": "string"},
}


def _exemplo_erro(slug: str, detalhes=None) -> dict:
    return {
        "erro": slug,
        "mensagem": MENSAGENS[slug],
        "detalhes": detalhes,
        "request_id": "req_01jfp9d7f8",
    }


_RESPOSTAS_ERRO_COMUNS: dict[int | str, dict] = {
    401: {
        "model": ErroResponse,
        "description": "Bearer ausente ou inválido quando API_TOKEN está definido (`nao_autorizado`).",
        "headers": {"WWW-Authenticate": _WWW_AUTH_HEADER},
        "content": {"application/json": {"example": _exemplo_erro("nao_autorizado")}},
    },
    422: {
        "model": ErroResponse,
        "description": (
            "Código fora do padrão SRO ou lote fora de 2 a 20 códigos únicos após "
            "trim+upper e deduplicação (`codigo_invalido`)."
        ),
        "content": {
            "application/json": {
                "example": {
                    "erro": "codigo_invalido",
                    "mensagem": MENSAGEM_LOTE_INVALIDO,
                    "detalhes": {"recebidos": 2, "unicos": 1, "minimo": 2, "maximo": 20},
                    "request_id": "req_01jfp9a1c2",
                }
            }
        },
    },
    429: {
        "model": ErroResponse,
        "description": (
            "Janela de 8 envios/10 min esgotada, fila cheia (16/25 s) ou 429 do portal "
            "(`rate_limit`, `detalhes.origem` = pacing_local | fila_saturada | portal_429)."
        ),
        "headers": {"Retry-After": _RETRY_AFTER_HEADER},
        "content": {
            "application/json": {
                "example": _exemplo_erro(
                    "rate_limit", {"origem": "pacing_local", "retry_after_segundos": 42}
                )
            }
        },
    },
    502: {
        "model": ErroResponse,
        "description": (
            "Portal dos Correios indisponível, resposta inválida ou 403 persistente "
            "após o retry único (`portal_indisponivel`)."
        ),
        "headers": {"Retry-After": _RETRY_AFTER_HEADER},
        "content": {"application/json": {"example": _exemplo_erro("portal_indisponivel")}},
    },
    503: {
        "model": ErroResponse,
        "description": (
            "Desafio Turnstile não concluiu no tempo limite (`desafio_falhou`) ou "
            "Chrome/CDP local indisponível no boot (`portal_indisponivel`)."
        ),
        "headers": {"Retry-After": _RETRY_AFTER_HEADER},
        "content": {"application/json": {"example": _exemplo_erro("desafio_falhou")}},
    },
}

RESPOSTAS_GET: dict[int | str, dict] = {
    **_RESPOSTAS_ERRO_COMUNS,
    404: {
        "model": ErroResponse,
        "description": (
            "Objeto fora da janela de 180 dias do portal ou sem registro ativo "
            "(`periodo_invalido`); cacheado negativamente por 15 min."
        ),
        "content": {
            "application/json": {
                "example": _exemplo_erro(
                    "periodo_invalido", {"codigo": "AA000000000BR"}
                )
            }
        },
    },
}

RESPOSTAS_POST: dict[int | str, dict] = {
    **_RESPOSTAS_ERRO_COMUNS,
}
# POST não devolve 404: período inválido vem como item ok=false no HTTP 200.

DESCRICAO_APP = """\
API self-hosted para rastreio de objetos dos Correios pelo portal oficial.

**Autenticação:** `Bearer` opcional — obrigatório apenas quando `API_TOKEN` está definido.
Use o botão **Authorize** no Swagger UI para testar as rotas protegidas.

**Envelope de erro:** `ErroResponse` = `{erro, mensagem, detalhes, request_id}` para
`401`, `404`, `422`, `429`, `502` e `503`. Toda resposta traz `X-Request-ID`.

**Lote (`POST /v1/rastreio`):** aceita de **2 a 20 códigos SRO únicos** após `trim`+`upper`
e deduplicação silenciosa (preserva a primeira ocorrência e a ordem). Duplicatas são
removidas; qualquer código fora do formato rejeita o lote inteiro com `422`.
`periodo_invalido` retorna `ok:false` apenas no item afetado, dentro do HTTP 200.

**Capacidade:** uma consulta por vez, fila FIFO (até 16 aguardando / 25 s), janela
deslizante de 8 envios ao portal a cada 10 min por IP e cache (60/30 min; negativo 15 min).
Respostas `429`/`502`/`503` trazem o header `Retry-After` em segundos.

**Saúde:** `GET /health` é aberto, consulta apenas o CDP local (`127.0.0.1:9333`) e
responde `503` com `status: "degradado"` quando o Chrome não responde.

**Documentação:** `GET /docs` (Swagger UI com Authorize) e `GET /openapi.json` são abertos.
"""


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

    request.state.inicio = time.perf_counter()
    incoming = request.headers.get(REQUEST_ID_HEADER, "").strip()
    request.state.request_id = incoming if _RE_REQUEST_ID.match(incoming) else novo_request_id()
    response = await call_next(request)
    response.headers[REQUEST_ID_HEADER] = request.state.request_id
    return response


def _duracao_ms(request: Request) -> float | None:
    inicio = getattr(request.state, "inicio", None)
    if inicio is None:
        return None
    return round((time.perf_counter() - inicio) * 1000, 1)


def _rota_para_log(request: Request) -> str:
    rota = request.scope.get("route")
    return str(getattr(rota, "path", request.url.path))


def _log_rejeicao(request: Request, status: int, erro: str) -> None:
    log_evento(
        "requisicao_rejeitada",
        nivel=logging.WARNING,
        request_id=_request_id(request),
        rota=_rota_para_log(request),
        duration_ms=_duracao_ms(request),
        status_http=status,
        erro=erro,
    )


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

    corpo = ErroResponse(
        erro="codigo_invalido",
        mensagem=_MENSAGEM_REQUISICAO_INVALIDA,
        detalhes={"erros": erros},
        request_id=_request_id(request),
    )
    _log_rejeicao(request, 422, "codigo_invalido")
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


async def _handler_inesperado(request: Request, exc: Exception) -> JSONResponse:
    rid = _request_id(request)
    corpo = ErroResponse(
        erro="erro_interno",
        mensagem="Erro interno inesperado. Informe o request_id ao suporte.",
        detalhes=None,
        request_id=rid,
    )
    return JSONResponse(
        status_code=500, content=corpo.model_dump(), headers={REQUEST_ID_HEADER: rid}
    )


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


def verificar_autorizacao(
    request: Request,
    credenciais: HTTPAuthorizationCredentials | None = Depends(_bearer),
) -> None:
    """Bearer opcional: se API_TOKEN está definido, valida antes de qualquer cache."""

    servico = _obter_servico(request)
    esperado = servico.settings.api_token.get_secret_value()
    if not esperado:
        return
    if credenciais is None:
        _log_rejeicao(request, 401, "nao_autorizado")
        raise NaoAutorizadoError()
    apresentado = credenciais.credentials.strip()
    if not secrets.compare_digest(apresentado.encode("utf-8"), esperado.encode("utf-8")):
        _log_rejeicao(request, 401, "nao_autorizado")
        raise NaoAutorizadoError()


def criar_app(servico: ServicoRastreio | None = None, sonda_chrome=None) -> FastAPI:
    """Cria a instância FastAPI com rotas, auth, OpenAPI, middleware e handlers."""

    app = FastAPI(
        title="rastreio-correios",
        version=__version__,
        description=DESCRICAO_APP,
        license_info={"name": "MIT"},
        openapi_tags=[
            {"name": "Saúde", "description": "Probe de operação (API + Chrome)."},
            {"name": "Rastreio", "description": "Consulta individual e em lote."},
        ],
        lifespan=_lifespan,
    )
    app.state.servico = servico
    app.state.sonda_chrome = sonda_chrome or sondar_navegador
    app.middleware("http")(request_id_middleware)
    app.add_exception_handler(RastreioError, _handler_rastreio_error)
    app.add_exception_handler(RequestValidationError, _handler_validacao)
    app.add_exception_handler(StarletteHTTPException, _handler_http)
    app.add_exception_handler(Exception, _handler_inesperado)

    @app.get(
        "/health",
        response_model=HealthStatus,
        tags=["Saúde"],
        summary="Estado da API e do Chrome",
        description=(
            "Aberto (sem Bearer). Consulta apenas o CDP local (`/json/version` e `/json/list`); "
            "nunca consulta o portal dos Correios. Retorna 503 com `status: \"degradado\"` quando "
            "o Chrome/WebSocket CDP não responde."
        ),
        responses={
            200: {"model": HealthStatus, "description": "API e Chrome operacionais."},
            503: {
                "model": HealthStatus,
                "description": "Chrome/CDP indisponível (status degradado).",
            },
        },
    )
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
        tags=["Rastreio"],
        summary="Rastreia um objeto pelo código SRO",
        description=(
            "Aceita um código SRO (`AA123456789BR`; trim+upper aplicado antes de validar). "
            "Com `API_TOKEN` definido exige `Authorization: Bearer <token>` antes do cache. "
            "Cache positivo de 60 min (30 min quando o último evento indica saída para entrega) "
            "e negativo de 15 min para `periodo_invalido` (404)."
        ),
        dependencies=[Depends(verificar_autorizacao)],
        responses=RESPOSTAS_GET,
    )
    async def rastrear_individual(codigo: str, request: Request) -> ObjetoRastreio:
        servico_local = _obter_servico(request)
        medicao = MedicaoConsulta()
        inicio = time.perf_counter()
        status = 200
        erro: str | None = None
        origem_429: str | None = None
        resultado_log: dict | None = None
        try:
            objeto = await servico_local.consultar_individual(codigo, medicao=medicao)
            resultado_log = {
                "codigo": objeto.codigo,
                "ok": True,
                "erro": None,
                "cache": medicao.cache,
            }
        except RastreioError as exc:
            status = exc.status_code
            erro = exc.erro
            if status == 429 and isinstance(exc.detalhes, dict):
                origem_429 = exc.detalhes.get("origem")
            resultado_log = {
                "codigo": codigo.strip().upper(),
                "ok": False,
                "erro": exc.erro,
                "cache": medicao.cache,
            }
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
                origem_429=origem_429,
                resultado=resultado_log,
            )
        return objeto

    @app.post(
        "/v1/rastreio",
        response_model=LoteRastreio,
        tags=["Rastreio"],
        summary="Rastreia um lote de 2 a 20 códigos SRO",
        description=(
            "Pipeline: trim+upper → deduplicação silenciosa (primeira ocorrência) → validação "
            "SRO de todos os códigos → contagem de 2 a 20 únicos (senão 422 `codigo_invalido` "
            "para o lote inteiro). Misses vão ao portal numa única chamada: 1 código usa "
            "`resultado.php`; 2 a 20 usam `rastroMulti.php`. Retorna 200 com "
            "`{total, sucesso, falha, consultado_em, resultados[{codigo, ok, rastreio, erro, mensagem}]}` "
            "na ordem da primeira ocorrência; `periodo_invalido` vem com `ok:false` apenas no item."
        ),
        dependencies=[Depends(verificar_autorizacao)],
        responses=RESPOSTAS_POST,
    )
    async def rastrear_lote(corpo: LoteRequest, request: Request) -> LoteRastreio:
        servico_local = _obter_servico(request)
        medicao = MedicaoConsulta()
        inicio = time.perf_counter()
        status = 200
        erro: str | None = None
        origem_429: str | None = None
        resultados_log: list[dict] | None = None
        try:
            lote = await servico_local.consultar_lote(corpo.codigos, medicao=medicao)
            resultados_log = [
                {
                    "codigo": item.codigo,
                    "ok": item.ok,
                    "erro": item.erro,
                    "cache": bool(item.rastreio.cache) if item.rastreio is not None else None,
                }
                for item in lote.resultados
            ]
        except RastreioError as exc:
            status = exc.status_code
            erro = exc.erro
            medicao.codigos_qtd = len(corpo.codigos)
            if status == 429 and isinstance(exc.detalhes, dict):
                origem_429 = exc.detalhes.get("origem")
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
                origem_429=origem_429,
                resultados=resultados_log or [],
            )
        return lote

    return app


app = criar_app()

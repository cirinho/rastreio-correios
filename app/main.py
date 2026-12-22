"""Aplicação FastAPI do rastreio-correios."""

from __future__ import annotations

from fastapi import FastAPI

from app import __version__

app = FastAPI(
    title="rastreio-correios",
    version=__version__,
    description="API self-hosted para rastreio de objetos dos Correios.",
)

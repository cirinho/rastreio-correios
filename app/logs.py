"""Logs estruturados em JSON (uma linha, pt-BR) sem segredos."""

from __future__ import annotations

import json
import logging
import sys
from datetime import datetime, timezone
from typing import Any

_LOGGER = logging.getLogger("rastreio")


def configurar_logs(level: str = "INFO") -> None:
    """Configura o logger da aplicação para escrever JSON em stdout."""

    _LOGGER.setLevel(level.upper())
    if not any(isinstance(h, logging.StreamHandler) for h in _LOGGER.handlers):
        handler = logging.StreamHandler(sys.stdout)
        handler.setFormatter(logging.Formatter("%(message)s"))
        _LOGGER.addHandler(handler)
    _LOGGER.propagate = False


def log_evento(evento: str, nivel: int = logging.INFO, **campos: Any) -> None:
    """Emite um evento JSON de linha única com timestamp UTC."""

    registro: dict[str, Any] = {
        "ts": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
        "nivel": logging.getLevelName(nivel),
        "evento": evento,
    }
    registro.update(campos)
    _LOGGER.log(nivel, json.dumps(registro, ensure_ascii=False, default=str))

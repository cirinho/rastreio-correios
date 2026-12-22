"""Configuração tipada e imutável da instância (12-factor, via ambiente)."""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Variáveis de ambiente da instância com os defaults da v1.

    A instância é imutável (`frozen=True`) e o `API_TOKEN` é `SecretStr`
    para nunca aparecer em `repr`, logs ou mensagens de erro.
    """

    model_config = SettingsConfigDict(
        env_file=None,
        env_file_encoding="utf-8",
        extra="ignore",
        frozen=True,
    )

    api_token: SecretStr = SecretStr("")
    port: int = Field(default=8000, ge=1, le=65535)

    cache_ttl_min: int = Field(default=60, ge=1)
    cache_neg_ttl_min: int = Field(default=15, ge=1)

    pace_max: int = Field(default=8, ge=1)
    pace_window_min: int = Field(default=10, ge=1)

    queue_max_size: int = Field(default=16, ge=1)
    queue_timeout_sec: int = Field(default=25, ge=1)

    turnstile_timeout_sec: int = Field(default=12, ge=1)

    chrome_cdp_url: str = "http://127.0.0.1:9333"
    chrome_user_data_dir: str = "/data/chrome-profile"
    chrome_no_sandbox: bool = True

    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    tz: str = "America/Sao_Paulo"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Retorna a configuração da instância (memoizada por processo)."""

    return Settings()

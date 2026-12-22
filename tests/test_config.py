"""Testes da configuração tipada."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.config import Settings, get_settings


def _limpar_ambiente(monkeypatch: pytest.MonkeyPatch) -> None:
    for chave in (
        "API_TOKEN",
        "PORT",
        "CACHE_TTL_MIN",
        "CACHE_NEG_TTL_MIN",
        "PACE_MAX",
        "PACE_WINDOW_MIN",
        "QUEUE_MAX_SIZE",
        "QUEUE_TIMEOUT_SEC",
        "TURNSTILE_TIMEOUT_SEC",
        "CHROME_CDP_URL",
        "CHROME_USER_DATA_DIR",
        "CHROME_NO_SANDBOX",
        "LOG_LEVEL",
        "TZ",
    ):
        monkeypatch.delenv(chave, raising=False)


def test_defaults_v1(monkeypatch: pytest.MonkeyPatch) -> None:
    _limpar_ambiente(monkeypatch)
    s = Settings()

    assert s.cache_ttl_min == 60
    assert s.cache_neg_ttl_min == 15
    assert s.pace_max == 8
    assert s.pace_window_min == 10
    assert s.queue_max_size == 16
    assert s.queue_timeout_sec == 25
    assert s.turnstile_timeout_sec == 12
    assert s.chrome_cdp_url == "http://127.0.0.1:9333"
    assert s.chrome_user_data_dir == "/data/chrome-profile"
    assert s.chrome_no_sandbox is True
    assert s.port == 8000
    assert s.log_level == "INFO"
    assert s.tz == "America/Sao_Paulo"
    assert s.api_token.get_secret_value() == ""


def test_sobrescrita_por_ambiente(monkeypatch: pytest.MonkeyPatch) -> None:
    _limpar_ambiente(monkeypatch)
    monkeypatch.setenv("CACHE_TTL_MIN", "45")
    monkeypatch.setenv("PACE_MAX", "5")
    monkeypatch.setenv("CHROME_NO_SANDBOX", "false")
    monkeypatch.setenv("LOG_LEVEL", "DEBUG")
    monkeypatch.setenv("API_TOKEN", "supersecreto")

    s = Settings()

    assert s.cache_ttl_min == 45
    assert s.pace_max == 5
    assert s.chrome_no_sandbox is False
    assert s.log_level == "DEBUG"
    assert s.api_token.get_secret_value() == "supersecreto"


def test_token_nao_aparece_em_repr(monkeypatch: pytest.MonkeyPatch) -> None:
    _limpar_ambiente(monkeypatch)
    monkeypatch.setenv("API_TOKEN", "supersecreto")

    s = Settings()

    assert "supersecreto" not in repr(s)
    assert "supersecreto" not in str(s)


def test_settings_imutavel() -> None:
    s = Settings()

    with pytest.raises(ValidationError):
        s.cache_ttl_min = 10  # type: ignore[misc]


def test_get_settings_memoizado(monkeypatch: pytest.MonkeyPatch) -> None:
    _limpar_ambiente(monkeypatch)
    get_settings.cache_clear()
    assert get_settings() is get_settings()
    get_settings.cache_clear()

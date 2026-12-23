"""Contrato do .env.example: todas as variáveis de runtime/entrypoint documentadas."""

from __future__ import annotations

import re
from pathlib import Path

from app.config import Settings

ENV_EXAMPLE = Path(__file__).resolve().parents[1] / ".env.example"
REPO_ROOT = Path(__file__).resolve().parents[1]

_DECL_RE = re.compile(r"^(?P<commented>#\s*)?(?P<key>[A-Z][A-Z0-9_]*)=(?P<value>.*)$")


def _parse_declarations() -> tuple[dict[str, str], dict[str, str]]:
    active: dict[str, str] = {}
    commented: dict[str, str] = {}
    for line in ENV_EXAMPLE.read_text(encoding="utf-8").splitlines():
        match = _DECL_RE.match(line.strip())
        if not match:
            continue
        target = commented if match.group("commented") else active
        target[match.group("key")] = match.group("value").strip()
    return active, commented


def test_env_example_covers_settings_entrypoint_internal_and_tests() -> None:
    active, commented = _parse_declarations()
    declared = set(active) | set(commented)

    settings_vars = {name.upper() for name in Settings.model_fields}
    entrypoint_only = {"API_TOKEN_FILE", "CHROME_CDP_PORT", "DISPLAY"}
    internals = {"PYTHONDONTWRITEBYTECODE", "PYTHONUNBUFFERED", "PIP_NO_CACHE_DIR", "HOME"}
    test_only = {"CORREIOS_SMOKE_CODIGO"}

    assert settings_vars <= declared, sorted(settings_vars - declared)
    assert entrypoint_only <= declared, sorted(entrypoint_only - declared)
    assert internals <= set(commented), sorted(internals - set(commented))
    assert test_only <= set(commented), sorted(test_only - set(commented))

    # Só as variáveis de runtime/entrypoint ficam ativas no exemplo; as internas
    # e as exclusivas de teste ficam comentadas.
    assert set(active) == settings_vars | entrypoint_only
    assert "API_TOKEN" not in commented
    assert active["API_TOKEN"] == ""
    assert active["API_TOKEN_FILE"] == ""


def _env_default(value: object) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if value is None:
        return ""
    return str(value)


def _entrypoint_default(name: str) -> str:
    text = (REPO_ROOT / "docker" / "entrypoint.sh").read_text(encoding="utf-8")
    match = re.search(rf"\$\{{{name}:-([^}}]+)\}}", text)
    assert match, f"default de {name} não encontrado no entrypoint"
    return match.group(1)


def test_env_example_defaults_match_documented_values() -> None:
    active, _ = _parse_declarations()
    # Deriva os defaults de Settings (fonte única do app) em vez de duplicá-los.
    expected = {
        name.upper(): _env_default(field.default)
        for name, field in Settings.model_fields.items()
    }
    # Variáveis usadas apenas pelo bootstrap do container.
    expected["CHROME_CDP_PORT"] = _entrypoint_default("CHROME_CDP_PORT")
    expected["DISPLAY"] = _entrypoint_default("DISPLAY")
    expected["API_TOKEN_FILE"] = ""
    assert active == expected

"""Testes offline dos scripts Docker (docker mocks, sem daemon/portal)."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]

DOCKER_MOCK = r'''#!/usr/bin/env python3
import json
import os
import sys
from pathlib import Path

root = Path(os.environ["MOCK_ROOT"])
root.mkdir(parents=True, exist_ok=True)
scenario = os.environ.get("MOCK_SCENARIO", "ok")
args = sys.argv[1:]
with (root / "docker_calls.jsonl").open("a", encoding="utf-8") as fh:
    fh.write(json.dumps(args) + "\n")


def emit(text="", code=0):
    if text:
        print(text)
    raise SystemExit(code)


if args[:1] == ["info"]:
    if any("Swarm.ControlAvailable" in arg for arg in args):
        not_manager = scenario in {"no-swarm-manager"}
        emit("false" if not_manager else "true")
    emit("")


if args[:2] == ["stack", "config"]:
    emit("", 1 if scenario == "bad-stack" else 0)


if args[:1] == ["network"]:
    if scenario == "missing-network":
        raise SystemExit(1)
    if any("{{.Driver}}" in arg for arg in args):
        emit("bridge" if scenario == "bad-network-driver" else "host")
    emit("")


if args[:1] == ["secret"]:
    if scenario == "missing-secret":
        raise SystemExit(1)
    emit("")


if args[:1] == ["image"]:
    if args[:2] == ["image", "inspect"]:
        if scenario == "missing-image-inspect" and any("{{.Id}}" in a for a in args):
            raise SystemExit(1)
        if any("{{.Id}}" in arg for arg in args):
            emit("sha256:testimage")
        if (root / "built").exists() or os.environ.get("MOCK_IMAGE_EXISTS") == "1":
            emit("")
        raise SystemExit(1)
    emit("")


if args[:1] == ["build"]:
    (root / "built").write_text("1", encoding="utf-8")
    if "-t" in args:
        (root / "last_image").write_text(args[args.index("-t") + 1], encoding="utf-8")
    emit("")


if args[:1] == ["run"]:
    if scenario == "bad-image-validate" and "--entrypoint" in args and "google-chrome-stable" in args:
        raise SystemExit(1)
    if "-d" in args:
        (root / "container").write_text("1", encoding="utf-8")
    emit("")


if args[:2] == ["service", "inspect"]:
    if scenario == "missing-service":
        raise SystemExit(1)
    fmt = args[-1] if len(args) > 2 else ""
    if "ContainerSpec.Image" in fmt:
        emit(os.environ.get("MOCK_SERVICE_IMAGE", "rastreio-correios:0.1.0"))
    if "Replicated.Replicas" in fmt:
        emit(os.environ.get("MOCK_REPLICAS", "1"))
    emit("")


if args[:2] == ["service", "ps"]:
    if scenario == "no-task":
        emit("task123|Starting 1 second ago")
    try:
        count = int(os.environ.get("MOCK_RUNNING_TASKS", "1"))
    except ValueError:
        count = 1
    names = ["task123", "task456", "task789"]
    emit(
        "\n".join(
            f"{names[i] if i < len(names) else f'task{i + 1}'}|Running 10 seconds ago"
            for i in range(count)
        )
    )


if args[:1] == ["ps"]:
    joined = " ".join(args)
    if "com.docker.swarm.task.id=" in joined:
        emit("" if scenario == "no-local-task" else "cid123")
    if "-aq" in args:
        emit("oldcid" if (root / "container").exists() else "")
    if "-q" in args:
        emit("cid123" if (root / "container").exists() else "")
    emit("")


if args[:1] == ["rm"]:
    (root / "container").unlink(missing_ok=True)
    emit("")


if args[:1] == ["inspect"]:
    joined = " ".join(args)
    if "Config.Image" in joined:
        emit(
            os.environ.get(
                "MOCK_CONTAINER_IMAGE",
                os.environ.get("MOCK_SERVICE_IMAGE", "rastreio-correios:0.1.0"),
            )
        )
    if "{{.Image}}" in joined:
        emit(os.environ.get("MOCK_CONTAINER_IMAGE_ID", "sha256:testimage"))
    if "NetworkSettings.Networks" in joined:
        emit(os.environ.get("MOCK_TASK_NETWORKS", "host "))
    if "State.Health.Status" in joined:
        emit("starting" if scenario == "unhealthy" else "healthy")
    emit("starting" if scenario == "unhealthy" else "healthy")


if args[:1] == ["exec"]:
    joined = " ".join(args)
    if "challenges.cloudflare.com" in joined:
        emit("000" if scenario == "ipv6-fail" else "200")
    if "/health" in joined:
        if scenario == "health-fail":
            emit('{"status":"degraded","chrome_conectado":false}')
        emit('{"status":"ok","chrome_conectado":true,"sessao_portal_pronta":false}')
    if "openapi.json" in joined:
        emit("503" if scenario == "openapi-fail" else "200")
    emit("")


if args[:1] == ["logs"]:
    emit("Traceback (most recent call last):" if scenario == "logs-fail" else "")

emit("")
'''

SS_MOCK = r'''#!/usr/bin/env python3
import os
from pathlib import Path

root = Path(os.environ["MOCK_ROOT"])
if (root / "container").exists() or os.environ.get("MOCK_PORT_IN_USE") == "1":
    print("LISTEN 0 4096 0.0.0.0:18000 0.0.0.0:*")
'''

CURL_MOCK = r'''#!/usr/bin/env bash
case "$*" in
  *challenges.cloudflare.com*)
    if [ "${MOCK_SCENARIO:-ok}" = "ipv6-fail" ]; then printf '000'; else printf '200'; fi
    ;;
  *-w*) printf '200' ;;
  *) printf '{"status":"ok","chrome_conectado":true}' ;;
esac
exit 0
'''


def _setup_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    (repo / "docker").mkdir(parents=True, exist_ok=True)
    for relative in (
        "docker/Dockerfile",
        "docker/entrypoint.sh",
        "docker/run.sh",
        "docker/deploy.sh",
        "docker/docker-compose.yml",
        "docker/rastreio-correios.yml",
        ".env.example",
    ):
        source = REPO_ROOT / relative
        target = repo / relative
        shutil.copy2(source, target)
        if target.suffix in {".sh"}:
            target.chmod(0o755)
    # o entrypoint precisa continuar executável no repo de teste
    (repo / "docker" / "entrypoint.sh").chmod(0o755)
    return repo


def _setup_mocks(tmp_path: Path) -> Path:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    (tmp_path / "mock").mkdir(exist_ok=True)
    for name, content in (("docker", DOCKER_MOCK), ("ss", SS_MOCK), ("curl", CURL_MOCK)):
        path = bin_dir / name
        path.write_text(content, encoding="utf-8")
        path.chmod(0o755)
    return bin_dir


def _run_script(
    tmp_path: Path,
    script: str,
    *args: str,
    scenario: str = "ok",
    image_exists: str = "0",
    extra_env: dict[str, str] | None = None,
) -> tuple[subprocess.CompletedProcess[str], list[list[str]]]:
    repo = _setup_repo(tmp_path)
    bin_dir = _setup_mocks(tmp_path)
    env = os.environ.copy()
    env.update(
        {
            "PATH": f"{bin_dir}:{env['PATH']}",
            "MOCK_ROOT": str(tmp_path / "mock"),
            "MOCK_SCENARIO": scenario,
            "MOCK_IMAGE_EXISTS": image_exists,
        }
    )
    if extra_env:
        env.update(extra_env)
    proc = subprocess.run(
        ["bash", str(repo / "docker" / script), *args],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )
    calls_file = tmp_path / "mock" / "docker_calls.jsonl"
    calls = []
    if calls_file.exists():
        for line in calls_file.read_text(encoding="utf-8").splitlines():
            if line.strip():
                calls.append(json.loads(line))
    return proc, calls


def _assert_no_mutation(calls: list[list[str]]) -> None:
    forbidden = (
        ["stack", "deploy"],
        ["stack", "rm"],
        ["service", "update"],
        ["service", "rollback"],
        ["rm"],
        ["container", "prune"],
        ["system", "prune"],
    )
    for call in calls:
        for prefix in forbidden:
            assert call[: len(prefix)] != prefix, f"chamada mutante inesperada: {call}"


# ----------------------------- deploy.sh ----------------------------------


def test_deploy_build_generates_immutable_tag_and_validates_offline(tmp_path: Path) -> None:
    proc, calls = _run_script(tmp_path, "deploy.sh", "--build")
    assert proc.returncode == 0, proc.stderr
    assert "Imagem construída e validada: rastreio-correios:nogit-" in proc.stdout
    assert re.search(r"rastreio-correios:nogit-py3\.12-\d{8}T\d{6}-\d+", proc.stdout)
    _assert_no_mutation(calls)

    build = next(call for call in calls if call[:1] == ["build"])
    assert "-f" in build and build[build.index("-f") + 1] == "docker/Dockerfile"
    assert "--platform" in build and build[build.index("--platform") + 1] == "linux/amd64"
    run_calls = [call for call in calls if call[:1] == ["run"]]
    assert run_calls
    assert all("--network" in call and "none" in call for call in run_calls)
    assert any("--entrypoint" in call and "/app/.venv/bin/python" in call for call in run_calls)
    assert any("google-chrome-stable" in call for call in run_calls)
    assert any("--entrypoint" in call and "sh" in call for call in run_calls)


def test_deploy_build_fails_if_image_validation_fails(tmp_path: Path) -> None:
    proc, calls = _run_script(tmp_path, "deploy.sh", "--build", scenario="bad-image-validate")
    assert proc.returncode != 0
    assert "Google Chrome" in proc.stderr
    _assert_no_mutation(calls)


def test_deploy_preflight_ok_checks_prereqs_without_mutation(tmp_path: Path) -> None:
    proc, calls = _run_script(tmp_path, "deploy.sh", "--preflight")
    assert proc.returncode == 0, proc.stderr
    assert "Pré-requisitos OK" in proc.stdout
    flat = [" ".join(call) for call in calls]
    assert any("stack config" in call for call in flat)
    assert any("network inspect host" in call for call in flat)
    assert any("secret inspect rastreio_correios_api_token" in call for call in flat)
    assert not any(call.startswith("build") for call in flat)
    _assert_no_mutation(calls)


@pytest.mark.parametrize(
    ("scenario", "expected"),
    [
        ("missing-secret", "Secret externo"),
        ("missing-network", "Rede externa"),
        ("bad-network-driver", "driver"),
        ("no-swarm-manager", "manager do Docker Swarm"),
        ("bad-stack", "docker stack config"),
    ],
)
def test_deploy_preflight_fails_on_missing_prerequisite(
    tmp_path: Path, scenario: str, expected: str
) -> None:
    proc, calls = _run_script(tmp_path, "deploy.sh", "--preflight", scenario=scenario)
    assert proc.returncode != 0
    assert expected in proc.stderr
    _assert_no_mutation(calls)
    assert not any(call[:1] == ["build"] for call in calls)


def test_deploy_verify_only_checks_health_openapi_and_ipv6(tmp_path: Path) -> None:
    proc, calls = _run_script(
        tmp_path,
        "deploy.sh",
        "--verify-only",
        "--image",
        "rastreio-correios:0.1.0",
    )
    assert proc.returncode == 0, proc.stderr
    assert "Serviço verificado com sucesso" in proc.stdout
    assert "IPv6 200" in proc.stdout
    _assert_no_mutation(calls)
    flat = [" ".join(call) for call in calls]
    assert any("service inspect rastreio-correios_rastreio-correios" in call for call in flat)
    assert any(
        "service ps --no-trunc --format" in call for call in flat
    )
    assert not any("desired-state" in call for call in flat)
    assert any(
        "ps -q --no-trunc --filter label=com.docker.swarm.task.id=task123" in call
        for call in flat
    )
    assert any(
        "inspect --format {{.Config.Image}} cid123" in call for call in flat
    )
    assert any(
        "NetworkSettings.Networks" in call and "inspect" in call for call in flat
    )
    assert any("exec cid123" in call and "/health" in call for call in flat)
    assert any("exec cid123" in call and "openapi.json" in call for call in flat)
    assert any("exec cid123" in call and "challenges.cloudflare.com" in call for call in flat)


def test_deploy_verify_rejects_replicas_other_than_one(tmp_path: Path) -> None:
    proc, calls = _run_script(
        tmp_path, "deploy.sh", "--verify-only", extra_env={"MOCK_REPLICAS": "2"}
    )
    assert proc.returncode != 0
    assert "INV-2" in proc.stderr
    _assert_no_mutation(calls)
    assert not any(call[:1] == ["exec"] for call in calls)


def test_deploy_verify_rejects_multiple_running_tasks(tmp_path: Path) -> None:
    proc, calls = _run_script(
        tmp_path, "deploy.sh", "--verify-only", extra_env={"MOCK_RUNNING_TASKS": "2"}
    )
    assert proc.returncode != 0
    assert "INV-2" in proc.stderr
    _assert_no_mutation(calls)
    assert not any(call[:1] == ["exec"] for call in calls)


def test_deploy_verify_requires_task_running_on_local_node(tmp_path: Path) -> None:
    proc, calls = _run_script(tmp_path, "deploy.sh", "--verify-only", scenario="no-local-task")
    assert proc.returncode != 0
    assert "neste nó" in proc.stderr
    _assert_no_mutation(calls)
    assert not any(call[:1] == ["exec"] for call in calls)


def test_deploy_verify_requires_host_network_on_task(tmp_path: Path) -> None:
    proc, calls = _run_script(
        tmp_path,
        "deploy.sh",
        "--verify-only",
        extra_env={"MOCK_TASK_NETWORKS": "bridge "},
    )
    assert proc.returncode != 0
    assert "rede host" in proc.stderr
    _assert_no_mutation(calls)
    assert not any(call[:1] == ["exec"] for call in calls)


def test_deploy_verify_requires_task_container_image_match(tmp_path: Path) -> None:
    proc, calls = _run_script(
        tmp_path,
        "deploy.sh",
        "--verify-only",
        extra_env={"MOCK_CONTAINER_IMAGE": "rastreio-correios:9.9.9"},
    )
    assert proc.returncode != 0
    assert "diferente da imagem do serviço" in proc.stderr
    _assert_no_mutation(calls)
    assert not any(call[:1] == ["exec"] for call in calls)


def test_deploy_verify_normalizes_service_image_digest(tmp_path: Path) -> None:
    imagem_com_digest = "rastreio-correios:0.1.0@sha256:abc123"
    proc, _ = _run_script(
        tmp_path,
        "deploy.sh",
        "--verify-only",
        "--image",
        "rastreio-correios:0.1.0",
        extra_env={"MOCK_SERVICE_IMAGE": imagem_com_digest},
    )
    assert proc.returncode == 0, proc.stderr
    assert imagem_com_digest in proc.stdout

    proc, _ = _run_script(
        tmp_path,
        "deploy.sh",
        "--verify-only",
        "--image",
        imagem_com_digest,
        extra_env={"MOCK_SERVICE_IMAGE": imagem_com_digest},
    )
    assert proc.returncode == 0, proc.stderr

    proc, _ = _run_script(
        tmp_path,
        "deploy.sh",
        "--verify-only",
        "--image",
        "rastreio-correios:0.2.0@sha256:outro",
        extra_env={"MOCK_SERVICE_IMAGE": imagem_com_digest},
    )
    assert proc.returncode != 0
    assert "diferente" in proc.stderr or "digest" in proc.stderr

    proc, _ = _run_script(
        tmp_path,
        "deploy.sh",
        "--verify-only",
        extra_env={"MOCK_SERVICE_IMAGE": "rastreio-correios:latest@sha256:abc123"},
    )
    assert proc.returncode != 0
    assert ":latest" in proc.stderr


def test_deploy_verify_rejects_different_task_digest(tmp_path: Path) -> None:
    proc, calls = _run_script(
        tmp_path,
        "deploy.sh",
        "--verify-only",
        "--image",
        "rastreio-correios:0.1.0@sha256:abc123",
        extra_env={
            "MOCK_SERVICE_IMAGE": "rastreio-correios:0.1.0@sha256:abc123",
            "MOCK_CONTAINER_IMAGE": "rastreio-correios:0.1.0@sha256:def456",
            "MOCK_CONTAINER_IMAGE_ID": "sha256:outro",
        },
    )
    assert proc.returncode != 0
    assert "digest" in proc.stderr or "ID" in proc.stderr
    _assert_no_mutation(calls)
    assert not any(call[:1] == ["exec"] for call in calls)


def test_deploy_verify_rejects_task_image_id_mismatch(tmp_path: Path) -> None:
    proc, calls = _run_script(
        tmp_path,
        "deploy.sh",
        "--verify-only",
        "--image",
        "rastreio-correios:0.1.0@sha256:abc123",
        extra_env={
            "MOCK_SERVICE_IMAGE": "rastreio-correios:0.1.0@sha256:abc123",
            "MOCK_CONTAINER_IMAGE": "rastreio-correios:0.1.0@sha256:abc123",
            "MOCK_CONTAINER_IMAGE_ID": "sha256:outro",
        },
    )
    assert proc.returncode != 0
    assert "ID" in proc.stderr
    _assert_no_mutation(calls)
    assert not any(call[:1] == ["exec"] for call in calls)


def test_deploy_verify_fails_without_ipv6(tmp_path: Path) -> None:
    proc, calls = _run_script(tmp_path, "deploy.sh", "--verify-only", scenario="ipv6-fail")
    assert proc.returncode != 0
    assert "IPv6" in proc.stderr
    _assert_no_mutation(calls)


@pytest.mark.parametrize(
    ("scenario", "expected"),
    [
        ("unhealthy", "healthy"),
        ("health-fail", "/health"),
        ("openapi-fail", "/openapi.json"),
        ("no-task", "Nenhuma task"),
        ("missing-service", "não encontrado"),
        ("logs-fail", "Erro recente"),
    ],
)
def test_deploy_verify_fails_on_unhealthy_target(
    tmp_path: Path, scenario: str, expected: str
) -> None:
    proc, _ = _run_script(tmp_path, "deploy.sh", "--verify-only", scenario=scenario)
    assert proc.returncode != 0
    assert expected in proc.stderr


def test_deploy_verify_rejects_image_mismatch_and_latest(tmp_path: Path) -> None:
    proc, _ = _run_script(
        tmp_path,
        "deploy.sh",
        "--verify-only",
        "--image",
        "rastreio-correios:0.2.0",
    )
    assert proc.returncode != 0
    assert "diferente" in proc.stderr

    proc, _ = _run_script(
        tmp_path,
        "deploy.sh",
        "--verify-only",
        extra_env={"MOCK_SERVICE_IMAGE": "rastreio-correios:latest"},
    )
    assert proc.returncode != 0
    assert ":latest" in proc.stderr


def test_deploy_rejects_image_option_without_verify(tmp_path: Path) -> None:
    proc, calls = _run_script(tmp_path, "deploy.sh", "--build", "--image", "x")
    assert proc.returncode != 0
    assert "--image" in proc.stderr
    assert not calls


# ------------------------------- run.sh -----------------------------------


def test_run_script_runs_from_docker_dir_and_creates_token(tmp_path: Path) -> None:
    proc, calls = _run_script(tmp_path, "run.sh", "--yes", "--port", "18000")
    assert proc.returncode == 0, proc.stderr
    assert "Sistema no ar: http://localhost:18000" in proc.stdout
    env_file = tmp_path / "repo" / ".env"
    assert env_file.exists()
    assert oct(env_file.stat().st_mode & 0o777) == "0o600"
    content = env_file.read_text(encoding="utf-8")
    match = re.search(r"^API_TOKEN=([0-9a-f]{64})$", content, re.M)
    assert match, "run.sh deveria gerar API_TOKEN com 64 hex"
    assert match.group(1) not in proc.stdout

    build = next(call for call in calls if call[:1] == ["build"])
    assert build[build.index("-f") + 1] == "docker/Dockerfile"
    run_call = next(call for call in calls if call[:1] == ["run"])
    joined = " ".join(run_call)
    assert "--network host" in joined
    assert "--restart unless-stopped" in joined
    assert "--env-file .env" in joined
    assert "-e PORT=18000" in joined
    assert "-v rastreio-chrome:/data/chrome-profile" in joined
    assert " -p " not in f" {joined} "
    assert any(call[:1] == ["exec"] and "challenges.cloudflare.com" in " ".join(call) for call in calls)


def test_run_script_fails_without_ipv6_without_claiming_system_up(tmp_path: Path) -> None:
    proc, _ = _run_script(tmp_path, "run.sh", "--yes", scenario="ipv6-fail")
    assert proc.returncode != 0
    assert "IPv6" in proc.stderr
    assert "Sistema no ar" not in proc.stdout


def test_run_script_rejects_invalid_port_before_build(tmp_path: Path) -> None:
    proc, calls = _run_script(tmp_path, "run.sh", "--port", "70000")
    assert proc.returncode != 0
    assert "porta inválida" in proc.stderr.lower()
    assert not any(call[:1] == ["build"] for call in calls)
    assert not any(call[:1] == ["run"] for call in calls)
    assert not (tmp_path / "repo" / ".env").exists()


def test_run_script_rejects_empty_port_before_env(tmp_path: Path) -> None:
    proc, calls = _run_script(tmp_path, "run.sh", "--port", "")
    assert proc.returncode != 0
    assert "porta inválida" in proc.stderr.lower()
    assert not calls
    assert not (tmp_path / "repo" / ".env").exists()


def test_run_script_rejects_numeric_overflow_port(tmp_path: Path) -> None:
    proc, calls = _run_script(tmp_path, "run.sh", "--port", "9223372036854775808")
    assert proc.returncode != 0
    assert "porta inválida" in proc.stderr.lower()
    assert not calls
    assert not (tmp_path / "repo" / ".env").exists()


def test_run_script_respects_api_token_file_without_generating_token(tmp_path: Path) -> None:
    _setup_repo(tmp_path)
    env_example = (tmp_path / "repo" / ".env.example").read_text(encoding="utf-8")
    env_content = env_example.replace(
        "API_TOKEN_FILE=\n",
        "API_TOKEN_FILE=/run/secrets/rastreio_correios_api_token\n",
        1,
    )
    assert env_content != env_example
    (tmp_path / "repo" / ".env").write_text(env_content, encoding="utf-8")

    proc, calls = _run_script(tmp_path, "run.sh", "--yes")
    assert proc.returncode == 0, proc.stderr
    assert "Token gerado" not in proc.stdout
    content = (tmp_path / "repo" / ".env").read_text(encoding="utf-8")
    assert re.search(r"^API_TOKEN=\s*$", content, re.M)
    assert "API_TOKEN_FILE=/run/secrets/rastreio_correios_api_token" in content
    assert any(call[:1] == ["run"] for call in calls)


def test_run_script_skips_build_when_image_exists(tmp_path: Path) -> None:
    proc, calls = _run_script(tmp_path, "run.sh", "--yes", image_exists="1")
    assert proc.returncode == 0, proc.stderr
    assert not any(call[:1] == ["build"] for call in calls)
    assert any(call[:1] == ["run"] for call in calls)


def test_run_script_removes_old_container_before_port_check(tmp_path: Path) -> None:
    proc, calls = _run_script(tmp_path, "run.sh", "--yes")
    assert proc.returncode == 0, proc.stderr
    proc2, calls2 = _run_script_existing_container(tmp_path)
    assert proc2.returncode == 0, proc2.stderr
    flat2 = [" ".join(call) for call in calls2]
    assert any(call.startswith("rm -f rastreio-correios") for call in flat2)
    assert any(call.startswith("run -d") for call in flat2)


def _run_script_existing_container(tmp_path: Path) -> tuple[subprocess.CompletedProcess[str], list[list[str]]]:
    repo = tmp_path / "repo"
    bin_dir = tmp_path / "bin"
    env = os.environ.copy()
    env.update(
        {
            "PATH": f"{bin_dir}:{env['PATH']}",
            "MOCK_ROOT": str(tmp_path / "mock"),
            "MOCK_SCENARIO": "ok",
            "MOCK_IMAGE_EXISTS": "1",
        }
    )
    (tmp_path / "mock" / "container").write_text("1", encoding="utf-8")
    (tmp_path / "mock" / "docker_calls.jsonl").unlink(missing_ok=True)
    proc = subprocess.run(
        ["bash", str(repo / "docker" / "run.sh"), "--yes"],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )
    calls_file = tmp_path / "mock" / "docker_calls.jsonl"
    calls = [json.loads(line) for line in calls_file.read_text(encoding="utf-8").splitlines() if line.strip()]
    return proc, calls

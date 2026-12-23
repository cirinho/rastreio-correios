#!/usr/bin/env bash
# =============================================================================
# deploy.sh — prepara/valida a imagem e verifica o serviço Swarm implantado
# =============================================================================
# Este script NÃO executa `docker stack deploy`, `docker service update` nem
# altera o YAML/stack. Ele constrói uma imagem com tag imutável, valida a
# imagem offline, valida pré-requisitos do Swarm e verifica o serviço que já
# está em execução (réplica única, saúde, OpenAPI e saída IPv6).
# A aplicação da atualização da stack deve ser feita no gerenciador da stack.
# =============================================================================

set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT"

STACK_NAME="rastreio-correios"
STACK_FILE="docker/rastreio-correios.yml"
SERVICE_NAME="${STACK_NAME}_rastreio-correios"
SECRET_NAME="rastreio_correios_api_token"
EXTERNAL_NETWORK="host"
IMAGE_NAME="rastreio-correios"
DOCKERFILE="docker/Dockerfile"
PLATFORM="linux/amd64"

MODE=""
VERIFY_IMAGE=""

log() { printf '[deploy] %s\n' "$*"; }
die() { printf '[deploy] Erro: %s\n' "$*" >&2; exit 1; }

usage() {
  cat <<'EOF'
Uso: ./docker/deploy.sh [modo] [opções]

Modos:
  (sem argumento), --build     Constrói e valida uma imagem com tag imutável,
                               mostra a referência e o próximo passo
  --preflight                  Valida Docker, stack, Swarm, rede host e secret
                               sem alterar nenhum recurso
  --verify-only [--image REF]  Verifica o serviço já implantado: uma réplica,
                               task saudável, /health, /openapi.json e IPv6
  --help, -h                   Mostra esta ajuda

Observações:
  - O script nunca altera stack, serviços, segredos ou volumes.
  - --verify-only não consulta o portal dos Correios; só usa /health,
    /openapi.json e o teste IPv6 contra challenges.cloudflare.com.
  - A referência da imagem na stack deve ser atualizada no gerenciador da
    stack; este script apenas prepara e verifica.
EOF
}

while [ "$#" -gt 0 ]; do
  case "$1" in
    --build)
      [ -z "$MODE" ] || die "Escolha apenas um modo."
      MODE="build"; shift ;;
    --preflight)
      [ -z "$MODE" ] || die "Escolha apenas um modo."
      MODE="preflight"; shift ;;
    --verify-only)
      [ -z "$MODE" ] || die "Escolha apenas um modo."
      MODE="verify"; shift ;;
    --image)
      [ "$#" -ge 2 ] || die "--image exige uma referência."
      VERIFY_IMAGE="$2"; shift 2 ;;
    --help|-h)
      usage; exit 0 ;;
    *)
      usage >&2
      die "Argumento inválido: $1" ;;
  esac
done

if [ -n "$VERIFY_IMAGE" ] && [ "$MODE" != "verify" ]; then
  die "--image só pode ser usado com --verify-only."
fi
[ -n "$MODE" ] || MODE="build"

preflight_static() {
  command -v docker >/dev/null 2>&1 || die "Docker CLI não encontrado no PATH."
  docker info >/dev/null 2>&1 || die "Daemon do Docker inacessível."
  [ -f "$DOCKERFILE" ] || die "Dockerfile ausente: $DOCKERFILE."
  [ -f "$STACK_FILE" ] || die "Stack de referência ausente: $STACK_FILE."
  [ -x "docker/entrypoint.sh" ] || die "Entrypoint ausente ou sem permissão: docker/entrypoint.sh."
  docker stack config -c "$STACK_FILE" >/dev/null 2>&1 \
    || die "O arquivo $STACK_FILE não passou em docker stack config."
  if grep -Eq '^[[:space:]]*image:[[:space:]]*[^#]*:latest([[:space:]]|$)' "$STACK_FILE"; then
    die "$STACK_FILE usa imagem com tag mutável :latest."
  fi
}

preflight_swarm() {
  local control
  control="$(docker info --format '{{.Swarm.ControlAvailable}}' 2>/dev/null || true)"
  [ "$control" = "true" ] || die "Este nó não é um manager do Docker Swarm."

  docker network inspect "$EXTERNAL_NETWORK" >/dev/null 2>&1 \
    || die "Rede externa '$EXTERNAL_NETWORK' não encontrada no Swarm."
  local network_driver
  network_driver="$(docker network inspect "$EXTERNAL_NETWORK" --format '{{.Driver}}' 2>/dev/null || true)"
  [ "$network_driver" = "host" ] \
    || die "Rede '$EXTERNAL_NETWORK' tem driver '$network_driver'; esperado 'host'."

  docker secret inspect "$SECRET_NAME" >/dev/null 2>&1 \
    || die "Secret externo '$SECRET_NAME' não encontrado no Swarm."
}

build_image() {
  local git_short tag image_id
  git_short="$(git rev-parse --short HEAD 2>/dev/null || echo nogit)"
  tag="${git_short}-py3.12-$(date -u +%Y%m%dT%H%M%S)-$$"
  IMAGE="${IMAGE_NAME}:${tag}"
  case "$IMAGE" in
    *:latest) die "Tag mutável :latest não é permitida." ;;
  esac

  if docker image inspect "$IMAGE" >/dev/null 2>&1; then
    die "A tag $IMAGE já existe; execute novamente para gerar outra tag."
  fi

  log "Construindo imagem $IMAGE..."
  docker build --pull --platform "$PLATFORM" -f "$DOCKERFILE" -t "$IMAGE" .

  image_id="$(docker image inspect "$IMAGE" --format '{{.Id}}' 2>/dev/null || true)"
  [ -n "$image_id" ] || die "Não foi possível inspecionar a imagem construída."

  log "Validando a imagem offline (sem rede)..."
  docker run --rm --network none --entrypoint /app/.venv/bin/python "$IMAGE" \
    -c 'import app.main, app.config' \
    || die "Falha ao importar app.main/app.config dentro da imagem."
  docker run --rm --network none --entrypoint google-chrome-stable "$IMAGE" \
    --version >/dev/null \
    || die "Google Chrome não executou dentro da imagem."
  docker run --rm --network none --entrypoint sh "$IMAGE" -c \
    'test -x /usr/local/bin/entrypoint.sh && test "$(id -un)" = "appuser" && ! find /app -maxdepth 3 -name ".env*" -print -quit | grep -q .' \
    || die "Falha na validação de entrypoint, usuário appuser ou ausência de .env* em /app."

  cat <<EOF
Imagem construída e validada: $IMAGE
ID da imagem: $image_id
Manifesto de referência: $STACK_FILE

Próximo passo:
  Atualize a referência da imagem da stack para $IMAGE no gerenciador da stack
  e aplique a atualização. Este script não altera a stack nem serviços.
EOF
}

verify_only() {
  preflight_static
  preflight_swarm

  local image_spec image_ref verify_ref replicas running_tasks running_count task_id
  local task_cids task_cid_count task_cid task_image task_image_ref task_digest
  local service_digest service_image_id task_image_id task_networks
  local health_status health_body openapi_status ipv6_status logs_error
  image_spec="$(docker service inspect "$SERVICE_NAME" \
    --format '{{.Spec.TaskTemplate.ContainerSpec.Image}}' 2>/dev/null || true)"
  [ -n "$image_spec" ] || die "Serviço '$SERVICE_NAME' não encontrado no Swarm."
  image_ref="${image_spec%%@*}"
  case "$image_ref" in
    *:latest) die "O serviço usa tag mutável :latest; use uma tag imutável." ;;
  esac
  if [ -n "$VERIFY_IMAGE" ]; then
    verify_ref="${VERIFY_IMAGE%%@*}"
    [ "$verify_ref" = "$image_ref" ] \
      || die "Imagem implantada é '$image_spec', diferente da esperada '$VERIFY_IMAGE'."
    case "$VERIFY_IMAGE" in
      *@sha256:*)
        [ "$VERIFY_IMAGE" = "$image_spec" ] \
          || die "A imagem esperada inclui digest diferente do implantado ('$image_spec')."
        ;;
    esac
  fi

  replicas="$(docker service inspect "$SERVICE_NAME" \
    --format '{{.Spec.Mode.Replicated.Replicas}}' 2>/dev/null || true)"
  [ "$replicas" = "1" ] \
    || die "Serviço com replicas='${replicas:-desconhecido}'; INV-2 exige exatamente 1 réplica."

  running_tasks="$(docker service ps --no-trunc \
    --format '{{.ID}}|{{.CurrentState}}' "$SERVICE_NAME" 2>/dev/null || true)"
  running_count="$(printf '%s\n' "$running_tasks" \
    | awk -F'|' '$2 ~ /^Running/ {c++} END {print c+0}')"
  if [ "$running_count" = "0" ]; then
    die "Nenhuma task Running encontrada para '$SERVICE_NAME'."
  fi
  [ "$running_count" = "1" ] \
    || die "Serviço com ${running_count} tasks Running; INV-2 exige exatamente 1."
  task_id="$(printf '%s\n' "$running_tasks" \
    | awk -F'|' '$2 ~ /^Running/ {print $1; exit}')"
  [ -n "$task_id" ] || die "Nenhuma task Running encontrada para '$SERVICE_NAME'."

  task_cids="$(docker ps -q --no-trunc --filter "label=com.docker.swarm.task.id=${task_id}" 2>/dev/null || true)"
  task_cid_count="$(printf '%s\n' "$task_cids" | awk 'NF {c++} END {print c+0}')"
  [ "$task_cid_count" = "1" ] \
    || die "Task Running '$task_id' não está neste nó (containers locais encontrados: $task_cid_count). Execute --verify-only no nó que hospeda a task."
  task_cid="$(printf '%s\n' "$task_cids" | awk 'NF {print; exit}')"

  task_image="$(docker inspect --format '{{.Config.Image}}' "$task_cid" 2>/dev/null || true)"
  task_image_ref="${task_image%%@*}"
  [ "$task_image_ref" = "$image_ref" ] \
    || die "A task '$task_id' usa imagem '${task_image:-desconhecida}', diferente da imagem do serviço '$image_ref'."

  task_digest=""
  case "$task_image" in
    *@sha256:*) task_digest="${task_image#*@}" ;;
  esac
  service_digest=""
  case "$image_spec" in
    *@sha256:*) service_digest="${image_spec#*@}" ;;
  esac
  if [ -n "$service_digest" ]; then
    if [ -n "$task_digest" ] && [ "$task_digest" != "$service_digest" ]; then
      die "A task '$task_id' usa digest '${task_digest}', diferente do digest do serviço '${service_digest}'."
    fi
    service_image_id="$(docker image inspect "$image_spec" \
      --format '{{.Id}}' 2>/dev/null || true)"
    [ -n "$service_image_id" ] \
      || die "Não foi possível inspecionar localmente a imagem '$image_spec'."
    task_image_id="$(docker inspect --format '{{.Image}}' "$task_cid" 2>/dev/null || true)"
    [ "$task_image_id" = "$service_image_id" ] \
      || die "A task '$task_id' usa imagem (ID '${task_image_id:-desconhecido}'), diferente da imagem do serviço '$image_spec' (ID '$service_image_id')."
  fi

  task_networks="$(docker inspect --format '{{range $k, $v := .NetworkSettings.Networks}}{{$k}} {{end}}' "$task_cid" 2>/dev/null || true)"
  case " ${task_networks} " in
    *" host "*) ;;
    *) die "A task '$task_id' não está ligada à rede host (redes: '${task_networks:-nenhuma}')." ;;
  esac

  health_status="$(docker inspect --format '{{.State.Health.Status}}' "$task_cid" 2>/dev/null || true)"
  [ "$health_status" = "healthy" ] \
    || die "Task '$task_id' não está healthy (estado: '${health_status:-desconhecido}')."

  health_body="$(docker exec "$task_cid" sh -c \
    'curl -fsS "http://127.0.0.1:${PORT:-8000}/health"' 2>/dev/null || true)"
  printf '%s' "$health_body" | grep -Eq '"status"[[:space:]]*:[[:space:]]*"ok"' \
    || die "/health não retornou status ok."
  printf '%s' "$health_body" | grep -Eq '"chrome_conectado"[[:space:]]*:[[:space:]]*true' \
    || die "/health não confirmou chrome_conectado=true."

  openapi_status="$(docker exec "$task_cid" sh -c \
    'curl -fsS -o /dev/null -w "%{http_code}" "http://127.0.0.1:${PORT:-8000}/openapi.json"' 2>/dev/null || true)"
  [ "$openapi_status" = "200" ] \
    || die "/openapi.json retornou HTTP '${openapi_status:-vazio}' (esperado 200)."

  ipv6_status="$(docker exec "$task_cid" curl -6 -fsS --max-time 10 -o /dev/null \
    -w '%{http_code}' https://challenges.cloudflare.com 2>/dev/null || true)"
  [ "$ipv6_status" = "200" ] \
    || die "Sem saída IPv6 do container (challenges.cloudflare.com retornou '${ipv6_status:-vazio}', esperado 200)."

  logs_error="$(docker logs --since 2m "$task_cid" 2>&1 \
    | grep -E 'Traceback|processo base encerrado' || true)"
  [ -z "$logs_error" ] || die "Erro recente nos logs do container: $logs_error"

  log "Serviço verificado com sucesso: $SERVICE_NAME"
  log "Imagem implantada: $image_spec"
  log "Task saudável: $task_id (1 réplica, rede host, /health ok, /openapi.json 200, IPv6 200)."
}

case "$MODE" in
  build)
    preflight_static
    build_image
    ;;
  preflight)
    preflight_static
    preflight_swarm
    if docker service inspect "$SERVICE_NAME" >/dev/null 2>&1; then
      log "Serviço existente: $SERVICE_NAME"
    else
      log "Serviço ainda ausente no Swarm: $SERVICE_NAME"
    fi
    log "Pré-requisitos OK; nenhuma alteração aplicada."
    ;;
  verify)
    verify_only
    ;;
esac

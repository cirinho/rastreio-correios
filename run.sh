#!/usr/bin/env bash
# Sobe o sistema rastreio-correios em Docker a partir de um .env na raiz do repositório.
# O token Bearer é gerado automaticamente se estiver vazio, sem nunca ser exibido.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$REPO_ROOT"

ENV_EXAMPLE=".env.example"
ENV_FILE=".env"
IMAGE="rastreio-correios:local"
CONTAINER="rastreio-correios"
VOLUME="rastreio-chrome"
DEFAULT_PORT=8000
CONTAINER_PORT=8000

BUILD=0
HELP=0

usage() {
  cat <<EOF
Uso: ./run.sh [opções]

Opções:
  --build   Força o rebuild da imagem Docker
  --help    Mostra esta ajuda
EOF
}

for arg in "$@"; do
  case "$arg" in
    --build) BUILD=1 ;;
    --help) HELP=1 ;;
    *) echo "Argumento desconhecido: $arg" >&2; exit 1 ;;
  esac
done

if [ "$HELP" = "1" ]; then
  usage
  exit 0
fi

if ! command -v docker >/dev/null 2>&1; then
  echo "Erro: Docker não encontrado no PATH." >&2
  exit 1
fi

if ! docker info >/dev/null 2>&1; then
  echo "Erro: daemon do Docker não está acessível. Inicie o Docker e tente de novo." >&2
  exit 1
fi

# 1) Garante o .env.example (chave API_TOKEN).
if [ ! -f "$ENV_EXAMPLE" ]; then
  cat >"$ENV_EXAMPLE" <<'EOF'
# Copie para .env (o run.sh faz isso automaticamente se .env não existir):
#   cp .env.example .env
#
# Token Bearer obrigatório nas rotas /v1/rastreio*.
# Se vazio, o run.sh gera um token automaticamente com openssl rand -hex 32.
API_TOKEN=

# Opcionais (padrões da API):
# CACHE_TTL_MIN=60
# CACHE_NEG_TTL_MIN=15
# PACE_MAX=8
# PACE_WINDOW_MIN=10
# QUEUE_MAX_SIZE=16
# QUEUE_TIMEOUT_SEC=25
# TURNSTILE_TIMEOUT_SEC=12
# LOG_LEVEL=INFO
# TZ=America/Sao_Paulo
EOF
  echo "Criado $ENV_EXAMPLE (chave API_TOKEN)."
fi

# 2) Garante o .env a partir do exemplo.
if [ ! -f "$ENV_FILE" ]; then
  cp "$ENV_EXAMPLE" "$ENV_FILE"
  echo "Criado $ENV_FILE a partir de $ENV_EXAMPLE."
fi
chmod 600 "$ENV_FILE"

# 3) Gera o token se vazio/ausente, sem exibi-lo no terminal.
gerar_token() {
  if ! command -v openssl >/dev/null 2>&1; then
    echo "Erro: openssl não encontrado. Gere um token e preencha API_TOKEN no .env:" >&2
    echo "  openssl rand -hex 32" >&2
    exit 1
  fi
  local token
  token="$(openssl rand -hex 32)"
  if grep -q '^API_TOKEN=' "$ENV_FILE"; then
    sed -i.bak "s|^API_TOKEN=.*|API_TOKEN=${token}|" "$ENV_FILE"
    rm -f "${ENV_FILE}.bak"
  else
    printf 'API_TOKEN=%s\n' "$token" >>"$ENV_FILE"
  fi
  echo "Token gerado e salvo em $ENV_FILE (valor não exibido)."
}

if ! grep -q '^API_TOKEN=[^[:space:]]' "$ENV_FILE"; then
  gerar_token
fi

# 4) Porta: padrão 8000 ou custom.
porta="$DEFAULT_PORT"
read -r -p "Usar a porta padrão ${DEFAULT_PORT}? [Y/n] " resposta
case "${resposta:-}" in
  [Nn]*)
    while true; do
      read -r -p "Qual porta usar? " porta
      if [[ "$porta" =~ ^[0-9]+$ ]] && [ "$porta" -ge 1 ] && [ "$porta" -le 65535 ]; then
        break
      fi
      echo "Porta inválida: use um inteiro entre 1 e 65535." >&2
    done
    ;;
esac

if command -v ss >/dev/null 2>&1 && [ -n "$(ss -tlnH "sport = :${porta}" 2>/dev/null)" ]; then
  echo "Erro: porta ${porta} já está em uso. Escolha outra." >&2
  exit 1
fi

# 5) Build da imagem (se faltar ou com --build).
if [ "$BUILD" = "1" ] || ! docker image inspect "$IMAGE" >/dev/null 2>&1; then
  echo "Buildando imagem ${IMAGE}..."
  docker build -t "$IMAGE" .
fi

# 6) Substitui container anterior, se existir.
if [ -n "$(docker ps -aq -f "name=^${CONTAINER}$")" ]; then
  echo "Substituindo container ${CONTAINER} existente..."
  docker rm -f "$CONTAINER" >/dev/null
fi

# 7) Sobe o container.
docker run -d --name "$CONTAINER" \
  -p "${porta}:${CONTAINER_PORT}" \
  --shm-size=512m \
  -v "${VOLUME}:/data/chrome-profile" \
  --env-file "$ENV_FILE" \
  -e PORT="${CONTAINER_PORT}" \
  "$IMAGE" >/dev/null

# 8) Aguarda a API ficar saudável (Chrome/CDP demoram alguns segundos).
echo "Aguardando a API responder em http://127.0.0.1:${porta}/health..."
ok=0
if command -v curl >/dev/null 2>&1; then
  for _ in $(seq 1 90); do
    if curl -fsS "http://127.0.0.1:${porta}/health" >/dev/null 2>&1; then
      ok=1
      break
    fi
    if ! docker ps -q -f "name=^${CONTAINER}$" | grep -q .; then
      break
    fi
    sleep 1
  done
else
  echo "curl não encontrado; pulando health check." >&2
fi

if [ "$ok" = "1" ]; then
  echo "Sistema no ar: http://localhost:${porta} (docs em /docs)."
  echo "Para usar o token sem exibi-lo no histórico:"
  echo "  source .env && curl -H \"Authorization: Bearer \$API_TOKEN\" http://localhost:${porta}/v1/rastreio/AA123456789BR"
else
  echo "Erro: a API não ficou saudável. Logs do container:" >&2
  docker logs "$CONTAINER" >&2 || true
  exit 1
fi

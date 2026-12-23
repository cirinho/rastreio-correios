#!/usr/bin/env bash
# Sobe o sistema rastreio-correios em Docker a partir de um .env na raiz do repositório.
# O token Bearer é gerado automaticamente se estiver vazio, sem nunca ser exibido.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT"

ENV_EXAMPLE=".env.example"
ENV_FILE=".env"
IMAGE="rastreio-correios:local"
CONTAINER="rastreio-correios"
VOLUME="rastreio-chrome"
DEFAULT_PORT=8000
DOCKERFILE="docker/Dockerfile"

BUILD=0
HELP=0
PORT_ARG=""
ASSUME_YES=0

usage() {
  cat <<EOF
Uso: ./docker/run.sh [opções]

Opções:
  --build         Força o rebuild da imagem Docker
  --port <porta>  Porta da API no host (1-65535; padrão ${DEFAULT_PORT})
  -y, --yes       Não pergunta a porta; usa a padrão (ou --port)
  --help          Mostra esta ajuda
EOF
}

while [ "$#" -gt 0 ]; do
  case "$1" in
    --build) BUILD=1; shift ;;
    --help|-h) HELP=1; shift ;;
    --port)
      [ "$#" -ge 2 ] || { echo "Erro: --port exige um número." >&2; exit 1; }
      case "$2" in
        ''|*[!0-9]*)
          echo "Erro: porta inválida em --port: use um inteiro entre 1 e 65535." >&2
          exit 1
          ;;
      esac
      if [ "${#2}" -gt 5 ] || [ "$2" -lt 1 ] || [ "$2" -gt 65535 ]; then
        echo "Erro: porta inválida em --port: use um inteiro entre 1 e 65535." >&2
        exit 1
      fi
      PORT_ARG="$2"
      shift 2
      ;;
    -y|--yes) ASSUME_YES=1; shift ;;
    *) echo "Argumento desconhecido: $1" >&2; exit 1 ;;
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

if ! command -v curl >/dev/null 2>&1; then
  echo "Erro: curl não encontrado no PATH; ele é necessário para validar /health e a saída IPv6." >&2
  exit 1
fi

# 1) Exige o .env.example na raiz como única fonte das variáveis.
if [ ! -f "$ENV_EXAMPLE" ]; then
  echo "Erro: $ENV_EXAMPLE não encontrado na raiz do repositório." >&2
  exit 1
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

if ! grep -q '^API_TOKEN=[^[:space:]]' "$ENV_FILE" \
  && ! grep -q '^API_TOKEN_FILE=[^[:space:]]' "$ENV_FILE"; then
  gerar_token
fi

# 4) Porta: padrão 8000, --port ou pergunta interativa.
porta="$DEFAULT_PORT"
if [ -n "$PORT_ARG" ]; then
  porta="$PORT_ARG"
elif [ "$ASSUME_YES" != "1" ]; then
  if ! read -r -p "Usar a porta padrão ${DEFAULT_PORT}? [Y/n] " resposta; then
    echo "Erro: entrada interrompida; use --yes ou --port." >&2
    exit 1
  fi
  case "${resposta:-}" in
    [Nn]*)
      while true; do
        if ! read -r -p "Qual porta usar? " porta; then
          echo "Erro: entrada interrompida." >&2
          exit 1
        fi
        if [[ "$porta" =~ ^[0-9]+$ ]] && [ "$porta" -ge 1 ] && [ "$porta" -le 65535 ]; then
          break
        fi
        echo "Porta inválida: use um inteiro entre 1 e 65535." >&2
      done
      ;;
  esac
fi

# 5) Build da imagem (se faltar ou com --build). O contexto é a raiz do repo.
if [ "$BUILD" = "1" ] || ! docker image inspect "$IMAGE" >/dev/null 2>&1; then
  echo "Buildando imagem ${IMAGE}..."
  docker build -t "$IMAGE" -f "$DOCKERFILE" .
fi

# 6) Substitui container anterior, se existir.
if [ -n "$(docker ps -aq -f "name=^${CONTAINER}$")" ]; then
  echo "Substituindo container ${CONTAINER} existente..."
  docker rm -f "$CONTAINER" >/dev/null
fi

# 7) Verifica a porta no host depois de liberar a do container anterior
#    (host network: a API escuta direto na porta escolhida).
if command -v ss >/dev/null 2>&1 && [ -n "$(ss -tlnH "sport = :${porta}" 2>/dev/null)" ]; then
  echo "Erro: porta ${porta} já está em uso por outro processo. Escolha outra." >&2
  exit 1
fi

# 8) Sobe o container em host network (a API usa a porta escolhida no host;
#    o CDP do Chrome permanece em 127.0.0.1:9333).
docker run -d --name "$CONTAINER" \
  --network host \
  --restart unless-stopped \
  --shm-size=512m \
  -v "${VOLUME}:/data/chrome-profile" \
  --env-file "$ENV_FILE" \
  -e PORT="${porta}" \
  "$IMAGE" >/dev/null

# 9) Aguarda a API ficar saudável (Chrome/CDP demoram alguns segundos).
echo "Aguardando a API responder em http://127.0.0.1:${porta}/health..."
ok=0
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

if [ "$ok" = "1" ]; then
  # 10) Valida saída IPv6 exigida pelo desafio Turnstile antes de anunciar.
  codigo_ipv6="$(docker exec "$CONTAINER" curl -6 -fsS -o /dev/null -w '%{http_code}' https://challenges.cloudflare.com 2>/dev/null || true)"
  if [ "$codigo_ipv6" != "200" ]; then
    echo "Erro: sem saída IPv6 do container (https://challenges.cloudflare.com respondeu '${codigo_ipv6:-nenhuma}')." >&2
    echo "O host precisa de IPv6 de saída; veja docs/OPERACAO.md." >&2
    docker logs "$CONTAINER" >&2 || true
    exit 1
  fi
  echo "Sistema no ar: http://localhost:${porta} (docs em /docs)."
  echo "Para usar o token sem exibi-lo no histórico:"
  echo "  source .env && curl -H \"Authorization: Bearer \$API_TOKEN\" http://localhost:${porta}/v1/rastreio/AA123456789BR"
else
  echo "Erro: a API não ficou saudável. Logs do container:" >&2
  docker logs "$CONTAINER" >&2 || true
  exit 1
fi

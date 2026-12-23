#!/usr/bin/env bash
set -euo pipefail

export DISPLAY="${DISPLAY:-:99}"
PORT="${PORT:-8000}"
CHROME_CDP_PORT="${CHROME_CDP_PORT:-9333}"
CHROME_USER_DATA_DIR="${CHROME_USER_DATA_DIR:-/data/chrome-profile}"
CHROME_NO_SANDBOX="${CHROME_NO_SANDBOX:-true}"
APP_DIR="/app"

# Mantém CHROME_CDP_URL coerente com CHROME_CDP_PORT quando a URL não vier
# explicitamente do ambiente (ex.: stack usando apenas CHROME_CDP_PORT=19333).
if [ -z "${CHROME_CDP_URL:-}" ]; then
  CHROME_CDP_URL="http://127.0.0.1:${CHROME_CDP_PORT}"
fi
export CHROME_CDP_URL

API_PID=""
CHROME_PID=""
XVFB_PID=""

cleanup() {
  for pid in "$API_PID" "$CHROME_PID" "$XVFB_PID"; do
    if [ -n "$pid" ]; then
      kill -TERM "$pid" 2>/dev/null || true
    fi
  done
  wait 2>/dev/null || true
}
trap 'cleanup; exit 0' TERM INT

# Segredo via Docker secret/arquivo (API_TOKEN_FILE), sem gravar no repositório.
if [ -z "${API_TOKEN:-}" ] && [ -n "${API_TOKEN_FILE:-}" ]; then
  if [ ! -r "${API_TOKEN_FILE}" ]; then
    echo "[entrypoint] API_TOKEN_FILE configurado, mas ilegível: ${API_TOKEN_FILE}" >&2
    exit 1
  fi
  API_TOKEN="$(tr -d '\r\n' < "${API_TOKEN_FILE}")"
  if [ -z "${API_TOKEN}" ]; then
    echo "[entrypoint] API_TOKEN_FILE está vazio: ${API_TOKEN_FILE}" >&2
    exit 1
  fi
  export API_TOKEN
fi

mkdir -p "$CHROME_USER_DATA_DIR"

echo "[entrypoint] iniciando Xvfb em ${DISPLAY}"
Xvfb "$DISPLAY" -screen 0 1280x800x24 -nolisten tcp &
XVFB_PID=$!
sleep 1

CHROME_FLAGS=(
  "--user-data-dir=${CHROME_USER_DATA_DIR}"
  "--remote-debugging-address=127.0.0.1"
  "--remote-debugging-port=${CHROME_CDP_PORT}"
  "--no-first-run"
  "--no-default-browser-check"
  "--disable-translate"
  "--disable-dev-shm-usage"
  "--enable-unsafe-swiftshader"
  "--window-size=1280,800"
  "about:blank"
)
if [ "${CHROME_NO_SANDBOX,,}" = "true" ] || [ "$CHROME_NO_SANDBOX" = "1" ]; then
  CHROME_FLAGS=(--no-sandbox "${CHROME_FLAGS[@]}")
fi

echo "[entrypoint] iniciando Chrome (CDP 127.0.0.1:${CHROME_CDP_PORT})"
google-chrome-stable "${CHROME_FLAGS[@]}" &
CHROME_PID=$!

# Aguarda o CDP local responder (máx ~20 s)
for _ in $(seq 1 40); do
  if curl -fsS "http://127.0.0.1:${CHROME_CDP_PORT}/json/version" >/dev/null 2>&1; then
    break
  fi
  if ! kill -0 "$CHROME_PID" 2>/dev/null; then
    echo "[entrypoint] Chrome encerrou antes do CDP ficar pronto" >&2
    cleanup
    exit 1
  fi
  sleep 0.5
done

if ! curl -fsS "http://127.0.0.1:${CHROME_CDP_PORT}/json/version" >/dev/null 2>&1; then
  echo "[entrypoint] CDP não respondeu em 20 s" >&2
  cleanup
  exit 1
fi

echo "[entrypoint] iniciando uvicorn na porta ${PORT}"
"${APP_DIR}/.venv/bin/uvicorn" app.main:app --host 0.0.0.0 --port "${PORT}" --workers 1 &
API_PID=$!

# Supervisão: se qualquer processo base morrer, o container encerra (Swarm reinicia).
while kill -0 "$XVFB_PID" 2>/dev/null && kill -0 "$CHROME_PID" 2>/dev/null && kill -0 "$API_PID" 2>/dev/null; do
  sleep 2
done

echo "[entrypoint] processo base encerrado; derrubando container" >&2
cleanup
exit 1

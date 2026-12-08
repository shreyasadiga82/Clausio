#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PORT="${CLAUSIO_PORT:-8000}"
NO_BROWSER=0
REBUILD=0

for arg in "$@"; do
  case "$arg" in
    --no-browser) NO_BROWSER=1 ;;
    --rebuild) REBUILD=1 ;;
    --port=*) PORT="${arg#*=}" ;;
  esac
done

VENV_PY="$ROOT/.venv/bin/python"
if [[ ! -x "$VENV_PY" ]]; then
  echo "[clausio] Creating Python virtual environment in .venv..."
  python3 -m venv "$ROOT/.venv"
  "$VENV_PY" -m pip install -e "$ROOT[dev]"
fi

if [[ ! -d "$ROOT/web/node_modules" ]]; then
  echo "[clausio] Installing web dependencies..."
  (cd "$ROOT/web" && (test -f package-lock.json && npm ci || npm install))
fi

if [[ "$REBUILD" -eq 1 || ! -f "$ROOT/web/dist/index.html" ]]; then
  echo "[clausio] Building production web bundle (web/dist)..."
  (cd "$ROOT/web" && npm run build)
fi

SELECTED_PORT=""
for candidate in $(seq "$PORT" "$((PORT + 20))"); do
  if "$VENV_PY" -c "import socket, sys; s=socket.socket();
try:
  s.bind(('127.0.0.1', $candidate))
  s.close()
  sys.exit(0)
except OSError:
  sys.exit(1)" 2>/dev/null; then
    SELECTED_PORT="$candidate"
    break
  fi
done
if [[ -z "$SELECTED_PORT" ]]; then
  echo "[clausio] No free port found in range $PORT..$((PORT + 20))." >&2
  exit 1
fi
if [[ "$SELECTED_PORT" != "$PORT" ]]; then
  echo "[clausio] Port $PORT is already in use; switching to http://127.0.0.1:$SELECTED_PORT"
fi
PORT="$SELECTED_PORT"

API_PID=""
cleanup() {
  if [[ -n "$API_PID" ]] && kill -0 "$API_PID" 2>/dev/null; then
    echo ""
    echo "[clausio] Stopping Clausio server (PID $API_PID)..."
    kill "$API_PID" 2>/dev/null || true
    wait "$API_PID" 2>/dev/null || true
  fi
}
trap cleanup EXIT INT TERM

echo "[clausio] Starting Clausio Demo Mode on http://127.0.0.1:$PORT ..."
(cd "$ROOT" && "$VENV_PY" -m uvicorn clausio.api.main:app --host 127.0.0.1 --port "$PORT") &
API_PID=$!

HEALTH_URL="http://127.0.0.1:$PORT/health"
READY=0
for _ in $(seq 1 60); do
  if ! kill -0 "$API_PID" 2>/dev/null; then
    echo "[clausio] Server exited prematurely." >&2
    exit 1
  fi
  if "$VENV_PY" -c "import urllib.request, json, sys; d=json.loads(urllib.request.urlopen('$HEALTH_URL', timeout=2).read()); sys.exit(0 if d.get('status')=='ok' else 1)" 2>/dev/null; then
    sleep 0.2
    if kill -0 "$API_PID" 2>/dev/null; then
      READY=1
      break
    fi
  fi
  sleep 0.5
done

if [[ "$READY" -ne 1 ]]; then
  echo "[clausio] Timed out waiting for $HEALTH_URL" >&2
  exit 1
fi

APP_URL="http://127.0.0.1:$PORT"
echo "=========================================================="
echo " Clausio is running (Demo Mode | Single Port | LLM: OFF)"
echo "   App UI:   $APP_URL"
echo "   API Docs: $APP_URL/docs"
echo " Press Ctrl+C to stop cleanly."
echo "=========================================================="

if [[ "$NO_BROWSER" -eq 0 ]]; then
  if command -v xdg-open >/dev/null 2>&1; then
    xdg-open "$APP_URL" >/dev/null 2>&1 || true
  elif command -v open >/dev/null 2>&1; then
    open "$APP_URL" || true
  fi
fi

wait "$API_PID"

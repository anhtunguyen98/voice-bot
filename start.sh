#!/usr/bin/env bash
# Start voicebot HOST processes: FastAPI (token + healthz) + LiveKit Agent
# worker + Vite. The heavy GPU services run in Docker — bring them up first
# with:
#     docker compose up -d
set -euo pipefail

cd "$(dirname "$0")"
ROOT="$PWD"

if [ -f .env ]; then
  set -af
  # shellcheck disable=SC1091
  source .env
  set +af
fi

HOST="${HOST:-0.0.0.0}"
PORT="${PORT:-8000}"
ASR_BASE_URL="${ASR_BASE_URL:-http://localhost:8002}"
TTS_BASE_URL="${TTS_BASE_URL:-http://localhost:8003}"
QWEN_BASE_URL="${QWEN_BASE_URL:-http://localhost:8001/v1}"
LOG_DIR="${ROOT}/logs"
mkdir -p "$LOG_DIR"

check_service() {
  local name="$1" url="$2"
  if curl -fsS -m 2 "$url" >/dev/null 2>&1; then
    echo "  ✓ ${name}  ${url}"
  else
    echo "  ✗ ${name}  ${url}  (not reachable — start it with: docker compose up -d ${name})"
  fi
}

echo "==> Checking GPU services"
check_service "vllm" "${QWEN_BASE_URL%/v1}/health"
check_service "asr"  "${ASR_BASE_URL}/healthz"
check_service "tts"  "${TTS_BASE_URL}/healthz"

echo "==> Syncing host Python deps (uv sync)"
uv sync --quiet

if [ ! -d frontend/node_modules ]; then
  echo "==> Installing frontend deps (npm install)"
  (cd frontend && npm install --silent)
fi

PIDS=()
cleanup() {
  echo
  echo "==> Stopping host processes…"
  for pid in "${PIDS[@]:-}"; do
    if [ -n "${pid:-}" ] && kill -0 "$pid" 2>/dev/null; then
      kill "$pid" 2>/dev/null || true
    fi
  done
  wait 2>/dev/null || true
  echo "==> Stopped. (Docker services keep running; \`docker compose down\` to stop them.)"
}
trap cleanup INT TERM EXIT

echo "==> FastAPI (token + healthz) on http://${HOST}:${PORT}   (logs: ${LOG_DIR}/backend.log)"
uv run uvicorn backend.main:app --host "$HOST" --port "$PORT" --reload \
  >"${LOG_DIR}/backend.log" 2>&1 &
PIDS+=($!)

echo "==> LiveKit agent worker                                  (logs: ${LOG_DIR}/agent.log)"
uv run python -m backend.agent dev \
  >"${LOG_DIR}/agent.log" 2>&1 &
PIDS+=($!)

echo "==> Frontend (vite) on http://localhost:5173              (logs: ${LOG_DIR}/frontend.log)"
(cd frontend && npm run dev -- --host) \
  >"${LOG_DIR}/frontend.log" 2>&1 &
PIDS+=($!)

echo
echo "voicebot host processes are up."
echo "  Frontend : http://localhost:5173"
echo "  Backend  : http://localhost:${PORT}/healthz"
echo "  Logs     : tail -f ${LOG_DIR}/{backend,agent,frontend}.log"
echo "  Stop     : Ctrl+C"
echo

wait -n "${PIDS[@]}" 2>/dev/null || true

#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."

# Load .env if present (so HOST/PORT/LOG_LEVEL get honored).
[ -f .env ] && set -a && source .env && set +a

HOST="${HOST:-0.0.0.0}"
PORT="${PORT:-8000}"

exec uv run uvicorn backend.main:app --host "$HOST" --port "$PORT" --reload

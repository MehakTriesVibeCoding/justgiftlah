#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")"

if [[ -n "${VIRTUAL_ENV:-}" && -x "${VIRTUAL_ENV}/bin/uvicorn" ]]; then
  UVICORN="${VIRTUAL_ENV}/bin/uvicorn"
elif [[ -x ".venv/bin/uvicorn" ]]; then
  UVICORN=".venv/bin/uvicorn"
elif command -v uvicorn >/dev/null 2>&1; then
  UVICORN="$(command -v uvicorn)"
else
  echo "uvicorn is missing. Install dependencies with: pip install -r requirements.txt" >&2
  exit 1
fi

export DEV_RELOAD=true
exec "$UVICORN" app.main:app --reload --reload-dir app --host 127.0.0.1 --port "${PORT:-8080}"
#!/usr/bin/env bash
set -euo pipefail

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$DIR"

PORT="${PORT:-8000}"
HOST="${HOST:-127.0.0.1}"

if [ ! -d "frontend/dist" ]; then
  echo "Building frontend..."
  npm --prefix frontend run build
fi

echo "Starting DownVid at http://${HOST}:${PORT}"
exec .venv/bin/uvicorn backend.main:app --host "$HOST" --port "$PORT"

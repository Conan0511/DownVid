#!/usr/bin/env bash
set -euo pipefail

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$DIR"

PORT="${PORT:-8000}"
HOST="${HOST:-127.0.0.1}"

if [[ "${1:-}" == "--lan" ]]; then
  HOST="0.0.0.0"
fi

if [ ! -d "frontend/dist" ]; then
  echo "Building frontend..."
  npm --prefix frontend run build
fi

echo "Starting DownVid at http://127.0.0.1:${PORT}"
if [[ "$HOST" == "0.0.0.0" ]]; then
  LAN_IP="$(hostname -I 2>/dev/null | awk '{print $1}')"
  if [ -n "$LAN_IP" ]; then
    echo "Phone / LAN URL:   http://${LAN_IP}:${PORT}"
  fi
fi

exec .venv/bin/uvicorn backend.main:app --host "$HOST" --port "$PORT"

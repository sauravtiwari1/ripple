#!/usr/bin/env bash
set -euo pipefail
PROJECT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
if [[ ! -x "$PROJECT_DIR/backend/.venv/bin/python" || ! -d "$PROJECT_DIR/frontend/node_modules" ]]; then
  echo "Install backend and frontend dependencies first; see README.md."
  exit 1
fi
pids=()
cleanup() {
  for pid in "${pids[@]}"; do kill "$pid" 2>/dev/null || true; done
}
trap cleanup EXIT
trap 'exit 0' INT TERM
cd "$PROJECT_DIR/backend"
.venv/bin/python -m app.seed
.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 &
pids+=("$!")
cd "$PROJECT_DIR/frontend"
npm run dev &
pids+=("$!")
echo "RIPPLE: http://127.0.0.1:3000 · API: http://127.0.0.1:8000/docs"
wait

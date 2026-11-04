#!/usr/bin/env bash
set -euo pipefail
PROJECT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
if [[ ! -x "$PROJECT_DIR/backend/.venv/bin/python" || ! -f "$PROJECT_DIR/frontend/.next/BUILD_ID" ]]; then
  echo "Prepare before the pitch: install dependencies, then run npm run build in frontend."
  exit 1
fi
export RIPPLE_ENV=development
export RIPPLE_OFFLINE=1
export NEXT_TELEMETRY_DISABLED=1
pids=()
cleanup() { for pid in "${pids[@]}"; do kill "$pid" 2>/dev/null || true; done; }
trap cleanup EXIT
trap 'exit 0' INT TERM
cd "$PROJECT_DIR/backend"
.venv/bin/python -m app.seed
.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-access-log &
pids+=("$!")
api_pid="$!"
ready=0
for attempt in {1..150}; do
  if ! kill -0 "$api_pid" 2>/dev/null; then
    echo "The backend stopped during startup. Check whether port 8000 is already in use."
    exit 1
  fi
  if curl --silent --fail --max-time 1 http://127.0.0.1:8000/api/health >/dev/null; then ready=1; break; fi
  sleep 0.2
done
if [[ "$ready" != 1 ]]; then echo "Backend startup timed out; no frontend was started."; exit 1; fi
cd "$PROJECT_DIR/frontend"
npm run start &
pids+=("$!")
echo "RIPPLE pitch mode: http://127.0.0.1:3000 · local extraction only · internet not required"
wait

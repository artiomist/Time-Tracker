#!/usr/bin/env bash
# Starts Time Tracker on http://127.0.0.1:${PORT:-8430}
set -e
cd "$(dirname "$0")"
PORT="${PORT:-8430}"

[ -d runtime/venv ] || python3 -m venv runtime/venv
if [ ! -f runtime/venv/.deps-ok ] || [ requirements.txt -nt runtime/venv/.deps-ok ]; then
  runtime/venv/bin/pip install -q -r requirements.txt
  touch runtime/venv/.deps-ok
fi

exec runtime/venv/bin/python -m uvicorn main:app --app-dir app/backend --host 127.0.0.1 --port "$PORT"

#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
[ -d .venv ] || python3 -m venv .venv
.venv/bin/pip install -q -r requirements.txt
echo "PROJECT-K local (SQLite: ${PROJECT_K_DB_PATH:-project-k.db}) -> http://127.0.0.1:8000"
exec .venv/bin/uvicorn app:app --host 127.0.0.1 --port 8000

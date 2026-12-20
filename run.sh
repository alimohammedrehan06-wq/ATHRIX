#!/usr/bin/env bash
# ATHRIX LOCAL DEMO launcher — loopback only, NOT a hosted deployment.
# Demo defaults below (development env, open sign-up, non-Secure
# cookie) exist so http://127.0.0.1 works out of the box. Hosted /
# compose / Docker defaults are fail-closed (production, sign-up
# closed, Secure cookies); never copy the demo values to a server.
# Explicitly exported ATHRIX_* values win over the demo defaults.
set -euo pipefail
cd "$(dirname "$0")"
[ -d .venv ] || python3 -m venv .venv

# Install dependencies only when the lock (or interpreter) changed.
# Stamp = sha256(requirements.lock + python version); a matching
# stamp with uvicorn present skips pip entirely (no reinstall, and
# no network, on every launch). Delete .venv/.athrix-deps-stamp to
# force a reinstall.
REQ_FILE="requirements.lock"
[ -f "$REQ_FILE" ] || REQ_FILE="requirements.txt"
STAMP_FILE=".venv/.athrix-deps-stamp"
STAMP="$(
  .venv/bin/python - "$REQ_FILE" <<'PY'
import hashlib, pathlib, sys
h = hashlib.sha256(pathlib.Path(sys.argv[1]).read_bytes())
h.update(sys.version.encode())
print(h.hexdigest())
PY
)"
if [ -x .venv/bin/uvicorn ] && [ -f "$STAMP_FILE" ] \
   && [ "$(cat "$STAMP_FILE")" = "$STAMP" ]; then
  echo "Dependencies current ($REQ_FILE unchanged) — skipping pip install."
else
  echo "Installing dependencies from $REQ_FILE ..."
  # Pin pip itself: venvs created by older Pythons bundle pip
  # versions with known vulnerabilities (pip-audit 2026-12-20).
  printf 'pip==26.3.1 \\\n    --hash=sha256:5a08f47025d7d2502ca1434017098ba9ad26ab253cbfde8065aa4accc0d22afb \\\n    --hash=sha256:ee241985dd691cdaad474d27452e5014a546fb24b174c8b6419f8b77792c6a79\n' \
    | .venv/bin/pip install -q --require-hashes -r /dev/stdin
  if [ "$REQ_FILE" = "requirements.lock" ]; then
    .venv/bin/pip install -q --require-hashes -r "$REQ_FILE"
  else
    .venv/bin/pip install -q -r "$REQ_FILE"
  fi
  printf '%s\n' "$STAMP" > "$STAMP_FILE"
fi

# Local DEMO defaults (see header). Exported so a copied .env with
# fail-closed hosted values does not break the loopback demo, and so
# the mode is explicit rather than inherited by accident.
export ATHRIX_ENV="${ATHRIX_ENV:-development}"
export ATHRIX_ALLOW_SIGNUP="${ATHRIX_ALLOW_SIGNUP:-1}"
export ATHRIX_COOKIE_SECURE="${ATHRIX_COOKIE_SECURE:-0}"

echo "ATHRIX local DEMO (env=$ATHRIX_ENV signup=$ATHRIX_ALLOW_SIGNUP, SQLite: ${ATHRIX_DB_PATH:-athrix.db}) -> http://127.0.0.1:8000"
echo "Demo only: do not expose this port publicly; use docker compose / hosted config for anything shared."
# No proxy in front of a loopback demo: forwarded headers are off
# entirely, so X-Forwarded-* can never spoof client IP/scheme here.
exec .venv/bin/uvicorn app:app --host 127.0.0.1 --port 8000 \
  --no-proxy-headers --forwarded-allow-ips=127.0.0.1

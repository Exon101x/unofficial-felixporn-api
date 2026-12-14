#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"

# .env is optional here: the app logs a generated key when FELIX_API_KEYS is empty
if [ -f .env ]; then
  set -a; . ./.env; set +a
fi

# build the venv on first run so a fresh clone works
if [ ! -x .venv/bin/uvicorn ]; then
  python3 -m venv .venv
  .venv/bin/pip install --quiet --upgrade pip
  .venv/bin/pip install --quiet -r requirements.txt
fi

exec .venv/bin/uvicorn felixdl.main:app --host 0.0.0.0 --port "${PORT:-8000}" \
  --proxy-headers --forwarded-allow-ips '*'

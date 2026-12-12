#!/bin/bash
cd "$(dirname "$0")"
set -a; . ./.env; set +a
exec .venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 3000

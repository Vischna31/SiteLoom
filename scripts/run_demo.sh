#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
export DJANGO_DEBUG=0
export SITELOOM_DEMO=1
export SITELOOM_INLINE_WORKER=1
export SITELOOM_PARSER_INLINE=1
export DJANGO_ALLOWED_HOSTS="*"
PY="${PYTHON:-.venv/bin/python}"
"$PY" manage.py migrate --noinput
"$PY" manage.py seed_demo
"$PY" manage.py collectstatic --noinput
"$PY" manage.py seed_demo_audits
exec "$PY" -m gunicorn siteloom.wsgi:application --bind 127.0.0.1:8765 --workers 1 --threads 4

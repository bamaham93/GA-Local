#!/usr/bin/env bash
set -euo pipefail

APP_DIR="/home/bamaham93/Documents/GA-Local"
PROJECT_DIR="$APP_DIR/greenacres"
VENV_BIN="$APP_DIR/venv/bin"
ENV_FILE="${CROSSCUT_ENV_FILE:-/etc/ga-local/env}"

if [ -f "$ENV_FILE" ]; then
  set -a
  # shellcheck disable=SC1090
  source "$ENV_FILE"
  set +a
fi

exec "$VENV_BIN/gunicorn" --chdir "$PROJECT_DIR" greenacres.wsgi:application \
  --bind 127.0.0.1:8000 \
  --workers 2 \
  --timeout 60

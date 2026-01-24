#!/usr/bin/env bash
set -euo pipefail

APP_DIR="/home/bamaham93/Documents/GA-Local"
VENV_BIN="$APP_DIR/venv/bin"

cd "$APP_DIR"

exec "$VENV_BIN/gunicorn" greenacres.greenacres.wsgi:application \
  --bind 0.0.0.0:8000 \
  --workers 2 \
  --timeout 60

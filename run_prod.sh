#!/usr/bin/env bash
set -euo pipefail

APP_DIR="/home/bamaham93/Documents/GA-Local"
PROJECT_DIR="$APP_DIR/greenacres"
VENV_BIN="$APP_DIR/venv/bin"

exec "$VENV_BIN/gunicorn" --chdir "$PROJECT_DIR" greenacres.wsgi:application \
  --bind 127.0.0.1:8000 \
  --workers 2 \
  --timeout 60

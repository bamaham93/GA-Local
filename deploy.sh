#!/usr/bin/env bash
set -euo pipefail

APP_DIR="/home/bamaham93/Documents/GA-Local"
BRANCH="main"
LOCKFILE="/tmp/crosscut_deploy.lock"

exec > >(tee -a "$APP_DIR/deploy.log") 2>&1
echo "=== Deploy start: $(date -Is) ==="

exec 200>"$LOCKFILE"
flock -n 200 || { echo "Another deploy is running; exiting."; exit 0; }

cd "$APP_DIR"

echo "Fetch origin/$BRANCH"
git fetch origin "$BRANCH"
echo "Reset to origin/$BRANCH"
git reset --hard "origin/$BRANCH"

echo "Install dependencies"
"$APP_DIR/venv/bin/pip" install -r requirements.txt

echo "Migrate"
"$APP_DIR/venv/bin/python" greenacres/manage.py migrate --noinput

echo "Collect static"
"$APP_DIR/venv/bin/python" greenacres/manage.py collectstatic --noinput

echo "Restart crosscut"
sudo systemctl restart crosscut
sudo systemctl --no-pager --full status crosscut || true

echo "=== Deploy complete: $(date -Is) ==="

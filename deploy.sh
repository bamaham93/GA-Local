#!/usr/bin/env bash
set -euo pipefail

APP_DIR="/home/bamaham93/Documents/GA-Local"
PROJECT_DIR="$APP_DIR/greenacres"
VENV_BIN="$APP_DIR/venv/bin"
BRANCH="main"
NGINX_BIN="${NGINX_BIN:-/usr/sbin/nginx}"

if [ ! -x "$NGINX_BIN" ]; then
  if ! NGINX_BIN="$(command -v nginx 2>/dev/null)"; then
    NGINX_BIN=""
  fi
fi

if [ -z "$NGINX_BIN" ] || [ ! -x "$NGINX_BIN" ]; then
  echo "NGINX executable not found. Checked /usr/sbin/nginx and PATH. Set NGINX_BIN to specify its location."
  exit 1
fi

echo "=== Deploy start: $(date -Iseconds) ==="

cd "$APP_DIR"

# Ensure scripts stay runnable even if git flips perms / CRLF
sed -i 's/\r$//' "$APP_DIR/deploy.sh" "$APP_DIR/run_prod.sh" 2>/dev/null || true
chmod 755 "$APP_DIR/deploy.sh" "$APP_DIR/run_prod.sh" 2>/dev/null || true

echo "Fetch origin/$BRANCH"
git fetch origin "$BRANCH"

echo "Reset to origin/$BRANCH"
git reset --hard "origin/$BRANCH"

echo "Install Python deps"
"$VENV_BIN/pip" install --upgrade pip
"$VENV_BIN/pip" install -r "$APP_DIR/requirements.txt"

echo "Migrate"
cd "$PROJECT_DIR"
"$VENV_BIN/python" manage.py migrate --noinput

echo "Collect static"
"$VENV_BIN/python" manage.py collectstatic --noinput

echo "Install/update NGINX site"
sudo mkdir -p /etc/nginx/sites-available /etc/nginx/sites-enabled
sed "s|__APP_DIR__|$APP_DIR|g" "$APP_DIR/deploy/nginx/crosscut.conf" | sudo tee /etc/nginx/sites-available/crosscut >/dev/null
sudo ln -sf /etc/nginx/sites-available/crosscut /etc/nginx/sites-enabled/crosscut
sudo rm -f /etc/nginx/sites-enabled/default

echo "Restart crosscut (Gunicorn)"
sudo systemctl restart crosscut
sudo systemctl is-active --quiet crosscut

echo "Test and reload NGINX"
if ! sudo "$NGINX_BIN" -t; then
  echo "NGINX config test failed"
  exit 1
fi
sudo systemctl reload nginx

echo "Status"
sudo systemctl status crosscut --no-pager -l
sudo systemctl status nginx --no-pager -l

echo "=== Deploy complete: $(date -Iseconds) ==="

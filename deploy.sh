#!/usr/bin/env bash
set -euo pipefail

APP_DIR="/home/bamaham93/Documents/GA-Local"
PROJECT_DIR="$APP_DIR/greenacres"
VENV_BIN="$APP_DIR/venv/bin"
BRANCH="main"
NGINX_BIN="${NGINX_BIN:-/usr/sbin/nginx}"

resolve_nginx_bin() {
  if [ -x "$NGINX_BIN" ]; then
    return
  fi

  if ! NGINX_BIN="$(command -v nginx 2>/dev/null)"; then
    NGINX_BIN=""
  fi
}

install_nginx() {
  if command -v apt-get >/dev/null 2>&1; then
    sudo apt-get update
    sudo apt-get install -y nginx
    return $?
  fi

  if command -v dnf >/dev/null 2>&1; then
    sudo dnf install -y nginx
    return $?
  fi

  if command -v yum >/dev/null 2>&1; then
    sudo yum install -y nginx
    return $?
  fi

  return 1
}

ensure_nginx_ready() {
  resolve_nginx_bin

  if [ -z "$NGINX_BIN" ] || [ ! -x "$NGINX_BIN" ]; then
    echo "nginx executable not found. Installing nginx..."
    if ! install_nginx; then
      echo "Failed to install nginx: no supported package manager (apt-get/dnf/yum) available or installation failed."
      exit 1
    fi
    resolve_nginx_bin
  fi

  if [ -z "$NGINX_BIN" ] || [ ! -x "$NGINX_BIN" ]; then
    echo "nginx still not found after installation attempt. Verify /usr/sbin/nginx exists or nginx is in PATH."
    exit 1
  fi

  if ! command -v systemctl >/dev/null 2>&1; then
    echo "systemctl is required to start nginx, but it is not available on this system."
    exit 1
  fi

  if ! sudo systemctl enable --now nginx; then
    echo "Failed to enable/start nginx via systemctl. Verify systemd and the nginx service are available."
    exit 1
  fi
}

echo "=== Deploy start: $(date -Iseconds) ==="

cd "$APP_DIR"
ensure_nginx_ready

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

#!/usr/bin/env bash
set -euo pipefail

APP_DIR="/home/bamaham93/Documents/GA-Local"
PROJECT_DIR="$APP_DIR/greenacres"
VENV_BIN="$APP_DIR/venv/bin"
BRANCH="main"
NGINX_BIN="${NGINX_BIN:-/usr/sbin/nginx}"
ENV_FILE="${CROSSCUT_ENV_FILE:-/etc/ga-local/env}"
CROSSCUT_SERVICE="crosscut"
TWENTY_SYNC_SERVICE="crosscut-twenty-sync"

require_twenty_sync_config() {
  if ! sudo test -r "$ENV_FILE"; then
    echo "CrossCut environment file is missing or unreadable: $ENV_FILE"
    echo "Create it and set required production integration values before deploying."
    exit 1
  fi

  if ! sudo grep -Eq '^[[:space:]]*TWENTY_SYNC_ENABLED[[:space:]]*=[[:space:]]*true[[:space:]]*$' "$ENV_FILE"; then
    echo "TWENTY_SYNC_ENABLED=true is required in $ENV_FILE"
    exit 1
  fi

  if ! sudo grep -Eq '^[[:space:]]*TWENTY_SYNC_WEBHOOK_URL[[:space:]]*=[[:space:]]*https?://[^[:space:]]+(/webhooks/workflow/[^/[:space:]]+|/webhooks/workflows/[^/[:space:]]+/[^/[:space:]]+)[[:space:]]*$' "$ENV_FILE"; then
    echo "A valid TWENTY_SYNC_WEBHOOK_URL is required in $ENV_FILE"
    echo "The deployed CrossCut host must use the network address of the Twenty host, not localhost."
    exit 1
  fi
}

require_ntfy_config() {
  if ! sudo grep -Eq '^[[:space:]]*NTFY_ENABLED[[:space:]]*=[[:space:]]*true[[:space:]]*$' "$ENV_FILE"; then
    echo "NTFY_ENABLED=true is required in $ENV_FILE"
    exit 1
  fi

  if ! sudo grep -Eq '^[[:space:]]*NTFY_SERVER_URL[[:space:]]*=[[:space:]]*https://notify[.]jacob-mcgowin[.]us/?[[:space:]]*$' "$ENV_FILE"; then
    echo "NTFY_SERVER_URL=https://notify.jacob-mcgowin.us is required in $ENV_FILE"
    exit 1
  fi

  if ! sudo grep -Eq '^[[:space:]]*NTFY_TOPIC[[:space:]]*=[[:space:]]*crosscut_shed_notify[[:space:]]*$' "$ENV_FILE"; then
    echo "NTFY_TOPIC=crosscut_shed_notify is required in $ENV_FILE"
    exit 1
  fi

  if ! sudo grep -Eq '^[[:space:]]*NTFY_EVENT_TYPES[[:space:]]*=[[:space:]]*([^#]*,)?[[:space:]]*(shed_sold|[*])([[:space:]]*,|[[:space:]]*$)' "$ENV_FILE"; then
    echo "NTFY_EVENT_TYPES must include shed_sold in $ENV_FILE"
    exit 1
  fi
}

install_twenty_sync_service() {
  local service_user service_group

  service_user="$(stat -c '%U' "$APP_DIR")"
  service_group="$(stat -c '%G' "$APP_DIR")"

  sed \
    -e "s|__SERVICE_USER__|$service_user|g" \
    -e "s|__SERVICE_GROUP__|$service_group|g" \
    -e "s|__PROJECT_DIR__|$PROJECT_DIR|g" \
    -e "s|__VENV_BIN__|$VENV_BIN|g" \
    -e "s|__ENV_FILE__|$ENV_FILE|g" \
    "$APP_DIR/deploy/systemd/crosscut-twenty-sync.service" \
    | sudo tee "/etc/systemd/system/$TWENTY_SYNC_SERVICE.service" >/dev/null

  sudo systemctl daemon-reload
  sudo systemctl enable "$TWENTY_SYNC_SERVICE"
  sudo systemctl restart "$TWENTY_SYNC_SERVICE"
  sudo systemctl is-active --quiet "$TWENTY_SYNC_SERVICE"
}

install_crosscut_service() {
  local service_user service_group

  service_user="$(stat -c '%U' "$APP_DIR")"
  service_group="$(stat -c '%G' "$APP_DIR")"

  sed \
    -e "s|__SERVICE_USER__|$service_user|g" \
    -e "s|__SERVICE_GROUP__|$service_group|g" \
    -e "s|__APP_DIR__|$APP_DIR|g" \
    -e "s|__ENV_FILE__|$ENV_FILE|g" \
    "$APP_DIR/deploy/systemd/crosscut.service" \
    | sudo tee "/etc/systemd/system/$CROSSCUT_SERVICE.service" >/dev/null

  sudo systemctl daemon-reload
  sudo systemctl enable "$CROSSCUT_SERVICE"
  sudo systemctl restart "$CROSSCUT_SERVICE"
  sudo systemctl is-active --quiet "$CROSSCUT_SERVICE"
}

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
require_twenty_sync_config
require_ntfy_config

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

echo "Install/restart CrossCut web service"
install_crosscut_service

echo "Install/restart Twenty sync worker"
install_twenty_sync_service

echo "Test and reload NGINX"
if ! sudo "$NGINX_BIN" -t; then
  echo "NGINX config test failed"
  exit 1
fi
sudo systemctl reload nginx

echo "Status"
sudo systemctl status "$CROSSCUT_SERVICE" --no-pager -l
sudo systemctl status "$TWENTY_SYNC_SERVICE" --no-pager -l
sudo systemctl status nginx --no-pager -l

echo "=== Deploy complete: $(date -Iseconds) ==="

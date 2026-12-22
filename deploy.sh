#!/usr/bin/env bash
# -E propagates the ERR trap into functions and subshells, so a failure inside
# any helper still triggers the rollback handler instead of exiting silently.
set -Eeuo pipefail

APP_DIR="/home/bamaham93/Documents/GA-Local"
PROJECT_DIR="$APP_DIR/greenacres"
VENV_BIN="$APP_DIR/venv/bin"
BRANCH="main"
NGINX_BIN="${NGINX_BIN:-/usr/sbin/nginx}"
ENV_FILE="${CROSSCUT_ENV_FILE:-/etc/ga-local/env}"
CROSSCUT_SERVICE="crosscut"
TWENTY_SYNC_SERVICE="crosscut-twenty-sync"
# Retired: the backup email is a Celery job now.  Kept so deploy can remove it.
DB_BACKUP_UNIT="crosscut-db-backup"
ALERT_UNIT="crosscut-alert@.service"
SCHEDULED_JOBS_OFF_MARKER="/etc/ga-local/disable-scheduled-jobs"
# Local Redis used by the Celery worker and Beat.  The defaults match the
# distro package and the CELERY_BROKER_URL default in settings.py.
REDIS_HOST="${CROSSCUT_REDIS_HOST:-127.0.0.1}"
REDIS_PORT="${CROSSCUT_REDIS_PORT:-6379}"

# Post-restart health gate.  A deploy that leaves the site down is a failed
# deploy even when every command exited 0.
HEALTHCHECK_URL="${CROSSCUT_HEALTHCHECK_URL:-http://127.0.0.1:8001/accounts/login/}"
HEALTHCHECK_RETRIES="${CROSSCUT_HEALTHCHECK_RETRIES:-10}"

# Deploy alerts go to their own ntfy topic so failures do not land in the
# sold-shed feed.  Token is read from ENV_FILE; alerting never fails a deploy.
NTFY_SERVER_URL="${NTFY_SERVER_URL:-https://notify.jacob-mcgowin.us}"
NTFY_DEPLOY_TOPIC="${NTFY_DEPLOY_TOPIC:-crosscut_shed_notify_deploy}"

# Rollback bookkeeping, read by on_error().
DEPLOY_STAGE="startup"
PREV_COMMIT=""
TREE_MUTATED=0
PREFLIGHT_REQ=""

notify() {
  local title="$1" priority="$2" body="$3"
  local token="" args=()

  if sudo test -r "$ENV_FILE"; then
    token="$(sudo sed -n 's/^[[:space:]]*NTFY_TOKEN[[:space:]]*=[[:space:]]*//p' "$ENV_FILE" | tail -n1)"
  fi

  args=(-fsS --max-time 10 -H "Title: $title" -H "Priority: $priority" -H "Tags: crosscut,deploy")
  if [ -n "$token" ]; then
    args+=(-H "Authorization: Bearer $token")
  fi

  if ! curl "${args[@]}" -d "$body" "$NTFY_SERVER_URL/$NTFY_DEPLOY_TOPIC" >/dev/null 2>&1; then
    echo "  (ntfy deploy alert could not be delivered)"
  fi
}

# Record the commit that is actually checked out.  settings.py reads this to
# tag Sentry issues with a release, so it is rewritten on rollback as well --
# a stale stamp would blame the wrong commit for the errors that follow.
stamp_release() {
  git -C "$APP_DIR" rev-parse --short HEAD >"$APP_DIR/.release" 2>/dev/null || true
}

wait_for_healthy() {
  local attempt code=""
  for attempt in $(seq 1 "$HEALTHCHECK_RETRIES"); do
    code="$(curl -s -o /dev/null -w '%{http_code}' --max-time 5 "$HEALTHCHECK_URL" || true)"
    case "$code" in
      200|301|302)
        echo "  health check OK (HTTP $code after ${attempt} attempt(s))"
        return 0
        ;;
    esac
    sleep 2
  done
  echo "  health check FAILED (last HTTP ${code:-000} after $HEALTHCHECK_RETRIES attempts)"
  return 1
}

on_error() {
  local exit_code=$?
  local line="$1"
  trap - ERR EXIT

  # Also wired to EXIT so the guard clauses that `exit 1` directly (missing env
  # file, failed preflight, bad nginx config) alert as well.  A clean exit is
  # handled on the success path, which stands the trap down first.
  if [ "$exit_code" -eq 0 ]; then
    rm -f "$PREFLIGHT_REQ" 2>/dev/null || true
    return 0
  fi

  echo
  echo "!!! Deploy FAILED during stage '$DEPLOY_STAGE' (line $line, exit $exit_code)"

  local outcome="no rollback needed -- working tree was never modified"
  if [ "$TREE_MUTATED" -eq 1 ] && [ -n "$PREV_COMMIT" ]; then
    stop_periodic_services || echo "Could not stop the scheduled-job services; check their units."
    echo "Rolling back source to $PREV_COMMIT and reinstalling its dependencies"
    if git -C "$APP_DIR" reset --hard "$PREV_COMMIT"       && stamp_release       && "$VENV_BIN/pip" install -q -r "$APP_DIR/requirements.txt"       && sudo systemctl restart "$CROSSCUT_SERVICE"; then
      if wait_for_healthy; then
        outcome="rolled back to $PREV_COMMIT -- service healthy"
      else
        outcome="rolled back to $PREV_COMMIT -- SERVICE STILL UNHEALTHY"
      fi
    else
      outcome="ROLLBACK FAILED -- manual intervention required"
    fi
    echo
    echo "NOTE: applied database migrations are NOT reversed automatically."
    echo "Reversing them can destroy data, so review them by hand if the failure"
    echo "occurred at or after the migrate stage."
  fi

  echo "Result: $outcome"
  notify "CrossCut deploy FAILED" "urgent" "Host: $(hostname)
Stage: $DEPLOY_STAGE (line $line, exit $exit_code)
Target: origin/$BRANCH
Rollback: $outcome
Inspect: journalctl -u $CROSSCUT_SERVICE -n 100 --no-pager"

  rm -f "$PREFLIGHT_REQ" 2>/dev/null || true
  exit "$exit_code"
}

trap 'on_error $LINENO' ERR EXIT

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

require_production_settings() {
  # DEBUG must be off in production.  settings.py defaults it to True for local
  # development, so the production host has to opt out explicitly.
  if ! sudo grep -Eq '^[[:space:]]*DJANGO_DEBUG[[:space:]]*=[[:space:]]*(false|0|no|off)[[:space:]]*$' "$ENV_FILE"; then
    echo "DJANGO_DEBUG must be set to false in $ENV_FILE before deploying."
    echo "Add this line, then re-run deploy.sh:"
    echo
    echo "  DJANGO_DEBUG=false"
    echo
    echo "Running production with DEBUG=True exposes tracebacks and settings"
    echo "to anyone who can reach the site."
    exit 1
  fi

  # A real secret key must come from the environment.  settings.py falls back
  # to a key committed to a public repository, which would let anyone forge
  # session cookies and password-reset tokens.
  if ! sudo grep -Eq '^[[:space:]]*DJANGO_SECRET_KEY[[:space:]]*=[[:space:]]*[^[:space:]]+[[:space:]]*$' "$ENV_FILE"; then
    echo "DJANGO_SECRET_KEY must be set in $ENV_FILE before deploying."
    echo "Generate one on this host and add it, then re-run deploy.sh:"
    echo
    echo "  python3 -c 'from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())'"
    echo
    echo "settings.py otherwise falls back to a key committed to the"
    echo "repository, which anyone can use to forge sessions."
    exit 1
  fi

  if sudo grep -Eq '^[[:space:]]*DJANGO_SECRET_KEY[[:space:]]*=.*django-insecure' "$ENV_FILE"; then
    echo "DJANGO_SECRET_KEY in $ENV_FILE is the published development key."
    echo "Generate a fresh one before deploying."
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

install_alert_unit() {
  # Installed before the units whose OnFailure= points at it, so a failure
  # during this very deploy still reaches ntfy.
  sed     -e "s|__APP_DIR__|$APP_DIR|g"     -e "s|__ENV_FILE__|$ENV_FILE|g"     "$APP_DIR/deploy/systemd/$ALERT_UNIT"     | sudo tee "/etc/systemd/system/$ALERT_UNIT" >/dev/null

  sudo chmod 0755 "$APP_DIR/deploy/notify-unit-failure.sh"
  sudo systemctl daemon-reload
  # Template units are not enabled or started; systemd instantiates one on
  # demand when an OnFailure= fires.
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

# Scheduled jobs (Celery worker + Beat) are on by default.  Creating
# $SCHEDULED_JOBS_OFF_MARKER on the host turns them off: deploy then stops and
# disables both units, and their ConditionPathExists keeps them from starting.
scheduled_jobs_disabled() {
  sudo test -f "$SCHEDULED_JOBS_OFF_MARKER"
}

install_periodic_services() {
  local service_user service_group unit
  service_user="$(stat -c '%U' "$APP_DIR")"
  service_group="$(stat -c '%G' "$APP_DIR")"
  for unit in ga-celery-worker.service ga-celery-beat.service; do
    sed -e "s|__SERVICE_USER__|$service_user|g" \
        -e "s|__SERVICE_GROUP__|$service_group|g" \
        -e "s|__PROJECT_DIR__|$PROJECT_DIR|g" \
        -e "s|__VENV_BIN__|$VENV_BIN|g" \
        -e "s|__ENV_FILE__|$ENV_FILE|g" \
        "$APP_DIR/deploy/systemd/$unit" \
      | sudo tee "/etc/systemd/system/$unit" >/dev/null
  done
  sudo systemctl daemon-reload
  if scheduled_jobs_disabled; then
    stop_periodic_services
    sudo systemctl disable ga-celery-worker.service ga-celery-beat.service || true
    echo "Scheduled jobs are turned off ($SCHEDULED_JOBS_OFF_MARKER exists)."
  else
    sudo systemctl enable ga-celery-worker.service ga-celery-beat.service
    sudo systemctl restart ga-celery-worker.service ga-celery-beat.service
    sudo systemctl is-active --quiet ga-celery-worker.service
    sudo systemctl is-active --quiet ga-celery-beat.service
  fi
}

# --- Redis -----------------------------------------------------------------
# Try Redis.  If it answers, carry on.  If it is not installed, run the
# separate deploy/install-redis.sh (taken from the commit being deployed),
# then check again.  If it is installed but stopped, start it and check again.
# Runs before the working tree changes, so a failure here leaves the running
# deployment untouched.

redis_ping() {
  # Speaks the Redis protocol over bash's /dev/tcp, so the check does not
  # depend on redis-cli being installed.
  local reply=""
  if ! { exec 3<>"/dev/tcp/$REDIS_HOST/$REDIS_PORT"; } 2>/dev/null; then
    return 1
  fi
  printf 'PING\r\n' >&3
  IFS= read -r -t 3 reply <&3 || true
  exec 3<&- 3>&-
  [ "${reply%$'\r'}" = "+PONG" ]
}

redis_unit() {
  local candidate
  for candidate in redis-server redis; do
    if grep -q "^$candidate\.service" \
        < <(systemctl list-unit-files "$candidate.service" --no-legend 2>/dev/null); then
      echo "$candidate"
      return 0
    fi
  done
  return 1
}

redis_installed() {
  command -v redis-server >/dev/null 2>&1 || redis_unit >/dev/null
}

wait_for_redis() {
  local attempt
  for attempt in 1 2 3 4 5 6 7 8 9 10; do
    if redis_ping; then
      return 0
    fi
    sleep 1
  done
  return 1
}

ensure_redis_ready() {
  if scheduled_jobs_disabled; then
    echo "Scheduled jobs are turned off; skipping the Redis check."
    return 0
  fi

  if redis_ping; then
    echo "Redis is running at $REDIS_HOST:$REDIS_PORT."
    return 0
  fi

  local unit installer
  if ! redis_installed; then
    echo "Redis is not installed. Running deploy/install-redis.sh..."
    installer="$(mktemp)"
    if ! git show "origin/$BRANCH:deploy/install-redis.sh" >"$installer"; then
      rm -f "$installer"
      echo "Could not read deploy/install-redis.sh from origin/$BRANCH."
      exit 1
    fi
    if ! bash "$installer"; then
      rm -f "$installer"
      echo "Redis install FAILED -- deploy aborted, nothing was changed."
      exit 1
    fi
    rm -f "$installer"
  else
    unit="$(redis_unit || true)"
    if [ -z "$unit" ]; then
      echo "Redis is installed but has no systemd unit to start, and it is not"
      echo "answering at $REDIS_HOST:$REDIS_PORT. Deploy aborted, nothing was changed."
      exit 1
    fi
    echo "Redis is installed but not answering. Starting $unit.service..."
    sudo systemctl enable --now "$unit.service"
  fi

  if ! wait_for_redis; then
    echo "Redis still is not answering at $REDIS_HOST:$REDIS_PORT."
    echo "Deploy aborted, nothing was changed."
    exit 1
  fi
  echo "Redis is running at $REDIS_HOST:$REDIS_PORT."
}

stop_periodic_services() {
  local unit
  for unit in ga-celery-beat.service ga-celery-worker.service; do
    if sudo test -f "/etc/systemd/system/$unit"; then
      sudo systemctl stop "$unit" || return
    fi
  done
}

retire_db_backup_timer() {
  # The weekly database backup email is now the Celery job
  # maintenance.tasks.email_db_backup (Django admin, Periodic tasks), so every
  # scheduled job goes through Celery.  Remove the old systemd timer and its
  # oneshot service if an earlier deploy installed them.
  local unit
  local removed=0

  if sudo test -f "/etc/systemd/system/$DB_BACKUP_UNIT.timer"; then
    sudo systemctl disable --now "$DB_BACKUP_UNIT.timer" || true
  fi
  for unit in timer service; do
    if sudo test -f "/etc/systemd/system/$DB_BACKUP_UNIT.$unit"; then
      sudo rm -f "/etc/systemd/system/$DB_BACKUP_UNIT.$unit"
      removed=1
    fi
  done
  if [ "$removed" -eq 1 ]; then
    sudo systemctl daemon-reload
    sudo systemctl reset-failed "$DB_BACKUP_UNIT.service" "$DB_BACKUP_UNIT.timer" 2>/dev/null || true
    echo "Removed the old $DB_BACKUP_UNIT systemd timer; the backup email runs on Celery now."
  fi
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
DEPLOY_STAGE="preflight: nginx"
ensure_nginx_ready
DEPLOY_STAGE="preflight: twenty sync config"
require_twenty_sync_config
DEPLOY_STAGE="preflight: production settings"
require_production_settings

# Ensure scripts stay runnable even if git flips perms / CRLF
sed -i 's/\r$//' "$APP_DIR/deploy.sh" "$APP_DIR/run_prod.sh" 2>/dev/null || true
chmod 755 "$APP_DIR/deploy.sh" "$APP_DIR/run_prod.sh" 2>/dev/null || true

echo "Fetch origin/$BRANCH"
git fetch origin "$BRANCH"

# Preflight: resolve the INCOMING requirements against this host's interpreter
# before mutating the working tree.  deploy.sh runs under `set -e`, so a pip
# failure after `git reset --hard` aborts the deploy with new source code on
# disk and a stale venv -- gunicorn workers then crash on import while already
# running workers keep serving from a cached URLconf.  Fail here instead, while
# the tree is still the last good deploy.
DEPLOY_STAGE="preflight: dependencies"
echo "Preflight: check incoming requirements against $("$VENV_BIN/python" -V)"
PREFLIGHT_REQ="$(mktemp)"
git show "origin/$BRANCH:requirements.txt" >"$PREFLIGHT_REQ"
if ! "$VENV_BIN/pip" install --dry-run --quiet -r "$PREFLIGHT_REQ"; then
  echo
  echo "Dependency preflight FAILED -- deploy aborted, nothing was changed."
  echo "The running deployment is untouched and still serving."
  echo "Most likely the incoming requirements.txt needs a newer Python than"
  echo "$("$VENV_BIN/python" -V) in $VENV_BIN. Upgrade the interpreter and"
  echo "rebuild the venv, or relax the pin, then re-run deploy.sh."
  exit 1
fi

DEPLOY_STAGE="preflight: redis"
ensure_redis_ready

# Everything past this point is recoverable: on_error() restores PREV_COMMIT,
# reinstalls its dependencies and restarts the service.
PREV_COMMIT="$(git rev-parse HEAD)"
echo "Rollback point: $PREV_COMMIT"

# Point of no return: from here the deploy must either finish or fail on its
# own error (which rolls back).  A stop signal -- e.g. a cancelled workflow run
# -- must not kill it halfway, because on_error would then roll the code back
# while migrations that already ran stay applied.  Ignored signals are
# inherited by pip/manage.py, so they finish too.  (SIGKILL cannot be ignored.)
trap '' HUP INT TERM

DEPLOY_STAGE="reset"
echo "Reset to origin/$BRANCH"
stop_periodic_services
TREE_MUTATED=1
git reset --hard "origin/$BRANCH"
stamp_release

DEPLOY_STAGE="pip install"
echo "Install Python deps"
"$VENV_BIN/pip" install --upgrade pip
"$VENV_BIN/pip" install -r "$APP_DIR/requirements.txt"

DEPLOY_STAGE="ZIP map dependencies"
cd "$PROJECT_DIR"
bash "$APP_DIR/deploy/check-zip-map.sh" "$VENV_BIN/python"

DEPLOY_STAGE="migrate"
echo "Migrate"
"$VENV_BIN/python" manage.py migrate --noinput

DEPLOY_STAGE="collectstatic"
echo "Collect static"
"$VENV_BIN/python" manage.py collectstatic --noinput

DEPLOY_STAGE="nginx site"
echo "Install/update NGINX site"
sudo mkdir -p /etc/nginx/sites-available /etc/nginx/sites-enabled
sed "s|__APP_DIR__|$APP_DIR|g" "$APP_DIR/deploy/nginx/crosscut.conf" | sudo tee /etc/nginx/sites-available/crosscut >/dev/null
sudo ln -sf /etc/nginx/sites-available/crosscut /etc/nginx/sites-enabled/crosscut
sudo rm -f /etc/nginx/sites-enabled/default

DEPLOY_STAGE="failure alert unit"
echo "Install unit-failure ntfy alerting"
install_alert_unit

DEPLOY_STAGE="crosscut service"
echo "Install/restart CrossCut web service"
install_crosscut_service

DEPLOY_STAGE="health check"
echo "Verify the restarted service actually serves traffic"
wait_for_healthy

DEPLOY_STAGE="twenty sync worker"
echo "Install/restart Twenty sync worker"
install_twenty_sync_service

DEPLOY_STAGE="retire db backup timer"
echo "Remove the old database backup timer (the backup email runs on Celery)"
retire_db_backup_timer

DEPLOY_STAGE="nginx reload"
echo "Test and reload NGINX"
if ! sudo "$NGINX_BIN" -t; then
  echo "NGINX config test failed"
  exit 1
fi
sudo systemctl reload nginx

DEPLOY_STAGE="status"
echo "Status"
sudo systemctl status "$CROSSCUT_SERVICE" --no-pager -l
sudo systemctl status "$TWENTY_SYNC_SERVICE" --no-pager -l
sudo systemctl status nginx --no-pager -l

DEPLOY_STAGE="scheduled job services"
install_periodic_services

# Deploy succeeded: stand the error trap down so the success alert cannot be
# mistaken for a failure, and report the commit now serving.
trap - ERR EXIT
rm -f "$PREFLIGHT_REQ" 2>/dev/null || true
DEPLOYED_COMMIT="$(git -C "$APP_DIR" rev-parse --short HEAD)"
notify "CrossCut deploy OK" "low" "Host: $(hostname)
Deployed: $DEPLOYED_COMMIT (origin/$BRANCH)
Previous: $(git -C "$APP_DIR" rev-parse --short "$PREV_COMMIT")
Health check passed against $HEALTHCHECK_URL"

echo "=== Deploy complete: $(date -Iseconds) ==="

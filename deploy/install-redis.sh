#!/usr/bin/env bash
# Install Redis on the production host, then start it.
#
# deploy.sh runs this only when its Redis check finds Redis is not installed.
# It is safe to run by hand too:
#
#   sudo bash deploy/install-redis.sh
#
# Redis is the message queue between the CrossCut web app, Celery Beat and the
# Celery worker, and (with LISTINGS_CACHE_URL set) the shared listings cache.
# The distro package listens on localhost only, which is all CrossCut needs;
# nothing here opens it to the network.
#
# Exits 0 once Redis is installed, enabled at boot and running; nonzero
# otherwise, with the reason on stderr.
set -Eeuo pipefail

SUDO=""
if [ "$(id -u)" -ne 0 ]; then
  SUDO="sudo"
fi

say() { echo "[install-redis] $*"; }
fail() { echo "[install-redis] ERROR: $*" >&2; exit 1; }

if command -v apt-get >/dev/null 2>&1; then
  say "Installing redis-server with apt-get"
  $SUDO env DEBIAN_FRONTEND=noninteractive apt-get update -q
  $SUDO env DEBIAN_FRONTEND=noninteractive apt-get install -y -q redis-server
elif command -v dnf >/dev/null 2>&1; then
  say "Installing redis with dnf"
  $SUDO dnf install -y redis
elif command -v yum >/dev/null 2>&1; then
  say "Installing redis with yum"
  $SUDO yum install -y redis
else
  fail "no supported package manager (apt-get, dnf or yum) found."
fi

# Debian and Raspberry Pi OS name the unit redis-server; Fedora/RHEL use redis.
unit=""
for candidate in redis-server redis; do
  if grep -q "^$candidate\.service" \
      < <(systemctl list-unit-files "$candidate.service" --no-legend 2>/dev/null); then
    unit="$candidate"
    break
  fi
done
[ -n "$unit" ] || fail "Redis was installed but no redis-server or redis systemd unit exists."

say "Enabling and starting $unit.service"
$SUDO systemctl enable --now "$unit.service"
$SUDO systemctl is-active --quiet "$unit.service" \
  || fail "$unit.service did not start. Check: journalctl -u $unit.service -n 50"

say "Redis is installed and running ($unit.service)."

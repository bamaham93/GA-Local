#!/usr/bin/env bash
# Post an ntfy alert when a CrossCut unit enters the failed state.
#
# Invoked by OnFailure=crosscut-alert@%n.service, which passes the failed
# unit's name as $1.
#
# Deliberately no `set -e`, and it always exits 0: a notifier that fails is
# itself a failed unit, and an outage is the worst possible moment to start a
# cascade of alerts about the alerting. If delivery fails, say so in the
# journal and stop there.
set -uo pipefail

UNIT="${1:-unknown}"

# Alerts reuse the deploy topic: same operator, same kind of "the server is
# unhappy" message, one subscription. NTFY_ALERT_TOPIC splits them if that
# feed ever gets noisy.
NTFY_SERVER_URL="${NTFY_SERVER_URL:-https://notify.jacob-mcgowin.us}"
TOPIC="${NTFY_ALERT_TOPIC:-${NTFY_DEPLOY_TOPIC:-crosscut_shed_notify_deploy}}"
TOKEN="${NTFY_TOKEN:-}"

state="$(systemctl show "$UNIT" --property=ActiveState --value 2>/dev/null || echo unknown)"
result="$(systemctl show "$UNIT" --property=Result --value 2>/dev/null || echo unknown)"
recent="$(journalctl -u "$UNIT" -n 12 --no-pager 2>/dev/null || echo '(journal unavailable)')"

body="$(
  printf '%s\n' \
    "Host: $(hostname)" \
    "Unit: $UNIT" \
    "State: $state (result: $result)" \
    "" \
    "systemd has stopped retrying this unit. It stays down until someone runs:" \
    "  sudo systemctl reset-failed $UNIT && sudo systemctl start $UNIT" \
    "" \
    "Last log lines:" \
    "$recent"
)"

args=(
  -fsS --max-time 10
  -H "Title: CrossCut unit FAILED: $UNIT"
  -H "Priority: urgent"
  -H "Tags: crosscut,systemd,failure"
)
if [ -n "$TOKEN" ]; then
  args+=(-H "Authorization: Bearer $TOKEN")
fi

if ! curl "${args[@]}" -d "$body" "$NTFY_SERVER_URL/$TOPIC" >/dev/null 2>&1; then
  logger -t crosscut-alert "ntfy failure alert for $UNIT could not be delivered"
fi

exit 0

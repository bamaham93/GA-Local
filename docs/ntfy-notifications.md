# CrossCut ntfy Notifications

CrossCut can publish operational notifications to ntfy without blocking the
underlying inventory workflow. Delivery attempts are recorded in Django Admin
under Inventory -> Notification Deliveries.

The current production ntfy payload mirrors the plain-text sold-shed email:
serial, customer code, size/style, colors, website listing, thumbnail when
available, and the standard footer. Other event hooks can reuse the same ntfy
publisher later, but only `shed_sold` is enabled by default.

## Production Settings

Production reads `/etc/ga-local/env` through `run_prod.sh`. Set:

```ini
NTFY_ENABLED=true
NTFY_SERVER_URL=https://notify.jacob-mcgowin.us
NTFY_TOPIC=crosscut_shed_notify
NTFY_EVENT_TYPES=shed_sold
# NTFY_TOKEN=replace-with-a-token-from-your-ntfy-server
# NTFY_TIMEOUT_SECONDS=5
```

`NTFY_EVENT_TYPES` is comma-separated. Add `load_received` later if received-load
notifications should go to ntfy, or use `*` to enable all implemented ntfy event
types.

After changing `/etc/ga-local/env`, restart the web service:

```bash
sudo systemctl restart crosscut
```

Production deploys validate the ntfy settings above so CrossCut does not
silently deploy without the intended sold-shed notification channel.

## Smoke Test

To send one non-mutating test notification from Django Admin, open Inventory ->
Notification Deliveries and click `Send TEST ntfy`.

You can also run the same smoke test from the production checkout:

```bash
cd /home/bamaham93/Documents/GA-Local/greenacres
../venv/bin/python manage.py send_ntfy_test
```

The command sends a `TEST-SOLD` message through the same ntfy publisher used by
real sold-shed events. The ntfy title starts with `TEST - ` and the message body
starts with `TEST NOTIFICATION`. It creates a `NotificationDelivery` audit row,
but it does not create or update any shed records.

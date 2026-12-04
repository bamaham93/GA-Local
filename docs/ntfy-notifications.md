# CrossCut ntfy Notifications

CrossCut can publish operational notifications to ntfy without blocking the
underlying inventory workflow. Delivery attempts are recorded in Django Admin
under Inventory -> Notification Deliveries.

The current production ntfy payload mirrors the plain-text sold-shed email:
serial, customer code, size/style, colors, website listing, thumbnail when
available, and the standard footer. Other event hooks can reuse the same ntfy
publisher later, but only `shed_sold` is enabled by default.

## Channels

Three separate ntfy topics, so one feed's noise never lands in another:

| Topic | Carries | Published by |
| --- | --- | --- |
| `crosscut_shed_notify` | Real production events only (e.g. `shed_sold`) | Django |
| `crosscut_shed_notify_test` | Every TEST send: the `send_ntfy_test` command, the admin "Send TEST ntfy" button, and sold-shed workflow test sends | Django |
| `crosscut_shed_notify_deploy` | Deploy success and failure alerts, plus systemd unit-failure alerts | `deploy.sh`, `deploy/notify-unit-failure.sh` |

Topic names are **case-sensitive**. `crosscut_shed_notify_test` and
`crosscut_Shed_Notify_Test` are different channels, and publishing to the wrong
case succeeds silently while nobody receives it.

`NTFY_TEST_TOPIC` is pinned in `settings.py` rather than derived from
`NTFY_TOPIC`. Deriving it meant renaming the production topic silently renamed
the test topic too. `NtfyTopicSeparationTests` guards this.

Routing is decided by the `is_test` argument to `_publish_ntfy()`. All TEST
entry points go through `send_sold_shed_ntfy_test()`, which passes
`is_test=True`; real events leave it at its `False` default.

Each topic can be overridden per host via `/etc/ga-local/env`
(`NTFY_TEST_TOPIC`, `NTFY_DEPLOY_TOPIC`, `NTFY_ALERT_TOPIC`).

Unit-failure alerts share the deploy topic by default: same operator, same
"the server is unhappy" category, one subscription to keep watching. Set
`NTFY_ALERT_TOPIC` to give them their own feed if deploys ever drown them out.

## Feature Flags

ntfy enablement is controlled in `greenacres/settings.py`:

```python
FEATURE_FLAGS = {
    "ntfy_shed_sold_notifications": True,
    "ntfy_load_received_notifications": False,
}
```

`ntfy_shed_sold_notifications` is enabled by default. Enable
`ntfy_load_received_notifications` later if received-load notifications should
go to ntfy.

## Production Settings

Production reads `/etc/ga-local/env` through `run_prod.sh`. Only credentials and
timeout overrides belong there:

```ini
# NTFY_TOKEN=replace-with-a-token-from-your-ntfy-server
# NTFY_TIMEOUT_SECONDS=5
```

After changing `/etc/ga-local/env`, restart the web service:

```bash
sudo systemctl restart crosscut
```

ntfy delivery is fault-isolated. A missing token, server outage, or delivery
error creates a `NotificationDelivery` audit row without blocking deploys,
sales, or native sold-shed email.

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

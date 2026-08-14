# CrossCut to Twenty Sync

CrossCut queues CRUD changes for these models and can replay them to Twenty when
the laptop-hosted Twenty container is available:

- `Shed`
- `TruckLoad`
- `ShadeStructure`
- `ExtraLoadItem`

The queue is stored in `integrations.TwentySyncEvent`. Normal CrossCut saves and
deletes only add rows to this local outbox; a separate worker sends the queued
events to Twenty. If Twenty is offline, events stay in the queue and are retried.

## Twenty Setup

Create a Twenty workflow with a webhook trigger. In Twenty:

1. Go to Workflows.
2. Create a workflow with an external webhook trigger.
3. Define an expected JSON body using this shape:

```json
{
  "eventId": "uuid",
  "source": "crosscut",
  "action": "created",
  "sourceModel": "inventory.Shed",
  "sourceObjectType": "shed",
  "sourceObjectId": "123",
  "externalId": "crosscut:inventory.Shed:123",
  "label": "LS260001",
  "occurredAt": "2026-07-27T12:00:00-04:00",
  "data": {
    "serial": "LS260001",
    "status": "Inventory",
    "loadId": "7"
  }
}
```

Use `externalId` as the stable unique identifier in Twenty. The workflow can then
branch on `sourceObjectType` and `action` to upsert or delete the corresponding
Twenty record.

## CrossCut Settings

Set these environment variables where CrossCut runs:

```ini
TWENTY_SYNC_ENABLED=true
TWENTY_SYNC_WEBHOOK_URL=http://100.100.106.63:3000/webhooks/workflows/YOUR-WORKSPACE-ID/YOUR-WORKFLOW-ID
```

Production reads these values from `/etc/ga-local/env`. CrossCut and Twenty run
on different hosts, so the URL must use the Twenty host's network address. Do
not use `localhost:3000`; from the deployed CrossCut server that would refer to
the CrossCut host itself. Copy the full URL from Twenty's webhook trigger rather
than constructing it from the workflow page URL. The deploy validator accepts
both Twenty's hosted `/webhooks/workflow/<id>` form and the self-hosted
`/webhooks/workflows/<workspace-id>/<workflow-id>` form.

Optional settings in the same environment file:

```ini
TWENTY_SYNC_WEBHOOK_SECRET=shared-secret
TWENTY_SYNC_TIMEOUT_SECONDS=5
TWENTY_SYNC_RETRY_BASE_SECONDS=60
TWENTY_SYNC_MAX_RETRY_DELAY_SECONDS=3600
```

Queueing defaults to enabled so changes made while Twenty is absent are not
missed. Delivery only starts when `TWENTY_SYNC_WEBHOOK_URL` is configured and the
worker command is running. `deploy.sh` validates this configuration, installs
the `crosscut-twenty-sync` systemd unit, and restarts the worker on each deploy.

Check the production worker with:

```bash
sudo systemctl status crosscut-twenty-sync --no-pager -l
sudo journalctl -u crosscut-twenty-sync -n 100 --no-pager
```

Queue the current records that predate the integration:

```bash
cd /home/bamaham93/Documents/GA-Local/greenacres
../venv/bin/python manage.py backfill_twenty_sync --dry-run
../venv/bin/python manage.py backfill_twenty_sync
```

The command skips any object that already has a sync event, regardless of that
event's current status. This makes the initial backfill safe to rerun while the
normal worker drains the queue. Use `--force` only when every current object
must be deliberately re-queued.

Limit a repair backfill to one model when only that destination needs replaying:

```bash
../venv/bin/python manage.py backfill_twenty_sync --model extraLoadItem --force
```

Extra load item containment IDs and labels are JSON arrays encoded as text
(for example, `[]` or `["315"]`) because their Twenty destination fields are
text fields.

## Worker Commands

Run one delivery pass:

```powershell
C:\Users\Jacob\AppData\Local\Python\bin\python.exe manage.py sync_twenty
```

Run continuously:

```powershell
C:\Users\Jacob\AppData\Local\Python\bin\python.exe manage.py sync_twenty --watch --interval 30
```

Preview due events without sending:

```powershell
C:\Users\Jacob\AppData\Local\Python\bin\python.exe manage.py sync_twenty --dry-run
```

Run these from the inner `greenacres` directory.


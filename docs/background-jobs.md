# Background Jobs

> **What runs in production:** the weekly database backup, via the
> `crosscut-db-backup` systemd timer; the `crosscut-twenty-sync` service; and
> one Celery worker plus one Celery Beat for scheduled jobs managed in Django
> Admin. All are installed by `deploy.sh`.

## Weekly database backup (deployed)

A compressed copy of the SQLite database is emailed every Sunday at 03:00.

| Piece | Where |
|---|---|
| Command | `manage.py email_db_backup` |
| Units | `deploy/systemd/crosscut-db-backup.{service,timer}` |
| Installed by | `deploy.sh`, stage `db backup timer` |
| Recipient | `BACKUP_EMAIL_RECIPIENT` in `/etc/ga-local/env` |

The timer uses `Persistent=true`, so a backup missed while the Pi was off runs
at the next boot rather than being skipped for the week.

The command exits nonzero on failure, which is what makes systemd record the
run as failed instead of quietly succeeding. Check it with:

```bash
systemctl list-timers crosscut-db-backup.timer
journalctl -u crosscut-db-backup.service -n 50
```

Managers can also send one on demand from the management dashboard card, or a
superuser from the Django admin Operational Email Attempts page. Both always
send to `BACKUP_EMAIL_RECIPIENT`; the dashboard card additionally accepts one
extra address.

Two guards worth knowing about:

- **Size.** If the compressed artifact exceeds `BACKUP_MAX_ATTACHMENT_BYTES`
  (20 MB by default) the send is refused and recorded as failed. A backup that
  silently stops arriving once the database outgrows the mail provider's limit
  still looks healthy from the outside, which is the worst available failure
  mode.
- **Retention.** `BACKUP_RETENTION_COUNT` (8 by default) artifacts are kept in
  `BACKUP_DIR`; older ones are pruned after each successful backup. Nothing
  pruned them before, and the host is a Pi on an SD card.

Every attempt, successful or not, is recorded as an `OperationalEmailAttempt`
row and is visible in the Django admin.

---

# Scheduled jobs (Celery)

Scheduled jobs run on **Celery**, with **Redis** as the broker,
**django-celery-beat** for schedules kept in the database and edited in Django
Admin, and **django-celery-results** for run history.

| Component | Role |
|---|---|
| **Redis** | Message broker only (`CELERY_BROKER_URL`, default `redis://localhost:6379/0`) |
| **`ga-celery-worker`** | Runs jobs from the `crosscut-jobs` queue, one at a time |
| **`ga-celery-beat`** | Sends due jobs to the worker; the only Beat anywhere |
| **django-celery-beat** | Periodic tasks and crontab schedules, in Django Admin |
| **django-celery-results** | Run history (`TaskResult`), kept 90 days |

## Approved jobs

Only jobs listed in `APPROVED_JOBS` in `greenacres/maintenance/jobs.py` can be
scheduled or run on demand. Beat drops any other periodic task with a warning,
and forces approved ones onto the `crosscut-jobs` queue, so an Admin edit cannot
send work anywhere else.

| Job | Task | Notes |
|---|---|---|
| Listings report email | `webtools.tasks.email_listings_report` | Sends email to `CROSSCUT_LISTINGS_REPORT_RECIPIENT` |
| Refresh website listings | `webtools.tasks.refresh_website_listings` | Stores listings in the shared listings cache for 26 hours and saves each listed shed's retail and sale price |
| Refresh Set Tag audit | `inventory.tasks.refresh_set_tag_audit` | Refreshes the Set Tag website and photo snapshots and saves website prices on confirmed Set Tag matches; schedule nightly |

The database backup is deliberately not on this list; it stays on its systemd
timer. The old `maintenance.tasks.backup_sqlite_db` task is not approved.

To add a job: write a `@shared_task` with an explicit `name=`, add an
`ApprovedJob` entry (set `sends_messages=True` if it emails or messages
anyone), and add a test.

## Scheduling a job

1. Django Admin, **Periodic Tasks**, **Add**.
2. Pick an approved task, and create a **Crontab** schedule. Set the crontab's
   timezone to `America/New_York` so it follows Eastern time.
3. Leave arguments empty and do not set queue or routing; Beat overrides them.
4. Save it disabled, test with **Run now**, then enable it.

No schedules are seeded. The weekly listings report is not scheduled until
someone creates one.

## Running a job now

Superusers only:

- **Staff UI:** Management dashboard, **Scheduled jobs** card
  (`/management/maintenance/jobs/`). Each job has a **Run now** button, its
  schedules, and its recent runs with who started them. Jobs that send email
  ask for confirmation first. A job already running (started in the last 15
  minutes) cannot be started again.
- **Django Admin:** Periodic Tasks, select rows, action **Run selected jobs
  now**.

Every run, scheduled or on demand, is listed in Django Admin under **Celery
Results, Task results**. On-demand runs record "Run now by <user> (ui/admin)".

## Windows Dev

Windows Dev runs no worker or Beat. `CELERY_TASK_ALWAYS_EAGER` defaults to on
when the OS is Windows, so **Run now** runs the job inside the request and the
page shows the result when it finishes. Schedules can be edited there but do not
fire. Set `CELERY_TASK_ALWAYS_EAGER=0` to use a real worker.

## Running locally with a worker

```bash
cd greenacres
celery -A greenacres worker -Q crosscut-jobs -c 1 --loglevel=info
celery -A greenacres beat --scheduler maintenance.scheduler:ApprovedJobScheduler --loglevel=info
```

## Production (Raspberry Pi)

`deploy.sh` makes sure Redis answers before it changes anything, installing it
with `deploy/install-redis.sh` if needed, and installs and restarts both units
from `deploy/systemd/`. Create `/etc/ga-local/disable-scheduled-jobs` to keep
them off. See `docs/deployment.md`, "Scheduled jobs (Celery)".

Set in `/etc/ga-local/env`:

```ini
CELERY_BROKER_URL=redis://localhost:6379/0
LISTINGS_CACHE_URL=redis://127.0.0.1:6379/1
CROSSCUT_LISTINGS_REPORT_RECIPIENT=someone@example.com
```

Without `LISTINGS_CACHE_URL`, each gunicorn process keeps its own in-memory
cache and never sees what the worker refreshed.

## Failure alerts

- A job that raises on the worker posts "CrossCut job failed: <job>" to
  `NTFY_ALERT_TOPIC` (falls back to the deploy topic).
- If a unit keeps failing, systemd runs `crosscut-alert@<unit>`.

Check status:

```bash
systemctl status ga-celery-worker ga-celery-beat redis-server
journalctl -u ga-celery-worker -n 100
```

## Troubleshooting

| Symptom | Check |
|---|---|
| Run now says the job could not be queued | Redis is down: `systemctl status redis-server` |
| Run stays Pending | Worker is down, or listening to another queue |
| Schedule never fires | Beat is running; the task is approved and enabled; crontab timezone |
| Website listings look stale | `LISTINGS_CACHE_URL` is set and the refresh job is scheduled |

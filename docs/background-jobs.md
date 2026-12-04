# Background Jobs

> **What actually runs in production today:** the weekly database backup, via
> the `crosscut-db-backup` systemd timer, plus the `crosscut-twenty-sync`
> service. **No Celery worker or beat is deployed.** `deploy.sh` installs only
> `crosscut`, `crosscut-twenty-sync` and `crosscut-db-backup.timer`. The Celery
> sections below describe an intended setup that was never installed, and the
> `ga-celery-*.service` files point at a `/opt/ga-local` layout the production
> host does not use. Treat them as a proposal, not as documentation of the
> running system.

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

# Celery (configured, not deployed)

GA-Local uses **Celery** for background and scheduled jobs, with **Redis** as the
message broker and **django-celery-beat** for admin-managed schedules.

---

## Architecture

| Component | Role |
|---|---|
| **Redis** | Message broker + result backend |
| **Celery worker** | Executes tasks (runs on the same Pi as the app) |
| **Celery Beat** | Scheduler — enqueues tasks at the configured time |
| **django-celery-beat** | Stores schedules in the SQLite DB; managed via Django admin |

---

## Installing Redis on Raspberry Pi

```bash
sudo apt update
sudo apt install -y redis-server

# Enable and start the service
sudo systemctl enable redis-server
sudo systemctl start redis-server

# Verify
redis-cli ping   # should reply PONG
```

Redis listens on `127.0.0.1:6379` by default — no external access needed.

---

## Required Environment Variables

Add these to the environment file used by your systemd units (e.g.
`/etc/ga-local/env`):

```ini
# Broker / backend — default matches the Redis install above
CELERY_BROKER_URL=redis://localhost:6379/0
CELERY_RESULT_BACKEND=redis://localhost:6379/0

# Where backup files are written — the process user must have write access
BACKUP_DIR=/var/lib/ga-local/backups
```

See `.env.example` at the repository root for a full reference.
For ntfy-specific production setup and smoke testing, see
`docs/ntfy-notifications.md`.

The production web process also loads `/etc/ga-local/env` through
`run_prod.sh`. After adding or changing values in that file, restart the web
service:

```bash
sudo systemctl restart crosscut
```

---

## Running Locally (development)

Activate the virtual environment, then open two extra terminal windows:

```bash
# Window 1 – worker
celery -A greenacres worker -Q default,maintenance -c 2 --loglevel=info

# Window 2 – beat scheduler
celery -A greenacres beat --loglevel=info
```

> The `-A greenacres` flag tells Celery which app to use.  The working
> directory must be `greenacres/` (where `manage.py` lives) **or** the
> `DJANGO_SETTINGS_MODULE` env var must point to `greenacres.settings`.

---

## Scheduling Tasks via Django Admin

1. Ensure migrations are applied (`python manage.py migrate`).
2. Open Django admin → **Periodic Tasks** → **Add Periodic Task**.
3. Fill in:
   - **Name**: e.g. `Daily SQLite backup`
   - **Task (registered)**: `maintenance.tasks.backup_sqlite_db`
   - **Schedule**: create a Crontab schedule, e.g. `0 3 * * *` (03:00 UTC daily)
4. Enable the task and click **Save**.

Beat will pick up the new schedule within one scheduler tick (default: 5 s).

---

## Manually Triggering a Task

```bash
# From the Django shell
cd greenacres
python manage.py shell -c "from maintenance.tasks import backup_sqlite_db; print(backup_sqlite_db.delay())"

# Or directly via the Celery CLI (worker must be running)
celery -A greenacres call maintenance.tasks.backup_sqlite_db
```

---

## Deployment on Raspberry Pi (systemd)

> **Not installed.** These steps were never run on the production host, and the
> unit files still reference `/opt/ga-local` and a `ga-local` user that do not
> exist there. Fix the paths before using them.

Sample unit files are provided in `deploy/systemd/`.  Copy them to
`/etc/systemd/system/` and adjust paths / user as needed.

```bash
sudo cp deploy/systemd/ga-celery-worker.service /etc/systemd/system/
sudo cp deploy/systemd/ga-celery-beat.service   /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable ga-celery-worker ga-celery-beat
sudo systemctl start  ga-celery-worker ga-celery-beat
```

Check status:

```bash
sudo systemctl status ga-celery-worker
sudo systemctl status ga-celery-beat
journalctl -u ga-celery-worker -f
```

---

## Adding New Tasks

1. Create a `tasks.py` in the relevant Django app (or add to
   `maintenance/tasks.py` for general maintenance work).
2. Decorate with `@shared_task`:

   ```python
   from celery import shared_task

   @shared_task(name="myapp.tasks.do_something", queue="default")
   def do_something():
       ...
   ```

3. Run migrations if you added new models.
4. Register a schedule in Django admin as described above.

---

## Delivery Stub (backup task)

`maintenance/tasks.py` still contains a `deliver_backup()` stub, called only by
the dormant `backup_sqlite_db` Celery task. Delivery for the path that actually
runs lives in `maintenance/services.py` (`send_sqlite_backup_email`), which the
`email_db_backup` command and both on-demand buttons use.

---

## Troubleshooting

| Symptom | Check |
|---|---|
| Worker cannot connect | `redis-cli ping`; check `CELERY_BROKER_URL` |
| Tasks not enqueued | Beat is running; `CELERY_BEAT_SCHEDULER` is `DatabaseScheduler`; periodic task is enabled in admin |
| `ModuleNotFoundError: maintenance` | Worker cwd must be `greenacres/`; or set `PYTHONPATH` |
| Backup file not created | Check `BACKUP_DIR` is writable by the service user |

# CrossCut Deployment

> New to this system? Read [`operations-runbook.md`](operations-runbook.md) first.
> It covers the whole path from merge to running site, dev vs production,
> recovery and access. This page is the detailed reference for `deploy.sh`.

Production runs on `gaga` (`100.100.106.69`): gunicorn behind nginx, managed by
the `crosscut` systemd unit. `deploy.sh` is the only supported way to ship.

```bash
cd /home/bamaham93/Documents/GA-Local && ./deploy.sh
```

## Required environment

`deploy.sh` reads `/etc/ga-local/env` and refuses to run without these:

```ini
TWENTY_SYNC_ENABLED=true
TWENTY_SYNC_WEBHOOK_URL=https://<twenty-host>/webhooks/workflow/<id>
DJANGO_DEBUG=false
DJANGO_SECRET_KEY=<generated per host, never committed>
```

`DJANGO_DEBUG=false` is mandatory in production. `settings.py` defaults `DEBUG`
to `True` so local development and the test suite need no setup, so production
has to opt out explicitly. Running production with `DEBUG=True` exposes
tracebacks and settings to anyone who can reach the site.

`DJANGO_SECRET_KEY` is likewise mandatory. `settings.py` falls back to a
throwaway key for local development and the test suite, and that key is
committed to this repository -- anyone holding it can forge session cookies and
password-reset tokens. With `DEBUG` off and no key in the environment the site
refuses to start rather than sign with the published key, and `deploy.sh`
rejects both a missing key and the development key pasted into the env file.

Generate one on the host it will serve, so the value never travels:

```bash
python3 -c 'from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())'
```

Rotating the key invalidates every active session and outstanding
password-reset link, so everyone signs in again after the deploy that
introduces it.

## How the environment file is read

`/etc/ga-local/env` is read **once**, by systemd, and is **never executed**.

Every unit declares `EnvironmentFile=/etc/ga-local/env`, so systemd parses it
with its own `KEY=value` reader and hands the values to the process before it
starts. That parser treats values literally: no expansion, no substitution, and
a line it dislikes is skipped with a warning rather than aborting the start.

`run_prod.sh` used to `source` the same file a second time. That took
production down on 2026-09-19. `source` *executes* the file, so a generated
`DJANGO_SECRET_KEY` containing `)` was a bash syntax error, `set -e` killed the
script before `exec gunicorn`, and `Restart=always` looped it for fifteen
minutes behind a 502 -- while the value systemd had already parsed correctly
sat unused in the environment. A replacement key containing `$(...)` was worse:
bash ran the contents as a command. `crosscut` was the only unit that routed
through a shell, and the only one that broke.

`run_prod.sh` now parses the file literally instead, and only for a hand-run
outside systemd: it splits each line on the first `=`, strips one layer of
matching quotes exactly as systemd does, and exports the rest verbatim.
Variables already in the environment are never overwritten, so the copy systemd
loaded always wins.

**Quote anything with punctuation anyway.** systemd and the loader both handle
it, but the file is easier to reason about, and anyone who reaches for
`source` out of habit is not punished for it:

```ini
DJANGO_SECRET_KEY='x9)k&m$q(2z!7w-EXAMPLE-ONLY'
```

Single quotes, not double: `"` still lets `$` and backticks through in a shell.
Better still, generate keys without shell metacharacters at all --
64 alphanumeric characters carry more entropy than Django's 50-character
default and are inert under every parser:

```bash
python3 -c "import secrets, string; print(''.join(secrets.choice(string.ascii_letters + string.digits) for _ in range(64)))"
```

## Unit failure alerts

`crosscut` and `crosscut-twenty-sync` post an urgent ntfy alert when they enter
the failed state, via `OnFailure=crosscut-alert@%n.service`. The alert names the
unit, its state, and the last twelve journal lines, and gives the command to
bring it back.

This needed a change to how the units give up. `Restart=always` on its own
retries forever, and a unit that is perpetually about to restart never reaches
the `failed` state -- which is why the outage above ran for eighty-nine restarts
with nobody told. Both units now carry `StartLimitIntervalSec=300` and
`StartLimitBurst=5`: after five failures in five minutes systemd stops, which is
what makes the alert fire.

The trade-off is deliberate. A persistent fault now stays down until someone
acts, instead of flapping silently -- nothing about a sixth restart was going to
fix a syntax error. Transient faults still recover inside the five attempts.
Recovery is:

```bash
sudo systemctl reset-failed crosscut && sudo systemctl start crosscut
```

Alerts reuse the deploy topic by default, since it is the same operator and the
same kind of message; set `NTFY_ALERT_TOPIC` to split them. The notifier never
fails loudly: delivery problems go to the journal under the `crosscut-alert`
tag and it always exits 0, so a broken notifier cannot itself become a failed
unit raising alerts about the alerting.

Note that **Sentry cannot see this class of failure.** These processes die
during settings import, before `sentry_sdk.init()` runs; there is no SDK in
memory to report anything. Sentry covers errors inside a running app, and these
alerts cover the app not running at all.

## Non-production tint

Every host except production renders with a light blue page background so a dev
or staging tab is never mistaken for the live site. `DJANGO_DEBUG` is the
marker: `false` means production and renders normally, anything else is tinted.
That reuses the setting deploy.sh already enforces rather than adding a second
one to forget on a new dev machine.

## Deploy stages

The script fails safe. Nothing on disk changes until the dependency preflight
passes:

1. `preflight: nginx` — nginx installed and running
2. `preflight: twenty sync config` — required env values present
3. `preflight: production settings` — `DJANGO_DEBUG=false` and a real
   `DJANGO_SECRET_KEY`
4. `preflight: dependencies` — resolve the **incoming** `requirements.txt`
   against this host's interpreter, *before* touching the working tree
5. `reset` — `git reset --hard origin/main` (first mutating step)
6. `pip install` → `migrate` → `collectstatic`
7. `nginx site`, `crosscut service`
8. `health check` — the restarted service must actually serve traffic
9. `twenty sync worker`, `nginx reload`, `status`

Stage 4 exists because of a real outage: a `Django==6.0.8` pin requiring Python
3.12+ was deployed to a host running 3.11. `pip install` failed *after*
`git reset --hard` had already updated the source, leaving new code against an
old venv. Gunicorn workers that restarted crashed on import while workers
holding a cached URLconf kept serving, so the site failed on roughly a
per-request basis rather than going cleanly down.

## Failure handling

Any nonzero exit — a failed command or an explicit guard — triggers rollback:

- Source is reset to the commit that was deployed before this run
- That commit's dependencies are reinstalled
- `crosscut` is restarted and health-checked
- An `urgent` ntfy alert is sent naming the stage, exit code and rollback result

A failure before stage 5 reports `no rollback needed` — the tree was never
touched and the running deployment kept serving throughout.

Successful deploys send a `low` priority ntfy confirmation.

**Database migrations are not reversed automatically.** Reversing them can
destroy data. If a deploy fails at or after `migrate`, the code is rolled back
but applied migrations remain; review them by hand.

## Alert topic

Deploy alerts use their own topic so they do not land in the sold-shed feed:

```ini
# optional overrides in /etc/ga-local/env
NTFY_DEPLOY_TOPIC=crosscut_shed_notify_deploy
CROSSCUT_HEALTHCHECK_URL=http://127.0.0.1:8001/accounts/login/
CROSSCUT_HEALTHCHECK_RETRIES=10
```

Alerting never fails a deploy. If ntfy is unreachable the script prints a notice
and carries on.

## Shed Designer email (Save Design / Submit for Quote)

With Django's SMTP backend and `smtp.gmail.com`, Designer uses a complete
`EMAIL_HOST_USER` / `EMAIL_HOST_PASSWORD` pair from the service environment if
present. `DEFAULT_FROM_EMAIL` may specify an authorized Send As alias; otherwise
use the authenticated mailbox. If the pair is incomplete, Designer uses the
enabled **global SMTP fallback user** and that user's saved Google App Password
in Django Admin under **Accounts → User email credential settings**. It never
uses the submitting user's SMTP credential or a customer address as From.

Gmail `530 5.7.0 Authentication Required` with `webmaster@localhost` indicates
that the previous delivery path reached Gmail without authenticating. Verify the
shared mailbox configuration, not the customer address. If authentication is
refused after the change, check the configured shared mailbox's App Password and
Send As alias. Confirm delivery only with an explicitly approved test address and
test submission. Do not paste credentials into logs, Sentry, or tickets.

## Weekly database backup

A compressed copy of the SQLite database is emailed every Sunday at 03:00 by
the `crosscut-db-backup` timer, which `deploy.sh` installs and enables. Set the
recipient in `/etc/ga-local/env`:

```ini
BACKUP_EMAIL_RECIPIENT=jacob@greenacres.info
```

Sending uses the global SMTP fallback account configured in Django admin, since
an unattended run has no logged-in user to borrow credentials from. Without one
the command exits nonzero and systemd records the run as failed.

```bash
systemctl list-timers crosscut-db-backup.timer
journalctl -u crosscut-db-backup.service -n 50
```

Managers can send one on demand from the management dashboard, which always
copies `BACKUP_EMAIL_RECIPIENT` and optionally one more address. See
`docs/background-jobs.md` for the size and retention guards.

**Verify a restore before trusting any of this.** Take a delivered artifact and
confirm it actually opens:

```bash
gunzip -c greenacres-<timestamp>.sqlite3.gz > /tmp/restore-check.sqlite3
sqlite3 /tmp/restore-check.sqlite3 "pragma integrity_check; .tables"
```

## Error monitoring (Sentry)

Runtime errors report to Sentry's hosted service. Reporting is opt-in: with no
`SENTRY_DSN` set nothing initialises and nothing is sent, which is how local
development and the test suite run.

```ini
# /etc/ga-local/env
SENTRY_DSN=https://<key>@<org>.ingest.us.sentry.io/<project-id>
```

`SENTRY_ENVIRONMENT` is optional and defaults to `production`. Set it only if a
second reporting host is ever added. Reporting starts after a restart:

```bash
sudo systemctl restart crosscut crosscut-twenty-sync
```

**Production only — do not set a DSN on the dev instance.** Dev runs with
`DEBUG=True`, so a failure already puts the full traceback in front of whoever
caused it and aggregation adds nothing. Performance data would be actively
misleading: dev is Windows running `runserver --noreload` against SQLite on a
desktop, prod is gunicorn with two workers on a Pi. Sharing a project would
invite comparisons between two environments that have no reason to resemble
each other. Verify the integration against prod instead, with the smoke test
below.

Coverage comes from the SDK's automatic integrations — no per-view wiring:

- unhandled exceptions in Django views and middleware
- `crosscut-twenty-sync`, which runs `manage.py sync_twenty --watch` under
  `Restart=always`. An exception there is otherwise invisible: systemd restarts
  the loop and nobody is watching. Captured via the SDK's `excepthook` and
  `logging` integrations.
- any `logger.error` / `logger.exception` record anywhere in the app

### Opt-in scheduled reports

Production deploy installs one supervised Celery worker and one Beat service on
the Pi, but starts neither unless `/etc/ga-local/enable-scheduled-reports`
exists. Do not start another Beat process elsewhere. The worker consumes only
the `crosscut-reports` queue and Beat reads only approved report tasks from
Django Admin's Periodic tasks. No report schedules or recipients are seeded.

Before opting in, provision Redis (the default is local `redis-server`), verify
the global SMTP fallback in Django Admin, and set
`CROSSCUT_LISTINGS_REPORT_RECIPIENT` in the production environment file to a
single approved address (use a test inbox first). In Django Admin create a
disabled Periodic task for `webtools.tasks.email_listings_report` with the
desired crontab timezone, no arguments, and no routing overrides. Create the
opt-in marker, use the normal production deployment, check both units in
systemd, and enable the test schedule only when ready. Confirm the worker
completed the job and the message arrived before changing the recipient or
setting a recurring production schedule.

The job fetches fresh listings itself rather than depending on a worker-local
cache. The manual Gmail draft command is unchanged. The existing weekly
`crosscut-db-backup.timer` remains the only backup schedule; do not add the
legacy Celery backup task. If deployment rolls back, the report services stay
stopped until a successful deploy or operator verification. To turn periodic
reports off, disable the Admin schedule, remove the marker, and stop/disable
both units. No change to the web service or Windows Dev is required.

### Smoke test

With `SENTRY_DSN` set in the environment, on the prod host:

```bash
cd /home/bamaham93/Documents/GA-Local/greenacres
../venv/bin/python manage.py shell -c "import sentry_sdk; sentry_sdk.capture_message('crosscut sentry smoke test')"
```

The event should reach the project within seconds; the `atexit` integration
flushes on exit.

### Release tagging

`deploy.sh` writes the deployed short SHA to `<repo root>/.release` after the
reset stage, and rewrites it during rollback so a failed deploy does not leave
the previous commit blamed for the next errors. `settings.py` reads that file;
`CROSSCUT_RELEASE` in the environment overrides it for hosts started some other
way. Issues are then grouped by the commit that was running, which is what makes
"what did this deploy break" answerable after the fact.

### What is deliberately not sent

`send_default_pii` and `include_local_variables` are both off. This app handles
customer names, addresses and invoice data, and either option would ship that
into a third-party service — `include_local_variables` in particular attaches
every local in the failing frame, which here means whole customer records. The
stack trace is what makes an issue actionable; the customer data is not.

Tracing is off (`traces_sample_rate=0.0`). Spans bill separately and profiling
two gunicorn workers on a Pi costs more than the data is worth.

### Quota

The free Developer plan allows 5,000 errors per month with 30-day retention and
a single seat. Normal volume here is far below that, but a crash loop can burn
the month's allowance in an afternoon, so leave spike protection enabled in the
Sentry project settings.

## Upgrading the Python interpreter

`requirements.txt` tracks the Python version in the README badge. When that
moves past what the production venv provides, the dependency preflight fails and
the deploy stops with the tree untouched. Rebuild the venv **in place** — never
create it under one name and rename it, because console scripts such as
`pip` and `gunicorn` hardcode an absolute shebang to the venv's own interpreter:

```bash
cd /home/bamaham93/Documents/GA-Local
sudo systemctl stop crosscut
mv venv venv-backup
uv venv --python <version> --seed venv
./venv/bin/pip install -r requirements.txt
head -1 venv/bin/pip venv/bin/gunicorn   # must point into .../venv/bin/python
cd greenacres && ../venv/bin/python manage.py check
cd .. && ./deploy.sh
```

Keep `venv-backup` until the site is verified, then remove it. To roll back,
restore `venv-backup` and `git reset --hard` to the matching commit — the venv
and the source are a matched pair.

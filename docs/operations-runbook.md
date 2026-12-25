# CrossCut Operations Runbook

Start here if you have to keep CrossCut running and the person who built it is
not available. It assumes you are comfortable with Linux, git and GitHub, and
that you have never seen this system before.

This is the **map**. The mechanics of each piece live in the deeper docs, which
are linked where they matter:

| Topic | Doc |
| --- | --- |
| `deploy.sh` stages, env file, failure alerts, Sentry, venv upgrade | [`deployment.md`](deployment.md) |
| HTTPS / private CA for the offline PWA | [`https.md`](https.md) |
| `gaga.local` hostname and nginx front door | [`lan-hostname.md`](lan-hostname.md) |
| ntfy topics | [`ntfy-notifications.md`](ntfy-notifications.md) |
| Twenty CRM sync | [`twenty-sync.md`](twenty-sync.md) |
| Backups and background jobs | [`background-jobs.md`](background-jobs.md) |

> Items marked **FILL IN** are not recorded anywhere in the repository. Whoever
> maintains this system should complete them (see
> [Things only a person knows](#things-only-a-person-knows)). Items marked
> **confirm** are inferred from the scripts rather than checked on the machine.

---

## 1. What this is

CrossCut is a Django application (SQLite database) that Green Acres Outdoor
Living's Marietta, Georgia location uses to run shed inventory, delivery loads
and reporting. It runs **on-prem only**, on a Raspberry Pi on the store LAN.
There is no cloud hosting and no off-site access.

```text
Staff browser / phone  (store LAN only)
        |
        v   http://gaga.local   (HTTPS once docs/https.md is complete)
     nginx :80 / :8000 / :443
        |
        v   127.0.0.1:8001
     gunicorn (2 workers)  <-- systemd unit `crosscut`
        |
        v
     Django app  --->  SQLite file  greenacres/db.sqlite3
        |
        +--> `crosscut-twenty-sync` (systemd)  --> Twenty CRM webhook
        +--> ntfy server  (sold-shed feed, deploy + failure alerts)
        +--> Sentry       (runtime errors, production only)
        +--> SMTP         (weekly database backup email)
```

Source of truth is the GitHub repo **`bamaham93/GA-Local`** (private).

## 2. The two environments

| | **Production** | **Dev** |
| --- | --- | --- |
| Purpose | The live site staff use | Try changes before production |
| Host | Raspberry Pi, hostname `gaga` (`gaga.local`, LAN IP `100.100.106.69`) | Jacob's Windows PC |
| App directory | `/home/bamaham93/Documents/GA-Local` | `C:\Users\Jacob\Documents\GA-Local-dev` |
| Git branch | `main` | `dev` |
| Runs as | systemd unit `crosscut` (gunicorn) behind nginx | Windows service `CrossCutDev` (Django dev server) |
| Local port | gunicorn `127.0.0.1:8001`, nginx 80/8000 | `127.0.0.1:8000` |
| Health URL | `http://127.0.0.1:8001/accounts/login/` (deploy gate); `/api/health/` (public) | `http://127.0.0.1:8000/api/health/` |
| Database | `<app dir>/greenacres/db.sqlite3` | `<app dir>\greenacres\db.sqlite3` (separate from prod) |
| Settings/secrets | `/etc/ga-local/env` (systemd `EnvironmentFile`) | environment of the service (**FILL IN**: how `CrossCutDev` gets its variables) |
| Deploy trigger | Automatic after CI passes on `main` | Automatic after CI passes on `dev` |
| Deploy script | `deploy.sh` | `deploy-dev.ps1` |
| GitHub runner labels | `self-hosted, crosscut, prod` | `self-hosted, crosscut, dev, Windows` |
| How to tell which you are on | Normal page background | **Light blue** page background (any host with `DJANGO_DEBUG` not `false`) |

The two databases are independent. Dev data is not a copy of production.

## 3. How a change reaches production

```text
feature branch --PR--> dev --CI--> auto-deploy to the dev PC --verify--> PR --> main --CI--> auto-deploy to the Pi
```

1. Branch from `dev`, make the change, add or update tests, open a PR into
   **`dev`**.
2. CI (GitHub Actions, `ci.yml`) runs on the PR. Merge when green.
3. The merge to `dev` runs CI again. When it passes, `deploy-dev.yml` runs on
   the dev PC's runner and executes `deploy-dev.ps1`. **Check the change on the
   dev instance** before promoting.
4. Open a PR into **`main`** (either the same change, or `dev` -> `main`).
   Merge when green.
5. CI runs on `main`. When it passes, `deploy-prod.yml` runs on the Pi's runner
   and executes `deploy.sh`. ntfy sends "CrossCut deploy OK" or "FAILED".

Every change goes to **both** branches. A fix that only reaches `main` leaves
`dev` behind and will conflict at the next promotion.

How CI behaves, because it surprises people:

- **Docs-only changes** (`docs/**`, any `*.md`) do not run CI, so they do **not**
  deploy.
- **Same code, no re-test.** CI records the git *tree* hash it tested. If the
  next run sees an identical tree (for example the push to `main` right after
  merging an up-to-date PR) it skips the tests, still reports success, and the
  deploy proceeds.
- CI tests on Python 3.14 (what production runs). A weekly scheduled run also
  tests 3.12 and **never** deploys.
- Local checks before pushing: `python -m pytest -q -m "not e2e"`, plus the
  pre-commit hooks (black, isort, flake8). Setup is in `AGENTS.md`.

## 4. Is it up?

On the Pi (SSH in as the application user, **FILL IN** which account):

```bash
systemctl status crosscut crosscut-twenty-sync nginx --no-pager
curl -sS -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8001/accounts/login/   # expect 200 or 302
curl -sS http://127.0.0.1:8001/api/health/                                        # JSON, includes "version"
cat /home/bamaham93/Documents/GA-Local/.release                                   # commit currently deployed
journalctl -u crosscut -n 100 --no-pager
sudo nginx -t
```

From a phone or PC on the LAN: open `http://gaga.local` (or the Pi's IP). If the
name does not resolve but the IP works, the problem is mDNS on that device, not
the server.

On the dev PC: open `http://127.0.0.1:8000/api/health/`, and check the Windows
service `CrossCutDev` in Services.

Other signals: the ntfy deploy topic (section 9), and Sentry for errors inside a
running app.

## 5. Deploying by hand

Normally you never do this. Use it when auto-deploy did not run, or the runner
is down.

**Re-run a production deploy from GitHub.** Actions -> *Deploy Crosscut (prod)*
-> *Run workflow* on branch `main` (or
`gh workflow run deploy-prod.yml --ref main -f reason="why"`). It still checks
that CI passed for that commit. `skip_ci_check` bypasses the check and is for
emergencies only.

**Run it on the Pi directly** (works even if GitHub or the runner is down, as
long as the Pi can reach GitHub):

```bash
cd /home/bamaham93/Documents/GA-Local && ./deploy.sh
```

It needs passwordless `sudo` for the account running it (**confirm**) and a
valid `/etc/ga-local/env`. Preflight refuses to run without one. See
[`deployment.md`](deployment.md) for the stages and what each preflight checks.

**Dev:** the same GitHub workflow with *Deploy Crosscut (dev)*, or on the dev PC
from a checkout of the repo: `.\deploy-dev.ps1 -TargetSha <sha>`.

## 6. Rolling back

**Prefer a revert through the normal pipeline.** Revert the bad commit on a
branch, PR it into `dev`, then `main`. It is tested, auditable, and cannot be
silently undone by the next deploy.

**Automatic.** If any `deploy.sh` stage fails after the working tree changes, the
script resets the source to the previous commit, reinstalls that commit's
dependencies, restarts the service and health-checks it. The ntfy alert says
what happened. A failure before the reset reports "no rollback needed".

**Database migrations are never reversed automatically.** If a deploy failed at
or after `migrate`, the code rolls back but the schema stays forward. Look at
what ran (`manage.py showmigrations`) before assuming the old code is safe.

**Emergency manual rollback on the Pi:**

```bash
cd /home/bamaham93/Documents/GA-Local
git log --oneline -10                     # pick the last good commit
git reset --hard <good-sha>
./venv/bin/pip install -r requirements.txt
git rev-parse --short HEAD > .release
sudo systemctl restart crosscut
```

The next merge to `main` deploys forward again, overwriting this. Follow up with
a proper revert PR. A venv rebuild is matched to the source, see "Upgrading the
Python interpreter" in `deployment.md`.

The dev deploy (`deploy-dev.ps1`) has **no preflight and no automatic rollback**.
If it breaks, fix forward or `git reset --hard <sha>` in the dev checkout and
restart `CrossCutDev`.

## 7. When something is wrong

| Symptom | Likely cause | What to do |
| --- | --- | --- |
| Site shows **502** | `crosscut` is down or crash-looping | `systemctl status crosscut`, `journalctl -u crosscut -n 100`. Fix the cause, then `sudo systemctl reset-failed crosscut && sudo systemctl start crosscut` |
| ntfy: "unit failed" alert | `crosscut` or `crosscut-twenty-sync` hit 5 failures in 5 minutes and systemd stopped retrying (deliberate) | Read the last journal lines in the alert, fix, `reset-failed`, `start` |
| Fails to start, log mentions `SECRET_KEY` or `DEBUG` | `/etc/ga-local/env` missing, unreadable or wrong | `sudo cat /etc/ga-local/env` (names only, see section 10). Production needs `DJANGO_DEBUG=false` and a real `DJANGO_SECRET_KEY` |
| Deploy failed at **preflight: dependencies** | New `requirements.txt` needs a newer Python than the Pi's venv | Nothing was changed. Rebuild the venv per `deployment.md`, or relax the pin |
| Deploy failed at **preflight: twenty sync config** | `TWENTY_SYNC_ENABLED=true` or `TWENTY_SYNC_WEBHOOK_URL` missing/invalid | Fix the env file. This check blocks **all** deploys, see hazards below |
| Deploy failed at **nginx** stage | Bad nginx config | `sudo nginx -t` shows the line. Config source is `deploy/nginx/crosscut.conf` |
| Merged but nothing deployed | Docs-only change; CI failed; runner offline; or deploy cancelled by a newer one | Check the Actions tab. Then the runner (below) |
| Actions shows deploy job **queued forever** | The runner on that machine is offline | Section 8 |
| Some pages work, some error after a deploy | A deploy half-applied (new code, old venv) | Re-run `./deploy.sh`. It is built to avoid this, see "Deploy stages" in `deployment.md` |
| HTTPS page spins, "Not secure", or a phone will not install the app | A device does not trust the private CA (on iPhone, the Certificate Trust Settings switch is off) | `https.md` > Troubleshooting |
| `gaga.local` does not resolve | mDNS on that device or Avahi on the Pi | Use the IP. On the Pi `systemctl status avahi-daemon`, see `lan-hostname.md` |
| Everyone logged out | `DJANGO_SECRET_KEY` changed | Expected once after rotating it |
| Weekly backup email stopped | SMTP, recipient, or attachment over 20 MB | Django Admin, Celery Results, task `maintenance.tasks.email_db_backup`; see `background-jobs.md` |
| Pi will not boot / is very slow | SD card trouble | Section 11 (restore onto a replacement) |

## 8. The GitHub runners

Deploys run on **self-hosted GitHub Actions runners**, one on each machine. The
Pi's runner is what actually executes `deploy.sh`. If it is offline, merges
still pass CI but production does not update.

- Prod runner: the Pi, labels `self-hosted, crosscut, prod`.
- Dev runner: the Windows PC, labels `self-hosted, crosscut, dev, Windows`.
- Repo -> Settings -> Actions -> Runners shows whether each is online.

**FILL IN:**

- Runner install directory on the Pi: `____________________`
- Runner service name on the Pi (`systemctl list-units 'actions.runner.*'`): `____________________`
- Runner install directory and service/startup mechanism on the Windows PC: `____________________`
- How to register a replacement runner (GitHub -> Settings -> Actions -> Runners
  -> New self-hosted runner gives the token and commands; add the labels above).

How a prod deploy actually works, which is not obvious: the workflow checks out
the tested commit into the runner's workspace only to obtain the script, then
runs `deploy.sh`. The script operates on the **fixed directory**
`/home/bamaham93/Documents/GA-Local`, runs `git fetch origin main` and
`git reset --hard origin/main` there. So production gets the **tip of `main` at
that moment**, not necessarily the exact commit that triggered the run.

## 9. Alerts and monitoring

| Signal | Where it goes | Covers |
| --- | --- | --- |
| Deploy OK / FAILED | ntfy topic `crosscut_shed_notify_deploy` | Every `deploy.sh` run, including rollback result |
| Unit failed | Same ntfy topic | `crosscut`, `crosscut-twenty-sync` stopped retrying |
| Sold-shed events | ntfy topic `crosscut_shed_notify` | Business events, not ops |
| Runtime errors | Sentry (production only) | Exceptions inside the running app |
| Backup failures | Celery Results, `maintenance.tasks.email_db_backup` | Weekly backup |

The ntfy server is `https://notify.jacob-mcgowin.us`, which is **Jacob's
personal infrastructure, not the company's**. If it is down, deploy and failure
alerts silently go nowhere. Topic names are case-sensitive.

Sentry cannot see a service that fails to start (it dies before the SDK loads);
the ntfy unit-failure alert covers that.

**FILL IN:** who is subscribed to the deploy topic: `____________________`

## 10. Configuration and secrets

All production settings come from `/etc/ga-local/env` on the Pi (owned by root,
readable through `sudo`). systemd reads it once and passes it to each unit. It
is **never** `source`d, because a secret key containing shell characters once
took the site down (details in `deployment.md`). Quote values containing
punctuation. **No secrets are in the repository.**

Variables by purpose (names only, find the values on the Pi):

| Group | Variables | Notes |
| --- | --- | --- |
| Required to deploy | `DJANGO_DEBUG=false`, `DJANGO_SECRET_KEY`, `TWENTY_SYNC_ENABLED=true`, `TWENTY_SYNC_WEBHOOK_URL` | `deploy.sh` refuses to run without them |
| HTTPS | `CROSSCUT_HTTPS=1` | Only after the TLS steps in `https.md` |
| Alerts | `NTFY_TOKEN`, optional `NTFY_DEPLOY_TOPIC`, `NTFY_TEST_TOPIC`, `NTFY_ALERT_TOPIC` | |
| Backup | `BACKUP_EMAIL_RECIPIENT`, optional `BACKUP_DIR`, `BACKUP_MAX_ATTACHMENT_BYTES`, `BACKUP_RETENTION_COUNT` | |
| Email | `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_USE_TLS`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD` | Plus a global SMTP fallback account in Django admin |
| Google sign-in | `GOOGLE_OAUTH_CLIENT_ID`, `GOOGLE_OAUTH_CLIENT_SECRET`, `GOOGLE_WORKSPACE_ALLOWED_DOMAINS` | |
| Twenty sync | `TWENTY_SYNC_WEBHOOK_SECRET`, retry/timeout tunables | |
| Sentry | `SENTRY_DSN`, optional `SENTRY_ENVIRONMENT` | Production only |

Back up the env file somewhere safe (a password manager entry or an encrypted
copy). Without `DJANGO_SECRET_KEY` and the integration credentials the Pi cannot
be rebuilt as it was.

## 11. Backups and restoring

**What exists.** The whole application state is one SQLite file,
`/home/bamaham93/Documents/GA-Local/greenacres/db.sqlite3`. A compressed copy is
emailed every Sunday at 03:00 (Celery job "Weekly database backup email") to
`BACKUP_EMAIL_RECIPIENT`, and the last 8 are kept in `BACKUP_DIR`
(default `greenacres/backups/`) on the same SD card. Managers can also send one
on demand from the management dashboard.

The emailed copy is the only one that survives the Pi dying. Verify
periodically that these are arriving **and that one actually opens** (command in
`deployment.md`).

**Restore onto the existing Pi:**

```bash
sudo systemctl stop crosscut crosscut-twenty-sync
cd /home/bamaham93/Documents/GA-Local/greenacres
mv db.sqlite3 db.sqlite3.broken-$(date +%F)
gunzip -c /path/to/greenacres-<timestamp>.sqlite3.gz > db.sqlite3
sudo chown "$(stat -c '%U:%G' .)" db.sqlite3
sqlite3 db.sqlite3 "pragma integrity_check;"      # expect: ok
../venv/bin/python manage.py migrate --noinput    # if the backup predates the running code
sudo systemctl start crosscut crosscut-twenty-sync
```

Anything entered since the backup is lost. The Twenty sync queue lives in the
same database, so events queued after the backup are not replayed.

**Rebuilding on a new Pi** (outline, each step is documented elsewhere):

1. Install Raspberry Pi OS, set the hostname to `gaga`, install `git`,
   `nginx`, `avahi-daemon`, `sqlite3` and Python 3.14 (`uv venv --python 3.14`).
2. Create the application user and clone the repo to
   `/home/bamaham93/Documents/GA-Local` (**the path is hard-coded** in
   `deploy.sh`, `run_prod.sh` and `deploy-dev.ps1`; the account name is part of
   it).
3. Build the venv at `<app dir>/venv` and `pip install -r requirements.txt`.
4. Create `/etc/ga-local/env` (section 10).
5. Restore the database (above).
6. Run `./deploy.sh`. It installs the systemd units and nginx site, and retires the old backup timer.
7. Allow the deploy account passwordless `sudo` (**confirm** exact rule) and
   register a runner with labels `self-hosted, crosscut, prod` (section 8).
8. Redo the HTTPS steps in `https.md`; phones need the root certificate again if
   the CA was regenerated.

## 12. Known hazards

These are real behaviours of the current setup, not hypotheticals.

- **Deploys queue; they are never cancelled.** Both deploy workflows use
  `cancel-in-progress: false`, so a second merge waits for the running deploy
  and then deploys the newest commit (GitHub keeps only the latest waiting run).
  `deploy.sh` also ignores HUP/INT/TERM once it starts changing things, so a
  manual cancel of the run does not stop it halfway. It finishes, or fails on
  its own error and rolls back the code. A rollback happens only on error, never
  because a newer deploy is waiting. Migrations are never reversed automatically.
  Killing the runner process outright (SIGKILL, power loss) can still interrupt
  a deploy; if so, check `.release` and the service, and re-run `deploy.sh`.
- **Prod deploys the tip of `main`**, not the triggering commit (section 8).
- **Twenty is a hard dependency of every deploy.** Preflight requires
  `TWENTY_SYNC_ENABLED=true` and a valid webhook URL. Twenty runs in a container
  on a laptop. If it is retired, deploys fail until the check is changed or the
  variable is satisfied.
- **One runner per environment, one machine each.** If the Pi's runner dies,
  nothing deploys to production automatically (section 5 has the manual path).
- **Alerts depend on a personal server** (`notify.jacob-mcgowin.us`).
- **Hard-coded paths and account.** `/home/bamaham93/Documents/GA-Local`.
- **No automatic migration rollback**, and the dev deploy has no rollback at all.
- **Times.** The server, database and logs stay on UTC. Each page is shown in the time zone of the person's own computer, which the browser reports in the `cc_timezone` cookie (`LocalTimeMiddleware`). "Today" follows it too. Anything without the cookie, such as API clients, Claude's connection and scheduled jobs, uses UTC unless its schedule names a zone. In code, use `timezone.localdate()` and `timezone.localtime()`, never `date.today()`, `datetime.now()` or `timezone.now().date()`.
- **Released order packets.** `greenacres/order_packets/` is only on that card and is not in the emailed backup. Copy it when replacing the card.
- **SD card.** Database and local backups share one card.
- **One Celery worker and one Beat on the Pi.** Scheduled jobs stop if Redis
  or either unit is down; a failed unit sends an ntfy alert. See
  `background-jobs.md`.
- **LAN-only.** There is no remote access path. A fix needs someone on site or
  someone with a VPN, which is not set up.

## Things only a person knows

Complete this table and keep it somewhere that does not depend on the Pi, GitHub
or one person's memory. Record **where the credential lives**, never the secret.

| Item | Who has it / where it is |
| --- | --- |
| GitHub repo admin(s) for `bamaham93/GA-Local` | |
| Pi login account and how to get `sudo` (SSH keys, who) | |
| Windows dev PC login | |
| Password manager or sealed envelope with the above | |
| Pi runner install dir and service name (section 8) | |
| Windows runner install and `CrossCutDev` service setup (how it is created and what variables it gets) | |
| ntfy server: host, admin login, who runs it, token location | |
| Sentry account and project | |
| Google Cloud project owning the OAuth client | |
| SMTP account for the global fallback and backup email | |
| Twenty CRM: where it runs, how to restart it, webhook secret location | |
| Domain registrar and DNS for `jacob-mcgowin.us` | |
| Router / DHCP admin (the IT provider) and whether the Pi's IP can be reserved | |
| Who to call at Green Acres if the site is down and nobody technical is available | |
| Django admin superuser(s) | |

## Keeping this document true

Update it in the same PR as the change whenever you change how deploys work, the
host layout, or what a variable does. A runbook that is wrong is worse than none.

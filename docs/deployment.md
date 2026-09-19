# CrossCut Deployment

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
```

`DJANGO_DEBUG=false` is mandatory in production. `settings.py` defaults `DEBUG`
to `True` so local development and the test suite need no setup, so production
has to opt out explicitly. Running production with `DEBUG=True` exposes
tracebacks and settings to anyone who can reach the site.

## Deploy stages

The script fails safe. Nothing on disk changes until the dependency preflight
passes:

1. `preflight: nginx` — nginx installed and running
2. `preflight: twenty sync config` — required env values present
3. `preflight: production settings` — `DJANGO_DEBUG=false`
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
CROSSCUT_HEALTHCHECK_URL=http://127.0.0.1:8000/accounts/login/
CROSSCUT_HEALTHCHECK_RETRIES=10
```

Alerting never fails a deploy. If ntfy is unreachable the script prints a notice
and carries on.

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

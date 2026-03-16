# Copilot Instructions for GA-Local

## Repository Overview

GA-Local is a Django 5.1 application for managing custom shed operations at Green Acres Outdoor Living — covering inventory lifecycle, delivery load planning, buildsheet PDF generation, web-vs-inventory comparison, and a REST API.

- **Language / runtime:** Python 3.12 (CI), Django 5.1.2
- **Database:** SQLite (`greenacres/db.sqlite3`) — never delete or overwrite it
- **Key frameworks:** Django REST Framework, Playwright (E2E tests), pytest + pytest-django

---

## Project Layout

```
GA-Local/
├── manage.py                  # Root wrapper → forwards to greenacres.manage
├── conftest.py                # Global pytest collection guards
├── pytest.ini                 # pytest config; DJANGO_SETTINGS_MODULE=greenacres.settings
├── requirements.txt           # All pinned dependencies
├── .flake8                    # max-line-length=88, extend-ignore=E203,W503,E501
├── .pre-commit-config.yaml    # black, isort, flake8, run-tests, block-push-main hooks
├── greenacres/                # Django project root (all apps live here)
│   ├── manage.py              # Canonical entrypoint — invoked via `python -m greenacres.manage`
│   ├── greenacres/            # Django settings package
│   │   ├── settings.py
│   │   ├── urls.py
│   │   └── logging_config.py
│   ├── accounts/              # Auth / user management
│   ├── api/                   # DRF REST API (urls, serializers, views)
│   ├── conditions/            # Configuration/condition rules
│   ├── delivery/              # Delivery load planning + validation
│   ├── inventory/             # Core inventory lifecycle
│   ├── leadtime/              # Lead-time tracking
│   ├── notifications/         # Notification/toast system
│   ├── reference/             # Reference data
│   ├── reports/               # Reporting + PDF generation
│   ├── schedule/              # Scheduling
│   ├── todo/                  # To-do tracking
│   └── webtools/              # Web-scraping / comparison tooling
└── e2e_tests/                 # Playwright end-to-end tests
```

---

## Bootstrap & Environment Setup

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\Activate.ps1
pip install -r requirements.txt
python -m greenacres.manage migrate --noinput
```

> Always activate the virtualenv (or ensure packages are installed) before running any command.

---

## Build / Lint / Test Commands

Always run from the **repository root** unless noted.

### Lint & format

```bash
python -m black .
python -m isort .
python -m flake8 .
```

### Run Django unit tests

```bash
python -m greenacres.manage test          # Django test runner
python -m pytest -q                       # pytest (skips e2e by default in most envs)
python -m pytest greenacres/<app>/tests/  # targeted single-app tests
```

`pytest.ini` sets `DJANGO_SETTINGS_MODULE=greenacres.settings` and `pythonpath=greenacres` automatically.

### Run E2E tests (requires a running server + Playwright browsers)

```bash
playwright install chromium
pytest e2e_tests/ -v
```

### Collect static files (required after front-end changes)

```bash
python -m greenacres.manage collectstatic --noinput
```

---

## CI Pipeline (`.github/workflows/ci.yml`)

The CI workflow runs on every push/PR to `main`:

1. `pip install -r requirements.txt`
2. `playwright install --with-deps chromium`
3. `python -m greenacres.manage migrate --noinput`
4. `python -m greenacres.manage test`
5. `pytest e2e_tests/ -v`

PRs must pass all CI steps. Always run migrations before tests when models have changed.

---

## Key Conventions

- **Canonical command entrypoint:** `python -m greenacres.manage <cmd>` in scripts/automation (root `manage.py` is acceptable for local use only).
- **Schema changes:** always create and include Django migrations (`makemigrations`). Never edit the DB schema manually.
- **Code style:** Black (line length 88) + isort + flake8. Match the style of surrounding code.
- **Tests:** add or update tests for any behavior change. Place tests in `greenacres/<app>/tests/`.
- **Secrets:** never commit secrets or credentials to source.
- **Dependencies:** avoid adding or upgrading packages unless explicitly requested. All deps are pinned in `requirements.txt`.
- **Feature flags:** `settings.py` exposes boolean flags via `_env_bool()`; add new flags there.
- **REST API:** uses DRF token auth + session auth. New endpoints go under `api/`.
- **Notifications:** use `notifications/services.py` to create user-facing warnings.
- **Delivery validation:** validation logic lives in `delivery/validators.py`; views call it on assignment/reassignment.

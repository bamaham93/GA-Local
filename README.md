# GA-Local: Shed Inventory Management System

![Python](https://img.shields.io/badge/python-3.14-blue)
![Django](https://img.shields.io/badge/django-5.1.2-success)
[![CI](https://github.com/bamaham93/GA-Local/actions/workflows/ci.yml/badge.svg)](https://github.com/bamaham93/GA-Local/actions/workflows/ci.yml)
[![Deploy Crosscut (prod)](https://github.com/bamaham93/GA-Local/actions/workflows/deploy-prod.yml/badge.svg)](https://github.com/bamaham93/GA-Local/actions/workflows/deploy-prod.yml)

GA-Local is a Django web app built to manage custom shed inventory for Green Acres Outdoor Living. It provides internal tools for tracking, reviewing, and reporting on sheds from wishlist to delivery.

---

## 🔧 Features

- 🚚 Inventory lifecycle tracking: `Wishlist` → `To Order` → `Ordered` → `Inventory` → `Sold`
- ✅ Two-step review workflow with reviewer tracking and time-stamped review logs
- 📄 Buildsheet PDF generation for builders using ReportLab
- 🔍 Web vs inventory reconciliation tools for matching and reviewing listings
- 📬 Email automation hooks for notifications (toggleable)
- 🧾 Reports app for sold-sheds reporting (HTML, PDF planned)
- 📦 Clearance shed matching using serial numbers

---

## 📁 Project layout (top-level)

- `greenacres/` — Django project and apps (inventory, webtools, reports, etc.)
- `manage.py` — repo-root wrapper that forwards to `greenacres.manage`
- `requirements.txt` — dependency list
- `templates/`, `static/` — frontend assets

---

## 🚀 Quick start

1. Clone the repo:

```bash
git clone https://github.com/bamaham93/GA-Local.git
cd GA-Local
```

2. Create and activate a virtualenv

On macOS/Linux:

```bash
python -m venv .venv
source .venv/bin/activate
```

On Windows (PowerShell):

```powershell
python -m venv .venv
.venv\\Scripts\\Activate.ps1
```

3. Install dependencies and run migrations:

```bash
pip install -r requirements.txt
python manage.py migrate
python manage.py runserver
```

4. Create a superuser:

```bash
python manage.py createsuperuser
```

---

## 🧪 Tests

Run the Django test suite:

```bash
python manage.py test
```

### End-to-End Tests

The repository includes Playwright-based E2E tests to verify critical user workflows and prevent UI/UX regressions.

**Prerequisites:**
1. Install Playwright browsers (one-time setup):
   ```bash
   playwright install chromium
   ```

**Run E2E tests:**
```bash
# Run all E2E tests
pytest e2e_tests/

# Run specific test file
pytest e2e_tests/test_smoke.py
```

For more details, see [e2e_tests/README.md](e2e_tests/README.md)

### Troubleshooting dependency installs

If `pip install -r requirements.txt` fails in your environment, confirm your network or
proxy settings allow access to a Python package index. In restricted environments,
set `HTTP_PROXY`/`HTTPS_PROXY` or `PIP_INDEX_URL` to point at your approved internal
package mirror before running `pip install -r requirements.txt`.

---

## 🧠 Roadmap / Future work

- Status change logging
- Vinyl buildsheet support
- Clearance scraping improvements
- Two-step buildsheet review enhancements
- PDF report generation for sold sheds
- Marketing email toggle for sold sheds
- Drag-and-drop buildsheet layout editor
- Option model integration and DTO/log support for scraping pipeline

---

## 📦 Backup & Caching

- Uses Django caching to reduce scraping load and repeated work.
- Consider scheduled database backups (docs/backup.md planned).

---

## 📅 Pickup Date Propagation

The system automatically propagates pickup dates from TruckLoad to Shed models using Django signals (`inventory/signals.py`).

### How It Works

When you set or change a `pickup_date` on a TruckLoad:
- ✅ Automatically updates all sheds assigned to that load
- ✅ Only updates sheds with NULL pickup_date OR sheds matching the old date
- ✅ Preserves custom pickup dates on individual sheds

```python
# Setting pickup date on load automatically propagates to sheds
load.pickup_date = date(2025, 11, 20)
load.save()  # All sheds on load now have pickup_date = 2025-11-20

# Unless shed has custom date
shed.pickup_date = date(2025, 12, 1)  # Preserved during load updates
```

### Date Fields

**TruckLoad:**
- `pickup_date` - Scheduled pickup from manufacturer (propagates to sheds)
- `received_date` - Actual arrival at location

**Shed:**
- `order_date` - When ordered
- `pickup_date` - Auto-propagated from TruckLoad OR manual override

**Calendar Integration:**
- `LOAD_PICKUP` event tracks pickup_date
- `LOAD_ARRIVAL` event tracks received_date

**Note:** There is no "estimated arrival" field. The `received_date` is set only when the load actually arrives.

---

## ⚠️ Note about `manage.py`

The canonical Django entrypoint is `greenacres/manage.py`. The tiny wrapper at the repository root forwards to `greenacres.manage` so commands like `python manage.py test` also run from the repo root. Prefer editing `greenacres/manage.py` for management behavior changes and use `python -m greenacres.manage <command>` in automation to avoid ambiguity.

---

## ✅ High-impact cleanup & performance recommendations

1. Dependencies & CI: Clean and pin `requirements.txt` (remove duplicates, choose a single PDF/HTML library), add `pre-commit` and a GitHub Actions CI workflow to run tests and linting on every PR.
2. Observability & correctness: Replace ad-hoc `print()` calls with structured `logging` and a central logging config; add metrics and error reporting (Sentry) for production.
3. Performance & scaling: Add DB indexes for frequently filtered/sorted columns, move expensive scraping/reporting to background workers (Celery/RQ) with rate-limiting, and cache heavy views/data; serve static assets via WhiteNoise or a CDN and compress/optimize images.
4. Project hygiene: Remove or ignore editor/OS-specific artifacts, consolidate the entrypoints, and ensure env vars are used (dotenv) rather than hard-coded secrets.

---

If helpful, pick one recommendation (dependencies, logging, background tasks, or CI) and I can open a small PR to implement it.

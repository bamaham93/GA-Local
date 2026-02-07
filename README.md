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
- 🔌 REST API for external integrations (read-only access to inventory, schedules, lead times)

---

## 📁 Project layout

- `greenacres/` — Django project and apps (inventory, webtools, reports, schedule, api, etc.)
- `manage.py` — repo-root wrapper that forwards to `greenacres.manage`
- `requirements.txt` — dependency list
- `e2e_tests/` — End-to-end tests using Playwright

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
.venv\Scripts\Activate.ps1
```

3. Install dependencies and run migrations:

```bash
pip install -r requirements.txt
python manage.py migrate
```

4. Create a superuser:

```bash
python manage.py createsuperuser
```

5. Run the development server:

```bash
python manage.py runserver
```

---

## 🧪 Tests

Run the Django test suite:

```bash
python manage.py test
```

### End-to-End Tests

The repository includes Playwright-based E2E tests. See [e2e_tests/README.md](e2e_tests/README.md) for details.

**Quick start:**
```bash
playwright install chromium
pytest e2e_tests/
```

---

## 🔌 REST API

The application includes a REST API for external integrations. Access the browsable API at `/api/` when logged in.

**For complete API documentation**, see [API_DOCUMENTATION.md](API_DOCUMENTATION.md)

**Key endpoints:**
- `/api/truckloads/` - Truck loads with shed counts
- `/api/sheds/` - Shed inventory with filtering
- `/api/events/` - Calendar events
- `/api/leadtimes/` - Vendor lead times

**Quick start:**
```bash
# Get authentication token
curl -X POST http://your-domain.com/api/auth/token/ \
  -H "Content-Type: application/json" \
  -d '{"username": "user", "password": "pass"}'

# Use token for authenticated requests
curl -H "Authorization: Token your-token" http://your-domain.com/api/sheds/
```

---

## 🚀 Deployment

For production deployment:

```bash
# Backup database first
cp db.sqlite3 db.sqlite3.backup.$(date +%Y%m%d)

# Pull latest code
git pull origin main

# Install dependencies
pip install -r requirements.txt

# Run migrations (REQUIRED for schema changes)
python manage.py migrate

# Collect static files
python manage.py collectstatic --noinput

# Restart server
sudo systemctl restart your-service-name
```

**⚠️ CRITICAL**: Always use Django migrations for database schema changes. Never manually modify the database.

---

## 🤝 Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md) for contribution guidelines, including:
- Code standards and testing requirements
- Database migration best practices
- Security and data safety rules
- AI/Copilot contribution guidelines

---

## 📅 Pickup Date Propagation

The system automatically propagates pickup dates from TruckLoad to Shed models using Django signals.

**How it works:**
- Setting `pickup_date` on a TruckLoad automatically updates all sheds on that load
- Preserves custom pickup dates on individual sheds
- Integrates with calendar events for tracking

---

## ⚠️ Note about `manage.py`

The canonical Django entrypoint is `greenacres/manage.py`. The wrapper at the repository root forwards to `greenacres.manage`. Use `python -m greenacres.manage <command>` in automation to avoid ambiguity.

# GA-Local: Shed Inventory Management System

![Python](https://img.shields.io/badge/python-3.12-blue)
![Django](https://img.shields.io/badge/django-5.1.2-success)

GA-Local is a Django app for managing custom shed inventory at Green Acres Outdoor Living.

## Quick overview
- Inventory lifecycle tracking (Wishlist → To Order → Ordered → Inventory → Sold)
- Two-step review workflow and buildsheet PDF generation
- Web vs inventory reconciliation tools and reporting

## Project layout (top-level)
- `greenacres/` — Django project and apps
- `manage.py` — Django entrypoint
- `requirements.txt` — dependency list
- `templates/`, `static/` — frontend assets and templates

## Quick Start

1. Clone and enter the repo:

```bash
git clone https://github.com/bamaham93/GA-Local.git
cd GA-Local
```

2. Create and activate a virtualenv:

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

4. Create a superuser to access the admin:

```bash
python manage.py createsuperuser
```

## Tests

Run the Django test suite:

```bash
python manage.py test
```

## Notes & suggestions
- Replace ad-hoc `print()` debugging with `logging` (I can do this next).
- Consolidate duplicate dependencies in `requirements.txt` (e.g., `beautifulsoup4` vs `bs4`, and PDF libraries).
- Consider adding CI and a `pre-commit` config for `black`, `isort`, and `ruff`/`flake8`.

If you want, I can (pick one):
1. Convert `print()` → `logging` in detected files, add a logging config.
2. Produce a cleaned `requirements.txt` (dedupe + choose one PDF/BS4 library).
3. Scaffold a GitHub Actions workflow and `pre-commit` config.

Pick a number and I’ll start the task.

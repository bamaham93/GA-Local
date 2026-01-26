# GitHub Copilot / AI Agent Instructions — GA-Local

Short, actionable guidance to make code edits safe and consistent in this repo.

- Project type: Django (nested package at `greenacres/greenacres`). The repo is a monorepo of Django apps: `inventory`, `webtools`, `reports`, `schedule`, etc.
- Canonical entrypoint: prefer `greenacres/manage.py` (inner project) for automation. The repo root `manage.py` is a tiny wrapper. For CI/automation use `python -m greenacres.manage <cmd>` to avoid ambiguity.

Key files to read before changing behavior:
- `greenacres/greenacres/settings.py` — runtime config, `INSTALLED_APPS`, `TEST_RUNNER`, `EMAIL_BACKEND`, and caching. Note: `DEBUG=True` and a hard-coded `SECRET_KEY` (development only).
- `greenacres/greenacres/urls.py` — top-level URL routing; most app routes are included here (e.g., `inventory`, `webtools`, `reports`).
- `greenacres/manage.py` — canonical Django wrapper used by developers.
- `run-fix-and-test.ps1` — primary Windows workflow for formatting, hooks, and tests (installs tooling, runs `isort`, `black`, pre-commit, and `pytest`).
- `requirements.txt` — dependency list (contains duplicates; be conservative when adding/removing packages).

Developer workflows (use these exact commands when possible):
- Windows (recommended local developer flow):
  - Create venv and activate: `python -m venv .venv` then `.venv\Scripts\Activate.ps1`.
  - Run full format/test flow: `.\run-fix-and-test.ps1` (optionally pass `-Commit` to auto-commit formatting).
  - Run the app: `python manage.py migrate` then `python manage.py runserver` (or `python -m greenacres.manage runserver`).
- Tests: `python -m pytest -q` or `python manage.py test`. Note: settings use `TEST_RUNNER = "greenacres.runner.DiscoverOnlyInstalledAppsTestRunner"` — read `greenacres/runner.py` if tests behave unexpectedly.

Project-specific conventions & patterns to follow:
- Templates: settings point to `greenacres/templates` (also app-level `templates/`). Check `TEMPLATES[0]["DIRS"]` before changing template loading.
- INSTALLED_APPS mixes app names and explicit `Config` classes (e.g., `inventory.apps.InventoryConfig`). Use the same pattern when adding new apps.
- Long-running or expensive work (scraping, PDF generation) is implemented inline in app services (`delivery/services`, `inventory/buildsheet_tool.py`, `webtools/InventoryInterface.py`). Prefer moving heavy work to background tasks if changing behavior.
- Email & external integrations: Postmark configured via `anymail` in `settings.py`. Be cautious when changing mail settings.

Avoid these common pitfalls:
- Do not assume production-ready config: `DEBUG=True`, SQLite DB, and hard-coded secrets exist in settings. For production changes, wire env vars and add secrets management.
- `manage.py` at repo root points to `greenacres.greenacres.settings` while inner `greenacres/manage.py` sets `greenacres.settings`. Use the inner script for clarity.
- `requirements.txt` has duplicated entries; when updating, check CI and tests. Prefer minimal, pinned upgrades.

Quick examples for small PRs an AI can safely propose:
- Run `isort`/`black` formatting changes and stage them (use `run-fix-and-test.ps1` locally).
- Fix a simple bug in `inventory/views.py` that matches patterns used in other app views (follow existing function/class-based view style).
- Add logging via the existing `logging_config.py` instead of print statements.

When unsure, follow this checklist before producing a patch:
1. Run `.\run-fix-and-test.ps1` (or at least `black`/`isort` and `pytest`).
2. Read `greenacres/greenacres/settings.py` and `greenacres/greenacres/urls.py` to confirm app impact.
3. Avoid committing credentials or switching `DEBUG` without env gating.
4. Prefer small, focused changes with tests; run tests locally.

**CRITICAL: Always run tests before finishing**
- **MANDATORY**: Before completing any issue, feature, or bugfix, run the test suite to ensure your changes don't break existing functionality.
- Test commands:
  - Full flow (recommended): `.\run-fix-and-test.ps1` (Windows) - runs formatting, hooks, and all tests
  - Quick test: `python manage.py test` or `python -m pytest -q`
  - For specific apps: `python manage.py test inventory` or `python -m pytest greenacres/inventory/tests/`
- CI validation: All PRs must pass the CI workflow (`.github/workflows/ci.yml`) which runs migrations and Django tests on Python 3.14.

If any guidance is ambiguous or you want more examples from a specific app (for example `inventory/models.py` or `webtools/InventoryInterface.py`), ask for the target area and I'll extract precise patterns and examples.

AI-specific rules (from CONTRIBUTING.md):
- Human review required: All AI-generated code must be submitted as a PR, flagged `[AI-Generated]`, and approved by a human maintainer before merge.
- Restricted edits: AI must not directly modify sensitive files, including `README.md`, `LICENSE`, deployment scripts, or core configuration files.
- Tests mandatory: AI-assisted changes must include tests for new behavior and must not weaken existing test coverage. Run the full test flow before proposing a PR.
- Data safety: Never delete or overwrite `db.sqlite3` or other production/dev DB files. Local tests should use Django's ephemeral test DB only.
- Dependencies: Do not add, remove, or modify dependencies without prior maintainer approval (security and license review required).
- Restricted autonomy: AI may propose issue breakdowns and code changes, but cannot close issues or merge PRs autonomously.
- Feature branches: Use feature branches and open a PR early; do not push experimental changes directly to `main`.

Followups: If you'd like, I can: add couple of concrete PR templates, or extract patterns for `inventory` and `webtools` into the guidance.

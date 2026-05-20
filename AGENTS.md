# AGENTS.md

Instructions for AI coding agents working in this repository.

## Scope and Entrypoints

- Project type: Django monorepo (`greenacres/` contains project/apps).
- Canonical command entrypoint: prefer `python -m greenacres.manage <command>` in automation.
- Root `manage.py` is a thin wrapper and is acceptable for local usage.

## Required Workflow

1. Make focused, minimal changes.
2. Add/update tests when behavior changes.
3. Run tests before finishing.
4. Keep security hygiene: no secrets, no destructive DB actions.

## Testing Commands

- Primary: `python -m pytest -q`
- Alternative: `python manage.py test`
- Targeted app tests: `python -m pytest greenacres/<app>/tests/`

## Guardrails

- Do not delete/overwrite local database files as part of normal task work.
- Use Django migrations for schema changes.
- Avoid dependency changes unless explicitly requested.
- Prefer existing project patterns from nearby files.
- All application views must require authentication by default. Use
  `LoginRequiredByDefaultMiddleware` for normal Django views and DRF
  `IsAuthenticated` permissions for API endpoints; only authentication entry
  points such as login/password reset and token issuance should be public.

## Useful Files

- `greenacres/greenacres/settings.py`
- `greenacres/greenacres/urls.py`
- `greenacres/manage.py`
- `run-fix-and-test.ps1`

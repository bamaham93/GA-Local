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
4. Deploy CrossCut changes to the local dev instance before treating them as
   ready for production promotion. The standard target is
   `C:\Users\Jacob\Documents\GA-Local-dev`; use the repo's dev deployment
   workflow or `deploy-dev.ps1`, then verify the changed UI or endpoint there.
5. Keep security hygiene: no secrets, no destructive DB actions.

## Testing Commands

- Primary: `python -m pytest -q`
- Alternative: `python manage.py test`
- Targeted app tests: `python -m pytest greenacres/<app>/tests/`

## Guardrails

- Do not delete/overwrite local database files as part of normal task work.
- Use Django migrations for schema changes.
- Avoid dependency changes unless explicitly requested.
- Prefer existing project patterns from nearby files.
- When debugging mismatched records, verify whether an apparent mapping should
  override an exact source-of-truth match or only act as a fallback; do not
  assume lookup/alias data has higher precedence than canonical identifiers.
- All application views must require authentication by default. Use
  `LoginRequiredByDefaultMiddleware` for normal Django views and DRF
  `IsAuthenticated` permissions for API endpoints; only authentication entry
  points such as login/password reset and token issuance should be public.

## Useful Files

- `greenacres/greenacres/settings.py`
- `greenacres/greenacres/urls.py`
- `greenacres/manage.py`
- `run-fix-and-test.ps1`

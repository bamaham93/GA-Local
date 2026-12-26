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

- Ultra-fast iteration: `python -m pytest -q -m ultra_fast`.
- Pre-push fast tier: `python -m pytest -q -m "ultra_fast or fast"`.
- Slow integration tier: `python -m pytest -q -m slow`.
- Full suite: `python -m pytest -q`; CI runs non-browser and browser tests.
- Excluding browser tests: `python -m pytest -q -m "not e2e"`
- Browser tests only: `python -m pytest -q -m e2e` (needs `playwright install`)
- Targeted app tests: `python -m pytest greenacres/<app>/tests/`
- `python manage.py test` still works, but pytest is canonical: it collects the
  pytest-style tests and the e2e suite that the Django runner cannot see. Use
  the root wrapper, which chdirs into `greenacres/`; running
  `python greenacres/manage.py test` from the repo root discovers almost
  nothing, because unittest will not recurse into `greenacres/` (no
  `__init__.py`).

## Local Hooks

Install once per clone:

```
pre-commit install --hook-type pre-commit --hook-type pre-push
```

- Commit runs black, isort and flake8 on the changed files. These come from
  pre-commit's own cached environments, so they work whether or not `.venv` is
  activated.
- Push runs the fast tier and blocks pushes to `main`/`master`. The test
  hook uses the active interpreter, so activate `.venv` before pushing.

## CI

- CI tests on Python 3.14 (the prod version). A weekly scheduled run also
  tests 3.12, and it never triggers a deploy.
- Each passing run records the git tree hash it tested. If a later run sees a
  tree that has already passed (for example the push to `main` right after
  merging an up-to-date PR), it skips the tests and still reports success, so
  deploys go ahead without testing identical code twice.
- Pushes that only touch `docs/**` or `*.md` do not trigger CI, so they do
  not deploy either. PRs like that run CI but skip the tests.
- `CI passed` is the check to require on `main`. It succeeds when the tests
  passed or were safely skipped.
- CI fails if two tests in a file share a name, because Python would silently
  drop the first one.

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

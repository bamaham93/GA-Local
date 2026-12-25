# GA-Local: Shed Inventory Management System

![Python](https://img.shields.io/badge/python-3.14-blue)
![Django](https://img.shields.io/badge/django-5.1.2-success)
[![CI](https://github.com/bamaham93/GA-Local/actions/workflows/ci.yml/badge.svg)](https://github.com/bamaham93/GA-Local/actions/workflows/ci.yml)
[![Deploy Crosscut (prod)](https://github.com/bamaham93/GA-Local/actions/workflows/deploy-prod.yml/badge.svg)](https://github.com/bamaham93/GA-Local/actions/workflows/deploy-prod.yml)

GA-Local is a Django application for managing custom shed operations at Green Acres Outdoor Living, from intake through delivery and reporting.

## Features

- Inventory lifecycle tracking: `Wishlist` → `To Order` → `Ordered` → `Inventory` → `Sold`
- Two-step review workflow with audit timestamps
- Buildsheet PDF generation
- Web-vs-inventory comparison tooling
- Delivery load planning and validation
- User notification/toast system for operational warnings
- REST API for inventory, truckloads, schedules, and lead times
- Progressive Web App support (manifest + service worker)

## Project Layout

- `greenacres/` — Django project and apps (`inventory`, `delivery`, `webtools`, `reports`, etc.)
- `manage.py` — repository root wrapper that forwards to `greenacres.manage`
- `greenacres/manage.py` — canonical project entrypoint
- `e2e_tests/` — Playwright-based end-to-end tests

## Quick Start

```bash
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\Activate.ps1
pip install -r requirements.txt
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

## Testing

Run the ultra-fast tests during tight edit loops:

```bash
python -m pytest -q -m ultra_fast
```

Run the expanded fast tier before pushing. The pre-push hook runs this tier
automatically:

```bash
python -m pytest -q -m "ultra_fast or fast"
```

Run the slower integration tier:

```bash
python -m pytest -q -m slow
```

Run the complete suite (the CI behavior) and show the 20 slowest tests:

```bash
python -m pytest -q
```

Run Django tests via manage.py:

```bash
python manage.py test
```

Run E2E tests:

```bash
playwright install chromium
pytest e2e_tests/
```

## REST API

Authentication supports session auth and DRF token auth.

## Google Workspace SSO

CrossCut supports Google Workspace SSO through django-allauth. Google verifies
identity, and CrossCut keeps using Django users, groups, staff flags, superuser
flags, store assignments, and application permissions for authorization.

Required environment values:

```bash
GOOGLE_WORKSPACE_ALLOWED_DOMAINS=greenacres.info
GOOGLE_OAUTH_CLIENT_ID=<google-oauth-client-id>
GOOGLE_OAUTH_CLIENT_SECRET=<google-oauth-client-secret>
```

Use Google OAuth redirect URIs such as:

```text
https://crosscut.greenacres.com/accounts/google/login/callback/
http://localhost:8000/accounts/google/login/callback/
```

The Google OAuth client only needs OpenID Connect identity scopes:
`openid`, `email`, and `profile`.

Common endpoints:

- `/api/truckloads/`
- `/api/sheds/`
- `/api/events/`
- `/api/leadtimes/`
- `/api/serial-aliases/`

Auto-generated API docs:

- OpenAPI schema: `/api/schema/`
- Swagger UI: `/api/docs/swagger/`
- ReDoc: `/api/docs/redoc/`

Example token flow:

```bash
curl -X POST http://localhost:8000/api/auth/token/ \
  -H "Content-Type: application/json" \
  -d '{"username": "user", "password": "pass"}'

curl -H "Authorization: Token <token>" http://localhost:8000/api/sheds/
```

## Delivery Load Validation + Notifications

- Validation runs immediately when items are assigned/reassigned to loads.
- Current default rule checks max effective load length (52 ft) and creates warning notifications when exceeded.
- Notifications are persisted and shown in UI toasts until dismissed.

Primary implementation areas:

- `greenacres/delivery/validators.py`
- `greenacres/delivery/views.py`
- `greenacres/notifications/services.py`

## PWA Notes

PWA functionality is implemented with:

- `greenacres/static/manifest.json`
- `greenacres/static/sw.js`
- app icons under `greenacres/static/icons/`

After updates, run:

```bash
python manage.py collectstatic --noinput
```

## Third-party front-end libraries

Bootstrap, htmx, Leaflet, FullCalendar and the table sorter are served from
`greenacres/static/vendor/`, so pages work without internet access. Do not load
libraries from a CDN; `tests/test_local_libraries.py` checks for it.

To upgrade one, take the files from its npm package, remove any
`sourceMappingURL` line, and put them in a new folder named for the version
(browsers may keep the old folder cached). Then update the template links and
`PRECACHED_LIBRARIES` in `greenacres/api/pwa_views.py`, and delete the old folder.

## UI highlighting and animation

CrossCut self-hosts [Animate.css v4.1.1](https://animate.style/) at
`greenacres/static/css/animate.min.css`, so the animation library does not
depend on internet access. It is loaded by `base.html` for every page.

For a server-rendered element, use Animate.css classes directly:

```django
<tr class="animate__animated animate__flash">...</tr>
```

For an existing element, the global `highlight()` helper replays an animation:

```js
highlight(document.querySelector('#email-field'), 'headShake');
highlight(document.querySelector('#cart-count'), 'heartBeat');
```

Use the `.highlight` class for a subtle yellow background fade. Both Animate.css
animations and `.highlight` respect the user's reduced-motion preference.

## Operations

How CrossCut is deployed, monitored, rolled back and restored (dev and production) is in
[`docs/operations-runbook.md`](docs/operations-runbook.md). Start there if you are
taking over the system.

## Contributing

- Use feature branches and open PRs for review.
- Run tests before submitting changes.
- Add/adjust tests for behavior changes.
- Use Django migrations for schema changes; never manually alter DB schema.
- Avoid unreviewed dependency changes.
- Do not commit secrets.

For AI-agent-specific workflow guidance, see `AGENTS.md`.

# Shed designer integration plan

Status: planning draft. No designer code, login changes, quote processing, or data migration is included yet.

## Source reviewed

The local `design-greenacres-info/app` project describes itself in `README.md` and `DJANGO_SETUP.md`. Its source is plain HTML, CSS and JavaScript ES modules; three.js, OrbitControls and fonts are vendored. `build.py` generates a standalone distribution and a Django template/static layout. The generated Django output is derived from `src/`, so choose and document a single source of truth before importing assets.

The current designer stores saved designs, favorites, ZIP, and welcome details in browser localStorage; a design can also be encoded in the URL fragment. Its login dialog does not authenticate. The quote button displays a success message without sending a request. These behaviors must be clear before staff or customers rely on the feature.

## Proposed first integration

1. Import the source and required licensed assets into a maintainable location in CrossCut, preserving third-party licenses and attribution. Adapt the existing Django build approach to CrossCut's template and static directories; ensure relative JavaScript imports and optional shared color configuration work after collectstatic. Document how to update the source without overwriting Django-specific changes.
2. Add a namespaced Django route and page for the designer, following existing navigation and permissions conventions. Start as an authenticated internal tool: CrossCut's default login-required middleware applies. Do not create a public exception until customer access is explicitly designed and approved. Provide navigation from an appropriate CrossCut page.
3. Replace the fake login form with a link to the existing named Django login route and a safe `next` return path. CrossCut currently mounts its account routes and Django auth under `/accounts/` and configures `LOGIN_URL = "/accounts/login/"`. Reuse the existing session and CSRF protection rather than collecting credentials or creating a second authentication system. Check the effective route resolution and existing Google sign-in behavior on both target branches. Decide whether the login control should instead show an account link or be hidden for authenticated users.
4. Disable or clearly label the quote action as unavailable until an actual backend exists; never report that a request was sent unless delivery succeeds. Similarly identify other placeholder actions and distinguish browser-only saves from account-backed saves. Check the user's existing saved links and localStorage behavior when moving origins.
5. Add targeted tests for route protection, login redirect and safe return, template/static resolution, and honest handling of unavailable actions. Exercise key designer interactions and shared links in a browser; verify local dev deployment and collectstatic. Run appropriate Django and JavaScript checks.

## Follow-on design decisions

- Define whether the designer is staff-only or eventually customer-facing. Public access requires a separate permission and privacy design rather than an incidental middleware exemption.
- Define how designs relate to CrossCut sheds, inventory options, pricing, vendors, customer records and buildsheets. Map units, style/option names, colors and placement coordinates; validate choices server-side before persisting or generating orders. Avoid assuming the designer catalog is current inventory or pricing.
- Decide ownership, sharing and retention of designs and leads before adding database models or syncing localStorage. Existing share links place design data in a URL fragment; assess what information should be shareable and avoid including sensitive customer details.
- Specify quote recipients, validation, persistence, delivery failures and spam controls before enabling quote submission.
- Review dependency licenses, accessibility, mobile performance, supported browsers and operational deployment; compare geometry and dimensions with real sheds before relying on them for sales or delivery.

## Completion criteria

A working internal designer opens through CrossCut with its existing authenticated session, handles login through the normal routes, accurately communicates unsupported actions and storage behavior, and passes targeted tests and local dev verification. Customer access, durable designs and quotes are separate milestones unless their requirements are agreed.

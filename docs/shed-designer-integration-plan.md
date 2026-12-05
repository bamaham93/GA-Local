# Shed designer integration plan

Status: initial integration implemented. The existing source is now in `greenacres/static/shed_designer/` and `greenacres/templates/shed_designer/designer.html`, served at `/designer/`. Edit those files in CrossCut for subsequent changes; generated files from the standalone project must not overwrite the Django authentication integration. Login uses Django; quote submission remains unavailable. No database migration is required. Dev deployment verification is pending.

## Source reviewed

The local `design-greenacres-info/app` project describes itself in `README.md` and `DJANGO_SETUP.md`. Its source is plain HTML, CSS and JavaScript ES modules; three.js, OrbitControls and fonts are vendored. `build.py` generates a standalone distribution and a Django template/static layout. The generated Django output is derived from `src/`, so choose and document a single source of truth before importing assets.

The current designer stores saved designs, favorites, ZIP, and welcome details in browser localStorage; a design can also be encoded in the URL fragment. Its login dialog does not authenticate. The quote button displays a success message without sending a request. These behaviors must be clear before staff or customers rely on the feature.

## Proposed first integration

1. Import the source and required licensed assets into a maintainable location in CrossCut, preserving third-party licenses and attribution. Adapt the existing Django build approach to CrossCut's template and static directories; ensure relative JavaScript imports and optional shared color configuration work after collectstatic. Document how to update the source without overwriting Django-specific changes.
2. Add a namespaced Django route and page for the designer, available without login to anyone who can reach CrossCut on the network. Add an explicit, narrowly scoped exception for this page to the login-required middleware; leave other CrossCut views protected. Show links back to CrossCut only when the user is authenticated and belongs to at least one Django group. Enforce this in server-rendered markup, and retain authorization checks on the destinations themselves.
3. Replace the fake login form with a link to the existing named Django login route and a safe `next` return path. Include the current path, query string and design fragment in the browser-generated return URL, percent-encoded as the `next` parameter; do not accept an external return target. Verify both password and configured social login flows preserve the return target. CrossCut currently mounts its account routes and Django auth under `/accounts/` and configures `LOGIN_URL = "/accounts/login/"`. Reuse the existing session and CSRF protection rather than collecting credentials or creating a second authentication system. Check the effective route resolution and existing Google sign-in behavior on both target branches. Decide whether the login control should instead show an account link or be hidden for authenticated users.
4. Disable or clearly label the quote action as unavailable until an actual backend exists; never report that a request was sent unless delivery succeeds. Similarly identify other placeholder actions and distinguish browser-only saves from account-backed saves. Check the user's existing saved links and localStorage behavior when moving origins.
5. Add targeted tests for route protection, login redirect and safe return, template/static resolution, and honest handling of unavailable actions. Exercise key designer interactions and shared links in a browser; verify local dev deployment and collectstatic. Run appropriate Django and JavaScript checks.

## Follow-on design decisions

- The designer is intentionally available without login to anyone who can reach it on the network. CrossCut navigation is visible only to authenticated users in at least one Django group; this visibility rule does not replace authorization on destination views.
- Define how designs relate to CrossCut sheds, inventory options, pricing, vendors, customer records and buildsheets. Map units, style/option names, colors and placement coordinates; validate choices server-side before persisting or generating orders. Avoid assuming the designer catalog is current inventory or pricing.
- Decide ownership, sharing and retention of designs and leads before adding database models or syncing localStorage. Existing share links place design data in a URL fragment; assess what information should be shareable and avoid including sensitive customer details.
- Specify quote recipients, validation, persistence, delivery failures and spam controls before enabling quote submission.
- Review dependency licenses, accessibility, mobile performance, supported browsers and operational deployment; compare geometry and dimensions with real sheds before relying on them for sales or delivery.

## Completion criteria

The designer opens without login on the network; staff can sign in through CrossCut's normal routes and return to the same design, and CrossCut links appear only for authenticated group members. It accurately communicates unsupported actions and storage behavior, and passes targeted tests and local dev verification. Durable designs and quotes are separate milestones unless their requirements are agreed.

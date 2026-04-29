# Frontend Interaction Policy

This document defines how server-browser interactions are handled in GA-Local to prevent duplication and maintain consistency.

---

## Rule 1 — HTMX is the default

Use **HTMX** for all standard CRUD-style interactions:
- Loading partial content (tables, lists, modal bodies)
- Inline form submission (edit, sell, assign, toggle)
- Polling or lazy-loading (e.g. checklist panels inside load views)

**Pattern for fragment endpoints**
- URL: `/<app>/<resource>/<id>/<fragment-name>/`
- Returns rendered HTML (not JSON)
- Swaps target with `hx-swap="outerHTML"` or `"innerHTML"`

**CSRF** is handled globally via a `htmx:configRequest` listener in `base.html` that reads the CSRF cookie and adds the `X-CSRFToken` header to every HTMX request. Standard Django forms with `{% csrf_token %}` continue to work too.

---

## Rule 2 — JS/fetch is allowed for complex editors

Keep `fetch()` + JSON where the browser manages significant client-side state:
- Floorplan editor (`sheds/<id>/floorplan/`)
- Buildsheet layout editor (`buildsheet/layouts/<id>/editor/`)
- Any canvas-based or drag-resize tool

These features behave like mini-apps and benefit from fine-grained JS control.

---

## Rule 3 — JS is allowed for drag/drop coordination

Drag-and-drop UX (e.g. delivery load planning) requires browser-native drag events which HTMX does not handle natively.  
Pattern:
1. Attach drag events in JS.
2. On drop, fire the assignment `fetch()` POST.
3. After a successful response, call `htmx.ajax('GET', url, {target, select, swap})` to do a **partial HTML refresh** instead of `location.reload()`.
4. Re-initialize drag listeners in `htmx:afterSettle` after the swap.

---

## Rule 4 — No inline `<script>` blocks for business logic

Inline scripts in templates are acceptable only for:
- Tiny bootstrapping (e.g. setting a form attribute before showing a modal)
- Third-party library calls that have no HTMX equivalent

Business logic (API calls, rendering, data processing) belongs in static JS files under `greenacres/static/js/`.

---

## Fragment naming conventions

| Context | Template path | URL suffix |
|---------|---------------|------------|
| Full dashboard row (with assignment UI) | `inventory/partials/checklist_row.html` | `/row/` |
| Compact embedded checklist panel | `inventory/partials/checklist_panel.html` | `/panel/` |
| Sell-shed form body (error re-render) | `inventory/partials/sell_shed_form_body.html` | (returned inline by `sell_shed` view) |

General convention: place partials under `templates/<app>/partials/` and name the URL suffix `/<noun>/`.

---

## Example: adding a new HTMX fragment endpoint

```python
# views.py
@login_required
@require_GET
def my_fragment(request, object_id):
    obj = get_object_or_404(MyModel, pk=object_id)
    return render(request, "myapp/partials/my_fragment.html", {"obj": obj})
```

```html
<!-- template with lazy load -->
<div
  hx-get="{% url 'my_fragment' object.id %}"
  hx-trigger="load"
  hx-swap="outerHTML"
>
  <span class="text-muted small">Loading…</span>
</div>
```

---

## What to avoid

| Anti-pattern | Preferred approach |
|---|---|
| `location.reload()` after a mutation | `htmx.ajax('GET', url, {target, select})` partial refresh |
| `fetch()` + `innerHTML` for normal CRUD | `hx-post` / `hx-get` returning HTML |
| Inline `<script>` with `fetch()` for forms | `hx-post` on the `<form>` element |
| Duplicate rendering logic (JS render + Django template) | One source of truth: Django template |

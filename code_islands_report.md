# Code Islands & Potentially Abandoned Code Report

_Date:_ 2026-04-30

## Method

This is a static-analysis pass based on:
- URL wiring checks (`greenacres/greenacres/urls.py` + per-app `urls.py`).
- Symbol/reference search using `rg`.
- Spot checks for templates referenced by `render(...)`, class-based view `template_name`, or `{% include %}`/`{% extends %}`.

> Important: this identifies **candidates**. Dynamic usage (management commands, admin hooks, string indirection, and runtime template resolution) can make true usage higher than visible static references.

## High-confidence islands (likely abandoned or stale)

1. **Commented-out route for buildsheet creation**
   - `inventory/urls.py` contains a commented route for `create_buildsheet`.
   - The template `templates/inventory/create_buildsheet.html` exists, but no active URL points to that page.
   - Evidence suggests previously removed feature path with residual template.

2. **Legacy/compat shim likely unused**
   - `greenacres/greenacres/compat.py` has no obvious import points in project search.
   - Candidate for deletion or consolidation if no external runtime imports rely on it.

3. **Standalone notebook/helper script path**
   - `webtools/webtools_colab.py` appears utility-oriented and is not wired via urls, admin, or command registry.
   - Candidate to move to `scripts/` or docs, or remove if obsolete.

## Medium-confidence islands (probably niche, but not fully abandoned)

1. **Management command with low discoverability**
   - `schedule/management/commands/sync_truckload_events.py` has low in-repo references.
   - It may still be invoked manually/cron via Django command discovery.
   - Recommendation: keep, but document scheduler/operational owner.

2. **Template fragment usage asymmetry**
   - `templates/schedule/fragments/event_create.html` is referenced indirectly by `schedule:event_create` flow.
   - `templates/schedule/fragments/event_detail.html` appears lightly referenced.
   - Recommendation: keep unless UI flow audit confirms dead path.

## Not abandoned (false-positive guards)

- `inventory/views_search.py` looked isolated by filename search, but it is actively routed in `inventory/urls.py` (`search_sheds`).
- `templates/registration/signup.html` is used by `accounts.views.SignUpView`.
- `templates/todo/todo_index.html`, `templates/conditions/index.html`, and `templates/leadtime/leadtime_index.html` are wired through app urls/views.

## Suggested cleanup sequence

1. Confirm runtime usage for `compat.py` and `webtools_colab.py` (prod logs/import traces).
2. If unused, remove dead files in one PR with tests/smoke checks.
3. For commented URL + orphan template:
   - either restore and test feature,
   - or delete template/comment and add changelog note.
4. Add a lightweight "dead-code audit" checklist to contributor docs to reduce future islands.

## Repro commands used

```bash
rg --files -g 'AGENTS.md'
rg --files | head -n 200
python - <<'PY'
# static candidate finder for low-ref Python files + template name search
...
PY
rg -n "views_search|sync_truckload_events|schedule_extras|event_create|load_list|sold_report|create_buildsheet|registration/signup|todo_index|conditions/index|leadtime" greenacres
```

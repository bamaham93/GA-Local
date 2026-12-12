# Updating a CrossCut shed from the Designer

Issue #615 lets staff save a Designer session back to the shed it was opened
from, or keep that shed and create a copy.

## Source binding

`/inventory/sheds/<id>/designer/` renders a signed source token
(`inventory/designer_update.py`, salt `inventory.designer-source`). It names the
shed, the signed-in user and a fingerprint of every stored field on the shed
record, its option assignments, floorplan placements and saved Designer
configuration. (Shed has no modified timestamp, so the whole record is
fingerprinted.) The token is embedded in the page and kept in the tab's
`sessionStorage` (`static/shed_designer/source-save.js`); it is never put into a
URL. A reload in the same tab keeps the binding. A shared `#d=` link opened in
another browser or by someone else has no binding and offers only the copy
actions. The update endpoint also checks the token's user, the shed id and
store access.

## Update or copy

- Wishlist and To Order sources show **Update shed** as the primary action.
  The existing **Create in Wishlist** and **Create in To Order** buttons (#614)
  remain available and save a copy.
- Ordered, Inventory and Sold sources show the copy actions and, since #616,
  **Save layout**, which changes door, window and floorplan item positions only
  (see `floorplan-editor-retirement.md`). The update endpoint refuses them with
  409, so the source's design is never changed.

`POST /inventory/sheds/<id>/designer/update/` validates the design with the
#614 mapping (`designer_create._forms`), then binds CrossCut's own `ShedForm`
and option formset to the existing record, exactly as the edit page does, so
the existing configuration and option rules apply. Only the design fields
(size, style, siding, NED, colors) change. ID, status, store, customer, serial,
load, dates and notes are kept. Options with a Designer mapping are updated or
removed and their placements replaced; options without a mapping are kept as
they are. Reviews are not reset, matching the edit page.

Copies use the #614 create flow, which builds a new record from the design
alone: new serial, no customer and no load.

## Reopening

When a shed has a saved Designer configuration, opening it uses that
configuration for per-feature settings (openings and positions, per-window trim
and shutters, vents, door finishes) and applies the current CrossCut value for
each shared field that maps cleanly: style, width, length, trim level, siding
material, roof type and colors. A Standard ("match") door stays Standard while
CrossCut's door color still equals the siding or trim color.

Openings or options added in CrossCut after the design was saved are not yet
merged into the saved walls.

## Stale tabs

If the fingerprint changed since the tab opened the shed, or the token is more
than 24 hours old, the update returns 409 with `stale: true`. The Designer shows
**Reload shed** (discards this tab's changes) and the copy actions.

# Retiring the legacy Floorplan Editor (#616)

The 3D Designer replaces the separate Floorplan Editor. This page lists what
the editor did, where each part lives now, and the checks to run before the
legacy route is removed.

## What the legacy editor did

| Legacy editor | In the Designer |
| --- | --- |
| Lists every locatable option (`ShedOption.is_locatable`), except window boxes, once per quantity | Doors and windows the Designer models (`OPENING_ALIASES`) are drawn on the 3D walls. Every other locatable option is listed under **Floorplan items**, one row per quantity. Window boxes are still left out. |
| Places doors and windows on a wall only | Same rule. A door or window without a 3D model can be put on any wall but not in the interior. |
| Places other items on a wall or freely in the interior | Floorplan items take a wall and a distance from that wall's left corner (seen from outside), or an interior position in feet from the left gable and from the front wall. |
| Placement counts and an unplaced banner | The Floorplan items heading shows "N of M placed"; 3D openings keep #613's guided placement for anything unplaced. |
| Saving creates or dismisses an "unplaced" notification per option | Update shed and Save layout run the same notification sync (`_sync_floorplan_notifications`). |
| Partial layouts | Allowed. An item set to **Not placed** has no placement and gets a reminder. On a later-stage shed, Save layout also accepts 3D openings left unplaced. |
| Saving replaces every placement on the shed | The Designer replaces placements only for what it shows. A saved item position the list cannot show (for example a wall item that is not on its wall edge) is kept unless that row is changed. |
| Works on a shed at any stage, for any signed-in user | Wishlist and To Order: **Update shed** (#615). Ordered, Inventory and Sold: **Save layout**, which changes positions only. Both need access to the shed's store and a launch from CrossCut. |

Placement records stay in `FloorplanPlacement`, in the legacy coordinate
system, so nothing is migrated. The Designer reads and writes that system
through `inventory/designer_layout.py`. The legacy "front" and "back" walls are
the short ends; the Designer calls them the left and right gables.

## Layout-only corrections

Ordered, Inventory and Sold sheds cannot be updated from the Designer (#615).
Operations may still need to correct where a door, window or item sits, as
they could in the old editor. **Save layout**
(`POST /inventory/sheds/<id>/designer/layout/`) saves positions only:

- The shed record, its stage and its options are not changed.
- The design must match the shed: same style, size, trim level, roof and
  colors, and the same doors, windows, shutters, window trim and other
  Designer-mapped options. Otherwise the save is refused and names what changed,
  and the user can undo it or save a copy.
- A saved Designer configuration keeps its walls in step with the new
  positions.
- The stale-tab and shared-link rules of #615 apply.

Who may correct a layout is the same as who may update a shed: a signed-in user
with access to the shed's store. The legacy editor had no store check.

## Routes

- `/inventory/sheds/<id>/floorplan/` (old bookmarks, name `floorplan_editor`)
  opens the shed in the Designer. If the shed cannot open in 3D (no Designer
  style, or a size over 100 ft) it opens the legacy editor instead, with a
  message.
- `/inventory/sheds/<id>/floorplan/legacy/` (`floorplan_editor_legacy`) and
  `/inventory/sheds/<id>/floorplan/save/` stay available for rollback.
- The edit page no longer has an **Open Floorplan Editor** button; **Open in
  3D** is the one layout control.

## Rollback

Set `FLOORPLAN_LEGACY_EDITOR=1` in the environment (for production,
`/etc/ga-local/env`) and restart. Old bookmarks then open the legacy editor
again. Nothing else changes, and placements saved from the Designer are
ordinary `FloorplanPlacement` rows the legacy editor reads.

## Deployed-data checks

Run on dev, then production, before removing the legacy route:

```
python -m greenacres.manage check_floorplan_retirement
```

It is read-only. It lists the locatable options and whether each is drawn in
3D or listed as a floorplan item, counts placements, and lists:

- door and window placements the Designer will ask to re-place,
- item placements the list cannot show (kept as saved),
- placements beyond an option's quantity (dropped on the next save, as before),
- sheds with placements that cannot open in 3D,
- open unplaced-item reminders.

It exits with status 1 when the first or second list is not empty. Compare a
few of those sheds in the legacy editor and in the Designer before retiring
the legacy route.

## Not done here

- Floorplan items are listed with positions; they are not drawn in the 3D
  view.
- Removing the legacy view and template, once the checks pass in production.

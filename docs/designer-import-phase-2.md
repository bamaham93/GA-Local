# Opening a CrossCut shed in 3D

Issue #613 adds **Open in 3D** to the Wishlist, To Order and Ordered tables and
the edit page beside Buildsheet. Both use the authenticated GET-only route
`/inventory/sheds/<id>/designer/`. It renders the phase-one import as a working
copy, without updating the source, its options or its floorplan records.

The edit page offers Save and open, Open saved version, and Cancel when the
form has unsaved changes. Opening the saved version uses a second tab so the
draft stays intact. Saving uses the existing form/formset validation; failed
validation stays on the edit page. The redirect is a fixed internal route.

## Placement

`static/shed_designer/import-placement.js` owns import planning and validation.
It reserves valid saved positions before proposing any missing ones. Identity
is the source assignment ID and 1-based occurrence, so three identical windows
with two valid saved locations prompt only for the third.

Imported shed-wide settings are applied first. Shutters and window trim become
per-window flags, allowing a salesperson to remove shutters from one window.
Designer standard openings are not added over the assigned source quantities.
The original option names, quantities, notes, grid/color values and mapping
exceptions remain visible under Imported options and are retained in the copy.

Missing side features default to the front; gable features default to the left.
Saved wall intent is retained even when its position was invalid. Garage doors
and Mini Barn openings default to gables. Front-side suggestions are processed
before gable suggestions. If a front opening blocks the left corner, the right
gable center is tried first, while saved valid gable positions take precedence.
The placement window shows one occurrence, a proposed wall/offset, validation
feedback, and controls for alternatives, acceptance, deferral or cancellation.

Validation uses finished opening widths including casing/shutters, existing
same-wall gaps and corner-board clearance, style restrictions, wall/roof
height, and a 12-inch finished return on at least one wall at a shared corner.
Garage doors retain their 9-foot size instead of being narrowed to fit. Standard
wood Mini Barn doors follow the existing model's gable-cut height convention.
Quaker, Monterey and Studio take a standard door on every wall: as in the 3D
model, the door is shortened to fit under a low wall (to no less than 66 inches).
Pre-hung doors keep their fixed height and still need a wall tall enough for them.
Roof profiles and wall-height settings come from the actual Designer renderer.

When nothing fits, the entire occurrence stays in `unplaced`, with its source
identity, decoration flags and explanation. The notice offers a retry after
adjusting the size or openings. Later design edits recheck placements and move
invalid ones into that list rather than discarding them. Browser saves, undo
and shared working-copy URLs retain the pending features and source context.
Unrecognized colors stay unresolved and visible; they use a neutral preview
swatch. Custom stays Custom, in its saved Designer shade when there is one. An unresolved roof material is explicitly marked for review.

Saving back to the source shed was added in #615; see `designer-source-update.md`.
The existing Save Design/email action retains its existing meaning.

## Verification

- `tests/js/designer_import.mjs` exercises saved/missing occurrences, all four
  corner orientations, front/left/right fallback, Mini Barn restrictions,
  full walls, decorations, retry and lossless revalidation.
- Django launch tests cover authentication, GET-only access, shared entry
  points, safe JSON embedding, unchanged source/placements, no email, and the
  explicit save-before-launch path including validation errors.
- Browser tests exercise both entry points, a third-window-only prompt,
  per-window shutters, reload, full-wall retention/retry, cancellation, and
  each choice in the unsaved-form prompt.

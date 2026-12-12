# CrossCut to Designer mapping, phase 1

The authenticated GET endpoint `/inventory/sheds/<id>/designer-preview/` returns a
read-only translation. It does not save a design, modify a shed, or send email.
The `exceptions` array lists every field or option that needs review. The source
option ID, EBMS code, name, quantity, color, grid color and note remain visible.
Use a shed in dev for acceptance before using the translation for editable imports.

## Exact mappings

- `Shed.Style` enum values map to the matching `STYLES` IDs in
  `static/shed_designer/data.js`; an unrecognized style stays visible in
  `source_style` and has a null Designer style.
- Width and length are feet; NED maps to `newengland` trim level, otherwise
  `signature`. `siding_painted` chooses paint or vinyl. Roof material follows
  the roofing color's shingle/metal group, except a custom roof is unresolved.
- Colors use stable `paint:<model value>` or `roof:<model value>` IDs, matching
  the stored palette. Unavailable and custom values produce exceptions.
- Verified opening names map to the explicit alias table in
  `inventory/designer_import.py`: 18×27, 24×36, 30×36, 24×47 windows;
  3-foot single, 5-foot double, 6-foot double and 9×7 garage doors.
  The original name and ID are always retained. All other product names are
  text-only until verified against the live option catalog; no substring
  matching guesses an opening type.
- Verified non-opening settings currently include ridge vent, treated floor,
  storage loft, workbench, shutters, window trim, front porch and build on site.
  Their quantity and original text are retained. These settings are advisory
  translation metadata; they do not automatically change Designer state yet.
- Occurrences use the assignment ID plus 1-based placement index. Missing
  indices are explicitly unplaced. Invalid edges and interior placements stay
  visible for manual review. Standard style openings are not inserted from
  Designer defaults, preventing an assigned door/window from being duplicated.

## Wall conversion

Legacy coordinates have X across width (left to right) and Y down length
from the short front gable. The Designer measures the center of each opening
from the middle of its wall, as viewed from outside:

| Legacy edge | Designer wall | Designer offset |
| --- | --- | --- |
| front, Y=0 | left gable | X − width/2 |
| back, Y=length | right gable | width/2 − X |
| left, X=0 | front wall | length/2 − Y |
| right, X=width | back wall | Y − length/2 |

These directions require a physical check on dev with an off-center opening
on each wall. Also compare a Mini Barn, an NED shed, duplicate windows, and
an unknown option against the buildsheet and old floorplan. This endpoint
alone does not prove that a current live option catalog has complete aliases.

# Designer opening placement

Opening positions are feet from the wall center, as seen from outside. The
Designer now searches exact feasible horizontal interval boundaries rather than
sampling a six-inch grid. The arrows prefer six-inch nudges but can stop at an
exact boundary. Each opening also has an **Inches from center** field accepting
fractional inches.

Staff can edit decorative allowances in **Size → Wall height settings → Opening
clearances**. This uses the existing Designer settings storage: changes apply in
that browser; download `settings.json` to distribute a shared file. Old settings
without opening rules inherit the existing conservative defaults. Nominal opening
sizes remain in `geometry-spec.js`; these cannot be reduced through this panel.

Defaults, in inches:

| Allowance | Default |
| --- | ---: |
| Wall end | 4.8 |
| Between openings | 3 |
| Door trim, each side | 2.5 |
| Window sill, total | 2.4 |
| Window casing, total | 7.68 |
| Adjacent-wall corner return | 12 |
| Shutter width, each side | 50% of nominal window width |

Numeric allowances accept 0–24 inches; shutter width accepts 0–100 percent.
Invalid imported values fall back to defaults.

A staff member can explicitly enable **Review tight fit on this wall** after
confirming the warning. It waives only horizontal decorative allowances for that
wall. Nominal opening collisions, wall bounds, garage minimum width, and the
existing style/height checks remain. The wall stays marked for trim, shutter and
corner review in the editor and in the Details/PDF/email summary. This flag is
saved with the design and retained by layout-only saves and fallback imports.
It is not factory or construction approval.

## Door height

Signature and Deluxe wood doors are built for the shed, so on a low wall they are made
shorter than 72" to fit, down to 60" (`SHORTEST_WOOD_DOOR` in `openings.js`). The Designer
says so when the door is added, lists every shortened door under Doors & Windows, and adds
**Shortened doors, confirm height** to the Details, PDF and email summary. Mini Barn doors
always follow the gable and are not listed.

Fiberglass doors, slab or pre-hung, come in fixed sizes and are never cut down. A slab needs
a wall that clears its full 72". One already recorded in CrossCut stays on its wall.

A resize or option change that cannot retain every normal-design opening is
rejected, preserving the previous design. Existing invalid saved placements stay
visible with a review warning. Imports retain their existing unplaced-feature
queue rather than discarding features.

## Regression assumptions

The real configuration fixture is [Green Acres LS254169](https://www.greenacresoutdoor.com/product/8x10-painted-a-frame-shed/): an 8×10 Painted A-Frame with a five-foot double door and two 18×27 windows with trim. The [listing photo](https://www.greenacresoutdoor.com/wp-content/uploads/2025/11/LS254169-8x10-Painted-A-Frame-Shed_01.jpg) shows one window either side of the door on the long wall, with no shutters visible.

`tests/fixtures/designer_ls254169.json` separates that observed configuration from
model assumptions: a centered door, window centers at ±42 inches, and the existing
decorative defaults above. No exact casing width, gap or coordinate was measured
from the photo. Default modeled window envelopes are 28.08 inches wide and the
modeled trimmed door is 65 inches wide. Those assumed envelopes reject this
layout under conservative defaults. Explicit tight-fit review permits the
nominally feasible layout and retains its trim options/review flag through import
and save/reopen; genuine cutout overlap or wall overrun still fails. This does not
certify the unmeasured decorative fit.

A separate synthetic bare-window/two-inch-gap fixture isolates a feasible interval
that the old six-inch grid misses. Conservative defaults remain unchanged.

Tests: `tests/test_designer_placement.py`, the existing geometry/import Node
suites, and `e2e_tests/test_designer_opening_clearances.py` (staff Designer entry
point, precise editing, URL reopen, overlap rejection, settings persistence).

Server create/update/layout validation reads nominal sizes from the same geometry
spec. Decorative settings remain browser/shared-file settings, not server-side
construction rules. The server prevents physical opening overlap and overrun;
this change does not introduce a structural or framing approval system.

## Reported 10×10 Quaker

`tests/fixtures/designer_quaker_10x10.json` records Jacob's as-built report of a
five-foot double door and two 18×27 windows on the front of a 10×10 Quaker.
Trim, shutters, casing envelopes and spacing have not been measured or confirmed.
Tests cover bare and trimmed windows with no shutters, using modeled ±42-inch
window centers. The unchanged conservative decorative rules reject both cases;
explicit staff tight-fit review permits the nominal layout while preserving
Quaker height/style checks and rejecting cutout overlap and wall overrun.
The browser add/save/reopen test is parameterized for this Quaker as well as
LS254169. This local change has not been released to the running Designer.

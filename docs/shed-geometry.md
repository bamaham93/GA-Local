# Shared shed geometry

Issue #684, Phases 1 and 2. One physical description of a shed, used by the 3D Designer, the buildsheet floorplan and the server.

| File | Holds |
| --- | --- |
| `static/shed_designer/geometry-spec.js` | **Every size**: roof pitches, wall heights, overhangs, openings, skids. Change a size here and nowhere else. |
| `static/shed_designer/geometry.js` | Turns those numbers into a building for the Designer. No drawing code. |
| `inventory/shed_geometry.py` | The same for the server, with where each value came from. |

The few roof formulas exist in both languages: the Designer runs in the visitor's browser (JavaScript) and the load planner's checks run on the server (Python). Sharing one copy would mean a server request on each style, size or wall height change, or a JavaScript engine on the server. `e2e_tests/test_shed_geometry_parity.py` fails if the two, or the drawn model, differ.

Trim boards, brackets, dormers and other decoration stay in `shed.js`.

**None of this changes a load decision yet.** The Load Review heights, eaves, clamps and warnings are exactly as before.

## Contract, version 2

Lengths are feet. Heights are above the bottom of the skids. The origin is the middle of the footprint.

| Axis | Direction |
| --- | --- |
| `x` | Along the length. Left gable is negative, right gable is positive. |
| `z` | Across the width. Back wall is negative, front wall is positive. |
| `y` | Up |

A wall position is feet from that wall's middle, left to right **as seen from outside**. Four systems meet here:

| System | Convert with |
| --- | --- |
| Saved placement (`FloorplanPlacement`) → wall position | `designer_import.convert_placement` |
| Wall position → saved placement | `designer_layout.to_legacy` |
| Wall position → `x`, `z` | `shed_geometry.wall_to_plan` |
| `x`, `z` → trailer | `shed_geometry.plan_to_trailer` |

The trailer conversion needs to know which gable faces the hitch. `loading_direction` works that out.

## Which way a shed faces on the truck

Green Acres' rules, confirmed December 2026. The first one that applies decides:

1. A garage door goes to the rear.
2. A dormer goes to the vehicle's right.
3. A door in a side wall goes to the vehicle's right.
4. A gable door goes to the rear.

- A rule that points both ways, such as a door in each side wall, is skipped.
- A garage door in a side wall cannot face the rear, so rule 3 covers it.
- Dormers always face the front wall.
- If a door with no recorded wall could change the answer, the direction is unknown. Kits have none.
- `unmet` lists lower rules the shed cannot also satisfy, so a planner can be told.

Nothing shows or uses this yet. Load Review will in Phase 3.

`as_dict()` returns `version`, `source`, `length`, `width`, `floor_height`, `walls`, `roof` (surface, ridges, pitches, overhang at each edge, material), `protrusions`, `openings`, `unplaced`, `interior`, `bounds`, `kit`, `loading` and `missing`.

## Where each value comes from

| Basis | Meaning |
| --- | --- |
| `measured` | Entered for this serial number |
| `catalog` | Published size |
| `calculated` | Worked out from other values |
| `estimate` | The Designer's drawing value. No one has confirmed it. |
| `unknown` | Not recorded. Also listed in `missing`. |

An entered overall height always replaces the calculated one. Roof thickness, overhangs, floor depth and ridge-vent heights are estimates. Cupolas ship unmounted, so they are left out of `bounds`. Door swing, dormer size and packed kit height are unknown. No tolerances are recorded because none have been supplied.

## Audit: where sizes live today

| Fact | Designer | Load planner | Floorplan and buildsheet |
| --- | --- | --- | --- |
| Wall height | Shared spec, or heights saved in the browser | Not used | Not used |
| Overall height | From the roof shape | `ShedHeightProfile` by style (optional width) plus add-ons | Not used |
| Eaves | 6 in along the slope on every shed; Quaker front 15 in | 7 in per end on Deluxe, **0 on Signature** | Not used |
| Cupola | Drawn about 35 in (medium) or 41 in (large) above the ridge | 0. They ship unmounted | Not used |
| Wall raise | 6, 12, 18 or 24 in | From the option or notes; 12 in default | Not used |
| Opening widths | Shared spec | Not used | Shared spec |

Wall heights someone saved in the Designer's **Wall Height Settings** apply only in that browser. The server cannot see them.

## Which height is used

1. A height entered for that serial number.
2. A height edited under **Shed heights & alerts**.
3. The starting value below.

**Lantz values are kept where we have them.** Lantz 2026 wall heights and roof pitches stay in the Designer. No overall peak from Lantz is recorded, so the planner starts from the Green Acres 2024 Marietta catalog. Do not calculate a peak from walls and pitch for the planner: a calculated 12-wide Dutch Barn was once 14 in too tall.

Peaks in inches, skids apparently included (`inventory/shed_height_reference.py`):

| Style | 6 wide | 8 wide | 10 wide | 12 wide | 14 wide |
| --- | --- | --- | --- | --- | --- |
| A-Frame | *105* | 105 | 111 | 114 | *114* |
| Cape Cod, Provincial, Monterey | *116* | 116 | 123 | 129 | *129* |
| Classic | *124* | 124 | 131 | 134 | *134* |
| Dutch Barn | *120* | 120 | 126 | 129 | *129* |
| Mini Barn | *90* | 90 | 96 | 99 | *99* |
| Quaker | *114* | 114 | 121 | *130* | *130* |

A-Frame Garage 126. Cape Cod and Dutch Barn garages 129. Double-Wide 137 at 24 wide.

*Italic* values are not in the catalog. 6 wide borrows 8 wide, and 14 wide borrows 12 wide. These keep the planner's earlier value: 12- and 14-wide Quaker 130, Studio 120, Classic Garage 131, 20-wide Double-Wide 137.

## Still open

- Lantz's own peak heights, and every italic value above.
- Garage walls are 7'4" by default, confirmed by Green Acres in December 2026. The Classic Garage is the exception at 6'4", checked on a 12 ft wide one. Garages and sheds of the same style have different walls.
- Classic Garage door size to confirm. The Designer lets a garage door as short as 6'6" fit there, the size the catalog lists for the Cape Cod Garage with 6'4" walls.
- Garage peaks to confirm: Classic Garage (planner 131, not in the catalog; walls and roof work out to about 136), and Cape Cod and Dutch Barn garages (planner 129, the catalog peak with 6'4" walls; up to 12 in more with 7'4" walls).
- The catalog's walls and pitches differ from Lantz 2026 (6'4" against 6'6"; Cape Cod 7/12 against 6/12; Classic 9/12 against 8/12, with 5'9" walls at 12 wide). Lantz is kept.

The Dutch Barn, Mini Barn and Double-Wide roof shapes had no source. They now match the catalog.

To compare live inventory with the drawn shapes (read-only): `python greenacres/manage.py compare_shed_geometry`.

## Not certified

Geometry does not establish transport height, route clearance, securement, axle loading or roof protection. `docs/shed-loading-policy.md` is still a draft and is not applied automatically.

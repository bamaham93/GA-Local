# Shared shed geometry

Issue #684, Phases 1 to 5. One physical description of a shed, used by the 3D Designer, the buildsheet floorplan and the server.

| File | Holds |
| --- | --- |
| `static/shed_designer/geometry-spec.js` | **Every size**: roof pitches, wall heights, overhangs, openings, skids. Change a size here and nowhere else. |
| `static/shed_designer/geometry.js` | **The only place the building's shape is worked out**: roof lines, eaves and overall size. Runs in the browser. No drawing code. |
| `inventory/shed_geometry.py` | What only the server knows: saved placements, a height entered for one serial, and which way the shed faces on a truck. **No roof math.** |

`model-config.js` turns a design into what `shed.js` draws. The Designer and Load Review both use it, so a dormer or color added for one shows in the other. If the server ever needs a shape, for a PDF for example, have the browser work it out and send it, or run `geometry.js` on the server. Do not write it again in Python.

The wall height lookup (style, garage door, wall raise) is the one small rule on both sides. The order view shows wall heights without a browser, and the Designer adds heights saved in that browser. `e2e_tests/test_shed_geometry_parity.py` checks that they agree.

`shed.js` draws. Roof edges follow photos of real sheds (December 2026). Both trim levels have a drip edge in the trim color and siding-colored boxed soffits, with corner boards that stop under them. Signature has no trim board: siding-colored edges and a fascia with clipped corners. New England Deluxe has wide trim boards and no frieze. Dormers, trim boards and brackets are still sized there. A dormer that should count toward a shed's size belongs in `geometry.js`.

**Drawn shapes never change the plan.** Load Review heights, eaves and warnings come from the planner's own numbers, and clamp suggestions leave the choice to the planner.

## Server contract, version 3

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

When a door has no saved position, the shed's **Door location** stands in: a side door is taken as the front wall and a gable door as the left gable, where the Designer puts them. With **Both**, a garage door is taken as the gable one.

## Load Review: real shapes

**Real shapes** on Load Review draws each shed with the Designer's own model, at the planner's positions and deck heights, facing the way the rules above say. It is the default. **Schematic** is one click away, and each browser remembers its choice.

- `delivery/services/load_models.py` sends facts (options, saved positions, colors, direction). It sends no notes and no shapes.
- `static/delivery/load_scene.js` draws. If it fails, the schematic comes back.
- **Top view** shows the Designer's own floorplans (`plan.js`) in place of the sheds, turned the way each one is loaded.
- **Front view** looks back from the hitch. Front, side and top views have almost no perspective, so near and far sheds can be compared.
- Doors and windows with no saved position go where the Designer suggests, and the table says so.
- Kits, sheds with no Designer style, and other cargo are boxes at the planned height. A kit is planned at 5 ft, the most one usually stands.
- Cupolas are left off. They ship unmounted.
- The trailer is drawn 8.5 ft wide. CrossCut does not record a width.
- Wall heights saved in someone's own browser are ignored here.

The table under the drawing compares drawn and planned sizes. **It is for checking only.** The planner's heights and allowances still decide every alert.

## Clamp suggestions

`static/delivery/clamp_rules.js` compares each roof line with the one directly ahead, in the browser, using `geometry.js`. `exposure` measures; `suggestClamps` applies the policy. `delivery/services/clamp_decisions.py` holds the policy settings, records each choice in `ClampDecision` and fingerprints the facts behind it. The rules are in `docs/shed-loading-policy.md`.

## Space between items

`static/delivery/spacing_rules.js` compares neighbors using `ends` (how far the roof and any porch reach past each gable) and `rakeBottom` (the underside of the roof edge) from `shedGeometry()`. `load_spacing.js` shows the results. The server sends only the allowances and the 6 in minimum gap. `clearance` in `load_scene.js` draws that gap along the same roof edges.

## Loading Guide PDF and load email

The server cannot draw a shed, so the browser draws the picture with the same models and posts it.

1. The page fetches `load_shed_models`: the plan, the shed facts and a `key` made from both.
2. `static/delivery/load_pictures.js` draws the plan. The guide gets the angled view that Load Review opens with, a flat driver's side view and the floorplan **Top view**. The email gets the passenger side view with T1 and L1 positions.
3. `delivery/services/load_pictures.py` checks the picture and that `key` still matches the saved plan, then saves the picture again as a plain JPEG. If the plan changed, the picture is not used and staff are told.

Pictures are not stored. The email preview signs its picture, so what is sent is what was previewed. **If drawing fails or takes over 20 seconds, both use the schematic.**

Opening the guide's address in a browser always draws the sheds first (`draw_loading_guide.html`). `?schematic=1` skips that. Page 1 has the angled view and the cargo table. Page 2 has the side view over the top view, at the same scale. The weight line is a fixed estimate (`ESTIMATED_WEIGHT`), because no weights are recorded.

The guide's **Facing** column comes from the loading rules above. **Not known** means no rule applied or a door has no recorded wall.

`as_dict()` returns `version`, `source`, `length`, `width`, `floor_height`, `walls`, `roof` (shape, pitch, material), `openings`, `unplaced`, `interior`, `measured_height`, `kit`, `loading` and `missing`.

`shedGeometry()` in `geometry.js` returns the shape: `profile`, `surface`, `roof`, `protrusions`, wall tops and `bounds` (overall length, width and height as shipped).

## Where each value comes from

| Basis | Meaning |
| --- | --- |
| `measured` | Entered for this serial number |
| `catalog` | Published size |
| `estimate` | The Designer's drawing value. No one has confirmed it. |
| `unknown` | Not recorded. Also listed in `missing`. |

`measured_height` is an overall height entered for that serial, and wins over anything drawn. Roof thickness, overhangs, floor depth and ridge-vent heights are estimates. Cupolas ship unmounted, so they are left out of `bounds`. Door swing, dormer size and packed kit height are unknown. No tolerances are recorded because none have been supplied.

## Audit: where sizes live today

| Fact | Designer | Load planner | Floorplan and buildsheet |
| --- | --- | --- | --- |
| Wall height | Shared spec, or heights saved in the browser | Not used | Not used |
| Overall height | From the roof shape | `ShedHeightProfile` by style (optional width) plus add-ons | Not used |
| Eaves | Long walls: 6 in along the slope; Quaker front 15 in. Gable ends: 7.2 in on Deluxe and 5.5 in on Signature, to the edge of the shingles (`gableOverhang`). Hip roofs: 6 in all around | 7 in per end on Deluxe and hip roofs. 6 in per end on Signature, measured at 5.5 in | Not used |
| Cupola | Drawn about 35 in (medium) or 41 in (large) above the ridge | 0. They ship unmounted | Not used |
| Wall raise | 6, 12, 18 or 24 in | From the option or notes; 12 in default | Not used |
| Opening widths | Shared spec | Not used | Shared spec |

Wall heights someone saved in the Designer's **Wall Height Settings** apply only in that browser. The server cannot see them.

## Which height is used

A kit is 5 ft (`KIT_HEIGHT_INCHES`) unless a height is entered for its serial number. For other sheds:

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

- Signature eaves along the long walls. The Designer draws 6 in plus the trim board. Gable ends are settled: 5.5 in from the nominal size to the edge of the shingles (Green Acres, December 2026).
- Depths of the drip edge, gable edge boards and fascia. They are estimated from photos, not measured.
- Lantz's own peak heights, and every italic value above.
- Garage walls are 7'4" by default, confirmed by Green Acres in December 2026. The Classic Garage is the exception at 6'4", checked on a 12 ft wide one. Garages and sheds of the same style have different walls.
- Classic Garage door size to confirm. The Designer lets a garage door as short as 6'6" fit there, the size the catalog lists for the Cape Cod Garage with 6'4" walls.
- Garage peaks to confirm: Classic Garage (planner 131, not in the catalog; walls and roof work out to about 136), and Cape Cod and Dutch Barn garages (planner 129, the catalog peak with 6'4" walls; up to 12 in more with 7'4" walls).
- The catalog's walls and pitches differ from Lantz 2026 (6'4" against 6'6"; Cape Cod 7/12 against 6/12; Classic 9/12 against 8/12, with 5'9" walls at 12 wide). Lantz is kept.

The Dutch Barn, Mini Barn and Double-Wide roof shapes had no source. They now match the catalog.

To compare drawn sheds with the planner's figures, open **Real shapes** on Load Review. That replaces the old `compare_shed_geometry` command.

## Not certified

Geometry does not establish transport height, route clearance, securement, axle loading or roof protection. `docs/shed-loading-policy.md` is still a draft and is only used for suggestions.

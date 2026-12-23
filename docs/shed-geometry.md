# Shared shed geometry

Issue #684, Phase 1. `inventory/shed_geometry.py` is one physical description of a shed that does not need a browser. **It does not change any load decision yet.** The Load Review heights, eaves, clamps and warnings are exactly as before.

## Contract, version 1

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

The trailer conversion needs to know which gable faces the hitch. CrossCut does not record that, so the caller must supply it.

`as_dict()` returns `version`, `source`, `length`, `width`, `floor_height`, `walls`, `roof` (surface, ridges, pitches, overhang at each edge, material), `protrusions`, `openings`, `unplaced`, `interior`, `bounds`, `kit` and `missing`.

## Where each value comes from

| Basis | Meaning |
| --- | --- |
| `measured` | Entered for this serial number |
| `catalog` | Published size |
| `calculated` | Worked out from other values |
| `estimate` | The Designer's drawing value. No one has confirmed it. |
| `unknown` | Not recorded. Also listed in `missing`. |

An entered overall height always replaces the calculated one. Roof thickness, overhangs, floor depth, cupola and ridge-vent heights are estimates. Door swing, dormer size, packed kit height and which gable faces the hitch are unknown. No tolerances are recorded because none have been supplied.

## Audit: where sizes live today

| Fact | Designer | Load planner | Floorplan and buildsheet |
| --- | --- | --- | --- |
| Wall height | `settings.js`, by style | Not used | Not used |
| Overall height | From the roof shape | `ShedHeightProfile` by style (optional width) plus add-ons | Not used |
| Eaves | 6 in along the slope on every shed; Quaker front 15 in | 7 in per end on Deluxe, **0 on Signature** | Not used |
| Cupola | About 36 in (medium) or 43 in (large) above the ridge | 6 in by default | Not used |
| Wall raise | 6, 12, 18 or 24 in | From the option or notes; 12 in default | Not used |
| Opening widths | `openings.js` | Not used | `buildsheet_floorplan.OPENING_WIDTHS` |

The roof shapes exist twice until the Designer reads this contract (Phase 2). `e2e_tests/test_shed_geometry_parity.py` compares them for every style, several widths, a wall raise, vents and a cupola, and fails if length, width or height differ by more than about 1½ in.

## Differences to settle before Phase 3

With CrossCut's built-in height profiles, one height covers every width of a style. The drawn shed gets taller as it gets wider. Heights in inches, planner / geometry:

| Style | 8 wide | 10 wide | 12 wide |
| --- | --- | --- | --- |
| Dutch Barn | 126 / 125 | 126 / 134 | 126 / 143 |
| Dutch Barn Garage | 129 / 143 | 129 / 152 | 129 / 161 |
| Classic Garage | 131 / 140 | 131 / 148 | 131 / 156 |
| Quaker | 130 / 118 | 130 / 125 | 130 / 132 |
| Studio | 120 / 109 | 120 / 115 | 120 / 121 |

Neither column is a measurement. Height profiles edited on the live server will differ. To compare the real inventory (read-only):

```
python greenacres/manage.py compare_shed_geometry --over 6 > heights.csv
```

Next: measure one or two sheds of each common style and width, enter those heights, and correct whichever source is wrong.

## Not certified

Geometry does not establish transport height, route clearance, securement, axle loading or roof protection. `docs/shed-loading-policy.md` is still a draft and is not applied automatically.

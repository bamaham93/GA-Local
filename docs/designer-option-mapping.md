# Designer to Shed Options catalog

Both Designer create and update, CrossCut import, and the buildsheet floorplan
use `inventory/designer_option_mapping.py`. They resolve a feature to an actual
ShedOption record, not a hard-coded database ID. The December 19, 2026 inventory
catalog screenshots and the existing buildsheet EBMS mappings are the source
for the initial mapping.

In Django admin > Inventory > Shed options, **Designer feature** reports the
resolved mapping and whether it came from the EBMS code, known name, or a manual
mapping. Verified EBMS codes are authoritative and remain stable when display
names change. Explicit mappings are used for products without a recognized code;
exact name aliases are only a fallback for legacy uncoded records. Equally ranked
duplicate matches are errors; the Designer never guesses. Admin prevents newly
introduced duplicate codes, while allowing existing duplicates to be reviewed.
Unmapped inventory-only products
remain attached on Designer updates.

- Standard painted doors: SPOD3, SPODD5, SPODD6, and SPOD8 or SPODD8 for the 8' double
  door (wood only; a Deluxe shed uses it too unless an option is mapped to the Deluxe one); Deluxe wood doors: SONED3,
  SODDD5, SONEDDD6.
- Pre-hung fiberglass doors without glass: SOD36X76 (36×76), SOD5 (60×76),
  SOD6 (72×80). EBMS says SOD36X76 and SOD5 need walls raised 6" to fit in a
  side wall, or a dormer. The Designer asks for a 7' side wall and skips that
  for a door under the front dormer. A door already recorded in CrossCut stays
  on its wall with a reminder to check the raise.
- Windows: SOW1827, SOW2436, SOW3036, SOW2447. The catalog also includes
  "Window: 24x26" with SOW2436, confirmed to be a typo. Migration 0097
  consolidates it into "Window: 24x36", preserving shed quantities and floorplan
  placements. Incompatible per-shed metadata is retained on an uncoded, unmapped
  legacy record and logged for review rather than discarded.
- Per-window trim: SPOWT (Miratec) only when trim is added to a window that has
  none by default, currently the Mini Barn. Other Signature styles include
  standard window trim and Deluxe sheds include New England window trim, so the
  Designer adds no trim option to them. A Designer update removes an SPOWT row
  from a shed whose style includes trim. SONEDWT is
  for New England trim on a Signature shed; it is added in CrossCut, and a
  Designer update keeps it. Shutters: SOVS (one pair per selected window).
- Custom swatch colors: saved to CrossCut as Custom. The exact shade is kept in
  the saved Designer configuration and is reused while CrossCut still says Custom.
- Treated floor: SOTF, not SOPT. Loft selection now requires one of SOL4,
  SOR4S, SOL6, SOL6-2X4; workbench: SOWB2.
- Fixed wall raises: SORW6/12/18/24. Do not infer an inch amount from a
  generic, model-dependent raise code. Vent/cupola/siding/roof settings
  use their specific catalog codes. Gable vents (SPOGV, SVOGV, SODGV, SOGV)
  are individual units; selecting a vent type places two vents, so create/update
  uses quantity two. Layout-only saves do not modify existing quantities.
- The migration seeds missing garage-door features, fiberglass door variants,
  porch and copper cupola roof with blank EBMS codes and exact mappings.
  These are legitimate CrossCut products awaiting their real manufacturer/EBMS
  codes; the migration does not invent codes, pricing, or availability.
- The migration corrects the reported malformed 14-foot partition code to
  SOP14 only when the old exact value exists and no other record uses SOP14.

Review the uncoded options against the vendor's price list before pricing or
sending orders where EBMS codes are required. Existing unrelated products and assignments are not rewritten. Migration 0098
corrects the other code errors confirmed by Green Acres: 6-foot loft SOL6,
6-foot loft with 2×4 joists SOL6-2X4, 6-foot ramp SOR6, and Country Dormer SOCD.
The 5-foot ramp remains SOR5 and Transom Dormer remains SOTD. These corrections
preserve option and assignment IDs and skip any unexpected occupied destination
code for manual review.

## Green Acres and Lantz catalog review, December 2026

Use Shed.Style for the 14 public names and preserve its stored values.
The photos under static/shed_designer/styles are reduced WebP copies from the
supplied catalogs. They illustrate the styles and may show paid upgrades.

| Green Acres name | Photo source, PDF page | Model rule |
| --- | --- | --- |
| A-Frame / Garage | Marietta 2024, 7 / 15 | 5/12 |
| Cape Cod / Garage | Marietta 2024, 8 / 16 | 6/12 |
| Classic / Garage | Lantz 2026, 16 / 29 | 8/12 |
| Provincial | Marietta 2024, 10 | Lantz Villa, hip, 6/12 |
| Monterey | Lantz 2026, 19 | 78″ front, 93″ rear, 6/12 |
| Quaker | Lantz 2026, 21 | 84″ front, 72″ rear, 7/12 and front overhang |
| Dutch Barn / Garage | Lantz 2026, 23 / Marietta 2024, 17 | Colonial Dutch, high gambrel |
| Mini Barn | Marietta 2024, 14 | Green Acres 48″ walls and gable-only openings |
| Double-Wide Garage | Marietta 2024, 18 | 20×20 and 24×20 through 24×36 in 2′ steps |
| Studio | Lantz 2026, 11 | Rear wall 72″. Front rises 3″ per foot of width. |

The current wall and pitch references are Lantz p. 3 and Green Acres
confirmation. The Studio's quoted 106″ front is not fixed across widths.
Browser and shared wall settings can override built-in defaults. The 78″
standard wall does not override the existing garage minimum. The older
Marietta PDF lists a 20×20 on p. 18 and Lantz shows one on p. 31. Both
single and double garages use the existing CrossCut 9×7 overhead door.
The historical 8×6′6″ door is not a separate mapped product. Single garages
start at 12×16. Keep 14′ widths out of new selections, preserving historical
inventory values. Migration 0100 adds the missing 22′ and 26′ lengths.

New designs start with 18×27 windows. Existing generic window identifiers
still mean 24×36. The 18×36 choice requires an unambiguous SOW1836 or
equivalent mapping. Vinyl uses the vinyl color list on both trim levels
and maps lap siding to SVOLS. Painted LP lap remains Deluxe-only (SVOLP).

### Dormers

Lantz p. 33 supplies the five reference photos and standard combinations.
Garage variants follow the corresponding roof family, with the Cape Cod
garage and double-wide examples on pp. 28 and 31. Page 9 labels the
five-window example over a glazed garage door Urban. It has no confirmed
Green Acres product code and no separate entry on p. 33.

| Designer option | EBMS | Eligible families |
| --- | --- | --- |
| Transom (Lantz Shed Dormer) | SOTD | Cape Cod, Classic, Monterey, Dutch Barn, Double-Wide Garage |
| Country | SOCD | Cape Cod, Classic, Monterey |
| Country with Doors | SOCDD | Cape Cod, Classic, Monterey |
| Frontier | SOFD | Classic shed |
| Reverse Gable | SOD | Cape Cod, Classic, Monterey |

Change DORMERS_REQUIRE_DELUXE in inventory/designer_option_mapping.py
to False to remove the trim requirement for both display and validation.
The public menu publishes only uniquely resolved products. Migration 0101
adds missing products for the five confirmed dormers, fills
blank codes for clear matches, and logs conflicts for review. Existing
Transom and Country identities come from the store catalog and 0098.

The model shows a single centered front roof feature. Select wall doors
and windows separately. Roof glass is part of the dormer and never becomes
a separate window assignment. Review door and window placement before
ordering. A full update protects existing multi-dormer orders from being
collapsed to one. The preview is for sales use and does not determine
shipping clearances.

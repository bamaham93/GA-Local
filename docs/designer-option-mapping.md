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

- Standard painted doors: SPOD3, SPODD5, SPODD6; Deluxe wood doors: SONED3,
  SODDD5, SONEDDD6.
- Windows: SOW1827, SOW2436, SOW3036, SOW2447. The catalog also includes
  "Window: 24x26" with SOW2436, confirmed to be a typo. Migration 0097
  consolidates it into "Window: 24x36", preserving shed quantities and floorplan
  placements. Incompatible per-shed metadata is retained on an uncoded, unmapped
  legacy record and logged for review rather than discarded.
- Per-window trim: SPOWT (Signature/Miratec), SONEDWT (Deluxe); shutters:
  SOVS (one pair per selected window).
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

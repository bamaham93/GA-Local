# Designer to Shed Options catalog

Both Designer create and update, CrossCut import, and the buildsheet floorplan
use `inventory/designer_option_mapping.py`. They resolve a feature to an actual
ShedOption record, not a hard-coded database ID. The December 19, 2026 inventory
catalog screenshots and the existing buildsheet EBMS mappings are the source
for the initial mapping.

In Django admin > Inventory > Shed options, **Designer feature** reports the
resolved mapping and whether it came from the EBMS code, known name, or a manual
mapping. Open an option to set **Designer mapping** explicitly if a catalog
product is renamed, added, or needs correction. An explicit mapping takes
precedence over automatic code/name matching. "Not a Designer feature" disables
automatic mapping without deleting the option. Equally ranked duplicate matches
are errors; the Designer never guesses. Unmapped inventory-only products
remain attached on Designer updates.

- Standard painted doors: SPOD3, SPODD5, SPODD6; Deluxe wood doors: SONED3,
  SODDD5, SONEDDD6.
- Windows: SOW1827, SOW2436, SOW3036, SOW2447. The catalog also includes
  "Window: 24x26" with SOW2436. That distinct size is deliberately excluded;
  it must not be substituted for the Designer's 24x36 window.
- Per-window trim: SPOWT (Signature/Miratec), SONEDWT (Deluxe); shutters:
  SOVS (one pair per selected window).
- Treated floor: SOTF, not SOPT. Loft selection now requires one of SOL4,
  SOR4S, SOR6, SOR6-2X4; workbench: SOWB2.
- Fixed wall raises: SORW6/12/18/24. Do not infer an inch amount from a
  generic, model-dependent raise code. Vent/cupola/siding/roof settings
  use their specific catalog codes.
- The migration seeds missing garage-door features, fiberglass door variants,
  porch and copper cupola roof with blank EBMS codes and exact mappings.
  These are legitimate CrossCut products awaiting their real manufacturer/EBMS
  codes; the migration does not invent codes, pricing, or availability.
- The migration corrects the reported malformed 14-foot partition code to
  SOP14 only when the old exact value exists and no other record uses SOP14.

Review the uncoded options against the vendor's price list before pricing or
sending orders where EBMS codes are required. Existing records, assignments,
notes, and codes other than the specific partition correction are not rewritten.

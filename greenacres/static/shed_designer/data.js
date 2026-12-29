// Catalogue of choices shown in the side panel.
import { roofOf, isGarageStyle } from './geometry.js';

// Roof shapes, garage styles and wall heights are in geometry-spec.js. Garage styles start with a garage door on the left gable.
// wide: offered in double-wide sizes.
// lowGarageDoor: walls are low enough that the garage door may be 6'6" instead of 7' (see minGarageHeight in openings.js).
// windowTrimDefault: false when windows have no trim unless it is added as an option (see STYLES_WITHOUT_WINDOW_TRIM in designer_option_mapping.py).
// doorsOnAnyWall: standard doors are made to fit under this style's lowest wall (see minDoorHeight in openings.js).

const std = (id, name, extra = {}) => ({ id, name, profile: roofOf(id), ...(isGarageStyle(id) && { garage: true }), ...extra });

// The style line-up (one list, no categories).
// Provincial = Cape Cod with a four-sided hip roof. Quaker = 7' front / 6' back wall with a deep front overhang.
// Lantz 2026, p. 3. Provincial and Dutch Barn retain the Green Acres names.
export const STYLES = [
  std('monterey', 'Monterey', { minWidth: 8, doorsOnAnyWall: true }), // starts at 8x8
  std('cape-cod', 'Cape Cod'),
  std('a-frame', 'A-Frame'),
  std('classic', 'Classic'),
  std('provincial', 'Provincial', { minWidth: 8, minLength: 10 }),        // Signature or Deluxe, from 8x10 up
  std('quaker', 'Quaker', { doorsOnAnyWall: true }),
  std('dutch-barn', 'Dutch Barn'),
  std('mini-barn', 'Mini Barn', { maxLength: 20, nedUnavailable: true, sideOpenings: false, windowTrimDefault: false }), // up to 12x20
  std('a-frame-garage', 'A-Frame Garage', { minWidth: 12, minLength: 16 }),
  std('cape-cod-garage', 'Cape Cod Garage', { minWidth: 12, minLength: 16 }),
  std('dutch-barn-garage', 'Dutch Barn Garage', { minWidth: 12, minLength: 16 }),
  std('double-wide-garage', 'Double-Wide Garage', { wide: true,
    sizes: [[20, 20], ...Array.from({ length: 9 }, (_, i) => [24, 20 + 2 * i])] }),
  std('classic-garage', 'Classic Garage', { lowGarageDoor: true, doorsOnAnyWall: true, minWidth: 12, minLength: 16 }),
  std('studio', 'Studio', { doorsOnAnyWall: true }),
];
export const DEFAULT_STYLE = 'a-frame';

// Kept as a single group so the rest of the app can treat styles the same way as before.
export const CATEGORIES = [{ id: 'all', name: 'Styles', styles: STYLES }];

export const SIDING = [
  { id: 'panel', name: 'Smooth Panel', swatch: 'repeating-linear-gradient(90deg,#8a909a 0 9px,#737984 9px 10px)' },
  { id: 'batten', name: 'Board & Batten', swatch: 'repeating-linear-gradient(90deg,#868c96 0 13px,#9aa0aa 13px 17px,#6f757f 17px 18px)' },
  // Painted LP lap requires Deluxe. Vinyl lap is available with either trim.
  { id: 'lap', name: 'Lap Siding', nedOnly: true, swatch: 'repeating-linear-gradient(180deg,#e6e0d2 0 9px,#c9c1ae 9px 10px)' },
];

// Trim level is chosen separately from the style.
// Signature: slim corner and rake trim, X-braced doors.
// New England Deluxe (per the original New England Cape): wide corner boards, rake and fascia,
// flat-cased windows with 2x4 panes and no shutters, plain trim-coloured board doors (no hinges shown).
export const TRIM_LEVELS = [
  { id: 'signature', name: 'Signature' },
  { id: 'newengland', name: 'New England Deluxe' },
];

export const PORCH = [
  { id: false, name: 'No Porch' },
  { id: true, name: 'Front Porch (Composite)' },
];

// Wall raise (inches) added on top of the style's wall height from the wall height settings.
// When each raise is allowed will be decided later; for now every style offers all of them.
export const WALL_RAISES = [
  { id: 0, name: 'No Raise' },
  { id: 6, name: '6" Wall Raise' },
  { id: 12, name: '12" Wall Raise' },
  { id: 18, name: '18" Wall Raise' },
  { id: 24, name: '24" Wall Raise' },
];

export const ROOFS = [
  { id: 'shingles', name: 'Architectural Shingles', swatch: 'repeating-linear-gradient(180deg,#3d4148 0 7px,#2a2d32 7px 8px)' },
  { id: 'metal', name: 'Metal', swatch: 'repeating-linear-gradient(90deg,#5b6068 0 10px,#454950 10px 12px)' },
];

// Walls are always 2x4 framed (2x6 isn't offered), so there's no framing choice.

/* ---------- Venting (from the Venting Options sheet) ---------- */
// Gable vents go high on both gable ends (not on hip roofs, which have no gables).
export const GABLE_VENTS = [
  { id: 'none', name: 'No Gable Vents' },
  { id: 'painted', name: 'Gable Vent (Painted Shed)' },
  { id: 'vinyl', name: 'Gable Vent (Vinyl Shed)' },
  { id: 'deluxe', name: 'Deluxe Gable Vent' },
  { id: 'garden', name: 'Garden Vent' },
];
export const CUPOLAS = [
  { id: 'none', name: 'No Cupola' },
  { id: 'medium', name: 'Medium Cupola (21")', size: 21 / 12 },
  { id: 'large', name: 'Large Cupola (25")', size: 25 / 12 },
];

/* ---------- Sizes ----------
 * Standard line-up (A-Frame and every style without its own rule):
 *   6 wide: 6–10 long, 8 wide: 8–16, 10 wide: 10–24, 12 wide: 12–36.
 *   Lengths go up in 2' steps through 20', then 4' steps (24, 28, 32, 36), plus a 12x30.
 * Per style (in STYLES): minWidth / minLength / maxLength trim the standard list; `sizes` replaces it. */
const MAX_LENGTH = { 6: 10, 8: 16, 10: 24, 12: 36 };
const EXTRA_SIZES = [[12, 30]];
export const STANDARD_SIZES = (() => {
  const out = [];
  for (const [w, max] of Object.entries(MAX_LENGTH)) {
    for (let l = +w; l <= max; l += l < 20 ? 2 : 4) out.push([+w, l]);
  }
  out.push(...EXTRA_SIZES);
  return out.sort((a, b) => a[0] - b[0] || a[1] - b[1]);
})();

/** Sizes [width, length] offered for a style. */
export function sizesFor(style) {
  if (style.sizes) return style.sizes;
  return STANDARD_SIZES.filter(([w, l]) =>
    (!style.minWidth || w >= style.minWidth) &&
    (!style.minLength || l >= style.minLength) &&
    (!style.maxLength || l <= style.maxLength));
}

// Colours live in colors.js (built-in list) and can be edited with the Manage Colors window.
// Door colour also offers 'Standard': siding colour on Signature trim, trim colour on New England Deluxe.

// Door and window sizes live in openings.js.

export const INTERIOR = [
  // Legacy saved designs keep their generic choice until a real variant is selected.
  { id: 'loft', name: 'Storage Loft (choose a variant)', legacy: true },
  { id: 'loft4', name: '4′ Loft' },
  { id: 'loft4_2x6', name: '4′ Loft — 2×6 Joists' },
  { id: 'loft6', name: '6′ Wide Loft' },
  { id: 'loft6_2x4', name: '6′ Wide Loft — 2×4 Joists' },
  { id: 'workbench', name: 'Workbench' },
];

export const FLOORING = [
  { id: 'standard', name: 'Standard Plywood' },
  { id: 'treated', name: 'Pressure-Treated Plywood' },
];

/* ---------- Garage doors (from the Garage Doors sheet) ---------- */
// Sizes: only 9' x 7' for now; more sizes to come.
export const GARAGE_STYLES = [
  { id: 'standard', name: 'Standard' },
  { id: 'homestead', name: 'Homestead' },
];
export const GARAGE_PANELS = [
  { id: 'sp', name: 'Short Panel' },
  { id: 'lp', name: 'Long Panel' },
];
// Homestead window options; `panels` = which panel layouts each comes in
export const GARAGE_WINDOWS = [
  { id: 'none', name: 'No Windows', panels: ['lp', 'sp'] },
  { id: 'plain', name: 'Plain Glass', panels: ['lp', 'sp'] },
  { id: 'cascade', name: 'Cascade', panels: ['lp', 'sp'] },
  { id: 'colonial', name: 'Colonial', panels: ['lp', 'sp'] },
  { id: 'sunburst', name: 'Sunburst', panels: ['lp', 'sp'] },
  { id: 'waterton', name: 'Waterton', panels: ['lp', 'sp'] },
  { id: 'wyndbridge', name: 'Wyndbridge', panels: ['lp'] },
  { id: 'somerton', name: 'Somerton', panels: ['lp'] },
  { id: 'stockton', name: 'Stockton', panels: ['lp'] },
  { id: 'stockbridge', name: 'Stockbridge', panels: ['lp'] },
  { id: 'cathedral', name: 'Cathedral', panels: ['sp'] },
  { id: 'sherwood', name: 'Sherwood', panels: ['sp'] },
];
export const GARAGE_COLORS = [
  { id: 'white', name: 'White', hex: '#f1f1ee', tier: 'Standard' },
  { id: 'almond', name: 'Almond', hex: '#d9d1b8', tier: 'Standard' },
  { id: 'brown', name: 'Brown', hex: '#463d36', tier: 'Standard' },
  { id: 'sandstone', name: 'Sandstone', hex: '#c9c1b0', tier: 'Standard' },
  { id: 'barnred', name: 'Barn Red', hex: '#6e1f22', tier: 'Standard' },
  { id: 'black', name: 'Black', hex: '#1c1d20', tier: 'Premium' },
  { id: 'darkgray', name: 'Dark Gray', hex: '#6b6a70', tier: 'Premium' },
  { id: 'lightgray', name: 'Light Gray', hex: '#d3d4d6', tier: 'Premium' },
  { id: 'green', name: 'Green', hex: '#173f36', tier: 'Premium' },
];

// Doors and windows placed on each wall.
// Each wall holds a list of { type, x } where x is the centre in feet from the middle of the wall,
// measured left (-) to right (+) as seen from outside that wall.

import { OPENING_SIZE, PREHUNG_HEIGHT } from './geometry.js';
import { openingRules } from './settings.js';

// Windows offered (kind, w and h in feet come from geometry-spec.js). Double-hung: each sash is `cols` x `rows` panes.
// The 24x47 is a 24x36 with an 11" transom above it.
export const OPENING_TYPES = {
  win18x27: { ...OPENING_SIZE.win18x27, name: '18" × 27" Window', short: 'Window 18×27', cols: 2, rows: 2 },
  win18x36: { ...OPENING_SIZE.win18x36, name: '18" × 36" Window', short: 'Window 18×36', cols: 2, rows: 2 },
  win24x36: { ...OPENING_SIZE.win24x36, name: '24" × 36" Window', short: 'Window 24×36', cols: 2, rows: 2 },
  win30x36: { ...OPENING_SIZE.win30x36, name: '30" × 36" Window', short: 'Window 30×36', cols: 3, rows: 2 },
  win24x47: { ...OPENING_SIZE.win24x47, name: '24" × 47" Window (with transom)', short: 'Window 24×47', cols: 2, rows: 2, transom: 11 / 12 },
  // Door widths are the opening; the trim sits outside it
  single: { ...OPENING_SIZE.single, name: 'Single Door', short: 'Single Door', leaves: 1 },
  double5: { ...OPENING_SIZE.double5, name: "5' Double Door", short: "5' Double Door", leaves: 2 },
  double6: { ...OPENING_SIZE.double6, name: "6' Double Door", short: "6' Double Door", leaves: 2 },
  double8: { ...OPENING_SIZE.double8, name: "8' Double Door", short: "8' Double Door", leaves: 2, woodOnly: true },
  garage: { ...OPENING_SIZE.garage, name: 'Garage Door', short: 'Garage Door' },
};
export const DEFAULT_WINDOW = 'win18x27';
export const isWindow = (type) => OPENING_TYPES[type]?.kind === 'window';

/** Each shutter is half the window's width, set just outside the window trim. */
export const shutterWidth = (spec) => spec.w * 0.5;
export const hasShutters = (spec, shutters) => shutters && spec.kind === 'window';
export const windowHasShutters = (o, fallback = false) => hasShutters(OPENING_TYPES[o.type], o.shutters ?? fallback);
export const windowHasTrim = (o, fallback = true) => OPENING_TYPES[o.type]?.kind === 'window' && (o.windowTrim ?? fallback);

/** Windows from older saved designs ('window' was a single 24x36) */
export const migrateType = (type) => (type === 'window' ? 'win24x36' : type === 'double' ? 'double5' : type);


/* ---------- Door options (per door) ----------
 * finish: the standard wood shed door, or fiberglass.
 * Fiberglass doors come in several glass ("lite") designs and as a slab (fits the standard opening)
 * or pre-hung in a frame with fixed finished sizes. */
export const DOOR_FINISHES = [
  { id: 'wood', name: 'Wood' },
  { id: 'fiberglass', name: 'Fiberglass' },
];
/** Materials a door comes in. The 8' double is only made as a wood door. */
export const finishOptions = (type) => DOOR_FINISHES.filter((f) => f.id === 'wood' || !OPENING_TYPES[type]?.woodOnly);
export const DOOR_LITES = [
  { id: 'standard', name: 'Standard (6-panel)' },
  { id: '4lite', name: '4-Lite' },
  { id: '6lite', name: '6-Lite' },
  { id: '9lite', name: '9-Lite' },
  { id: '11lite', name: '11-Lite' },
  { id: '15lite', name: '15-Lite', only: ['single', 'double6'] },
];
const HANG = {
  slab: { name: 'Slab', h: null },
  ph76: { name: 'Pre-hung 36" × 76"', h: PREHUNG_HEIGHT.ph76 },
  ph80: { name: 'Pre-hung 36" × 80"', h: PREHUNG_HEIGHT.ph80 },
};
/** Install options per door size: pre-hung singles are 36x76 or 36x80, 5' doubles 60x76, 6' doubles 72x80.
 * The 5' pre-hung (EBMS SOD5) is only sold without glass. */
export function hangOptions(type, lite = 'standard') {
  if (type === 'double5' && lite === 'standard') return [{ id: 'slab', name: 'Slab' }, { id: 'ph76', name: 'Pre-hung 60" × 76"' }];
  if (type === 'single') return ['slab', 'ph76', 'ph80'].map((id) => ({ id, name: HANG[id].name }));
  if (type === 'double6') return [{ id: 'slab', name: 'Slab' }, { id: 'ph80', name: 'Pre-hung 72" × 80"' }];
  return [{ id: 'slab', name: 'Slab' }];
}
/** Fiberglass doors offered as their own "add" buttons. Glass design is picked on the door afterwards. */
export const FIBERGLASS_DOORS = [
  { id: 'fg-single', type: 'single', hung: 'slab', short: "3' Fiberglass" },
  { id: 'fg-double5', type: 'double5', hung: 'slab', short: "5' Fiberglass" },
  { id: 'fg-double6', type: 'double6', hung: 'slab', short: "6' Fiberglass" },
  { id: 'ph-single76', type: 'single', hung: 'ph76', short: '36×76 Pre-hung' },
  { id: 'ph-single80', type: 'single', hung: 'ph80', short: '36×80 Pre-hung' },
  { id: 'ph-double5', type: 'double5', hung: 'ph76', short: '60×76 Pre-hung' },
  { id: 'ph-double6', type: 'double6', hung: 'ph80', short: '72×80 Pre-hung' },
];
export const liteOptions = (type, hung = 'slab') => DOOR_LITES.filter((l) => (!l.only || l.only.includes(type))
  && (type !== 'double5' || hung !== 'ph76' || l.id === 'standard'));
export const isDoor = (type) => OPENING_TYPES[type]?.kind === 'door';
export const isPrehung = (o) => isDoor(o.type) && o.finish === 'fiberglass' && o.hung && o.hung !== 'slab';

/** Height of the door itself (feet): pre-hung finished size, otherwise the standard opening. */
export function doorHeight(o) {
  if (isPrehung(o)) return HANG[o.hung].h;
  return OPENING_TYPES[o.type].h;
}

/* EBMS SOD36X76 and SOD5, the 76" pre-hungs: "Must raise walls 6\" for this to fit in side wall, or have a
   dormer". That is a 7' wall: the standard 6'6" raised 6". */
const PREHUNG76_SIDE_WALL = 7;
// Half widths of the dormers drawn in shed.js, centered on the front wall
const dormerHalf = (dormer) => (dormer === 'reverse_gable' ? 2.7 : 4);

/** Wall height (feet) a pre-hung door needs. `head` is the clearance above it, `s` the design.
 * A door already recorded in CrossCut only has to fit, so it stays on the wall it was ordered for. */
export function prehungWallHeight(o, wall, s, head, recorded = false) {
  const height = doorHeight(o) + head;
  if (recorded || o.hung !== 'ph76' || !['front', 'back'].includes(wall)) return height;
  const underDormer = wall === 'front' && s.dormer && s.dormer !== 'none'
    && Math.abs(o.x) + OPENING_TYPES[o.type].w / 2 <= dormerHalf(s.dormer) + 1e-6;
  return underDormer ? 0 : Math.max(height, PREHUNG76_SIDE_WALL);
}

/* Signature and Deluxe wood doors are built for the shed, so they are made shorter to fit under a low wall.
   This is as short as the Designer goes without someone asking. */
const SHORTEST_WOOD_DOOR = 60 / 12;
/** Room a wood door leaves above it (feet): under the soffit of a Deluxe long wall, or under the top of any other wall. */
export const woodDoorRoom = (underSoffit) => (underSoffit ? 0.47 : 0.35);
export const isWoodDoor = (o) => isDoor(o.type) && o.finish !== 'fiberglass';

/** Shortest a door can be on a wall (feet). Fiberglass doors, slab or pre-hung, come in fixed sizes and can't be
 * cut down. One already recorded in CrossCut stays on the wall it was ordered for. */
export function minDoorHeight(o, style, recorded = false) {
  if (isPrehung(o)) return doorHeight(o);
  if (style.id === 'mini-barn') return 4.5; // follows the gable cut, as in the standard Mini Barn model
  return isWoodDoor(o) || recorded ? SHORTEST_WOOD_DOOR : doorHeight(o);
}

/** Garage door height (feet) a wall has to clear. The Classic Garage isn't in the catalog; 6'6" is the door the catalog lists for the Cape Cod Garage with the same 6'4" walls. */
export const minGarageHeight = (style) => (style.lowGarageDoor ? 6.5 : OPENING_TYPES.garage.h);

/** Fill in / correct a door's options for its size. */
export function normalizeDoor(o) {
  if (!isDoor(o.type)) return o;
  const d = { finish: 'wood', lite: 'standard', hung: 'slab', ...o };
  if (!finishOptions(d.type).some((f) => f.id === d.finish)) Object.assign(d, { finish: 'wood', lite: 'standard', hung: 'slab' });
  if (!liteOptions(d.type).some((l) => l.id === d.lite)) d.lite = 'standard';
  if (!hangOptions(d.type, d.lite).some((h) => h.id === d.hung)) d.hung = 'slab';
  return d;
}

/** Short description of a door's options, e.g. "Fiberglass 6-Lite, pre-hung 36" × 80"". */
export function doorDetails(o) {
  if (!isDoor(o.type) || o.finish !== 'fiberglass') return '';
  const lite = (DOOR_LITES.find((l) => l.id === o.lite) || DOOR_LITES[0]).name;
  const hang = (hangOptions(o.type).find((h) => h.id === o.hung) || { name: 'Slab' }).name;
  return `Fiberglass ${lite}, ${hang.charAt(0).toLowerCase() + hang.slice(1)}`;
}

/* Clearance a door needs above it (feet): just the head trim on Signature walls; on New England
   Deluxe long walls the door also has to sit under the soffit. */
export const DOOR_HEAD_ROOM = { signature: 0.12, newengland: 0.47 };

export const WALLS = [
  { id: 'front', name: 'Front Wall' },
  { id: 'back', name: 'Back Wall' },
  { id: 'left', name: 'Left Gable' },
  { id: 'right', name: 'Right Gable' },
];

export const wallLength = (wall, L, W) => (wall === 'front' || wall === 'back' ? L : W);

export function openingWidth(o, wallLen, shutters, tight = false) {
  const spec = OPENING_TYPES[o.type], rules = openingRules(tight);
  if (!spec) return NaN;
  let w = spec.w;
  if (spec.kind === 'window') w += rules.windowSill / 12;
  if (spec.kind === 'door') w += 2 * rules.doorTrim / 12;
  if (windowHasTrim(o)) w += rules.windowTrim / 12;
  if (windowHasShutters(o, shutters)) w += 2 * spec.w * rules.shutterScale / 100;
  return w;
}

export function fits(list, cand, wallLen, shutters, ignore = -1, tight = false) {
  if (!OPENING_TYPES[cand.type] || !Number.isFinite(cand.x) || !Number.isFinite(wallLen) || wallLen <= 0) return false;
  if (cand.type === 'garage' && wallLen < 11) return false;
  const rules = openingRules(tight);
  const half = openingWidth(cand, wallLen, shutters, tight) / 2;
  const edge = wallLen / 2 - rules.edge / 12;
  if (cand.x - half < -edge - 1e-6 || cand.x + half > edge + 1e-6) return false;
  return list.every((o, i) => i === ignore || Math.abs(o.x - cand.x) >= half + openingWidth(o, wallLen, shutters, tight) / 2 + rules.gap / 12 - 1e-6);
}

/** Exact boundaries of every feasible interval; never quantize a valid position. */
export function placementCandidates(list, type, wallLen, shutters, near = 0, tight = false) {
  const opening = typeof type === 'string' ? { type } : type;
  const rules = openingRules(tight), half = openingWidth(opening, wallLen, shutters, tight) / 2;
  const limit = wallLen / 2 - rules.edge / 12 - half;
  if (!Number.isFinite(limit) || limit < -1e-6 || !Number.isFinite(near)) return [];
  const candidates = [Math.max(-limit, Math.min(limit, near)), -limit, limit];
  for (const o of list) {
    const clearance = half + openingWidth(o, wallLen, shutters, tight) / 2 + rules.gap / 12;
    candidates.push(o.x - clearance, o.x + clearance);
  }
  return [...new Set(candidates)].filter(x => fits(list, { ...opening, x }, wallLen, shutters, -1, tight))
    .sort((a, b) => Math.abs(a - near) - Math.abs(b - near) || b - a);
}

/** Nearest feasible point, including sub-inch gaps, or null when the wall is full. */
export function findSpot(list, type, wallLen, shutters, near = 0, tight = false) {
  return placementCandidates(list, type, wallLen, shutters, near, tight)[0] ?? null;
}

/** Re-check a resize without discarding features. The caller must reject a failed resize. */
export function fitWalls(walls, L, W, shutters, tightWalls = []) {
  let dropped = 0;
  const out = {};
  for (const { id } of WALLS) {
    const len = wallLength(id, L, W), tight = tightWalls.includes(id);
    const kept = [];
    for (const o of walls[id] || []) {
      if (fits(kept, o, len, shutters, -1, tight)) { kept.push({ ...o }); continue; }
      const x = findSpot(kept, o, len, shutters, o.x, tight);
      if (x === null) { dropped++; kept.push({ ...o }); } else kept.push({ ...o, x });
    }
    out[id] = kept;
  }
  return { walls: out, dropped };
}

/** The starting layout: double door and two windows on the front (or a garage door on the left gable). */
export function defaultWalls(L, W, garage, shutters = true, windowTrim = true) {
  const walls = { front: [], back: [], left: [], right: [] };
  if (garage) {
    walls.left = W >= 20 ? [-W / 4, W / 4].map(x => ({ type: 'garage', x })) : [{ type: 'garage', x: 0 }];
    walls.front.push(normalizeDoor({ type: 'single', x: L / 2 - 2.5 }));
  } else {
    walls.front.push(normalizeDoor({ type: W <= 6 ? 'single' : W >= 12 ? 'double6' : 'double5', x: 0 }));
  }
  const door = walls.front[0];
  const doorHalf = openingWidth(door, L, shutters) / 2 + 0.6;
  const leftSpan = [-L / 2 + 1.8, door.x - doorHalf - 1.3];
  const rightSpan = [door.x + doorHalf + 1.3, L / 2 - 1.8];
  const targetCount = garage && W >= 20 ? 3 : W <= 6 ? 1 : 2;
  for (const [a, b, side] of [[...leftSpan, -1], [...rightSpan, 1]]) {
    if (walls.front.filter(o => isWindow(o.type)).length >= targetCount) break;
    const target = Math.round((a + (b - a) * 0.45) * 2) / 2;
    // nearest free spot to the target that stays on this side of the door
    const windowOptions = { type: DEFAULT_WINDOW, windowTrim, shutters };
    const x = findSpot(walls.front, windowOptions, L, shutters, target);
    if (x !== null && Math.sign(x - door.x) === side) walls.front.push({ ...windowOptions, x });
  }
  const window = { type: DEFAULT_WINDOW, windowTrim, shutters };
  for (const wall of ['right', 'back', 'left']) {
    if (Object.values(walls).flat().filter(o => isWindow(o.type)).length >= targetCount) break;
    const x = findSpot(walls[wall], window, wallLength(wall, L, W), shutters);
    if (x !== null) walls[wall].push({ ...window, x });
  }
  return walls;
}

/** Standard Mini Barn layout: door on the left gable, 18x27 window on the right. */
export function miniBarnDefaultWalls(width) {
  const door = width <= 8 ? 'single' : width <= 10 ? 'double5' : 'double6';
  return {
    front: [], back: [],
    left: [normalizeDoor({ type: door, x: 0 })],
    right: [{ type: 'win18x27', x: 0, windowTrim: false, shutters: false }],
  };
}

/** Apply the new standard Mini Barn layout while keeping valid customer door selections. */
export function miniBarnWallsForSize(width, currentWalls) {
  const walls = miniBarnDefaultWalls(width);
  const currentDoor = (currentWalls?.left || []).find((opening) =>
    isDoor(opening.type) && opening.x === 0);
  if (currentDoor) {
    walls.left[0] = normalizeDoor({
      ...walls.left[0],
      finish: currentDoor.finish,
      lite: currentDoor.lite,
      hung: currentDoor.hung,
    });
  }
  const currentWindow = (currentWalls?.right || []).find((opening) =>
    opening.type === 'win18x27' && opening.x === 0);
  if (currentWindow) {
    walls.right[0] = {
      ...walls.right[0],
      windowTrim: currentWindow.windowTrim ?? false,
      shutters: currentWindow.shutters ?? false,
    };
  }
  return walls;
}

export function isMiniBarnDefaultWalls(walls, width) {
  const expected = miniBarnDefaultWalls(width);
  return WALLS.every(({ id }) => {
    const actual = walls?.[id] || [];
    return actual.length === expected[id].length && actual.every((opening, i) =>
      opening.type === expected[id][i].type && opening.x === expected[id][i].x);
  });
}

export const hasGarage = (walls) => Object.values(walls || {}).some((list) => list.some((o) => o.type === 'garage'));

export function positionText(x) {
  const r = Math.round(Math.abs(x) * 1200) / 1200;
  if (r === 0) return 'Centered';
  const ft = Math.floor(r), inch = Math.round((r - ft) * 1200) / 100;
  return `${ft}'${inch ? ` ${inch}"` : ''} ${x < 0 ? 'left' : 'right'} of center`;
}

// Doors and windows placed on each wall.
// Each wall holds a list of { type, x } where x is the centre in feet from the middle of the wall,
// measured left (-) to right (+) as seen from outside that wall.

export const OPENING_TYPES = {
  window: { name: 'Window (24x36)', w: 2, h: 3 },
  // Doors are built to order; w and h are the actual opening size in feet (h from the Lantz drawing, to confirm).
  door3: { name: "3' Door", w: 3, h: 5 },
  door5: { name: "5' Double Door", w: 5, h: 5 },
  door6: { name: "6' Double Door", w: 6, h: 5 },
  garage: { name: 'Garage Door', w: 9, h: 7 },
};

export const WINDOW_TOP = 4.8; // feet above the floor (22 in. sill, 36 in. window)

// Country dormer: windows are 24 in. wide on a 27 in. pitch, with 6 in. of wall at each end.
export const DORMER_WINDOW_PITCH = 2.25;
export function dormerSpec(n) {
  const xs = Array.from({ length: n }, (_, i) => (i - (n - 1) / 2) * DORMER_WINDOW_PITCH);
  return { n, xs, width: n * 2 + (n - 1) * 0.25 + 1 };
}

export const WALLS = [
  { id: 'front', name: 'Front Wall' },
  { id: 'back', name: 'Back Wall' },
  { id: 'left', name: 'Left Gable' },
  { id: 'right', name: 'Right Gable' },
];

const EDGE = 0.5;  // keep clear of the corner boards
const GAP = 0.4;   // space between neighbouring openings
const WINDOW_GAP = 0.25; // 3 in. between side-by-side windows
const gapBetween = (a, b) => (a.type === 'window' && b.type === 'window' ? WINDOW_GAP : GAP);

export const wallLength = (wall, L, W) => (wall === 'front' || wall === 'back' ? L : W);

export function openingWidth(o, wallLen, shutters) {
  let w = OPENING_TYPES[o.type].w;
  if (o.type === 'garage') w = Math.min(9, wallLen - 2);
  if (o.type === 'window' && shutters) w += 1.7;
  return w;
}

export function fits(list, cand, wallLen, shutters, ignore = -1) {
  const half = openingWidth(cand, wallLen, shutters) / 2;
  const edge = wallLen / 2 - EDGE;
  if (cand.x - half < -edge - 1e-6 || cand.x + half > edge + 1e-6) return false;
  return list.every((o, i) => i === ignore || Math.abs(o.x - cand.x) >= half + openingWidth(o, wallLen, shutters) / 2 + gapBetween(o, cand) - 1e-6);
}

/** Nearest free spot to the middle of the wall (0.5 ft steps), or null when the wall is full. */
export function findSpot(list, type, wallLen, shutters, near = 0) {
  for (let d = 0; d <= wallLen; d += 0.5) {
    for (const s of [1, -1]) {
      const x = Math.round((near + s * d) * 2) / 2;
      if (fits(list, { type, x }, wallLen, shutters)) return x;
    }
  }
  return null;
}

/** Re-check every opening after a size change: keep it, nudge it to the nearest free spot, or drop it. */
export function fitWalls(walls, L, W, shutters) {
  let dropped = 0;
  const out = {};
  for (const { id } of WALLS) {
    const len = wallLength(id, L, W);
    const kept = [];
    for (const o of walls[id] || []) {
      if (fits(kept, o, len, shutters)) { kept.push({ ...o }); continue; }
      const x = findSpot(kept, o.type, len, shutters, o.x);
      if (x === null) dropped++; else kept.push({ ...o, x });
    }
    out[id] = kept;
  }
  return { walls: out, dropped };
}

/** The starting layout: double door and two windows on the front (or a garage door on the left gable). */
export function defaultWalls(L, W, garage, shutters = true) {
  const walls = { front: [], back: [], left: [], right: [] };
  if (garage) {
    walls.left.push({ type: 'garage', x: 0 });
    walls.front.push({ type: 'door3', x: L / 2 - 2.5 });
  } else {
    walls.front.push({ type: 'door3', x: L / 2 - 2 });
  }
  const door = walls.front[0];
  const doorHalf = openingWidth(door, L, shutters) / 2 + 0.6;
  const leftSpan = [-L / 2 + 1.8, door.x - doorHalf - 1.3];
  const rightSpan = [door.x + doorHalf + 1.3, L / 2 - 1.8];
  for (const [a, b] of [leftSpan, rightSpan]) {
    if (b < a) continue;
    const x = Math.round((a + (b - a) * 0.45) * 100) / 100;
    if (fits(walls.front, { type: 'window', x }, L, shutters)) walls.front.push({ type: 'window', x });
  }
  return walls;
}

export const hasGarage = (walls) => Object.values(walls || {}).some((list) => list.some((o) => o.type === 'garage'));

export function positionText(x) {
  const r = Math.round(Math.abs(x) * 2) / 2;
  if (r === 0) return 'Centered';
  const ft = Math.floor(r), inch = Math.round((r - ft) * 12);
  return `${ft}'${inch ? ` ${inch}"` : ''} ${x < 0 ? 'left' : 'right'} of center`;
}

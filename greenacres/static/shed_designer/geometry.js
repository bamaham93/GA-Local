// Shed sizes for the Designer, in feet, with no drawing code. The numbers are in geometry-spec.js.
// This is the only place a roof or overall size is worked out. The server does not repeat it.
import SPEC from './geometry-spec.js';

const ft = (inches) => inches / 12;
const mapValues = (object, change) => Object.fromEntries(Object.entries(object).map(([k, v]) => [k, change(v)]));

export { SPEC };
export const FLOOR_HEIGHT = ft(SPEC.floorHeight);      // skid bottoms to the inside floor
export const WINDOW_SILL_HEIGHT = ft(SPEC.windowSill); // bottom of a window opening above the inside floor
export const RIDGE_VENT_HEIGHT = ft(SPEC.ridgeVentHeight);
export const CUPOLA_SIZE = mapValues(SPEC.cupolas, ft);
export const PREHUNG_HEIGHT = mapValues(SPEC.prehungDoors, ft);
export const OPENING_SIZE = mapValues(SPEC.openings, (o) => ({ kind: o.kind, w: ft(o.width), h: ft(o.height) }));

export const roofOf = (styleId) => SPEC.styles[styleId]?.roof;
export const isGarageStyle = (styleId) => !!SPEC.styles[styleId]?.garage;

/** Built-in wall heights: { front, back }, leaving out a side that uses the standard height. */
export function builtInWalls(styleId) {
  const { front, back } = SPEC.styles[styleId] || {};
  return { ...(front && { front: ft(front) }), ...(back && { back: ft(back) }) };
}

/** A garage door is narrowed to leave a foot each side of it on a short wall. */
export const openingSpan = (type, wallLen) => (OPENING_SIZE[type].kind === 'garage'
  ? Math.min(OPENING_SIZE[type].w, wallLen - 2) : OPENING_SIZE[type].w);

/** How much higher the front wall of a lean-to roof is than its back wall. */
export const leanRise = (W) => W * (SPEC.roofs.lean.pitch / 12);

/** Skid centre positions across the width, in feet from the middle. The spec has the shop drawings' spacing:
 *  6 ft wide: 2 skids, 57" apart.  8 ft: 2 skids, 72" apart.  10 ft: 5 skids, 25 / 34¼ / 34¼ / 25.
 *  12 ft: 5 skids, 34½" apart. */
export function skidOffsets(W) {
  const table = SPEC.skids[W];
  if (table) return table.map(ft);
  // Other widths (double-wides etc.) aren't specified: estimate with outer skids 3" in from
  // each side and the rest evenly spaced no more than 34½" apart.
  const half = W * 6 - 3;
  const gaps = Math.max(1, Math.ceil((2 * half) / 34.5));
  return Array.from({ length: gaps + 1 }, (_, i) => (-half + (i * 2 * half) / gaps) / 12);
}

// Dutch Barn and Mini Barn roofs barely gain height with width, so they cannot be scaled from it.
// barnRise gives the 2024 Marietta catalog peaks: Dutch Barn 10'0", 10'6" and 10'9", Mini Barn 7'6", 8'0" and 8'3".
export function barnRise(W) {
  const table = SPEC.barnRise;
  let i = table.findIndex(([w]) => W <= w);
  i = i < 0 ? table.length - 1 : Math.max(1, i);
  const [w1, r1] = table[i - 1], [w2, r2] = table[i];
  return ft(r1 + (r2 - r1) * (W - w1) / (w2 - w1));
}

/** Roof underside as points (z, y) from the back wall to the front wall.
 *  hb / hf: back and front wall heights in feet, from the wall height settings. */
export function roofProfile(roof, W, hb, hf = hb) {
  const half = W / 2;
  const spec = SPEC.roofs[roof] || SPEC.roofs.gable;
  const pitch = spec.pitch / 12;
  if (spec.shape === 'lean') return [[-half, hb], [half, hf]];
  if (spec.shape === 'hip') return [[-half, hf], [half, hf]]; // flat-topped walls; hipRoof gives the roof
  if (spec.shape === 'offset-ridge') {
    // Equal slopes put the ridge towards the higher wall. Quaker extends the front slope past that wall.
    const zp = Math.max(-half * 0.8, Math.min(half * 0.8, (hf - hb) / (2 * pitch)));
    return [[-half, hb], [zp, hb + pitch * (zp + half)], [half, hf]];
  }
  // Symmetric shapes are drawn from the front wall height; the back eave follows the back wall.
  let points;
  if (spec.shape === 'barn') {
    const rise = barnRise(W), inset = W * spec.kneeInset, knee = rise * spec.kneeHeight;
    points = [[-half, hf], [-half + inset, hf + knee], [0, hf + rise], [half - inset, hf + knee], [half, hf]];
  } else points = [[-half, hf], [0, hf + half * pitch], [half, hf]];
  points[0] = [-half, Math.min(hb, points[1][1] - 0.1)];
  return points;
}

/** Height of a roof line at z, or `outside` when z is past either end. */
export function heightAt(points, z, outside) {
  for (let i = 1; i < points.length; i++) {
    const [z1, y1] = points[i - 1], [z2, y2] = points[i];
    if (z >= z1 - 1e-6 && z <= z2 + 1e-6) return y1 + ((y2 - y1) * (z - z1)) / (z2 - z1 || 1);
  }
  return outside;
}

/** Four-sided roof: eave and ridge heights and half the ridge length. `length` includes any porch. */
function hipRoof(length, W, wallTop, overhang, thickness, pitch) {
  const halfWidth = W / 2 + overhang, halfLength = length / 2 + overhang;
  // The underside passes through the wall tops; the surface sits a roof thickness above it.
  const eaveUnder = wallTop - overhang * pitch;
  const eaveY = eaveUnder + thickness * Math.hypot(1, pitch);
  const run = Math.min(halfWidth, halfLength);
  return { halfWidth, halfLength, eaveUnder, eaveY, ridgeY: eaveY + run * pitch, ridgeHalf: Math.max(0, halfLength - run) };
}

/** Top of the roof across the width, eave to eave, as points (z, y). */
function roofSurface(roof) {
  const { hip, slopes, thickness } = roof;
  if (hip) return [[-hip.halfWidth, hip.eaveY], [0, hip.ridgeY], [hip.halfWidth, hip.eaveY]];
  const pitch = ({ along: [uz, uy] }) => uy / uz;
  const lift = (slope) => thickness * Math.hypot(1, pitch(slope));
  const first = slopes[0], last = slopes.at(-1);
  return [
    [first.from[0], first.from[1] + lift(first)],
    ...slopes.slice(1).map((after, i) => { // where two raised slopes meet
      const before = slopes[i], [z, y] = after.from, change = pitch(before) - pitch(after);
      const shift = change ? (lift(after) - lift(before)) / change : 0;
      return [z + shift, y + lift(before) + pitch(before) * shift];
    }),
    [last.to[0], last.to[1] + lift(last)],
  ];
}

/** Things standing above the roof. Cupolas ship unmounted, so they do not count toward the shipping height. */
function roofProtrusions(vents, top) {
  const cupola = CUPOLA_SIZE[vents?.cupola];
  return [
    ...(vents?.ridge ? [{ type: 'ridge vent', top: top + RIDGE_VENT_HEIGHT, shipsLoose: false }] : []),
    ...(cupola ? [{ type: 'cupola', top: top + 1.64 * cupola + 0.11, shipsLoose: true }] : []),
  ];
}

/** Overall size as shipped, with eaves and trim boards. */
function overallSize(roof, width, surface, protrusions, gableTrim) {
  const trim = ft(SPEC.trimBoard);
  // The roof deck is cut square, so a steep one reaches past the trim board.
  const edge = (rise) => Math.max(trim, roof.thickness * Math.abs(rise));
  const steep = SPEC.roofs.hip.pitch / Math.hypot(12, SPEC.roofs.hip.pitch);
  const ends = roof.hip ? [steep, steep] : [roof.slopes[0].along[1], roof.slopes.at(-1).along[1]];
  return {
    length: roof.length + 2 * gableTrim,
    width: surface.at(-1)[0] - surface[0][0] + edge(ends[0]) + edge(ends[1]),
    height: Math.max(...surface.map(([, y]) => y), ...protrusions.filter((p) => !p.shipsLoose).map((p) => p.top)),
  };
}

const byTrim = (sizes, trimLevel) => ft(sizes[trimLevel] ?? sizes.signature);
/** How far the edge boards hang below the roof underside: up the gables, and along the eaves. */
export const rakeDrop = (trimLevel) => byTrim(SPEC.rakeDrop, trimLevel);
export const fasciaDrop = (trimLevel) => byTrim(SPEC.fasciaDrop, trimLevel);

/** Bottom of the roof edge at a gable end, at z: the roof's own thickness and the board under it. Past the
 *  long walls, the end of the eave can hang lower. */
function rakeBottom(roof, width, surface, drop, eaveDrop) {
  if (roof.hip) return () => roof.hip.eaveUnder - eaveDrop; // the corners of a hip roof are its lowest edge
  const eave = (z) => (Math.abs(z) <= width / 2 ? Infinity : (z < 0 ? roof.slopes[0].from : roof.slopes.at(-1).to)[1] - eaveDrop);
  return (z) => {
    const i = Math.max(1, surface.findIndex(([end]) => z <= end + 1e-6));
    const [z1, y1] = surface[i - 1], [z2, y2] = surface[i];
    return Math.min(eave(z), heightAt(surface, z, Math.min(y1, y2)) - (roof.thickness + drop) * Math.hypot(1, (y2 - y1) / (z2 - z1)));
  };
}

/** Physical shape of the building. Heights are above the skid bottoms.
 *  cfg: { style: roof shape, width, length, wallFront, wallBack, porch, vents, trimLevel } */
export function shedGeometry(cfg) {
  const { length, width } = cfg;
  const spec = SPEC.roofs[cfg.style] || SPEC.roofs.gable;
  const profile = roofProfile(cfg.style, width, cfg.wallBack, cfg.wallFront).map(([z, y]) => [z, y + FLOOR_HEIGHT]);
  const porch = cfg.porch ? ft(SPEC.porchDepth) : 0;
  // A hip roof has eaves on all four sides. On other roofs the trim level decides how far
  // the roof passes the gable walls. Signature was measured from the nominal size to the edge of the shingles, and
  // has no board outside them.
  const isHip = spec.shape === 'hip', overhang = ft(SPEC.overhang);
  const gable = isHip ? overhang : byTrim(SPEC.gableOverhang, cfg.trimLevel);
  const gableTrim = isHip ? ft(SPEC.trimBoard) : byTrim(SPEC.gableTrimBoard, cfg.trimLevel);
  const thickness = ft(SPEC.roofThickness);
  const frontOverhang = ft(spec.frontOverhang ?? SPEC.overhang); // measured level when it is a deep one
  const backWallTop = profile[0][1], frontWallTop = profile.at(-1)[1];
  const roof = { thickness, overhang, length: length + 2 * gable + porch, xCenter: -porch / 2, hip: null, slopes: [] };
  if (isHip) {
    roof.hip = hipRoof(length + porch, width, frontWallTop, overhang, thickness, spec.pitch / 12);
  } else {
    // Each slope's underside, run out past the walls by the overhang. The standard one is measured along the slope.
    roof.slopes = profile.slice(1).map(([z2, y2], i) => {
      let [z1, y1] = profile[i];
      const dz = z2 - z1, dy = y2 - y1, len = Math.hypot(dz, dy), uz = dz / len, uy = dy / len;
      if (i === 0) { z1 -= uz * overhang; y1 -= uy * overhang; }
      if (i === profile.length - 2) {
        const out = frontOverhang > overhang ? frontOverhang / uz : overhang;
        z2 += uz * out; y2 += uy * out;
      }
      return { from: [z1, y1], to: [z2, y2], along: [uz, uy], angle: Math.atan2(-dy, dz) };
    });
  }
  const surface = roofSurface(roof);
  const protrusions = spec.shape === 'lean' ? [] : roofProtrusions(cfg.vents, Math.max(...surface.map(([, y]) => y)));
  return {
    surface, protrusions, bounds: overallSize(roof, width, surface, protrusions, gableTrim),
    /** How far the roof and any porch reach past each gable wall. */
    ends: { left: gable + gableTrim + porch, right: gable + gableTrim },
    rakeBottom: rakeBottom(roof, width, surface, rakeDrop(cfg.trimLevel), fasciaDrop(cfg.trimLevel)),
    length, width, porch, profile, backWallTop, frontWallTop, roof,
    floorHeight: FLOOR_HEIGHT,
    deepFront: frontOverhang > overhang,
    /** Wall top at x along a wall, seen from outside. */
    wallTop: (wall, x) => (wall === 'front' ? frontWallTop : wall === 'back' ? backWallTop
      : heightAt(profile, wall === 'left' ? x : -x, Math.min(backWallTop, frontWallTop))),
  };
}

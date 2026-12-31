// The yard under the shed: a level gravel pad on sloping ground, with an optional cutaway and retaining wall.
//
// Units are feet. The top of the pad is y = 0, where the Designer already stands its sheds. Everything is worked out
// along the slope: +x is downhill, then the whole site is turned to the direction the yard falls. An illustration
// only: real grading, stone depth and walls depend on the site.
import * as THREE from './vendor/three.module.min.js';
import { groundTexture } from './backdrops.js';

export const PAD_MARGIN = 0.5; // gravel past the shed on every side, at the top of the pile
export const STONE = 0.5; // depth of the gravel
export const SLOPES = [
  { id: 'right', name: 'Left to right', turn: 0 },
  { id: 'left', name: 'Right to left', turn: Math.PI },
  { id: 'front', name: 'Back to front', turn: -Math.PI / 2 },
  { id: 'back', name: 'Front to back', turn: Math.PI / 2 },
];
export const DEFAULT_SITE = { stage: 'done', drop: 16, slope: 'right', shed: true, guide: true, wall: false, detail: false };

const PILE = 0.5;  // how fast the gravel pile falls at its edges, in feet per foot
const FILL = 0.67; // the same for soil built up on the low side
const CUT = 0.8;   // and for the bank dug into the high side
const DEEP = 60;   // soil under a cutaway runs off the bottom of the picture
const BEAM = 0.3;  // a 4x4 timber
const LEVEL_OFF = 60, MOST_RISE = 8; // far from the shed the ground levels off

/** Sizes shared by the drawing, the measurements and the tests. `length` and `width` are the floor, porch included. */
export function siteShape({ length, width, drop, slope }) {
  const { turn } = SLOPES.find((s) => s.id === slope) ?? SLOPES[0];
  const along = Math.abs(Math.sin(turn)) < 0.5, run = along ? length : width, across = along ? width : length;
  const grade = drop / 12 / run;
  const a = run / 2 + PAD_MARGIN, b = across / 2 + PAD_MARGIN;
  const level = grade ? Math.max(a + 12, Math.min(LEVEL_OFF, MOST_RISE / grade)) : LEVEL_OFF;
  const native = (x) => -STONE - Math.max(-level, Math.min(level, x)) * grade;
  // Uphill of here the lawn is above the pad, so a retaining wall has nothing to hold
  const meet = grade ? Math.max(-a, -STONE / grade) : -a;
  return { turn, run, across, grade, a, b, level, native, meet };
}

/** Height of the ground before any work, at a point in the scene. */
export function yardHeight(shape, offset = 0) {
  const c = Math.cos(shape.turn), s = Math.sin(shape.turn);
  return (x, z) => shape.native((x - offset) * c - z * s);
}

/** Tells where the lawn is gone: under the gravel and banks, or in front of a cutaway. */
export function workedGround(shape, { stage, wall }, offset = 0) {
  const c = Math.cos(shape.turn), s = Math.sin(shape.turn), foot = STONE / PILE;
  return (wx, wz) => {
    const x = (wx - offset) * c - wz * s, z = (wx - offset) * s + wz * c;
    if (stage === 'cut' && z > -0.2) return true;
    if (stage === 'yard') return false;
    const d = Math.max(Math.abs(x) - shape.a, Math.abs(z) - shape.b);
    if (wall && x > shape.meet) return d < BEAM + 0.1;
    const lawn = shape.native(x);
    return d < foot + 0.1 || lawn < -STONE - FILL * (d - foot) || lawn > -STONE + CUT * (d - foot);
  };
}

/* ---------- Materials ---------- */
const speckled = (base, options) => new THREE.MeshLambertMaterial({ map: groundTexture({ base, strokes: 42000, length: 4, ...options }), side: THREE.DoubleSide });
let materials = null;
function palette() {
  return materials ??= {
    lawn: speckled([128, 150, 80], { strokes: 60000, length: 11 }),
    dirt: speckled([138, 92, 62], { marks: [[[104, 70, 48], 1400, 3], [[168, 124, 90], 900, 2.5]] }),
    fill: speckled([196, 138, 86], { marks: [[[166, 112, 70], 1200, 3]] }),
    stone: speckled([158, 162, 166], { strokes: 20000, marks: [[[186, 189, 192], 5200, 6], [[122, 127, 133], 5200, 5.5], [[150, 150, 146], 4200, 5]] }),
    timber: ['#ae7547', '#c58d58', '#d8ac72'].map((color) => new THREE.MeshLambertMaterial({ color })),
    steel: ['#384b60', '#748598'].map((color) => new THREE.MeshLambertMaterial({ color })),
  };
}
const TILE = { lawn: 14, dirt: 9, fill: 9, stone: 7 };

/* ---------- Flat pieces of ground ---------- */
/** The part of a polygon ([x, z] points) where `keep(x, z)` is not negative. `keep` has to be linear. */
function clip(polygon, keep) {
  const out = [];
  polygon.forEach((p, i) => {
    const q = polygon[(i + 1) % polygon.length], kp = keep(...p), kq = keep(...q);
    if (kp >= 0) out.push(p);
    if ((kp > 0 && kq < 0) || (kp < 0 && kq > 0)) { const t = kp / (kp - kq); out.push([p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t]); }
  });
  return out.length > 2 ? out : [];
}

class Pieces {
  constructor() { this.lists = {}; }

  /** A polygon of 3D points in order around its edge. */
  face(kind, points, flat = true) {
    if (points.length < 3) return;
    const list = this.lists[kind] ??= { position: [], uv: [] }, feet = TILE[kind];
    for (let i = 1; i < points.length - 1; i++) for (const [x, y, z] of [points[0], points[i], points[i + 1]]) {
      list.position.push(x, y, z);
      list.uv.push((flat ? x : x + z) / feet, (flat ? z : y) / feet);
    }
  }

  /** Ground seen from above. Corners are put in the order that faces it up, or it would be lit from below. */
  top(kind, polygon, height) {
    const area = polygon.reduce((sum, [x, z], i) => { const [u, v] = polygon[(i + 1) % polygon.length]; return sum + x * v - u * z; }, 0);
    this.face(kind, (area > 0 ? [...polygon].reverse() : polygon).map(([x, z]) => [x, height(x, z), z]));
  }

  /** An upright face between two heights along a line, wherever `high` is above `low`. */
  upright(kind, stops, low, high, place) {
    for (let i = 1; i < stops.length; i++) {
      let [u, v] = [stops[i - 1], stops[i]];
      if (v - u < 1e-6) continue;
      const e = 1e-7, gapU = high(u + e) - low(u + e), gapV = high(v - e) - low(v - e);
      if (gapU <= 1e-6 && gapV <= 1e-6) continue;
      const cross = u + (v - u) * gapU / (gapU - gapV);
      if (gapU < 0) u = cross; else if (gapV < 0) v = cross;
      this.face(kind, [place(u, low(u + e)), place(v, low(v - e)), place(v, high(v - e)), place(u, high(u + e))], false);
    }
  }

  addTo(group) {
    for (const [kind, { position, uv }] of Object.entries(this.lists)) {
      const g = new THREE.BufferGeometry();
      g.setAttribute('position', new THREE.Float32BufferAttribute(position, 3));
      g.setAttribute('uv', new THREE.Float32BufferAttribute(uv, 2));
      g.computeVertexNormals();
      const mesh = new THREE.Mesh(g, palette()[kind]);
      mesh.name = kind;
      mesh.receiveShadow = true;
      group.add(mesh);
    }
  }
}

/** The lawn, pad and banks, or the untouched lawn. `edge` is how far the lawn reaches: { x, z }. */
function ground(shape, { stage, wall }, edge) {
  const { a, b, native, level, meet } = shape, pieces = new Pieces(), cut = stage === 'cut', front = cut ? 0 : edge.z;
  const whole = (x1, x2) => [[x1, -edge.z], [x2, -edge.z], [x2, front], [x1, front]];
  const bands = [-edge.x, -level, level, edge.x].filter((x, i) => i === 0 || i === 3 || Math.abs(x) < edge.x);
  const lawn = (polygon) => { for (let i = 1; i < bands.length; i++) pieces.top('lawn', clip(clip(polygon, (x) => x - bands[i - 1]), (x) => bands[i] - x), native); };
  const walled = wall && stage !== 'yard';
  if (stage === 'yard') lawn(whole(-edge.x, edge.x));
  else {
    pieces.top('stone', clip([[-a, -b], [a, -b], [a, b], [-a, b]], (x, z) => front - z), () => 0);
    // Around the pad, each side has its own planes, meeting at the corners
    const sides = [(x) => x - a, (x) => -x - a, (x, z) => z - b, (x, z) => -z - b];
    for (const out of sides) {
      let area = whole(-edge.x, edge.x);
      for (const other of sides) if (other !== out) area = clip(area, (x, z) => out(x, z) - other(x, z));
      area = clip(area, out);
      if (walled) {
        lawn(clip(area, (x) => x - meet)); // the wall holds the pad here, so the lawn is left alone
        area = clip(area, (x) => meet - x);
      }
      const pile = (x, z) => -PILE * out(x, z), foot = STONE / PILE;
      const built = (x, z) => -STONE - FILL * (out(x, z) - foot), dug = (x, z) => -STONE + CUT * (out(x, z) - foot);
      pieces.top('stone', clip(area, (x, z) => foot - out(x, z)), pile);
      const beyond = clip(area, (x, z) => out(x, z) - foot);
      const near = clip(clip(beyond, (x) => x + level), (x) => level - x); // the banks meet the lawn before it levels off
      pieces.top('fill', clip(near, (x, z) => built(x, z) - native(x)), built);
      pieces.top('dirt', clip(near, (x, z) => native(x) - dug(x, z)), dug);
      lawn(clip(clip(near, (x, z) => native(x) - built(x, z)), (x, z) => dug(x, z) - native(x)));
      lawn(clip(beyond, (x) => -level - x)); lawn(clip(beyond, (x) => x - level));
    }
    if (walled) { // where the banks stop against the start of the wall
      const at = native(meet), foot = STONE / PILE, reach = foot + 1 / CUT + 4;
      const finished = (d) => (d < foot ? -PILE * d : at < -STONE ? Math.max(at, -STONE - FILL * (d - foot)) : Math.min(at, -STONE + CUT * (d - foot)));
      for (const side of cut ? [-1] : [-1, 1]) {
        const stops = [0, foot, reach], place = (d, y) => [meet, y, side * (b + d)];
        pieces.upright('stone', stops, () => at, finished, place);
        pieces.upright('dirt', stops, finished, () => at, place);
      }
    }
  }
  return { pieces, cut };
}

/** The face of a cutaway, looking uphill to downhill along the middle of the pad. */
function section(pieces, shape, { wall }, edge, bottom) {
  const { a, native, level, meet, grade } = shape, foot = STONE / PILE;
  const earth = (x) => {
    const d = Math.abs(x) - a;
    if (wall && x > meet) return x < a ? Math.min(native(x), -STONE) : native(x);
    if (d < foot) return -STONE;
    return native(x) < -STONE ? Math.max(native(x), -STONE - FILL * (d - foot)) : Math.min(native(x), -STONE + CUT * (d - foot));
  };
  const top = (x) => {
    const d = Math.abs(x) - a;
    return d <= 0 ? 0 : wall && x > meet ? native(x) : d < foot ? -PILE * d : earth(x);
  };
  // Bends: pad edges, foot of the pile, where the banks meet the lawn, and where the lawn levels off
  const meets = [1, -1].map((side) => side * (grade ? (a + foot + ((a + foot) * grade) / ((side > 0 ? FILL : CUT) - grade)) : a + foot));
  const stops = [-edge.x, edge.x, -level, level, -a - foot, -a, meet, 0, a, a + foot, ...meets].filter((x) => Math.abs(x) <= edge.x).sort((p, q) => p - q);
  const place = (x, y) => [x, y, 0];
  pieces.upright('dirt', stops, bottom, (x) => Math.min(native(x), earth(x)), place);
  pieces.upright('fill', stops, native, earth, place);
  pieces.upright('stone', stops, (x) => (Math.abs(x) < a + foot && !(wall && x > a) ? earth(x) : top(x)), top, place);
}

/* ---------- Retaining wall ---------- */
function retainingWall(group, shape, cut) {
  const { a, b, native, meet } = shape, { timber, steel } = palette();
  const rows = Math.ceil(-native(a) / BEAM) + 1, near = cut ? 0 : b + BEAM, far = -b - BEAM, sides = cut ? [-1] : [-1, 1];
  const add = (geometry, material, x, y, z) => {
    const m = new THREE.Mesh(geometry, material);
    m.position.set(x, y, z); m.castShadow = m.receiveShadow = true; m.name = 'wall';
    group.add(m);
  };
  for (let i = 0; i < rows; i++) {
    const y = -(i + 0.5) * BEAM, material = timber[i % 2 ? 0 : 1];
    add(new THREE.BoxGeometry(BEAM, BEAM - 0.012, near - far), material, a + BEAM / 2, y, (near + far) / 2);
    if (cut) add(new THREE.BoxGeometry(BEAM - 0.03, BEAM - 0.04, 0.008), timber[2], a + BEAM / 2, y, 0.004);
    // Side timbers butt against the inside face of the downhill wall
    for (const side of sides) add(new THREE.BoxGeometry(a - meet, BEAM - 0.012, BEAM), material, (a + meet) / 2, y, side * (b + BEAM / 2));
  }
  const length = rows * BEAM + 0.62;
  const pin = (x, z) => {
    add(new THREE.CylinderGeometry(0.049, 0.049, length, 12), steel[0], x, 0.04 - length / 2, z);
    for (let i = 0; i < length / 0.13; i++) add(new THREE.CylinderGeometry(0.059, 0.059, 0.023, 12), steel[1], x, 0.03 - i * 0.13, z);
  };
  for (const side of sides) for (let x = a - 1; x > meet; x -= 2.5) pin(x, side * (b + BEAM / 2));
  // The cutaway passes through a pin to show its center
  for (let z = 0; z < b; z += 2.5) for (const at of z ? [-z, z] : [0]) if (!cut || at <= 0) pin(a + BEAM / 2, at + 0.014);
}

/** The site as a group. `userData.setPlain(true)` swaps the endless lawn for a tidy block, for the plain background. */
export function buildSite(floor, options) {
  const shape = siteShape({ ...floor, ...options }), group = new THREE.Group(), { stage, wall } = options;
  const { a, b, native } = shape;
  // An uphill bank and a downhill fill both have to fit on the block
  const block = { x: Math.min(shape.level, a + 5 + shape.grade * 40), z: b + 5 + shape.grade * 20 };
  const versions = [{ edge: { x: 3000, z: 3000 }, bottom: () => -DEEP }, { edge: block, bottom: () => native(block.x) - 1.6 }];
  const [endless, tidy] = versions.map(({ edge, bottom }, plain) => {
    const part = new THREE.Group(), { pieces, cut } = ground(shape, options, edge);
    if (cut) section(pieces, shape, options, edge, bottom);
    if (plain) { // sides of the block
      const front = cut ? 0 : edge.z;
      for (const z of cut ? [-edge.z] : [-edge.z, edge.z]) pieces.upright('dirt', [-edge.x, edge.x], bottom, native, (x, y) => [x, y, z]);
      for (const x of [-edge.x, edge.x]) pieces.upright('dirt', [-edge.z, front], bottom, () => native(x), (z, y) => [x, y, z]);
    }
    pieces.addTo(part);
    group.add(part);
    return part;
  });
  if (wall && stage !== 'yard') retainingWall(group, shape, stage === 'cut');
  group.rotation.y = shape.turn;
  group.userData = {
    shape, block,
    setPlain(plain) { endless.visible = !plain; tidy.visible = plain; },
    setLawn(material) { endless.traverse((o) => { if (o.name === 'lawn') o.material = material ?? palette().lawn; }); },
  };
  group.userData.setPlain(true);
  return group;
}

export function disposeSite(group) { group?.traverse((o) => o.geometry?.dispose()); }

/* ---------- Measurements drawn over the picture ---------- */
const GREEN = '#163e33', BLUE = '#105e97';

/** Lines and labels as SVG. `project([x, y, z])` turns a point on the site into [left, top] on the screen. */
export function measurements(shape, options, project, { width, height, front = 1 }) {
  let svg = '';
  const line = ([x, y], [u, v], color, dash = '') => { svg += `<line x1="${x}" y1="${y}" x2="${u}" y2="${v}" stroke="${color}" stroke-width="2.5" stroke-dasharray="${dash}"/>`; };
  const tag = ([x, y], text, dy, color) => {
    const w = text.length * 7 + 18;
    x = Math.max(w / 2 + 2, Math.min(width - w / 2 - 2, x)); y = Math.max(14, Math.min(height - 14, y + dy));
    svg += `<g transform="translate(${x} ${y})"><rect x="${-w / 2}" y="-13" width="${w}" height="26" rx="7" fill="${color}"/><text text-anchor="middle" fill="white" font-size="13" font-weight="600" y="5">${text}</text></g>`;
  };
  const { a, b, run, native } = shape;
  if (options.detail) {
    for (const [x, y, dx, dy, label] of [[a - 1, -0.35, -35, -62, 'Gravel backfill'], [a + BEAM / 2, -0.27, 68, -55, 'Rebar pin'], [a + BEAM, -0.62, 78, 52, '4×4 timbers']]) {
      const from = project([x, y, 0.07]), to = [from[0] + dx, from[1] + dy];
      line(from, to, '#173e32'); tag(to, label, 0, '#173e32');
    }
    return svg;
  }
  const z = options.stage === 'cut' ? 0.02 : front * (b + 2), h = run / 2, high = native(-h);
  const from = project([-h, high, z]), to = project([h, high, z]), low = project([h, native(h), z]);
  line(from, to, GREEN); line(from, low, '#ffdf8a', '7 4'); line(to, low, BLUE);
  for (const [x, y] of [to, low]) line([x - 6, y], [x + 6, y], BLUE);
  tag(project([0, high, z]), `${run} ft level line`, -18, GREEN);
  tag([(to[0] + low[0]) / 2, low[1]], `${options.drop}″ drop`, 26, BLUE);
  return svg;
}

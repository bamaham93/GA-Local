// Procedural 3D shed built with three.js. Units are feet.
// X runs along the length, Z across the width (front wall faces +Z), Y is up.
import * as THREE from './vendor/three.module.min.js';
import { buildPlan } from './plan.js';
import { OrbitControls } from './vendor/OrbitControls.js';
import { SIGHT, setHaze } from './backdrops.js';
import { DEFAULT_SITE, buildSite, disposeSite, workedGround, yardHeight } from './site.js';
import { fasciaDrop, rakeDrop, shedGeometry, skidOffsets, heightAt, openingSpan, WINDOW_SILL_HEIGHT, RIDGE_VENT_HEIGHT, CUPOLA_SIZE } from './geometry.js';
import { OPENING_TYPES, wallLength, hasShutters, shutterWidth, doorHeight, isPrehung, woodDoorRoom, DOOR_HEAD_ROOM } from './openings.js';

const DEG = Math.PI / 180;
const VIEW_AZIMUTH = 47 * DEG;   // camera swings from the front wall toward the left gable end
const VIEW_ELEVATION = 4 * DEG;
const BACKGROUND = '#f7f7f7';

/* ---------- Canvas textures (grey-scale, tinted by material colour) ---------- */
function canvasTexture(w, h, draw) {
  const c = document.createElement('canvas');
  c.width = w; c.height = h;
  draw(c.getContext('2d'), w, h);
  const t = new THREE.CanvasTexture(c);
  t.wrapS = t.wrapT = THREE.RepeatWrapping;
  t.colorSpace = THREE.SRGBColorSpace;
  t.anisotropy = 4;
  return t;
}
function textureFrom(canvas, colorSpace) {
  const t = new THREE.CanvasTexture(canvas);
  t.wrapS = t.wrapT = THREE.RepeatWrapping;
  t.colorSpace = colorSpace;
  t.anisotropy = 4;
  return t;
}

/* One texture object per base texture and tiling. Texture.clone() marks the shared bitmap as changed,
 * so a fresh clone for every rebuild would upload the same pixels to the GPU again each time. */
const TILED = new Map();
function tiled(base, u, v) {
  if (!TILED.has(base)) TILED.set(base, new Map());
  const sizes = TILED.get(base), key = `${u}|${v}`;
  if (!sizes.has(key)) {
    const t = base.clone();
    t.repeat.set(u, v);
    sizes.set(key, t);
  }
  return sizes.get(key);
}

/* Seamless value noise that repeats every px x py lattice cells, sampled where columns xs meet rows ys
 * (never negative). Returns (column, row) => 0..1. The siding bitmaps read it over a million times, so
 * everything that depends on only the column or only the row is worked out up front. */
function periodicNoise(seed, px, py, xs, ys) {
  const lattice = new Float64Array(px * py);
  for (let y = 0; y < py; y++) {
    for (let x = 0; x < px; x++) {
      let h = (x * 374761393 + y * 668265263 + seed * 144269504) | 0;
      h = Math.imul(h ^ (h >>> 13), 1274126177);
      lattice[y * px + x] = ((h ^ (h >>> 16)) >>> 0) / 4294967295;
    }
  }
  const axis = (values, period, step) => {
    const from = new Int32Array(values.length), to = new Int32Array(values.length), mix = new Float64Array(values.length);
    values.forEach((value, i) => {
      const cell = Math.floor(value), f = value - cell;
      from[i] = (cell % period) * step; to[i] = ((cell + 1) % period) * step;
      mix[i] = f * f * (3 - 2 * f);
    });
    return [from, to, mix];
  };
  const [x0, x1, sx] = axis(xs, px, 1), [y0, y1, sy] = axis(ys, py, px);
  return (i, j) => {
    const s = sx[i], t = sy[j];
    const a = lattice[y0[j] + x0[i]], b = lattice[y0[j] + x1[i]], c = lattice[y1[j] + x0[i]], d = lattice[y1[j] + x1[i]];
    return a + (b - a) * s + (c - a) * t + (a - b - c + d) * s * t;
  };
}

/* Embossed wood-grain panel siding (like LP-style textured panels): returns colour and bump canvases. */
/* Embossed wood-grain siding bitmaps (tile = 4 ft x 4 ft, seamless). kind:
 *   'panel'  vertical grain with a groove every 8"            (standard smooth panel)
 *   'lap'    the same grain running sideways, 6" lap courses with a shadow line under each
 *   'batten' vertical grain boards with raised 2½" battens every 12"
 * Returns { color, bump } canvases: colour is grey-scale (tinted by the siding colour), bump gives
 * the grain, grooves and battens their relief without any extra geometry. */
function sidingBitmaps(kind, size = 512) {
  const pitch = size / { lap: 8, batten: 4, panel: 6 }[kind]; // 6" laps, battens every 12", grooves every 8"
  const shift = kind === 'batten' ? pitch / 2 : 0;           // batten boards are centred on their batten
  const at = Array.from({ length: size }, (_, i) => i / size);
  const noise = (seed, px, py, xs = at.map((v) => v * px)) => periodicNoise(seed, px, py, xs, at.map((v) => v * py));
  const wide = noise(11, 48, 3, at.map((v, i) => v * 12 + Math.floor((i + shift) / pitch) * 3.1)); // differs per board
  const narrow = noise(11, 96, 6, at.map((v) => v * 24));
  const wobble = noise(23, 48, 4), pores = noise(37, 160, 24);
  // Grain height at a pixel: `across` counts across the grain, `along` with it
  const grainAt = (across, along) => {
    const warp = wide(across, along) * 0.7 + narrow(across, along) * 0.3;
    const grain = Math.sin((at[across] * 54 + warp * 2.2 + wobble(across, along) * 0.6) * Math.PI * 2);
    const swell = 0.5 + 0.5 * grain, ridge = swell * swell * swell; // crisp raised grain
    return 0.75 * ridge + 0.25 * pores(across, along) + 0.12 * warp; // plus small pores
  };
  const color = document.createElement('canvas'), bump = document.createElement('canvas');
  color.width = bump.width = color.height = bump.height = size;
  const ci = color.getContext('2d').createImageData(size, size);
  const bi = bump.getContext('2d').createImageData(size, size);
  const cd = ci.data, bd = bi.data;
  const put = (x, y, c, b) => {
    const i = (y * size + x) * 4;
    cd[i] = cd[i + 1] = cd[i + 2] = Math.round(255 * Math.max(0, Math.min(1, c))); cd[i + 3] = 255;
    bd[i] = bd[i + 1] = bd[i + 2] = Math.round(255 * Math.max(0, Math.min(1, b))); bd[i + 3] = 255;
  };
  for (let y = 0; y < size; y++) {
    for (let x = 0; x < size; x++) {
      if (kind === 'lap') {
        const t = (y % pitch) / pitch;                   // 0 at the top of a course, 1 at its bottom edge
        const g = grainAt(y, x);                         // grain runs along the boards (sideways)
        const h = 0.25 + 0.55 * t + 0.2 * g;             // board thickens toward its bottom edge
        const shadow = t < 0.1 ? 0.74 + 2.2 * t : 1;     // shade cast by the course above
        put(x, y, (0.9 + 0.1 * g) * shadow, h);
      } else if (kind === 'batten') {
        const half = (2.5 / 48) * size / 2;              // 2½" wide
        const dx = Math.abs(((x + pitch / 2) % pitch) - pitch / 2);
        const g = grainAt(x, y);
        let h = 0.35 + 0.25 * g, c = 0.9 + 0.1 * g;
        if (dx < half) { h = 0.85 + 0.15 * g; c = 0.95 + 0.05 * g; }
        else if (dx < half + 3) { h = 0.35 + (0.5 * (half + 3 - dx)) / 3; c *= 0.8; } // shadowed edge
        put(x, y, c, h);
      } else {
        const g = grainAt(x, y);
        let h = 0.55 + 0.4 * g;
        const dx = Math.abs(((x + pitch / 2) % pitch) - pitch / 2);
        if (dx < 3.5) h *= dx < 1.5 ? 0.15 : 0.15 + (dx - 1.5) * 0.42;
        put(x, y, (0.9 + 0.1 * Math.min(1, h)) * (dx < 1.5 ? 0.72 : 1), h);
      }
    }
  }
  color.getContext('2d').putImageData(ci, 0, 0);
  bump.getContext('2d').putImageData(bi, 0, 0);
  return { color, bump };
}

/* Siding textures are made on first use and kept, so unused kinds cost nothing. */
const SIDING_TEX = {};
function sidingTextures(kind) {
  if (!SIDING_TEX[kind]) {
    const { color, bump } = sidingBitmaps(kind);
    SIDING_TEX[kind] = { map: textureFrom(color, THREE.SRGBColorSpace), bump: textureFrom(bump, THREE.NoColorSpace) };
  }
  return SIDING_TEX[kind];
}

const TEX = {};
function textures() {
  if (TEX.ready) return TEX;
  // Standard panel siding (also used on door slabs); lap and board & batten load on demand
  TEX.panel = sidingTextures('panel').map;
  // Shingles (canvas = 3 ft x 1 ft, 4 courses)
  TEX.shingle = canvasTexture(288, 96, (g, w, h) => {
    g.fillStyle = '#ffffff'; g.fillRect(0, 0, w, h);
    const rows = 4, rh = h / rows;
    let seed = 7;
    const rnd = () => ((seed = (seed * 16807) % 2147483647) / 2147483647);
    for (let r = 0; r < rows; r++) {
      const off = (r % 2) * 18;
      for (let x = -off; x < w; x += 36) {
        const v = 200 + Math.floor(rnd() * 55);
        g.fillStyle = `rgb(${v},${v},${v})`;
        g.fillRect(x + 1, r * rh, 34, rh - 2);
      }
      g.fillStyle = '#8a8a8a'; g.fillRect(0, r * rh + rh - 2, w, 2);
    }
  });
  // Ribbed metal (canvas = 3 ft wide panel)
  TEX.metal = canvasTexture(96, 16, (g, w, h) => {
    g.fillStyle = '#ffffff'; g.fillRect(0, 0, w, h);
    for (let x = 0; x < w; x += 24) { g.fillStyle = '#b8b8b8'; g.fillRect(x, 0, 3, h); g.fillStyle = '#f8f8f8'; g.fillRect(x + 3, 0, 2, h); }
  });
  TEX.garage = canvasTexture(64, 128, (g, w, h) => {
    g.fillStyle = '#ffffff'; g.fillRect(0, 0, w, h);
    for (let y = 0; y < h; y += 32) { g.fillStyle = '#c8c8c8'; g.fillRect(0, y, w, 2); }
  });
  TEX.ready = true;
  return TEX;
}

const mat = (color, opts = {}) => new THREE.MeshLambertMaterial({ color, ...opts });

/* Boxes of the same size share one geometry, so changing a design only creates the boxes that are new.
 * Never modify a box's geometry in place. The viewer disposes of sizes the design no longer uses. */
const BOXES = new Map();
function boxGeometry(w, h, d) {
  const key = `${w}|${h}|${d}`;
  let geometry = BOXES.get(key);
  if (!geometry) {
    geometry = new THREE.BoxGeometry(w, h, d);
    geometry.addEventListener('dispose', () => BOXES.delete(key));
    BOXES.set(key, geometry);
  }
  return geometry;
}

function box(w, h, d, material, x = 0, y = 0, z = 0) {
  const m = new THREE.Mesh(boxGeometry(w, h, d), material);
  m.position.set(x, y, z);
  m.castShadow = true;
  return m;
}

function shapeMesh(points, material) {
  const shape = new THREE.Shape(points.map(([a, b]) => new THREE.Vector2(a, b)));
  const m = new THREE.Mesh(new THREE.ShapeGeometry(shape), material);
  m.castShadow = true; m.receiveShadow = true;
  return m;
}

/* ---------- Building ---------- */
export function buildShed(cfg) {
  const T = textures();
  const g = new THREE.Group();
  const L = cfg.length, W = cfg.width;
  const geo = shedGeometry(cfg); // every physical size comes from here
  const { floorHeight: base, profile: prof, backWallTop: backH, frontWallTop: frontH } = geo;

  // Siding: wood-grain bitmap + bump map, tiled every 4 ft (wall UVs are in feet)
  const st = sidingTextures(['lap', 'batten'].includes(cfg.siding) ? cfg.siding : 'panel');
  const sidingTex = tiled(st.map, 1 / 4, 1 / 4), sidingBump = tiled(st.bump, 1 / 4, 1 / 4);
  const siding = mat(cfg.colors.siding, { map: sidingTex, bumpMap: sidingBump, bumpScale: 1.6, side: THREE.DoubleSide });
  const trim = mat(cfg.colors.trim);
  const dark = mat('#3b4048');
  const shutterM = mat(cfg.colors.shutter);

  // Skids (4" wide) along the length, spaced per the shop drawings
  for (const z of skidOffsets(W)) g.add(box(L, base, 4 / 12, dark, 0, base / 2, z));
  for (let x = -L / 2 + 1; x < L / 2; x += 2) g.add(box(0.35, base * 0.6, W - 0.1, dark, x, base * 0.7, 0));
  const floor = box(L, 0.08, W, dark, 0, base - 0.04, 0);
  floor.name = 'interior-floor'; g.add(floor);

  // Long walls (shape coords: x along length, y up)
  const wallMat = (id) => {
    if (cfg.highlight !== id) return siding;
    const m = siding.clone();
    m.emissive = new THREE.Color('#00b386');
    m.emissiveIntensity = 0.22;
    return m;
  };
  const front = shapeMesh([[-L / 2, base], [L / 2, base], [L / 2, frontH], [-L / 2, frontH]], wallMat('front'));
  front.position.z = W / 2; front.userData.wall = 'front'; g.add(front);
  const back = shapeMesh([[-L / 2, base], [L / 2, base], [L / 2, backH], [-L / 2, backH]], wallMat('back'));
  back.position.z = -W / 2; back.userData.wall = 'back'; g.add(back);
  // Gable ends (shape coords: z across, y up), rotated so local x -> world z
  const gablePts = [[-W / 2, base], ...prof, [W / 2, base]];
  const left = shapeMesh(gablePts, wallMat('left')); left.rotation.y = -Math.PI / 2; left.position.x = -L / 2; left.userData.wall = 'left'; g.add(left);
  const right = shapeMesh(gablePts, wallMat('right')); right.rotation.y = -Math.PI / 2; right.position.x = L / 2; right.userData.wall = 'right'; g.add(right);

  // Trim level: Signature (slim trim, X doors) or New England Deluxe (wide boards, panel doors)
  const ne = cfg.trimLevel === 'newengland';

  // Corner boards, each face: New England Deluxe 4½", Signature 1½"
  const cw = ne ? 4.5 / 12 : 1.5 / 12;
  for (const [x, z, hh] of [[-L / 2, W / 2, frontH], [L / 2, W / 2, frontH], [-L / 2, -W / 2, backH], [L / 2, -W / 2, backH]]) {
    // Corner boards stop under the boxed soffit
    const boxed = !geo.roof.hip && !(z > 0 && geo.deepFront);
    const ht = (boxed ? Math.min(hh, soffitLevel((z > 0 ? geo.roof.slopes.at(-1).to : geo.roof.slopes[0].from)[1], hh, cfg.trimLevel)) : hh) - base;
    g.add(box(cw, ht, 0.08, trim, x - Math.sign(x) * (cw / 2 - 0.04), base + ht / 2, z + Math.sign(z) * 0.05));
    g.add(box(0.08, ht, cw, trim, x + Math.sign(x) * 0.05, base + ht / 2, z - Math.sign(z) * (cw / 2 - 0.04)));
  }

  // Roof
  const { porch } = geo;
  const { thickness: t, length: lenTotal, xCenter } = geo.roof;
  const roofMat = roofMaterial(cfg, T);
  const covered = lenTotal + (ne && !geo.roof.hip ? 2 * TRIM_BOARD - 0.02 : 0); // shingles run out over the Deluxe rake boards, just short of their face
  let hip = null;                        // hip roof ridge, for vents and cupola
  if (geo.roof.hip) hip = addHipRoof(g, cfg, roofMat, trim, ne ? trim : mat(cfg.colors.siding), mat(cfg.colors.siding), geo.roof, fasciaDrop(cfg.trimLevel));
  else for (const { from: [z1, y1], to: [z2, y2], along: [uz, uy], angle } of geo.roof.slopes) {
    if (geo.deepFront && z2 > W / 2) addOverhangBrackets(g, siding, mat(cfg.colors.siding), L, W, frontH, z2, y2);
    const segLen = Math.hypot(z2 - z1, y2 - y1);
    const nz = -uy, ny = uz; // outward normal
    const material = roofMat.clone();
    if (material.map) material.map = tiled(roofMat.map, covered / roofMat.userData.tile[0], segLen / roofMat.userData.tile[1]);
    const slab = new THREE.Mesh(boxGeometry(covered, t, segLen), material);
    slab.rotation.x = angle;
    slab.position.set(xCenter, (y1 + y2) / 2 + ny * (t / 2), (z1 + z2) / 2 + nz * (t / 2));
    slab.castShadow = true; slab.receiveShadow = true;
    g.add(slab);
  }
  // Roof edges, shaped from this style's roof line so they meet cleanly at any pitch
  if (!hip) {
    if (ne) addRakesAndFascia(g, trim, prof, geo.roof.slopes[0].from, geo.roof.slopes.at(-1).to, t, rakeDrop(cfg.trimLevel), lenTotal, xCenter);
    addRoofEdges(g, siding, trim, geo, L, W, cfg.trimLevel);
  }
  // Ridge cap(s); with a ridge vent the vent takes the top ridge's place
  let peakIdx = -1;
  for (let i = 1; i < prof.length - 1; i++) if (peakIdx < 0 || prof[i][1] > prof[peakIdx][1]) peakIdx = i;
  for (let i = 1; i < prof.length - 1; i++) {
    if (i === peakIdx && cfg.vents?.ridge) continue;
    const [z, y] = prof[i];
    const capMat = roofMat.clone(); capMat.map = null; capMat.color = new THREE.Color(cfg.colors.roof).multiplyScalar(0.8);
    g.add(box(covered, 0.12, 0.6, capMat, xCenter, y + t + 0.02, z));
  }

  // Venting: gable vents, ridge vent, cupola
  const ridge = hip
    ? { x0: xCenter - hip.ridgeHalf, x1: xCenter + hip.ridgeHalf, y: hip.ridgeY, z: 0, cx: xCenter }
    : peakIdx > 0 ? { x0: -L / 2, x1: L / 2, y: prof[peakIdx][1] + t, z: prof[peakIdx][0], cx: 0 } : null;
  addVents(g, cfg, trim, prof, L, ridge);
  addDormer(g, cfg, prof, siding, trim, roofMat, ridge);

  // Porch deck and posts on the left gable end
  if (porch) {
    const x0 = -L / 2 - porch;
    g.add(box(porch, base, W, dark, x0 + porch / 2, base / 2, 0));
    g.add(box(porch, 0.08, W - 0.1, mat('#8a6f55'), x0 + porch / 2, base + 0.04, 0));
    const postH = Math.min(backH, frontH) - base;
    for (const z of [W / 2 - 0.3, -W / 2 + 0.3]) g.add(box(0.35, postH, 0.35, trim, x0 + 0.3, base + postH / 2, z));
    g.add(box(0.12, 1.2, W - 0.6, trim, x0 + 0.3, base + 1.6, 0));
  }

  // Openings on every wall, built in wall-local space (x along the wall seen from outside, z out of the wall)
  const frames = {
    front: { pos: [0, 0, W / 2], rot: 0 },
    back: { pos: [0, 0, -W / 2], rot: Math.PI },
    left: { pos: [-L / 2, 0, 0], rot: -Math.PI / 2 },
    right: { pos: [L / 2, 0, 0], rot: Math.PI / 2 },
  };
  for (const [wall, list] of Object.entries(cfg.walls || {})) {
    const f = frames[wall];
    if (!f || !list.length) continue;
    const og = new THREE.Group();
    og.position.set(...f.pos);
    og.rotation.y = f.rot;
    const len = wallLength(wall, L, W);
    for (const o of list) {
      const spec = OPENING_TYPES[o.type];
      if (!spec) continue;
      const w = openingSpan(o.type, len);
      const wallTop = Math.min(geo.wallTop(wall, o.x - w / 2), geo.wallTop(wall, o.x + w / 2)); // lowest wall top over the opening
      // New England: openings on the long walls stop under the soffit
      const underSoffit = ne && (wall === 'front' || wall === 'back');
      const top = underSoffit ? wallTop - SOFFIT_ROOM : wallTop;
      const room = top - base - (underSoffit ? 0.05 : 0.35);
      if (spec.kind === 'window') {
        // Align window bottoms, regardless of window height. Only lower a window when its
        // opening/casing cannot fit under the roof or New England soffit at this position.
        const head = ne && (o.windowTrim ?? cfg.windowTrim !== false) ? 0.34 : 0;
        const winTop = Math.min(base + WINDOW_SILL_HEIGHT + spec.h, top - head);
        addWindow(og, trim, cfg.colors.shutter, o.x, winTop, 0.03, spec, o, cfg.shutters, ne, cfg.windowTrim !== false);
      }
      else if (o.type === 'garage') addGarage(og, cfg, trim, o.x, base, w, Math.max(3, Math.min(spec.h, room)), T);
      else if (o.finish === 'fiberglass') {
        // Pre-hung doors keep their finished height; the planner raises the walls so they fit
        const headRoom = DOOR_HEAD_ROOM[ne ? 'newengland' : 'signature'];
        const fRoom = wallTop - base - (underSoffit ? headRoom : 2.5 / 12); // keep the head casing under the wall top
        addFiberglassDoor(og, cfg, trim, o, base, 0.03, Math.max(3, Math.min(doorHeight(o), isPrehung(o) ? doorHeight(o) : fRoom)));
      }
      else addDoor(og, cfg, trim, o.x, base, 0.03, o.type, T, Math.max(3, Math.min(spec.h, wallTop - base - woodDoorRoom(underSoffit))), ne);
    }
    og.traverse((m) => { m.userData.wall = wall; });
    g.add(og);
  }

  g.userData = { L, W, height: Math.max(...prof.map((p) => p[1])) + t, porch };
  return g;
}

// Illustrative roof detail from Lantz p. 33. Work in roof profile coordinates,
// with the front wall at +Z. Wall openings remain independent inventory items.
function addDormer(group, cfg, profile, siding, trim, roof, ridge) {
  const kind = cfg.dormer;
  if (!ridge || !kind || kind === 'none') return;
  const detail = new THREE.Group();
  detail.name = 'dormer-' + kind;
  group.add(detail);
  const [edge, wall] = profile.at(-1);
  const transom = kind === 'transom';
  const recessed = transom || kind === 'frontier';
  const face = edge - (recessed ? Math.min(1.25, edge * 0.22) : 0);
  const run = face - ridge.z;
  if (run <= 0) return;
  const [z, h] = profile.at(-2);
  const base = wall + (edge - face) * (h - wall) / (edge - z) + 0.18;
  const half = Math.min(kind === 'reverse_gable' ? 2.7 : 4, cfg.length / 2 - 0.35);
  const glass = mat('#344551');
  const beam = (...args) => detail.add(box(...args));

  if (kind === 'reverse_gable') {
    const peak = Math.min(ridge.y - 0.08, base + half * 0.82);
    const rise = peak - base;
    const panel = shapeMesh([[-half, base], [half, base], [0, peak]], siding);
    panel.position.z = face + 0.56;
    detail.add(panel);
    for (const sign of [-1, 1]) {
      const length = Math.hypot(half, rise) + 0.36;
      for (const [depth, material, center] of [[run + 0.8, roof, face + 0.4 - run / 2], [0.1, trim, face + 0.83]]) {
        const rake = box(length, 0.18, depth, material, sign * half / 2, base + rise / 2, center);
        rake.rotation.z = -sign * Math.atan2(rise, half);
        detail.add(rake);
      }
    }
    const ring = new THREE.Mesh(new THREE.CylinderGeometry(0.38, 0.38, 0.1, 32), trim);
    ring.rotation.x = Math.PI / 2;
    ring.position.set(0, base + rise * 0.44, face + 0.6);
    detail.add(ring);
    const pane = new THREE.Mesh(new THREE.CircleGeometry(0.3, 32), glass);
    pane.position.set(0, ring.position.y, face + 0.66);
    detail.add(pane);
    return;
  }

  const count = transom ? 2 : 3;
  const paneW = transom ? 3 : kind === 'country' ? 2 : 1.5;
  const paneH = transom ? 0.85 : paneW;
  const top = Math.min(ridge.y - 0.12, base + paneH + 0.48);
  const height = top - base;
  if (height <= 0.4) return;
  const center = base + height / 2;
  beam(half * 2, height, 0.12, siding, 0, center, face);
  const back = ridge.y - 0.1;
  for (const sign of [-1, 1]) {
    const side = shapeMesh([[ridge.z, back], [face, top], [face, base],
      ...profile.filter(([p]) => p > ridge.z && p < face).reverse()], siding);
    side.rotation.y = -Math.PI / 2;
    side.position.x = sign * half;
    detail.add(side);
    beam(0.16, height, 0.16, trim, side.position.x, center, face);
  }
  const pitch = Math.atan2(back - top, run);
  const slab = box(half * 2 + 0.54, 0.16, Math.hypot(run, back - top) + 0.36, roof,
    0, (back + top) / 2 + 0.07, ridge.z + run / 2 + 0.12);
  slab.rotation.x = pitch;
  detail.add(slab);
  beam(half * 2 + 0.54, 0.2, 0.1, trim, 0, top, face + 0.32);
  const width = Math.min(paneW, (2 * half - 0.6) / count - 0.18);
  const paneHeight = Math.min(paneH, height - 0.36);
  for (let i = 0; i < count; i++) {
    const x = (i - (count - 1) / 2) * (width + 0.18);
    beam(width + 0.16, paneHeight + 0.16, 0.1, trim, x, center, face + 0.09);
    const pane = box(width, paneHeight, 0.06, glass, x, center, face + 0.14);
    pane.name = 'dormer-window';
    detail.add(pane);
    const cols = transom ? 4 : 2;
    for (let j = 1; j < cols; j++) {
      beam(0.035, paneHeight, 0.04, trim, x + width * (j / cols - 0.5), center, face + 0.18);
    }
    if (!transom) beam(width, 0.035, 0.04, trim, x, center, face + 0.18);
  }
}

const SOFFIT_ROOM = 0.42; // New England soffits sit about 5" below the top of a long wall, or lower where nothing reaches them

/* ---------- Venting ----------
 * cfg.vents = { gable: 'none'|'painted'|'vinyl'|'deluxe'|'garden', ridge: bool, cupola: 'none'|'medium'|'large', copper: bool }
 * ridge = { x0, x1, y (roof surface at the ridge), z, cx } or null for roofs without a ridge (lean-to). */
let ventLouverTex = null;
function ventLouvers() {
  if (!ventLouverTex) {
    ventLouverTex = canvasTexture(128, 64, (g, w, h) => {
      g.fillStyle = '#ffffff'; g.fillRect(0, 0, w, h);
      for (let y = 4; y < h - 2; y += 8) { g.fillStyle = '#8a8a8a'; g.fillRect(0, y, w, 3); g.fillStyle = '#d6d6d6'; g.fillRect(0, y + 3, w, 1); }
    });
  }
  return ventLouverTex;
}

/** One gable vent in its own local space: centred on (0,0), facing +z. Returns [group, height]. */
function gableVent(type, trim) {
  const grp = new THREE.Group();
  const louver = (w, h) => {
    return mat(trim.color, { map: tiled(ventLouvers(), Math.max(1, w / 0.6), Math.max(1, h / 0.3)) });
  };
  if (type === 'painted') {            // wide rectangle, three louvered sections
    const w = 2, h = 0.9;
    grp.add(box(w, h, 0.05, trim, 0, 0, 0.02));
    const sw = (w - 0.25) / 3;
    for (let k = 0; k < 3; k++) grp.add(box(sw, h - 0.2, 0.04, louver(sw, h - 0.2), -w / 2 + 0.08 + sw / 2 + k * (sw + 0.045), 0, 0.05));
    return [grp, h];
  }
  if (type === 'vinyl') {              // square louvered vent with a flange
    grp.add(box(1.3, 1.3, 0.04, trim, 0, 0, 0.02));
    grp.add(box(1.0, 1.0, 0.05, louver(1, 1), 0, 0, 0.05));
    return [grp, 1.3];
  }
  if (type === 'garden') {             // louvered panel in a surround with an arched top
    const w = 1.2, h = 1.7, r = w / 2;
    const s = new THREE.Shape();
    s.moveTo(-r, -h / 2); s.lineTo(r, -h / 2); s.lineTo(r, h / 2 - r); s.absarc(0, h / 2 - r, r, 0, Math.PI, false); s.closePath();
    const surround = new THREE.Mesh(new THREE.ExtrudeGeometry(s, { depth: 0.05, bevelEnabled: false }), trim);
    grp.add(surround);
    grp.add(box(0.85, 1.0, 0.04, louver(0.85, 1), 0, -0.2, 0.07));
    return [grp, h];
  }
  if (type === 'deluxe') {             // half-round louvered vent
    const r = 0.9;
    const ring = new THREE.Shape();
    ring.absarc(0, 0, r + 0.12, 0, Math.PI, false); ring.lineTo(-r - 0.12, -0.12); ring.lineTo(r + 0.12, -0.12); ring.closePath();
    grp.add(new THREE.Mesh(new THREE.ExtrudeGeometry(ring, { depth: 0.05, bevelEnabled: false }), trim));
    const inner = new THREE.Shape(); inner.absarc(0, 0, r, 0, Math.PI, false); inner.closePath();
    const back = new THREE.Mesh(new THREE.ShapeGeometry(inner), mat('#2a2d32')); back.position.z = 0.06; grp.add(back);
    for (let k = 0; k < 6; k++) {
      const y = 0.06 + (r * k) / 6.5;
      const w = 2 * Math.sqrt(Math.max(0, r * r - y * y)) - 0.06;
      grp.add(box(w, 0.07, 0.04, trim, 0, y, 0.08));
    }
    grp.position.y = -r / 2;           // centre the half-round on (0,0)
    const wrap = new THREE.Group(); wrap.add(grp);
    return [wrap, r + 0.12];
  }
  return [null, 0];
}

function addVents(g, cfg, trim, prof, L, ridge) {
  const v = cfg.vents || {};
  // Gable vents, high on both gable ends (hip roofs have no gables)
  if (v.gable && v.gable !== 'none' && cfg.style !== 'hip') {
    let peak = prof[0];
    for (const p of prof) if (p[1] > peak[1]) peak = p;
    const half = Math.abs(prof[0][0]);
    const zc = Math.max(-half + 1.4, Math.min(half - 1.4, peak[0]));   // stay clear of the corners (lean-to)
    const eave = Math.min(prof[0][1], prof[prof.length - 1][1]);
    const room = heightAt(prof, zc, peak[1]) - eave;
    for (const sx of [-1, 1]) {
      const [vent, h] = gableVent(v.gable, trim);
      if (!vent) break;
      const scale = Math.min(1, (room * 0.62) / h);
      if (scale < 0.35) break;                     // no room on very low roofs
      vent.scale.setScalar(scale);
      vent.position.set(sx * (L / 2 + 0.02), eave + room * 0.42, zc);
      vent.rotation.y = sx < 0 ? -Math.PI / 2 : Math.PI / 2;
      g.add(vent);
    }
  }
  if (!ridge) return;
  const roofColor = new THREE.Color(cfg.colors.roof);
  // Ridge vent: a low, wide cap along the ridge, stopping short of the ends, with a dark vent slot
  if (v.ridge && ridge.x1 - ridge.x0 > 1) {
    const len = ridge.x1 - ridge.x0 - 0.8, cx = (ridge.x0 + ridge.x1) / 2;
    g.add(box(len, RIDGE_VENT_HEIGHT, 1.0, mat(roofColor.clone().multiplyScalar(0.75)), cx, ridge.y + RIDGE_VENT_HEIGHT / 2, ridge.z));
    g.add(box(len, 0.04, 1.04, mat('#15171a'), cx, ridge.y + 0.01, ridge.z));
  }
  // Cupola centred on the ridge
  const cup = CUPOLA_SIZE[v.cupola];
  if (cup) {
    const s = cup, x = ridge.cx, z = ridge.z, y0 = ridge.y;
    const body = trim;
    const sink = s;                                  // base runs down into the roof so it sits on any pitch
    g.add(box(s, 0.55 * s + sink, s, body, x, y0 + (0.55 * s - sink) / 2, z));
    g.add(box(s + 0.08, 0.06, s + 0.08, body, x, y0 + 0.55 * s, z));
    const ls = 0.8 * s, lh = 0.5 * s, ly = y0 + 0.58 * s + lh / 2;
    g.add(box(ls, lh, ls, mat(trim.color, { map: tiled(ventLouvers(), 1, 2) }), x, ly, z));
    for (const [px, pz] of [[-1, -1], [-1, 1], [1, -1], [1, 1]]) g.add(box(0.08 * s, lh, 0.08 * s, body, x + px * (ls / 2), ly, z + pz * (ls / 2)));
    const capY = ly + lh / 2;
    g.add(box(1.02 * s, 0.07, 1.02 * s, body, x, capY + 0.035, z));
    const roofMatC = v.copper ? new THREE.MeshStandardMaterial({ color: '#b5703c', metalness: 0.6, roughness: 0.35 }) : mat(roofColor);
    const cone = new THREE.Mesh(new THREE.ConeGeometry(0.75 * s, 0.5 * s, 4), roofMatC);
    cone.rotation.y = Math.PI / 4;
    cone.position.set(x, capY + 0.07 + 0.25 * s, z);
    cone.castShadow = true;
    g.add(cone);
    const finial = new THREE.Mesh(new THREE.SphereGeometry(0.06 * s, 12, 8), v.copper ? roofMatC : mat('#2b2d31'));
    finial.position.set(x, capY + 0.07 + 0.5 * s + 0.04, z);
    g.add(finial);
  }
}

/* The outline of a roof edge moved out by `distance`, square to each slope. Neighboring lines are then
 * intersected, which miters the boards at the ridge and each pitch break instead of leaving square ends. */
function offsetOutline(outline, distance) {
  const segments = outline.slice(0, -1).map(([z1, y1], i) => {
    const [z2, y2] = outline[i + 1];
    const dz = z2 - z1, dy = y2 - y1;
    const slopeScale = Math.hypot(dz, dy) / Math.abs(dz);
    return {
      start: [z1, y1 + distance * slopeScale],
      direction: [dz, dy],
    };
  });
  const cross = (a, b) => a[0] * b[1] - a[1] * b[0];
  const result = [segments[0].start];
  for (let i = 1; i < outline.length - 1; i++) {
    const previous = segments[i - 1], next = segments[i];
    const denominator = cross(previous.direction, next.direction);
    if (Math.abs(denominator) < 1e-8) {
      result.push([
        (previous.start[0] + previous.direction[0] + next.start[0]) / 2,
        (previous.start[1] + previous.direction[1] + next.start[1]) / 2,
      ]);
      continue;
    }
    const delta = [next.start[0] - previous.start[0], next.start[1] - previous.start[1]];
    const distanceAlongPrevious = cross(delta, next.direction) / denominator;
    result.push([
      previous.start[0] + distanceAlongPrevious * previous.direction[0],
      previous.start[1] + distanceAlongPrevious * previous.direction[1],
    ]);
  }
  const final = segments[segments.length - 1];
  result.push([
    final.start[0] + final.direction[0],
    final.start[1] + final.direction[1],
  ]);
  return result;
}

/* A flat board between two offsets of a roof edge outline, extruded `depth` along the shed. It covers
 * x - depth to x. */
function edgeBoard(outer, inner, depth, material, x) {
  const shape = new THREE.Shape();
  shape.moveTo(...outer[0]);
  for (const point of outer.slice(1)) shape.lineTo(...point);
  for (const point of inner.slice().reverse()) shape.lineTo(...point);
  shape.closePath();
  const m = new THREE.Mesh(new THREE.ExtrudeGeometry(shape, { depth, bevelEnabled: false }), material);
  m.rotation.y = -Math.PI / 2;    // local x -> world z, extrusion -> world -x
  m.position.x = x;
  m.castShadow = true;
  return m;
}

/* Rake boards on both gable ends plus the fascia on both eaves.
 * The rake is one flat board per gable that follows the roof line (any number of slopes): its top
 * tucks behind the drip edge and it hangs `below` under the roof. Near each low eave its bottom edge
 * levels off at the fascia's bottom edge, and its end is cut plumb, flush with the fascia's face, so the
 * rake and fascia meet in a clean corner instead of crossing. */
function addRakesAndFascia(g, trim, prof, eaveB, eaveF, t, below, lenTotal, xc) {
  const pts = [eaveB, ...prof.slice(1, -1), eaveF];          // roof underside, eave to eave
  const last = pts.length - 2;
  const segAt = (z) => { let i = 0; while (i < last && z > pts[i + 1][0]) i++; return i; };
  const P = (z) => { const i = segAt(z); const [z1, y1] = pts[i], [z2, y2] = pts[i + 1]; return y1 + ((y2 - y1) * (z - z1)) / (z2 - z1); };
  const sec = (i) => { const [z1, y1] = pts[i], [z2, y2] = pts[i + 1]; return Math.hypot(z2 - z1, y2 - y1) / Math.abs(z2 - z1); };
  const top = (z) => P(z) + t * sec(segAt(z));                // roof surface (vertical offset)
  const fd = TRIM_BOARD;
  const zB = eaveB[0] - fd, zF = eaveF[0] + fd;               // rake ends flush with the fascia faces

  // Fascia: plumb board across each eave, from the drip edge down `below`
  let peakZ = pts[0][0], peakY = -Infinity;
  for (const [z, y] of pts) if (y > peakY) { peakY = y; peakZ = z; }
  const floors = {};
  for (const [side, e, zEnd, seg] of [['back', eaveB, zB, 0], ['front', eaveF, zF, last]]) {
    const ft = top(zEnd) - (DRIP.shingle + 0.02) * sec(seg), fb = e[1] - below;
    g.add(box(lenTotal + 2 * fd, ft - fb, fd, trim, xc, (ft + fb) / 2, (e[0] + zEnd) / 2));
    const [, ya] = pts[seg], [, yb] = pts[seg + 1];
    const slopesDownToEnd = side === 'back' ? ya < yb : yb < ya;
    floors[side] = slopesDownToEnd ? fb : -Infinity;          // a high eave (lean-to front) needs no levelling
  }

  const outline = [[zB, P(zB)], ...pts.slice(1, -1), [zF, P(zF)]];
  const outer = offsetOutline(outline, t - DRIP.shingle - 0.02);
  const inner = offsetOutline(outline, -below);
  for (let i = 0; i < inner.length; i++) {
    const floor = outline[i][0] <= peakZ ? floors.back : floors.front;
    if (floor !== -Infinity) inner[i][1] = Math.max(inner[i][1], floor);
  }

  // Keep the rake boards outside the roof slab ends, as on the original placement.
  for (const x of [xc - lenTotal / 2, xc + lenTotal / 2 + fd]) g.add(edgeBoard(outer, inner, fd, trim, x));
}

/* Roof edges, from photos of a Signature and a New England Deluxe shed (Green Acres, December 2026).
 * Both have a drip edge in the trim color under the shingles all the way around, a siding-colored roof underside
 * past the gables, and boxed soffits in the siding color along the eaves. Deluxe has the wide trim boards of
 * addRakesAndFascia under the drip edge. Signature has none: a thin siding-colored edge up the gables, and along
 * the eaves a siding fascia with clipped corners. */
const TRIM_BOARD = 0.1; // thickness of the rake and fascia boards
const DRIP = { shingle: 0.5 / 12, height: 1.9 / 12, proud: 0.01 }; // shingle edge left showing, height, and how far it stands out
/** Height of the boxed soffit: just inside the bottom of the fascia. */
function soffitLevel(eaveY, wallTop, trimLevel) {
  const level = eaveY - fasciaDrop(trimLevel) + 0.04;
  return trimLevel === 'newengland' ? Math.max(level, wallTop - SOFFIT_ROOM) : level;
}
function addRoofEdges(g, siding, trim, geo, L, W, trimLevel) {
  const { thickness: t, length: lenTotal, xCenter: xc, slopes } = geo.roof;
  const ne = trimLevel === 'newengland', fd = TRIM_BOARD;
  const board = mat(siding.color), end = lenTotal / 2 + (ne ? fd : 0); // the outer face of the gable edge
  const eaveB = slopes[0].from, eaveF = slopes.at(-1).to;
  const extend = ([z, y], z2, { along: [uz, uy] }) => [z2, y + ((z2 - z) * uy) / uz];
  const outline = [extend(eaveB, eaveB[0] - fd, slopes[0]), ...slopes.slice(1).map((s) => s.from), extend(eaveF, eaveF[0] + fd, slopes.at(-1))];
  const band = (top, bottom, depth, material, right, left, along = outline) => {
    const outer = offsetOutline(along, top), inner = offsetOutline(along, bottom);
    g.add(edgeBoard(outer, inner, depth, material, right), edgeBoard(outer, inner, depth, material, left + depth));
  };
  const dripTop = t - DRIP.shingle, dripBottom = dripTop - DRIP.height;
  band(dripTop, dripBottom, 0.05, trim, xc + end + DRIP.proud, xc - end - DRIP.proud);
  if (!ne) band(dripBottom + 0.02, -rakeDrop(trimLevel), 0.08, board, xc + end + DRIP.proud / 2, xc - end - DRIP.proud / 2);
  // The strip where the gable siding meets the roof stops short of the fascia
  const strip = [extend(eaveB, eaveB[0] + 0.05, slopes[0]), ...outline.slice(1, -1), extend(eaveF, eaveF[0] - 0.05, slopes.at(-1))];
  band(0, -0.09, 0.06, board, L / 2 + 0.06, -L / 2 - 0.06, strip);
  // The underside of the roof shows past the gable walls
  for (const { from: [z1, y1], to: [z2, y2], angle } of slopes) {
    const deck = box(lenTotal - 0.04, 0.01, Math.hypot(z2 - z1, y2 - y1), board, xc, (y1 + y2) / 2 - 0.006, (z1 + z2) / 2);
    deck.rotation.x = angle;
    g.add(deck);
  }
  for (const [side, eave, slope, wallTop] of [[-1, eaveB, slopes[0], geo.backWallTop], [1, eaveF, slopes.at(-1), geo.frontWallTop]]) {
    const outer = eave[0] + side * fd, steep = Math.hypot(1, slope.along[1] / slope.along[0]);
    const top = extend(eave, outer, slope)[1] + (t - DRIP.shingle) * steep, height = DRIP.height * steep;
    const drip = box(2 * (end + DRIP.proud), height, 0.05, trim, xc, top - height / 2, outer - side * (0.025 - (ne ? DRIP.proud : 0)));
    drip.name = 'drip-edge';
    g.add(drip);
    if (!ne) {
      const bottom = eave[1] - fasciaDrop(trimLevel), x = end - DRIP.proud, clip = (top - 0.02 - bottom) * 0.45;
      const shape = new THREE.Shape([[-x, top - 0.02], [-x, bottom + clip], [-x + clip, bottom], [x - clip, bottom], [x, bottom + clip], [x, top - 0.02]]
        .map(([a, b]) => new THREE.Vector2(a, b)));
      const depth = fd - 0.02, fascia = new THREE.Mesh(new THREE.ExtrudeGeometry(shape, { depth, bevelEnabled: false }), siding);
      fascia.name = 'signature-fascia';
      fascia.position.set(xc, 0, side > 0 ? eave[0] : eave[0] - depth);
      fascia.castShadow = true;
      g.add(fascia);
    }
    if (side > 0 && geo.deepFront) continue; // its brackets and soffit are already there
    const level = soffitLevel(eave[1], wallTop, trimLevel), wall = side * W / 2;
    const soffit = box(L + geo.porch, 0.02, Math.abs(eave[0] - wall), board, xc, level, (wall + eave[0]) / 2);
    soffit.name = 'soffit';
    g.add(soffit);
    // The gable siding runs out to the fascia and closes the end of the soffit
    for (const gable of [-1, 1]) {
      const close = shapeMesh([[wall, level], [eave[0], level], [eave[0], Math.max(level, eave[1])], [wall, wallTop]], siding);
      close.rotation.y = -Math.PI / 2;
      close.position.x = gable * L / 2;
      g.add(close);
    }
  }
}

/* Curved brackets that close in the deep front overhang at both gable ends (Quaker). */
function addOverhangBrackets(g, siding, soffit, L, W, wallTop, tipZ, tipY) {
  const z0 = W / 2;
  const drop = Math.max(0.8, wallTop - tipY + 0.6); // how far down the wall the curve starts
  const s = new THREE.Shape();
  s.moveTo(z0, wallTop - drop);
  s.quadraticCurveTo(z0 + 0.05, tipY - 0.12, tipZ - 0.08, tipY - 0.12);
  s.lineTo(tipZ - 0.08, tipY + 0.05);
  s.lineTo(z0, wallTop + 0.05);
  s.closePath();
  for (const x of [-L / 2 - 0.01, L / 2 + 0.01]) {
    const m = new THREE.Mesh(new THREE.ShapeGeometry(s), siding);
    m.rotation.y = -Math.PI / 2;
    m.position.x = x;
    m.castShadow = true;
    g.add(m);
  }
  // Soffit board under the overhang
  const depth = tipZ - z0;
  g.add(box(L, 0.08, depth, soffit, 0, tipY - 0.14, z0 + depth / 2));
}

/* Four-sided hip roof (Provincial): Cape Cod pitch on every side, short ridge along the length. */
function addHipRoof(g, cfg, roofMat, trim, boards, under, { hip, xCenter: xc }, below) {
  const { halfWidth: hw, halfLength: hl, eaveUnder, eaveY, ridgeY, ridgeHalf: rl } = hip;
  const E = (sx, sz) => new THREE.Vector3(xc + sx * hl, eaveY, sz * hw);
  const R = (sx) => new THREE.Vector3(xc + sx * rl, ridgeY, 0);
  const faces = [
    [E(-1, 1), E(1, 1), R(1), R(-1)],     // front
    [E(1, -1), E(-1, -1), R(-1), R(1)],   // back
    [E(-1, -1), E(-1, 1), R(-1)],         // left hip end
    [E(1, 1), E(1, -1), R(1)],            // right hip end
  ];
  const [tu, tv] = roofMat.userData.tile;
  const pos = [], uv = [];
  for (const f of faces) {
    // UVs in feet: u along the eave, v up the slope, so shingle courses run level
    const a = f[0], b = f[1];
    const along = b.clone().sub(a).normalize();
    const tri = f.length === 4 ? [[0, 1, 2], [0, 2, 3]] : [[0, 1, 2]];
    const slopeLen = (p) => Math.hypot(p.y - eaveY, distToEave(p, a, along));
    for (const t of tri) {
      for (const i of t) {
        const p = f[i];
        pos.push(p.x, p.y, p.z);
        uv.push(p.clone().sub(a).dot(along) / tu, slopeLen(p) / tv);
      }
    }
  }
  const geo = new THREE.BufferGeometry();
  geo.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3));
  geo.setAttribute('uv', new THREE.Float32BufferAttribute(uv, 2));
  geo.computeVertexNormals();
  const m = roofMat.clone();
  m.side = THREE.DoubleSide;
  if (roofMat.map) m.map = tiled(roofMat.map, 1, 1);
  const roof = new THREE.Mesh(geo, m);
  roof.castShadow = true; roof.receiveShadow = true;
  g.add(roof);
  // Soffit under the overhang, level with the deck underside at the eave
  const soffit = new THREE.Mesh(boxGeometry(2 * hl, 0.08, 2 * hw), under);
  soffit.position.set(xc, eaveUnder - 0.04, 0); g.add(soffit);
  // Fascia on all four sides: from the shingle surface down `below` under the deck, mitred corners
  const fd = TRIM_BOARD, ft = eaveY, fb = eaveUnder - below, fy = (ft + fb) / 2, fh = ft - fb;
  const around = (height, y, out, material) => {
    for (const side of [-1, 1]) {
      g.add(box(2 * (hl + fd + out), height, fd, material, xc, y, side * (hw + fd / 2 + out)));
      g.add(box(fd, height, 2 * hw, material, xc + side * (hl + fd / 2 + out), y, 0));
    }
  };
  around(fh, fy, 0, boards); // siding-colored on Signature
  around(DRIP.height, ft - DRIP.shingle - DRIP.height / 2, DRIP.proud, trim);
  // Ridge and hip caps, sitting on the shingle surface. Hip caps stop short of the eave corner so
  // their square ends don't stick out past the fascia.
  const capMat = mat(new THREE.Color(cfg.colors.roof).multiplyScalar(0.8));
  const lift = new THREE.Vector3(0, 0.05, 0);
  const cap = (p, q, trimStart = 0) => {
    const dir = q.clone().sub(p);
    const full = dir.length();
    if (full - trimStart < 0.05) return;
    const a = p.clone().addScaledVector(dir.normalize(), trimStart);
    const c = box(0.4, 0.1, full - trimStart, capMat);
    c.position.copy(a).add(q).multiplyScalar(0.5).add(lift);
    c.lookAt(q.clone().add(lift));
    g.add(c);
  };
  if (!cfg.vents?.ridge) cap(R(-1), R(1));
  for (const [sx, sz] of [[-1, 1], [-1, -1], [1, 1], [1, -1]]) cap(E(sx, sz), R(sx), 0.35);
  return { ridgeY: ridgeY + 0.03, ridgeHalf: rl };
}

// Horizontal distance from point p to the eave line through a (direction along), for shingle UVs
function distToEave(p, a, along) {
  const d = new THREE.Vector3(p.x - a.x, 0, p.z - a.z);
  const al = new THREE.Vector3(along.x, 0, along.z).normalize();
  return d.sub(al.multiplyScalar(d.dot(al))).length();
}

/* ---------- Garage doors ----------
 * Drawn into one bitmap per style / panel / window choice (cached): four sections of raised panels,
 * short panel = 4 per section, long panel = 2. Homestead adds a carriage-house look (centre seam,
 * strap hinges, handles) and the chosen window design across the top section. The bitmap is grey-scale
 * with black hardware and dark glass, tinted by the door colour. */
const GARAGE_TEX = new Map();
function garageTexture(opt, gw, gh) {
  const key = `${opt.style}|${opt.panel}|${opt.windows}|${gw.toFixed(2)}|${gh.toFixed(2)}`;
  if (GARAGE_TEX.has(key)) return GARAGE_TEX.get(key);
  const W = 512, H = Math.round((512 * gh) / gw);
  const tex = canvasTexture(W, H, (g) => {
    g.fillStyle = '#ffffff'; g.fillRect(0, 0, W, H);
    const rows = 4, rh = H / rows;
    const per = opt.panel === 'lp' ? 2 : 4;
    const mx = W * 0.035, my = rh * 0.14;           // margins around the panels
    const pw = (W - mx * (per + 1)) / per, ph = rh - 2 * my;
    const homestead = opt.style === 'homestead';
    for (let r = 0; r < rows; r++) {
      const y0 = r * rh;
      // section joint
      g.fillStyle = '#9a9a9a'; g.fillRect(0, y0, W, 3);
      g.fillStyle = '#e4e4e4'; g.fillRect(0, y0 + 3, W, 2);
      for (let k = 0; k < per; k++) {
        const px = mx + k * (pw + mx), py = y0 + my;
        if (homestead && r === 0 && opt.windows !== 'none') drawGarageWindow(g, opt.windows, px, py, pw, ph);
        else {
          // raised panel: light top/left edge, shadow bottom/right
          g.fillStyle = '#f6f6f6'; g.fillRect(px, py, pw, ph);
          g.fillStyle = '#ffffff'; g.fillRect(px, py, pw, 3); g.fillRect(px, py, 3, ph);
          g.fillStyle = '#b5b5b5'; g.fillRect(px, py + ph - 3, pw, 3); g.fillRect(px + pw - 3, py, 3, ph);
          g.strokeStyle = '#d0d0d0'; g.lineWidth = 1; g.strokeRect(px + 7, py + 7, pw - 14, ph - 14);
        }
      }
    }
    if (homestead) {
      // centre seam, strap hinges at both edges, handles near the middle
      g.fillStyle = '#8f8f8f'; g.fillRect(W / 2 - 1.5, rh, 3, H - rh);
      g.fillStyle = '#16171a';
      for (const hy of [rh * 1.5, rh * 3.4]) {
        for (const side of [-1, 1]) {
          const x0 = side < 0 ? W * 0.03 : W * 0.97;
          const len = W * 0.13;
          g.beginPath();
          g.moveTo(x0, hy - 4); g.lineTo(x0 - side * len, hy - 2); g.lineTo(x0 - side * (len + 12), hy);
          g.lineTo(x0 - side * len, hy + 2); g.lineTo(x0, hy + 4); g.closePath(); g.fill();
        }
      }
      for (const dx of [-14, 8]) g.fillRect(W / 2 + dx, rh * 2.1, 6, rh * 0.7);
    } else {
      g.fillStyle = '#4a4a4a'; g.fillRect(W / 2 - 3, rh * 2.15, 6, rh * 0.5); // lift handle
    }
  });
  tex.wrapS = tex.wrapT = THREE.ClampToEdgeWrapping;
  GARAGE_TEX.set(key, tex);
  return tex;
}

function drawGarageWindow(g, kind, x, y, w, h) {
  const glass = '#25292f', bar = '#f2f2f2';
  const arched = ['cascade', 'wyndbridge', 'somerton'].includes(kind);
  const arch = arched ? h * 0.22 : 0;
  // glass shape
  g.fillStyle = '#ffffff'; g.fillRect(x, y, w, h);
  g.fillStyle = glass;
  g.beginPath();
  if (kind === 'cathedral') {
    g.moveTo(x + 4, y + h - 4); g.lineTo(x + 4, y + h * 0.6);
    g.quadraticCurveTo(x + w / 2, y - h * 0.15, x + w - 4, y + h * 0.6);
    g.lineTo(x + w - 4, y + h - 4); g.closePath();
  } else {
    g.moveTo(x + 4, y + h - 4); g.lineTo(x + 4, y + 4 + arch);
    g.quadraticCurveTo(x + w / 2, y + 4 - arch * 0.6, x + w - 4, y + 4 + arch);
    g.lineTo(x + w - 4, y + h - 4); g.closePath();
  }
  g.fill();
  g.save(); g.clip();
  g.strokeStyle = bar; g.lineWidth = 4;
  const line = (x1, y1, x2, y2) => { g.beginPath(); g.moveTo(x1, y1); g.lineTo(x2, y2); g.stroke(); };
  const grid = (cols, rws) => {
    for (let k = 1; k < cols; k++) line(x + (w * k) / cols, y, x + (w * k) / cols, y + h);
    for (let k = 1; k < rws; k++) line(x, y + (h * k) / rws, x + w, y + (h * k) / rws);
  };
  const wide = w > h * 2.2; // long-panel window
  switch (kind) {
    case 'cascade': grid(wide ? 6 : 3, 2); break;
    case 'colonial': grid(wide ? 4 : 2, 2); break;
    case 'somerton': grid(wide ? 5 : 3, 2); break;
    case 'stockton': grid(wide ? 7 : 4, 2); break;
    case 'wyndbridge': grid(wide ? 4 : 2, 1); break;
    case 'stockbridge': grid(3, 1); break;
    case 'sunburst':
    case 'sherwood':
      for (let k = 1; k <= 4; k++) line(x, y + h, x + (w * k) / 4.5, y);
      if (kind === 'sherwood') for (let k = 1; k <= 3; k++) line(x + w, y + h, x + w - (w * k) / 4, y);
      break;
    case 'waterton': {
      const n = wide ? 4 : 2;
      for (let k = 0; k < n; k++) {
        const cx = x + ((k + 0.5) * w) / n, dw = w / n / 2 - 4;
        g.beginPath(); g.moveTo(cx - dw, y + h / 2); g.lineTo(cx, y + 4); g.lineTo(cx + dw, y + h / 2); g.lineTo(cx, y + h - 4); g.closePath(); g.stroke();
      }
      break;
    }
    default: break; // plain glass, cathedral
  }
  g.restore();
}

function addGarage(g, cfg, trim, x, base, gw, gh, T) {
  const opt = cfg.garageDoor || { style: 'standard', panel: 'sp', windows: 'none', hex: '#f1f1ee' };
  const gTex = garageTexture(opt, gw, gh);
  g.add(box(gw, gh, 0.06, mat(opt.hex, { map: gTex }), x, base + gh / 2, 0.04));
  const b = 0.28;
  g.add(box(b, gh + b, 0.08, trim, x - gw / 2 - b / 2, base + (gh + b) / 2, 0.06));
  g.add(box(b, gh + b, 0.08, trim, x + gw / 2 + b / 2, base + (gh + b) / 2, 0.06));
  g.add(box(gw + 2 * b, b, 0.08, trim, x, base + gh + b / 2, 0.06));
}

/* ---------- Fiberglass doors ----------
 * Each leaf is one slab with a cached bitmap: raised panels, and the chosen glass design with white
 * muntins (4-, 6-, 9-, 11- or 15-lite, or the standard 6-panel). Set in 2½" casing; pre-hung doors
 * also get a jamb frame. */
const FIBERGLASS_TEX = new Map();
const FG_LAYOUTS = {
  // glass: [top, bottom, cols, rows] as fractions of the leaf; panels: rows of [top, bottom], 2 across
  standard: { glass: null, panels: [[0.07, 0.27], [0.33, 0.62], [0.67, 0.9]] },
  '4lite': { glass: [0.07, 0.16, 4, 1], panels: [[0.23, 0.55], [0.6, 0.9]] },
  '6lite': { glass: [0.07, 0.3, 3, 2], panels: [[0.36, 0.61], [0.66, 0.9]] },
  '9lite': { glass: [0.07, 0.48, 3, 3], panels: [[0.56, 0.9]] },
  '11lite': { glass: [0.07, 0.5, 3, 2], arch: true, panels: [[0.57, 0.9]] },
  '15lite': { glass: [0.07, 0.9, 3, 5], panels: [] },
};
function fiberglassTexture(lite, lw, dh) {
  const key = `${lite}|${lw.toFixed(2)}|${dh.toFixed(2)}`;
  if (FIBERGLASS_TEX.has(key)) return FIBERGLASS_TEX.get(key);
  const W = 256, H = Math.round((256 * dh) / lw);
  const L = FG_LAYOUTS[lite] || FG_LAYOUTS.standard;
  const tex = canvasTexture(W, H, (g) => {
    g.fillStyle = '#f6f6f6'; g.fillRect(0, 0, W, H);
    const m = W * 0.14, gap = W * 0.07;
    const panel = (x, y, w, h) => {
      g.fillStyle = '#ececec'; g.fillRect(x, y, w, h);
      g.fillStyle = '#ffffff'; g.fillRect(x, y, w, 3); g.fillRect(x, y, 3, h);         // lit bevel
      g.fillStyle = '#c2c2c2'; g.fillRect(x, y + h - 3, w, 3); g.fillRect(x + w - 3, y, 3, h); // shaded bevel
    };
    const pw = (W - 2 * m - gap) / 2;
    for (const [t, b] of L.panels) for (let k = 0; k < 2; k++) panel(m + k * (pw + gap), t * H, pw, (b - t) * H);
    if (L.glass) {
      const [layoutTop, layoutBottom, cols, rows] = L.glass;
      const t = lite === '15lite' ? (4 / 12) / dh : layoutTop;
      const b = lite === '15lite' ? 1 - (6 / 12) / dh : layoutBottom;
      const gx = m, gw = W - 2 * m, gy = t * H, gh = (b - t) * H;
      g.fillStyle = '#d8d8d8'; g.fillRect(gx - 4, gy - 4, gw + 8, gh + 8);   // glass frame
      g.fillStyle = '#23272d';
      g.beginPath();
      if (L.arch) {
        const r = gw / 2;
        g.moveTo(gx, gy + gh); g.lineTo(gx, gy + r); g.arc(gx + r, gy + r, r, Math.PI, 0); g.lineTo(gx + gw, gy + gh); g.closePath();
      } else g.rect(gx, gy, gw, gh);
      g.fill();
      g.save(); g.clip();
      g.strokeStyle = '#f2f2f2'; g.lineWidth = 5;
      const line = (x1, y1, x2, y2) => { g.beginPath(); g.moveTo(x1, y1); g.lineTo(x2, y2); g.stroke(); };
      if (L.arch) {
        const r = gw / 2, cx = gx + r, cy = gy + r;
        for (let k = 1; k < 4; k++) { const a = Math.PI + (Math.PI * k) / 4; line(cx, cy, cx + Math.cos(a) * r, cy + Math.sin(a) * r); }
        g.beginPath(); g.arc(cx, cy, r * 0.45, Math.PI, 0); g.stroke();
        line(gx, cy, gx + gw, cy);
        const below = gy + gh - cy;
        for (let k = 1; k < cols; k++) line(gx + (gw * k) / cols, cy, gx + (gw * k) / cols, gy + gh);
        for (let k = 1; k < rows; k++) line(gx, cy + (below * k) / rows, gx + gw, cy + (below * k) / rows);
      } else {
        for (let k = 1; k < cols; k++) line(gx + (gw * k) / cols, gy, gx + (gw * k) / cols, gy + gh);
        for (let k = 1; k < rows; k++) line(gx, gy + (gh * k) / rows, gx + gw, gy + (gh * k) / rows);
      }
      g.restore();
    }
  });
  tex.wrapS = tex.wrapT = THREE.ClampToEdgeWrapping;
  FIBERGLASS_TEX.set(key, tex);
  return tex;
}

function addFiberglassDoor(g, cfg, trim, o, base, z, dh) {
  const spec = OPENING_TYPES[o.type];
  const dw = spec.w, n = spec.leaves || 1, x = o.x;
  const prehung = isPrehung(o);
  const jamb = prehung ? 0.12 : 0;               // pre-hung: the frame is part of the finished size
  const lw = (dw - 2 * jamb) / n;
  const sh = dh - jamb;                          // slab height inside the frame
  const color = cfg.colors.fiberglass || '#f4f4f2';
  for (let k = 0; k < n; k++) {
    const cx = x - dw / 2 + jamb + lw * (k + 0.5);
    const tex = fiberglassTexture(o.lite || 'standard', lw, sh);
    g.add(box(lw - 0.015, sh, 0.07, mat(color, { map: tex }), cx, base + sh / 2, z + 0.01));
  }
  const zt = z + 0.06;
  if (prehung) {
    const jm = mat('#ededeb');
    g.add(box(jamb, dh, 0.09, jm, x - dw / 2 + jamb / 2, base + dh / 2, zt - 0.01));
    g.add(box(jamb, dh, 0.09, jm, x + dw / 2 - jamb / 2, base + dh / 2, zt - 0.01));
    g.add(box(dw, jamb, 0.09, jm, x, base + dh - jamb / 2, zt - 0.01));
  }
  // 2½" casing outside the door
  const c = 2.5 / 12;
  const sideH = dh + c;
  g.add(box(c, sideH, 0.07, trim, x - dw / 2 - c / 2, base + sideH / 2, zt));
  g.add(box(c, sideH, 0.07, trim, x + dw / 2 + c / 2, base + sideH / 2, zt));
  g.add(box(dw + 2 * c, c, 0.07, trim, x, base + dh + c / 2, zt));
  if (o.lite === '15lite') return; // Full-lite reference omits the handle.
  // Handle (lever) at the meeting edge, or on the latch side of a single door
  const iron = mat('#2b2d31');
  const hx = n === 2 ? x + 0.18 : x + dw / 2 - jamb - 0.3;
  g.add(box(0.07, 0.07, 0.08, iron, hx, base + 3, zt + 0.04));
  g.add(box(0.22, 0.05, 0.05, iron, hx - 0.08, base + 3, zt + 0.1));
}

/* New England Deluxe door (as on the original New England Cape): plain trim-coloured board doors
   set in a flat casing (decorative hinges left off). */
function addDoorNE(g, cfg, trim, x, base, z, type, T, dh) {
  const dw = OPENING_TYPES[type].w;  // the opening; casing sits outside it
  const two = OPENING_TYPES[type].leaves === 2;
  // Door slab (in the trim colour by default, like the New England photos), with vertical grooves.
  // The recessed panels are shaded a touch darker than the frame boards so the leaves read clearly.
  const doorTex = tiled(T.panel, dw / 4, dh / 4);
  const slabColor = new THREE.Color(cfg.colors.door).multiplyScalar(0.95);
  g.add(box(dw, dh, 0.06, mat(slabColor, { map: doorTex }), x, base + dh / 2, z));
  const zc = z + 0.02, zt = z + 0.06;

  // Narrow flat casing around the opening
  const c = 2.5 / 12;
  const sideH = dh + c;
  g.add(box(c, sideH, 0.05, trim, x - dw / 2 - c / 2, base + sideH / 2, zc));
  g.add(box(c, sideH, 0.05, trim, x + dw / 2 + c / 2, base + sideH / 2, zc));
  g.add(box(dw + 2 * c, c, 0.05, trim, x, base + dh + c / 2, zc));

  // Leaves: plain grooved board doors with a slim frame (wide outer stile, narrow meeting stile,
  // top / middle / bottom rails) and a handle at the meeting edge.
  const frameMat = mat(cfg.colors.door);
  const iron = mat('#1b1d21');
  const gap = 0.02;
  const leaves = two
    ? [[x - dw / 2, x - gap, -1], [x + gap, x + dw / 2, 1]]
    : [[x - dw / 2, x + dw / 2, -1]];
  const topRail = 0.2, midRail = 0.18, bottomRail = 0.24;
  for (const [a, bx, side] of leaves) {
    const lw = bx - a;
    const outer = 0.2, inner = two ? 0.1 : 0.2;
    const xl = side < 0 ? outer : inner;     // stile width on the leaf's left edge
    const xr = side < 0 ? inner : outer;     // and on its right edge
    g.add(box(xl, dh, 0.07, frameMat, a + xl / 2, base + dh / 2, zt));
    g.add(box(xr, dh, 0.07, frameMat, bx - xr / 2, base + dh / 2, zt));
    const inW = lw - xl - xr, inX = a + xl + inW / 2;
    g.add(box(inW, topRail, 0.07, frameMat, inX, base + dh - topRail / 2, zt));
    g.add(box(inW, midRail, 0.07, frameMat, inX, base + dh * 0.5, zt));
    g.add(box(inW, bottomRail, 0.07, frameMat, inX, base + bottomRail / 2, zt));
  }
  // Handle on the active leaf
  if (two) g.add(box(0.28, 0.05, 0.05, iron, x + 0.22, base + dh * 0.5 + 0.02, zt + 0.07));
  else g.add(box(0.05, 0.3, 0.05, iron, x + dw / 2 - 0.35, base + dh * 0.5, zt + 0.07));
}

function addDoor(g, cfg, trim, x, base, z, type, T, dh = 6, ne = false) {
  if (ne) { addDoorNE(g, cfg, trim, x, base, z, type, T, dh); return; }
  const spec = OPENING_TYPES[type];
  const dw = spec.w;                 // the opening; trim sits outside it
  const two = spec.leaves === 2;
  const doorTex = tiled(T.panel, dw / 4, dh / 4);
  const doorMat = mat(cfg.colors.door, { map: doorTex });
  const panel = box(dw, dh, 0.06, doorMat, x, base + dh / 2, z);
  g.add(panel);
  const b = 2.5 / 12;      // Signature door trim: 2½" boards
  const mid = b;           // centre stile between double-door leaves
  const zt = z + 0.06;     // frame boards sit proud of the door panel
  const midY = base + dh * 0.45;
  // Trim around the opening overhangs it on both sides and across the top
  g.add(box(b, dh + b, 0.08, trim, x - dw / 2 - b / 2, base + (dh + b) / 2, zt));
  g.add(box(b, dh + b, 0.08, trim, x + dw / 2 + b / 2, base + (dh + b) / 2, zt));
  g.add(box(dw + 2 * b, b, 0.08, trim, x, base + dh + b / 2, zt));
  // Rails on the door itself
  g.add(box(dw, b, 0.08, trim, x, base + dh - b / 2, zt));
  g.add(box(dw, b, 0.08, trim, x, base + b / 2, zt));
  g.add(box(dw, b, 0.08, trim, x, midY, zt));
  if (two) g.add(box(mid, dh, 0.08, trim, x, base + dh / 2, zt));

  // X braces filling the lower panel of each leaf, corner to corner between the frame boards.
  // They run slightly long and sit just behind the frame, so their ends tuck under it with no gaps.
  const bays = two
    ? [[x - dw / 2, x - mid / 2], [x + mid / 2, x + dw / 2]]
    : [[x - dw / 2, x + dw / 2]];
  const y0 = base + b, y1 = midY - b / 2;
  const bw = b, tuck = 0.2;
  for (const [x0, x1] of bays) {
    const w = x1 - x0, h = y1 - y0;
    const len = Math.hypot(w, h) + tuck;
    const ang = Math.atan2(h, w);
    for (const s of [1, -1]) {
      const br = box(len, bw, 0.06, trim, (x0 + x1) / 2, (y0 + y1) / 2, zt - 0.015);
      br.rotation.z = s * ang;
      g.add(br);
    }
  }
}

/* Windows: double-hung sashes, each `cols` x `rows` panes, a meeting rail between them and an
   optional transom above (24x47). Signature: 2½" trim with a sill; New England Deluxe: wide flat casing.
   Louvered shutters, each half the window's width, when the window takes them. */
const glassMat = mat('#20242a');
let louverTex = null;
function louvers() {
  if (!louverTex) {
    louverTex = canvasTexture(32, 128, (g, w, h) => {
      g.fillStyle = '#ffffff'; g.fillRect(0, 0, w, h);
      for (let y = 6; y < h - 6; y += 6) { g.fillStyle = '#7a7a7a'; g.fillRect(4, y, w - 8, 2); g.fillStyle = '#cfcfcf'; g.fillRect(4, y + 2, w - 8, 1); }
      g.fillStyle = '#9a9a9a'; g.fillRect(0, 0, w, 3); g.fillRect(0, h - 3, w, 3); g.fillRect(0, 0, 3, h); g.fillRect(w - 3, 0, 3, h);
    });
  }
  return louverTex;
}

function addWindow(g, trim, shutterColor, x, top, z, spec, opening, shutters, ne = false, defaultTrim = true) {
  const showTrim = opening.windowTrim ?? defaultTrim;
  const ww = spec.w, wh = spec.h;
  const cy = top - wh / 2;
  const zt = z + 0.05;
  // New England Deluxe: wide flat casing all round (no cap or sill)
  const c = ne && showTrim ? 0.32 : 0;
  if (ne && showTrim) {
    const zc = z + 0.02;
    g.add(box(c, wh + 2 * c, 0.06, trim, x - ww / 2 - c / 2, cy, zc));
    g.add(box(c, wh + 2 * c, 0.06, trim, x + ww / 2 + c / 2, cy, zc));
    g.add(box(ww, c, 0.06, trim, x, cy + wh / 2 + c / 2, zc));
    g.add(box(ww, c, 0.06, trim, x, cy - wh / 2 - c / 2, zc));
  }
  // Glass and outer frame
  g.add(box(ww - 0.1, wh - 0.1, 0.04, glassMat, x, cy, z));
  const b = showTrim ? (ne ? 0.14 : 2.5 / 12) : 0.08;
  if (showTrim) {
    g.add(box(b, wh, 0.08, trim, x - ww / 2 + b / 2, cy, zt));
    g.add(box(b, wh, 0.08, trim, x + ww / 2 - b / 2, cy, zt));
    g.add(box(ne ? ww : ww + 0.2, ne ? b : b * 1.2, ne ? 0.08 : 0.14, trim, x, cy + wh / 2 - (ne ? b : b * 1.2) / 2, zt));
    if (ne) g.add(box(ww, b, 0.08, trim, x, cy - wh / 2 + b / 2, zt));
    else g.add(box(ww + 0.2, b * 1.2, 0.14, trim, x, cy - wh / 2 + b / 2, zt)); // sill
  }
  // Inside the frame: transom (if any), then upper and lower sashes
  const innerW = ww - 2 * b;
  let sashTop = cy + wh / 2 - b;
  const sashBottom = cy - wh / 2 + b;
  if (spec.transom) {
    const tBottom = cy + wh / 2 - spec.transom;
    g.add(box(innerW, 0.1, 0.07, trim, x, tBottom, zt));                  // transom bar
    for (let k = 1; k < spec.cols; k++) g.add(box(0.04, spec.transom - b - 0.05, 0.05, trim, x - innerW / 2 + (innerW * k) / spec.cols, (tBottom + sashTop) / 2, zt));
    sashTop = tBottom - 0.05;
  }
  const meet = (sashTop + sashBottom) / 2;
  g.add(box(innerW, 0.1, 0.07, trim, x, meet, zt));                        // meeting rail
  for (const [y0, y1] of [[meet + 0.05, sashTop], [sashBottom, meet - 0.05]]) {
    const sh = y1 - y0;
    for (let k = 1; k < spec.cols; k++) g.add(box(0.04, sh, 0.05, trim, x - innerW / 2 + (innerW * k) / spec.cols, (y0 + y1) / 2, zt));
    for (let k = 1; k < spec.rows; k++) g.add(box(innerW, 0.04, 0.05, trim, x, y0 + (sh * k) / spec.rows, zt));
  }
  if (hasShutters(spec, opening.shutters ?? shutters)) {
    const sw = shutterWidth(spec);
    const sm = mat(shutterColor, { map: louvers() });
    for (const s of [-1, 1]) g.add(box(sw, wh, 0.08, sm, x + s * (ww / 2 + c + sw / 2 + 0.02), cy, z + 0.04));
  }
}

function roofMaterial(cfg, T) {
  const tiles = { shingles: [T.shingle, [3, 1]], metal: [T.metal, [3, 4]] };
  const [tex, tile] = tiles[cfg.roof] || tiles.shingles;
  const m = mat(cfg.colors.roof, { map: tex });
  m.userData.tile = tile;
  return m;
}

/* ---------- Viewer ----------
 * Frames are drawn only when something changed: call invalidate() after changing anything visible.
 * Camera moves, animations, resizes and new designs already do. */
/** A copy no wider than `most`. Leaves and grass make big files, and emailed pictures are limited to 8 MB. */
function within(canvas, most) {
  if (canvas.width <= most) return canvas;
  const copy = document.createElement('canvas');
  copy.width = most; copy.height = Math.round(canvas.height * most / canvas.width);
  copy.getContext('2d').drawImage(canvas, 0, 0, copy.width, copy.height);
  return copy;
}

export class ShedViewer {
  constructor(container) {
    this.container = container;
    const renderer = new THREE.WebGLRenderer({ antialias: true, preserveDrawingBuffer: true, alpha: false });
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    renderer.setClearColor(BACKGROUND, 1);
    renderer.shadowMap.enabled = true;
    renderer.shadowMap.type = THREE.PCFSoftShadowMap;
    renderer.shadowMap.autoUpdate = false; // the sun is fixed, so only a new model needs new shadows (see show)
    container.appendChild(renderer.domElement);
    this.renderer = renderer;

    this.scene = new THREE.Scene();
    this.camera = new THREE.PerspectiveCamera(35, 1, 0.5, 600);

    this.scene.add(new THREE.HemisphereLight('#ffffff', '#c9cbd0', 2.2));
    const sun = new THREE.DirectionalLight('#ffffff', 1.25);
    sun.position.set(-18, 30, 22);
    sun.castShadow = true;
    sun.shadow.mapSize.set(2048, 2048);
    Object.assign(sun.shadow.camera, { left: -25, right: 25, top: 25, bottom: -25, near: 1, far: 100 });
    sun.shadow.radius = 6;
    this.scene.add(sun);
    const ground = new THREE.Mesh(new THREE.PlaneGeometry(400, 400), new THREE.ShadowMaterial({ opacity: 0.12 }));
    ground.rotation.x = -Math.PI / 2; ground.receiveShadow = true;
    this.scene.add(ground);
    this.ground = ground;
    this.backdrop = null;
    this.siteOptions = { ...DEFAULT_SITE };
    this.site = null; // the yard and gravel pad, in the Site view
    this.backdropInPictures = false; // pictures, PDFs and emails are plain unless someone asks

    this.controls = new OrbitControls(this.camera, renderer.domElement);
    this.controls.enableDamping = true;
    this.controls.dampingFactor = 0.12;
    this.controls.maxPolarAngle = 88 * DEG;
    this.controls.enablePan = false;
    this.controls.addEventListener('change', () => this.invalidate()); // dragging, zooming and damping

    this.raycaster = new THREE.Raycaster();
    this.onPick = null;
    const el = renderer.domElement;
    let down = null;
    el.addEventListener('pointerdown', (e) => { down = { x: e.clientX, y: e.clientY, t: performance.now() }; });
    el.addEventListener('pointerup', (e) => {
      if (!down) return;
      const still = Math.hypot(e.clientX - down.x, e.clientY - down.y) < 6 && performance.now() - down.t < 700;
      down = null;
      if (still && this.onPick) { const wall = this.pick(e); if (wall) this.onPick(wall); }
    });
    el.addEventListener('pointermove', (e) => {
      if (e.buttons || e.pointerType === 'touch') return;
      el.style.cursor = this.pick(e) ? 'pointer' : 'grab';
    });

    // The browser can drop the WebGL context (sleep, driver reset). three.js restores it, except for the
    // background colour, and the picture has to be drawn again.
    el.addEventListener('webglcontextrestored', () => {
      renderer.setClearColor(BACKGROUND, 1);
      renderer.shadowMap.needsUpdate = true;
      this.invalidate();
    });

    this.mode = '3d';
    this.spin = false;
    this.anim = null;
    this.onFrame = null;
    this.retired = []; // replaced models and plans, freed after the next frame

    new ResizeObserver(() => this.resize()).observe(container);
    this.resize();
  }

  get spin() { return this.spinning; }
  set spin(on) { this.spinning = on; this.invalidate(); }

  /** Draw a frame soon. Several calls before the next frame draw it once. */
  invalidate() {
    if (this.frame) return;
    this.frame = requestAnimationFrame((t) => { this.frame = 0; this.tick(t); });
  }

  setDesign(cfg, refit = false) {
    const wasFitted = this.fitted;
    const key = JSON.stringify(cfg);
    // Panel changes that don't affect the building (notes, flooring, open sections) keep the model
    if (key !== this.designKey) {
      this.designKey = key;
      this.cfg = cfg;
      this.retired.push(...[this.model, this.plan].filter(Boolean));
      this.model = this.plan = null;
      this.show();
    }
    if (refit || !wasFitted) this.resetView(false);
  }

  /** Put the model or plan for the current mode in the scene, building it on first use. */
  show() {
    const next = this.mode === 'top'
      ? (this.plan ??= buildPlan(this.cfg, this.showDoorSwings))
      : (this.model ??= buildShed(this.cfg));
    if (next !== this.shed) {
      if (this.shed) this.scene.remove(this.shed);
      this.shed = next;
      this.scene.add(next);
      this.renderer.shadowMap.needsUpdate = true;
    }
    this.showSite();
    this.invalidate();
  }

  /** Free what replaced designs no longer share with the current one. This has to wait until the new
   *  design has been drawn: freeing the last material that uses a shader makes three.js compile it again. */
  freeRetired() {
    if (!this.retired.length) return;
    const collect = (roots) => {
      const used = new Set();
      for (const root of roots) root?.traverse((o) => {
        if (o.geometry) used.add(o.geometry);
        if (o.material) used.add(o.material);
      });
      return used;
    };
    const current = collect([this.model, this.plan]);
    for (const item of collect(this.retired)) {
      if (current.has(item)) continue;
      if (item.map?.userData.planOwned) item.map.dispose();
      item.dispose();
    }
    this.retired = [];
  }

  /** Change the yard's slope, stage and so on: see DEFAULT_SITE. */
  setSite(changes, reframe = false) {
    this.siteOptions = { ...this.siteOptions, ...changes };
    if (this.mode !== 'site' || !this.shed) return;
    this.showSite();
    if (reframe) this.resetView(false);
    this.invalidate();
  }

  /** The floor the pad is made for. A porch is on the left end, and stands on the gravel too. */
  get floor() {
    const { L, W, porch } = this.model.userData;
    return { length: L + porch, width: W, offset: -porch / 2 };
  }

  showSite() {
    const on = this.mode === 'site';
    if (this.model) this.model.visible = !on || (this.siteOptions.shed && this.siteOptions.stage === 'done');
    const key = on ? JSON.stringify([this.floor, this.siteOptions]) : null;
    if (key === this.siteKey) return;
    this.siteKey = key;
    this.site?.removeFromParent();
    disposeSite(this.site);
    this.site = null;
    if (on) {
      this.site = buildSite(this.floor, this.siteOptions);
      this.site.position.x = this.floor.offset;
      this.scene.add(this.site);
    }
    // A cutaway is looked at from its open side
    const facing = this.siteFacing(), cut = on && this.siteOptions.stage === 'cut';
    const middle = Math.atan2(facing.x, facing.z), reach = 80 * DEG;
    this.controls.minAzimuthAngle = cut ? middle - reach : -Infinity;
    this.controls.maxAzimuthAngle = cut ? middle + reach : Infinity;
    if (cut) this.spin = false;
    this.renderer.shadowMap.needsUpdate = true;
  }

  /** Which way the open side of a cutaway faces. */
  siteFacing() {
    const turn = this.site?.userData.shape.turn ?? 0;
    return new THREE.Vector3(Math.sin(turn), 0, Math.cos(turn));
  }

  /** Surroundings from backdrops.js, or null for the plain background. */
  setBackdrop(backdrop) {
    this.backdrop?.dispose();
    this.backdrop = backdrop;
    if (backdrop) this.scene.add(backdrop.group);
    if (this.site) this.resetView(false);
    this.showBackdrop();
    this.invalidate();
  }

  showBackdrop(on = true) {
    const { backdrop, camera } = this, shown = !!backdrop && on && this.mode !== 'top';
    if (backdrop) backdrop.group.visible = shown;
    this.ground.visible = !shown && !this.site; // a lawn takes the shadow instead
    this.site?.userData.setPlain(!shown);
    setHaze(this.scene, shown ? backdrop : null, camera.position.distanceTo(this.controls.target));
    const far = shown ? SIGHT : 600;
    if (camera.far !== far) { camera.far = far; camera.updateProjectionMatrix(); }
    if (!shown || !this.cfg) return;
    const { length, width, offset } = this.floor;
    if (this.site) {
      const { shape } = this.site.userData;
      this.site.userData.setLawn(backdrop.lawn);
      backdrop.settle(this.siteKey, {
        bare: workedGround(shape, this.siteOptions, offset), ground: yardHeight(shape, offset),
        cut: this.siteOptions.stage === 'cut' ? this.siteFacing() : null,
      });
    } else backdrop.settle(`${length}|${width}`, { bare: (x, z) => Math.abs(x - offset) < length / 2 + 0.3 && Math.abs(z) < width / 2 + 0.3 });
    backdrop.update(camera, this.controls.target);
  }

  /** Drop the backdrop while the page prints. */
  setPrinting(on) { this.printing = on; if (this.shed) this.draw(); }

  setDoorSwings(show) {
    this.showDoorSwings = show;
    this.plan?.traverse((o) => { if (o.name === 'door-swings') o.visible = show; });
    if (this.mode === 'top') this.resetView(false);
    this.invalidate();
  }

  resize() {
    const w = this.container.clientWidth || 1, h = this.container.clientHeight || 1;
    this.renderer.setSize(w, h, false);
    this.camera.aspect = w / h;
    this.camera.updateProjectionMatrix();
    if (!this.shed) return;
    this.resetView(false);
    this.draw(); // resizing clears the canvas, so redraw before the browser paints it
  }

  bounds() {
    this.shed.updateMatrixWorld(true);
    const bounds = new THREE.Box3();
    if (this.site) {
      const { shape: { a, b, native }, block } = this.site.userData, across = Math.abs(this.siteFacing().z) > 0.5;
      if (this.siteOptions.detail) return this.wallDetail();
      const [along, wide] = this.backdrop && !this.wholeBlock ? [a + 1, b + 1] : [block.x, block.z]; // the whole block on a plain background
      const [x, z] = across ? [along, wide] : [wide, along], { offset } = this.floor;
      bounds.min.set(offset - x, native(along), -z);
      bounds.max.set(offset + x, native(-along), z);
    }
    this.shed.traverseVisible((o) => {
      if (!o.geometry) return;
      if (!o.geometry.boundingBox) o.geometry.computeBoundingBox();
      bounds.union(o.geometry.boundingBox.clone().applyMatrix4(o.matrixWorld));
    });
    return bounds;
  }

  /** Around the cut end of the retaining wall. */
  wallDetail() {
    this.site.updateMatrixWorld(true);
    const { a, native } = this.site.userData.shape, low = Math.min(native(a), -1) - 0.6;
    return new THREE.Box3().setFromPoints([[a - 2, low, -1], [a + 1.4, 0.6, 0]].map((p) => new THREE.Vector3(...p).applyMatrix4(this.site.matrixWorld)));
  }

  /* Distance that makes the building fill the frame like the original */
  fitDistance(dir, center) {
    const box = this.bounds();
    const pts = [];
    for (const x of [box.min.x, box.max.x]) for (const y of [box.min.y, box.max.y]) for (const z of [box.min.z, box.max.z]) pts.push(new THREE.Vector3(x, y, z));
    const cam = this.camera.clone();
    const fw = 0.63, fh = 0.5;
    let lo = 2, hi = 400;
    for (let i = 0; i < 32; i++) {
      const mid = (lo + hi) / 2;
      cam.position.copy(center).addScaledVector(dir, mid);
      cam.lookAt(center); cam.updateMatrixWorld(); cam.updateProjectionMatrix();
      let minX = 1e9, maxX = -1e9, minY = 1e9, maxY = -1e9;
      for (const p of pts) { const q = p.clone().project(cam); minX = Math.min(minX, q.x); maxX = Math.max(maxX, q.x); minY = Math.min(minY, q.y); maxY = Math.max(maxY, q.y); }
      if ((maxX - minX) / 2 > fw || (maxY - minY) / 2 > fh) lo = mid; else hi = mid;
    }
    return hi;
  }

  viewDir(mode = this.mode) {
    if (mode === 'top') return new THREE.Vector3(0, 1, 0.0001).normalize();
    if (this.site) { // higher than the 3D view, to see over the pad
      const cut = this.siteOptions.stage === 'cut', facing = cut ? this.siteFacing() : new THREE.Vector3(0, 0, 1);
      const swing = this.siteLevel ? 0 : cut ? 0.3 : -VIEW_AZIMUTH, rise = this.siteLevel ? 0.02 : cut ? 0.28 : 0.34;
      return (this.siteLevel ? this.siteFacing() : facing).applyAxisAngle(new THREE.Vector3(0, 1, 0), swing).multiplyScalar(Math.cos(rise)).setY(Math.sin(rise));
    }
    return new THREE.Vector3(-Math.sin(VIEW_AZIMUTH) * Math.cos(VIEW_ELEVATION), Math.sin(VIEW_ELEVATION), Math.cos(VIEW_AZIMUTH) * Math.cos(VIEW_ELEVATION));
  }

  resetView(animate = true) {
    if (!this.shed) return;
    const box = this.bounds();
    const center = box.getCenter(new THREE.Vector3());
    const dir = this.viewDir();
    const dist = this.fitDistance(dir, center);
    const pos = center.clone().addScaledVector(dir, dist);
    this.controls.minDistance = dist * 0.35;
    this.controls.maxDistance = dist * 2.5;
    this.fitted = true;
    if (animate) this.flyTo(pos, center);
    else { this.anim = null; this.camera.position.copy(pos); this.controls.target.copy(center); this.controls.update(); }
  }

  setMode(mode) {
    if (!this.cfg) return;
    this.mode = mode;
    this.spin = false;
    this.siteLevel = false;
    this.controls.enableRotate = mode !== 'top';
    this.show();
    this.resetView(false);
  }

  flyTo(pos, target, ms = 600) {
    this.anim = { from: this.camera.position.clone(), to: pos, tFrom: this.controls.target.clone(), tTo: target, start: performance.now(), ms };
    this.invalidate();
  }

  rotate(deg) {
    const off = this.camera.position.clone().sub(this.controls.target);
    off.applyAxisAngle(new THREE.Vector3(0, 1, 0), deg * DEG);
    this.flyTo(this.controls.target.clone().add(off), this.controls.target.clone(), 400);
  }

  zoom(f) {
    const off = this.camera.position.clone().sub(this.controls.target);
    const len = THREE.MathUtils.clamp(off.length() * f, this.controls.minDistance, this.controls.maxDistance);
    off.setLength(len);
    this.flyTo(this.controls.target.clone().add(off), this.controls.target.clone(), 300);
  }

  /** Which wall (front, back, left, right) is under the pointer, if any. */
  pick(e) {
    if (!this.shed?.visible) return null;
    const r = this.renderer.domElement.getBoundingClientRect();
    const v = new THREE.Vector2(((e.clientX - r.left) / r.width) * 2 - 1, -((e.clientY - r.top) / r.height) * 2 + 1);
    this.raycaster.setFromCamera(v, this.camera);
    const hit = this.raycaster.intersectObjects(this.shed.children, true)[0];
    return hit ? hit.object.userData.wall || null : null;
  }

  project(v) {
    const p = v.clone().project(this.camera);
    const w = this.container.clientWidth, h = this.container.clientHeight;
    return { x: (p.x + 1) / 2 * w, y: (1 - p.y) / 2 * h, visible: p.z < 1 };
  }

  /** Straight on, to compare the slope with a level line. */
  sideView() { this.siteLevel = true; this.resetView(false); this.siteLevel = false; }

  /** The picture that is saved, emailed or put in a PDF. The screen keeps its own backdrop. */
  snapshot() {
    const { camera, controls: { target } } = this, position = camera.position.clone();
    if (this.site && this.backdrop && !this.backdropInPictures && !this.siteOptions.detail) {
      // The plain block of ground is wider than the view of the yard, so stand back by as much as it needs
      const away = position.clone().sub(target), dir = away.clone().normalize(), near = this.fitDistance(dir, target);
      this.wholeBlock = true;
      camera.position.copy(target).addScaledVector(away, this.fitDistance(dir, target) / near);
      this.wholeBlock = false;
      camera.updateMatrixWorld();
    }
    this.showBackdrop(this.backdropInPictures);
    this.renderer.render(this.scene, this.camera);
    const canvas = this.renderer.domElement;
    const picture = (this.backdrop?.group.visible ? within(canvas, 2000) : canvas).toDataURL('image/png');
    camera.position.copy(position);
    if (this.backdrop && !this.backdropInPictures) this.draw();
    return picture;
  }

  tick(t) {
    if (this.anim) {
      const a = this.anim;
      const k = Math.min(1, (t - a.start) / a.ms);
      const e = k < 0.5 ? 2 * k * k : 1 - Math.pow(-2 * k + 2, 2) / 2;
      this.camera.position.lerpVectors(a.from, a.to, e);
      this.controls.target.lerpVectors(a.tFrom, a.tTo, e);
      if (k >= 1) this.anim = null;
    } else if (this.spin) {
      const off = this.camera.position.clone().sub(this.controls.target);
      off.applyAxisAngle(new THREE.Vector3(0, 1, 0), 0.004);
      this.camera.position.copy(this.controls.target).add(off);
    }
    this.controls.update();
    this.draw();
    if (this.anim || this.spin) this.invalidate();
  }

  draw() {
    this.showBackdrop(!this.printing || this.backdropInPictures);
    this.renderer.render(this.scene, this.camera);
    this.freeRetired();
    if (this.onFrame) this.onFrame();
  }
}

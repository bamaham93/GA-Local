// Procedural 3D shed built with three.js. Units are feet.
// X runs along the length, Z across the width (front wall faces +Z), Y is up.
import * as THREE from './vendor/three.module.min.js';
import { OrbitControls } from './vendor/OrbitControls.js';
import { OPENING_TYPES, WINDOW_TOP, dormerSpec, wallLength } from './openings.js';

const DEG = Math.PI / 180;
const VIEW_AZIMUTH = 47 * DEG;   // camera swings from the front wall toward the left gable end
const VIEW_ELEVATION = 4 * DEG;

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
const TEX = {};
function textures() {
  if (TEX.ready) return TEX;
  // Vertical panel grooves every 8" (canvas = 4 ft)
  TEX.panel = canvasTexture(192, 64, (g, w, h) => {
    g.fillStyle = '#ffffff'; g.fillRect(0, 0, w, h);
    for (let x = 0; x < w; x += 32) {
      g.fillStyle = '#c4c4c4'; g.fillRect(x, 0, 2, h);
      g.fillStyle = '#e6e6e6'; g.fillRect(x + 2, 0, 1, h);
    }
  });
  // Horizontal lap siding, 6" exposure (canvas = 4 ft)
  TEX.lap = canvasTexture(64, 256, (g, w, h) => {
    const step = h / 8;
    for (let y = 0; y < h; y += step) {
      const grd = g.createLinearGradient(0, y, 0, y + step);
      grd.addColorStop(0, '#d4d4d4'); grd.addColorStop(0.15, '#ffffff'); grd.addColorStop(1, '#f0f0f0');
      g.fillStyle = grd; g.fillRect(0, y, w, step);
    }
  });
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
  TEX.seam = canvasTexture(96, 16, (g, w, h) => {
    g.fillStyle = '#f2f2f2'; g.fillRect(0, 0, w, h);
    for (let x = 0; x < w; x += 48) { g.fillStyle = '#9a9a9a'; g.fillRect(x, 0, 2, h); g.fillStyle = '#ffffff'; g.fillRect(x + 2, 0, 3, h); }
  });
  TEX.shake = canvasTexture(240, 80, (g, w, h) => {
    let seed = 11;
    const rnd = () => ((seed = (seed * 16807) % 2147483647) / 2147483647);
    const rows = 4, rh = h / rows;
    for (let r = 0; r < rows; r++) {
      let x = -(r % 2) * 9;
      while (x < w) {
        const sw = 12 + Math.floor(rnd() * 16);
        const v = 170 + Math.floor(rnd() * 85);
        g.fillStyle = `rgb(${v},${v},${v})`; g.fillRect(x + 1, r * rh, sw - 2, rh - 1);
        x += sw;
      }
      g.fillStyle = '#707070'; g.fillRect(0, r * rh + rh - 1, w, 1);
    }
  });
  TEX.garage = canvasTexture(64, 128, (g, w, h) => {
    g.fillStyle = '#ffffff'; g.fillRect(0, 0, w, h);
    for (let y = 0; y < h; y += 32) { g.fillStyle = '#c8c8c8'; g.fillRect(0, y, w, 2); }
  });
  TEX.ready = true;
  return TEX;
}

/* ---------- Roof profiles: points (z, y) from back eave to front eave ---------- */
export function roofProfile(style, W, h, pitch) {
  const half = W / 2;
  const rise = (fallback) => half * (pitch ? pitch / 12 : fallback);
  switch (style) {
    case 'gambrel': return [[-half, h], [-half + W * 0.17, h + W * 0.27], [0, h + W * 0.37], [half - W * 0.17, h + W * 0.27], [half, h]];
    case 'barn': return [[-half, h], [-half + W * 0.2, h + W * 0.22], [0, h + W * 0.3], [half - W * 0.2, h + W * 0.22], [half, h]];
    case 'cape': return [[-half, h], [0, h + rise(0.75)], [half, h]];
    case 'quaker': return [[-half, h], [-W * 0.14, h + half * 0.5], [half, h]];
    case 'lean': return [[-half, h], [half, h + W * 0.22]];
    case 'low': return [[-half, h], [0, h + half * 0.36], [half, h]];
    default: return [[-half, h], [0, h + rise(0.5)], [half, h]];
  }
}

const mat = (color, opts = {}) => new THREE.MeshLambertMaterial({ color, ...opts });

function box(w, h, d, material, x = 0, y = 0, z = 0) {
  const m = new THREE.Mesh(new THREE.BoxGeometry(w, h, d), material);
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
  const base = 7.625 / 12; // floor system height: skid bottom to top of floor (Lantz drawing, Detail A)
  const wallH = cfg.style === 'barn' ? Math.max(4.5, cfg.wallH - 2) : cfg.wallH;
  const prof = roofProfile(cfg.style, W, wallH, cfg.pitch).map(([z, y]) => [z, y + base]);
  const backH = prof[0][1], frontH = prof[prof.length - 1][1];

  const sidingTex = (cfg.siding === 'lap' ? T.lap : T.panel).clone();
  sidingTex.needsUpdate = true;
  sidingTex.repeat.set(1 / 4, 1 / 4);
  const siding = mat(cfg.colors.siding, { map: sidingTex, side: THREE.DoubleSide });
  const trim = mat(cfg.colors.trim);
  const dark = mat('#3b4048');
  const shutterM = mat(cfg.colors.shutter);

  // Floor runners
  for (const z of [-W / 2 + 0.55, 0, W / 2 - 0.55]) g.add(box(L - 0.2, base, 0.35, dark, 0, base / 2, z));
  for (let x = -L / 2 + 1; x < L / 2; x += 2) g.add(box(0.35, base * 0.6, W - 0.1, dark, x, base * 0.7, 0));
  const floor = box(L, 0.08, W, dark, 0, base - 0.04, 0); g.add(floor);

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

  // Corner boards
  const cw = cfg.trim === 'aluminum' ? 0.22 : cfg.trim === 'ne' ? 0.5 : 0.36;
  for (const [x, z, hh] of [[-L / 2, W / 2, frontH], [L / 2, W / 2, frontH], [-L / 2, -W / 2, backH], [L / 2, -W / 2, backH]]) {
    const ht = hh - base;
    g.add(box(cw, ht, 0.08, trim, x - Math.sign(x) * (cw / 2 - 0.04), base + ht / 2, z + Math.sign(z) * 0.05));
    g.add(box(0.08, ht, cw, trim, x + Math.sign(x) * 0.05, base + ht / 2, z - Math.sign(z) * (cw / 2 - 0.04)));
  }

  // Roof
  const porch = cfg.porch ? 4 : 0;
  const o = 0.5, t = 0.22;
  const roofMat = roofMaterial(cfg, T);
  const lenTotal = L + 2 * o + porch;
  const xCenter = -porch / 2;
  const dSpec = cfg.dormer && prof.length === 3 ? dormerSpec(cfg.dormer.windows) : null;
  const xL = xCenter - lenTotal / 2, xR = xCenter + lenTotal / 2;
  for (let i = 0; i < prof.length - 1; i++) {
    const [pz1, py1] = prof[i];
    const [pz2, py2] = prof[i + 1];
    const dz = pz2 - pz1, dy = py2 - py1;
    const len = Math.hypot(dz, dy);
    const ux = dz / len, uy = dy / len;
    const nz = -uy, ny = ux; // outward normal
    const angle = Math.atan2(-dy, dz);
    const isFront = i === prof.length - 2;
    // The front roof is cut away behind the dormer face (it sits inside the dormer volume)
    const pieces = dSpec && isFront
      ? [[xL, -dSpec.width / 2], [dSpec.width / 2, xR]]
      : [[xL, xR]];
    for (const [xa, xb] of pieces) {
      let z1 = pz1, y1 = py1, z2 = pz2, y2 = py2;
      if (i === 0) { z1 -= ux * o; y1 -= uy * o; }
      if (isFront) { z2 += ux * o; y2 += uy * o; }
      const segLen = Math.hypot(z2 - z1, y2 - y1);
      const pw = xb - xa, xm = (xa + xb) / 2;
      const material = roofMat.clone();
      if (material.map) {
        material.map = roofMat.map.clone();
        material.map.needsUpdate = true;
        material.map.repeat.set(pw / roofMat.userData.tile[0], segLen / roofMat.userData.tile[1]);
      }
      const slab = new THREE.Mesh(new THREE.BoxGeometry(pw, t, segLen), material);
      slab.rotation.x = angle;
      slab.position.set(xm, (y1 + y2) / 2 + ny * (t / 2), (z1 + z2) / 2 + nz * (t / 2));
      slab.castShadow = true; slab.receiveShadow = true;
      g.add(slab);
      // Rake trim at both gable ends
      for (const xs of [xL, xR]) {
        if (xs !== xa && xs !== xb) continue;
        const rk = box(0.1, 0.32, segLen, trim, xs, (y1 + y2) / 2 - ny * 0.05, (z1 + z2) / 2 - nz * 0.05);
        rk.rotation.x = angle; g.add(rk);
      }
      // Fascia at the eaves
      if (i === 0 || isFront) {
        const ez = i === 0 ? z1 : z2, ey = i === 0 ? y1 : y2;
        g.add(box(pw, 0.3, 0.1, trim, xm, ey - 0.08, ez));
      }
    }
  }
  // Ridge cap(s)
  for (let i = 1; i < prof.length - 1; i++) {
    const [z, y] = prof[i];
    const capMat = roofMat.clone(); capMat.map = null; capMat.color = new THREE.Color(cfg.colors.roof).multiplyScalar(0.8);
    g.add(box(lenTotal, 0.12, 0.6, capMat, xCenter, y + t + 0.02, z));
  }

  if (dSpec) addCountryDormer(g, { W, frontH, peak: prof[1][1], base, trim, siding, shutterM, roofMat, dSpec });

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
  const heightAtZ = (z) => {
    for (let i = 0; i < prof.length - 1; i++) {
      const [z1, y1] = prof[i], [z2, y2] = prof[i + 1];
      if (z >= z1 - 1e-6 && z <= z2 + 1e-6) return y1 + ((y2 - y1) * (z - z1)) / (z2 - z1 || 1);
    }
    return Math.min(backH, frontH);
  };
  const frames = {
    front: { pos: [0, 0, W / 2], rot: 0, top: () => frontH },
    back: { pos: [0, 0, -W / 2], rot: Math.PI, top: () => backH },
    left: { pos: [-L / 2, 0, 0], rot: -Math.PI / 2, top: (u) => heightAtZ(u) },
    right: { pos: [L / 2, 0, 0], rot: Math.PI / 2, top: (u) => heightAtZ(-u) },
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
      const w = o.type === 'garage' ? Math.min(9, len - 2) : spec.w;
      const top = Math.min(f.top(o.x - w / 2), f.top(o.x + w / 2)); // lowest wall top over the opening
      const room = top - base - 0.35;
      if (o.type === 'window') addWindow(og, trim, shutterM, o.x, Math.min(base + WINDOW_TOP, top - 0.4), 0.03, cfg.shutters);
      else if (o.type === 'garage') addGarage(og, cfg, trim, o.x, base, w, Math.max(3, Math.min(spec.h, room)), T);
      else addDoor(og, cfg, trim, o.x, base, 0.03, o.type, T, Math.max(3, Math.min(spec.h, room)));
    }
    og.traverse((m) => { m.userData.wall = wall; });
    g.add(og);
  }

  g.userData = { L, W, height: Math.max(...prof.map((p) => p[1])) + t, porch };
  return g;
}

/* Country dormer: a shed-roof dormer flush with the front wall (measured from the Lantz Classic drawing).
   Window tops are 100 in. above the floor, the fascia 105 in., and the dormer roof pitches 2:12. */
function addCountryDormer(g, { W, frontH, peak, base, trim, siding, shutterM, roofMat, dSpec }) {
  const half = W / 2, dw = dSpec.width, s = 2 / 12;
  const m = (peak - frontH) / half;            // main roof rise per foot of depth
  if (m <= s + 0.05) return;                   // roof too flat for this dormer
  let yTop = base + 8.75;
  let D = (yTop - frontH) / (m - s);           // depth where the dormer roof meets the main roof
  if (D > half - 0.6) { D = half - 0.6; yTop = frontH + (m - s) * D; }
  const yMeet = frontH + m * D;
  const t = 0.22;

  const face = shapeMesh([[-dw / 2, frontH - 0.2], [dw / 2, frontH - 0.2], [dw / 2, yTop], [-dw / 2, yTop]], siding);
  face.position.z = half + 0.005; face.userData.wall = 'front'; g.add(face);
  for (const sx of [-1, 1]) {
    const cheek = shapeMesh([[half, frontH - 0.2], [half, yTop], [half - D, yMeet + 0.1]], siding);
    cheek.rotation.y = -Math.PI / 2; cheek.position.x = sx * dw / 2; cheek.userData.wall = 'front'; g.add(cheek);
  }
  // Dormer roof: from a short overhang at the front back to where it meets the main roof
  const zFront = half + 0.3, zBack = half - D - 0.4;
  const run = zFront - zBack, rise = s * run;
  const len = Math.hypot(run, rise), ang = Math.atan2(rise, run);
  const mat2 = roofMat.clone();
  if (mat2.map) { mat2.map = roofMat.map.clone(); mat2.map.needsUpdate = true; mat2.map.repeat.set((dw + 0.5) / roofMat.userData.tile[0], len / roofMat.userData.tile[1]); }
  const slab = new THREE.Mesh(new THREE.BoxGeometry(dw + 0.5, t, len), mat2);
  slab.rotation.x = ang;
  slab.position.set(0, yTop + rise / 2 + Math.cos(ang) * t / 2, (zFront + zBack) / 2 + Math.sin(ang) * t / 2);
  slab.castShadow = true; slab.receiveShadow = true; slab.userData.wall = 'front'; g.add(slab);
  g.add(box(dw + 0.5, 0.3, 0.1, trim, 0, yTop - 0.05, zFront));
  // Windows on the dormer face
  const og = new THREE.Group();
  og.position.set(0, 0, half);
  for (const x of dSpec.xs) addWindow(og, trim, shutterM, x, base + 8.33, 0.03, false, 0.12);
  og.traverse((o) => { o.userData.wall = 'front'; });
  g.add(og);
}

function addGarage(g, cfg, trim, x, base, gw, gh, T) {
  const gTex = T.garage.clone(); gTex.needsUpdate = true; gTex.repeat.set(1, gh / 4);
  g.add(box(gw, gh, 0.06, mat(cfg.colors.garage || '#f2f2f2', { map: gTex }), x, base + gh / 2, 0.04));
  const b = 0.28;
  g.add(box(b, gh + b, 0.08, trim, x - gw / 2 - b / 2, base + (gh + b) / 2, 0.06));
  g.add(box(b, gh + b, 0.08, trim, x + gw / 2 + b / 2, base + (gh + b) / 2, 0.06));
  g.add(box(gw + 2 * b, b, 0.08, trim, x, base + gh + b / 2, 0.06));
}

function addDoor(g, cfg, trim, x, base, z, type, T, dh = 6) {
  const dw = OPENING_TYPES[type].w;
  const double = dw >= 4;
  const doorTex = T.panel.clone(); doorTex.needsUpdate = true; doorTex.repeat.set(dw / 4, dh / 4);
  const doorMat = mat(cfg.colors.door, { map: doorTex });
  const panel = box(dw, dh, 0.06, doorMat, x, base + dh / 2, z);
  g.add(panel);
  const b = 0.28, zt = z + 0.06;
  g.add(box(b, dh, 0.08, trim, x - dw / 2 + b / 2, base + dh / 2, zt));
  g.add(box(b, dh, 0.08, trim, x + dw / 2 - b / 2, base + dh / 2, zt));
  g.add(box(dw, b, 0.08, trim, x, base + dh - b / 2, zt));
  g.add(box(dw, b, 0.08, trim, x, base + b / 2, zt));
  g.add(box(dw, b, 0.08, trim, x, base + dh * 0.45, zt));
  if (double) g.add(box(0.16, dh, 0.09, trim, x, base + dh / 2, zt));
  // X braces in the lower half of each leaf
  const leaves = double ? [x - dw / 4, x + dw / 4] : [x];
  const lw = double ? dw / 2 : dw;
  const bh = dh * 0.45 - b;
  for (const cx of leaves) {
    const diag = Math.hypot(lw - 2 * b, bh - b);
    const ang = Math.atan2(bh - b, lw - 2 * b);
    for (const s of [1, -1]) {
      const br = box(diag, 0.22, 0.07, trim, cx, base + b / 2 + bh / 2, zt);
      br.rotation.z = s * ang; g.add(br);
    }
  }
}

function addWindow(g, trim, shutterM, x, top, z, shutters, sill = 0.3) {
  const ww = 2, wh = 3;
  const cy = top - wh / 2;
  g.add(box(ww - 0.2, wh - 0.2, 0.04, mat('#20242a'), x, cy, z));
  const b = 0.2, zt = z + 0.05;
  g.add(box(b, wh, 0.08, trim, x - ww / 2 + b / 2, cy, zt));
  g.add(box(b, wh, 0.08, trim, x + ww / 2 - b / 2, cy, zt));
  g.add(box(ww, b, 0.08, trim, x, cy + wh / 2 - b / 2, zt));
  g.add(box(ww + sill, b * 1.2, 0.14, trim, x, cy - wh / 2 + b / 2, zt));
  g.add(box(0.07, wh - 0.3, 0.06, trim, x, cy, zt));
  for (let k = 1; k <= 2; k++) g.add(box(ww - 0.3, 0.07, 0.06, trim, x, cy - wh / 2 + (wh * k) / 3, zt));
  if (shutters) {
    for (const s of [-1, 1]) g.add(box(0.8, wh, 0.08, shutterM, x + s * (ww / 2 + 0.45), cy, z + 0.04));
  }
}

function roofMaterial(cfg, T) {
  const tiles = {
    shingles: [T.shingle, [3, 1]], metal: [T.metal, [3, 4]], seam: [T.seam, [4, 4]], shake: [T.shake, [2.5, 0.85]],
  };
  if (cfg.roof === 'translucent') {
    const m = mat('#e9eef0', { transparent: true, opacity: 0.55, side: THREE.DoubleSide });
    m.userData.tile = [1, 1];
    return m;
  }
  const [tex, tile] = tiles[cfg.roof] || tiles.shingles;
  const color = cfg.roof === 'shake' ? '#9a7656' : cfg.colors.roof;
  const m = mat(color, { map: tex });
  m.userData.tile = tile;
  return m;
}

/* ---------- Viewer ---------- */
export class ShedViewer {
  constructor(container) {
    this.container = container;
    const renderer = new THREE.WebGLRenderer({ antialias: true, preserveDrawingBuffer: true, alpha: false });
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    renderer.setClearColor('#f7f7f7', 1);
    renderer.shadowMap.enabled = true;
    renderer.shadowMap.type = THREE.PCFSoftShadowMap;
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

    this.controls = new OrbitControls(this.camera, renderer.domElement);
    this.controls.enableDamping = true;
    this.controls.dampingFactor = 0.12;
    this.controls.maxPolarAngle = 88 * DEG;
    this.controls.enablePan = false;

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

    this.mode = '3d';
    this.spin = false;
    this.anim = null;
    this.onFrame = null;

    new ResizeObserver(() => this.resize()).observe(container);
    this.resize();
    const loop = (t) => {
      requestAnimationFrame(loop);
      this.tick(t);
    };
    requestAnimationFrame(loop);
  }

  setDesign(cfg, refit = false) {
    if (this.shed) {
      this.scene.remove(this.shed);
      this.shed.traverse((o) => { if (o.geometry) o.geometry.dispose(); });
    }
    this.shed = buildShed(cfg);
    this.scene.add(this.shed);
    if (refit || !this.fitted) this.resetView(false);
  }

  resize() {
    const w = this.container.clientWidth || 1, h = this.container.clientHeight || 1;
    this.renderer.setSize(w, h, false);
    this.camera.aspect = w / h;
    this.camera.updateProjectionMatrix();
    if (this.shed) this.resetView(false);
  }

  /* Distance that makes the building fill the frame like the original */
  fitDistance(dir, center) {
    const box = new THREE.Box3().setFromObject(this.shed);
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
    return new THREE.Vector3(-Math.sin(VIEW_AZIMUTH) * Math.cos(VIEW_ELEVATION), Math.sin(VIEW_ELEVATION), Math.cos(VIEW_AZIMUTH) * Math.cos(VIEW_ELEVATION));
  }

  resetView(animate = true) {
    if (!this.shed) return;
    const box = new THREE.Box3().setFromObject(this.shed);
    const center = box.getCenter(new THREE.Vector3());
    const dir = this.viewDir();
    const dist = this.fitDistance(dir, center);
    const pos = center.clone().addScaledVector(dir, dist);
    this.controls.minDistance = dist * 0.35;
    this.controls.maxDistance = dist * 2.5;
    this.fitted = true;
    if (animate) this.flyTo(pos, center);
    else { this.camera.position.copy(pos); this.controls.target.copy(center); this.controls.update(); }
  }

  setMode(mode) { this.mode = mode; this.resetView(true); }

  flyTo(pos, target, ms = 600) {
    this.anim = { from: this.camera.position.clone(), to: pos, tFrom: this.controls.target.clone(), tTo: target, start: performance.now(), ms };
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
    if (!this.shed) return null;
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

  snapshot() { this.renderer.render(this.scene, this.camera); return this.renderer.domElement.toDataURL('image/png'); }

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
    this.renderer.render(this.scene, this.camera);
    if (this.onFrame) this.onFrame();
  }
}

// Optional surroundings for the 3D viewers: backyards for sheds and site prep, and a shipping yard for loads.
//
// Everything is drawn by code, so there are no picture files to license or download. Units are feet, y is up.
// A backdrop adds no lights and never touches the building, so siding and roof colors look the same with or
// without one. It is for the screen only unless someone asks for it in pictures: see `backdropChoice`.
import * as THREE from './vendor/three.module.min.js';

export const PLAIN = 'none';
export const BACKYARDS = [
  { id: 'fenced', name: 'Fenced backyard' },
  { id: 'country', name: 'Open country' },
  { id: 'woods', name: 'Wooded lot' },
  { id: 'fall', name: 'Fall woods' },
];
export const SHIPPING_YARD = 'yard';

/** What this browser last chose. `pictures` (backdrop in saved pictures and PDFs) starts off. */
export function backdropChoice(key, ids, fallback = ids[0]) {
  let saved = {};
  try { saved = JSON.parse(localStorage.getItem(key)) || {}; } catch { /* private window or damaged: use the defaults */ }
  const choice = { id: [PLAIN, ...ids].includes(saved.id) ? saved.id : fallback, pictures: saved.pictures === true };
  return {
    get id() { return choice.id; },
    get pictures() { return choice.pictures; },
    set(changes) {
      Object.assign(choice, changes);
      try { localStorage.setItem(key, JSON.stringify(choice)); } catch { /* keep it for this page only */ }
    },
  };
}

/** Runs `plain` before the browser prints the page and `restore` afterwards. */
export function plainWhilePrinting(plain, restore) {
  window.addEventListener('beforeprint', plain);
  window.addEventListener('afterprint', restore);
}

/* ---------- Drawing helpers ---------- */
const randomizer = (seed) => () => ((seed = (seed * 16807) % 2147483647) / 2147483647);
const mix = (a, b, t) => a + (b - a) * t;
const rgb = (color, light = 1) => `rgb(${color.map((v) => Math.round(Math.max(0, Math.min(255, v * light)))).join()})`;
const flat = () => 0;

function paint(width, height, draw, { tile = false } = {}) {
  const canvas = document.createElement('canvas');
  canvas.width = width; canvas.height = height;
  draw(canvas.getContext('2d'), width, height);
  const texture = new THREE.CanvasTexture(canvas);
  texture.colorSpace = THREE.SRGBColorSpace;
  texture.anisotropy = 8;
  if (tile) texture.wrapS = texture.wrapT = THREE.RepeatWrapping;
  return texture;
}

/** Many small colored parts gathered into one mesh, so a fence of 400 boards is a single draw call. */
class Parts {
  constructor() { this.position = []; this.normal = []; this.color = []; this.uv = []; }

  add(geometry, color, { at = [0, 0, 0], turn = [0, 0, 0], size = [1, 1, 1] } = {}) {
    const g = geometry.index ? geometry.toNonIndexed() : geometry;
    g.applyMatrix4(new THREE.Matrix4().compose(new THREE.Vector3(...at),
      new THREE.Quaternion().setFromEuler(new THREE.Euler(...turn)), new THREE.Vector3(...size)));
    const shade = new THREE.Color(color);
    for (const name of ['position', 'normal', 'uv']) for (const v of g.attributes[name].array) this[name].push(v);
    for (let i = 0; i < g.attributes.position.count; i++) this.color.push(shade.r, shade.g, shade.b);
    g.dispose();
    return this;
  }

  box(w, h, d, color, at, turn) { return this.add(new THREE.BoxGeometry(w, h, d), color, { at, turn }); }

  mesh(material) {
    const g = new THREE.BufferGeometry();
    for (const [name, n] of [['position', 3], ['normal', 3], ['color', 3], ['uv', 2]]) g.setAttribute(name, new THREE.Float32BufferAttribute(this[name], n));
    return new THREE.Mesh(g, material);
  }
}

/* ---------- Trees and shrubs: painted cards facing the building ---------- */
const GREEN = { leaves: [[92, 122, 58], [78, 110, 52], [106, 130, 66]], shrub: [84, 116, 60] };
const FALL = { leaves: [[196, 112, 42], [176, 66, 40], [206, 156, 58]], shrub: [150, 92, 52] };
const CELL = 512;

/** One image with three leafy trees, a pine and a shrub side by side. */
function foliage(palette) {
  const random = randomizer(41);
  return paint(CELL * 5, CELL, (g) => {
    const cell = (n, draw) => { g.save(); g.beginPath(); g.rect(n * CELL, 0, CELL, CELL); g.clip(); g.translate(n * CELL, 0); draw(); g.restore(); };
    const dab = (x, y, r, color, light) => {
      g.fillStyle = rgb(color, light * (0.82 + random() * 0.36));
      g.beginPath(); g.ellipse(x, y, r, r * (0.45 + random() * 0.4), random() * 3.14, 0, 6.3); g.fill();
    };
    // Leaves in clumps, each lit from the upper left like the building
    const clumps = (list, color, count, leaf) => {
      for (const [cx, cy, r] of list) for (let i = 0; i < count; i++) {
        const angle = random() * 6.283, out = Math.sqrt(random()) * r * (0.86 + random() * 0.24);
        const dx = Math.cos(angle) * out, dy = Math.sin(angle) * out * 0.82;
        dab(cx + dx, cy + dy, leaf * (0.6 + random() * 0.8), color, 0.8 - (dx * 0.35 + dy) / r * 0.36);
      }
    };
    palette.leaves.forEach((color, n) => cell(n, () => {
      g.strokeStyle = '#584839'; g.lineCap = 'round';
      const limb = (x1, y1, x2, y2, width) => { g.lineWidth = width; g.beginPath(); g.moveTo(x1, y1); g.quadraticCurveTo(x1 + (x2 - x1) * 0.2, (y1 + y2) / 2, x2, y2); g.stroke(); };
      limb(256, 512, 252, 250, 24 - n * 3);
      for (let i = 0; i < 7; i++) limb(255, 400 - i * 22, 256 + (i % 2 ? 1 : -1) * (70 + random() * 80), 280 - i * 26, 9 - i * 0.7);
      const list = [];
      for (let i = 0; i < 24; i++) {
        const t = i / 23, y = mix(372, 74, t), reach = Math.sin(Math.PI * (0.2 + 0.72 * t)) * (168 - n * 18);
        list.push([256 + (random() * 2 - 1) * reach, y + (random() - 0.5) * 26, 48 + random() * 22]);
      }
      clumps(list, color.map((v) => v * 0.72), 130, 4.6); // shaded inside first
      clumps(list, color, 420, 3);
    }));
    cell(3, () => { // pine
      g.fillStyle = '#4d3f34'; g.fillRect(249, 440, 14, 72);
      for (let i = 0; i < 9500; i++) {
        const t = Math.pow(random(), 0.62), tier = (t * 13) % 1, half = 8 + t * 142 * (0.62 + 0.38 * tier);
        const side = random() * 2 - 1, x = 256 + side * half, y = 14 + t * 452 + Math.abs(side) * 14;
        const light = (0.62 + 0.42 * (1 - tier)) * (1 - side * 0.16);
        g.strokeStyle = rgb([72, 98, 66], light * (0.8 + random() * 0.4)); g.lineWidth = 2.2;
        g.beginPath(); g.moveTo(x, y); g.lineTo(x + side * 10 + (random() - 0.5) * 5, y + 5 + random() * 6); g.stroke();
      }
    });
    cell(4, () => {
      const list = Array.from({ length: 16 }, (_, i) => [90 + (i % 8) * 47, (i < 8 ? 415 : 335) + random() * 24, 74 + random() * 18]);
      clumps(list, palette.shrub.map((v) => v * 0.72), 100, 8);
      clumps(list, palette.shrub, 260, 6);
    });
  });
}

const PINE = 3, SHRUB = 4;
/** An upright card for picture `n`, turned to face the middle of the scene (or straight ahead). */
function card(parts, n, x, z, width, height, ground, light = 1, facing = Math.atan2(-x, -z)) {
  const plane = new THREE.PlaneGeometry(width, height), uv = plane.attributes.uv, inset = 0.004;
  for (let i = 0; i < uv.count; i++) uv.setX(i, (n + mix(inset, 1 - inset, uv.getX(i))) / 5);
  parts.add(plane, new THREE.Color(light, light, light), { at: [x, ground(x, z) + height / 2 - 0.25, z], turn: [0, facing, 0] });
}

/* ---------- Sky and ground ---------- */
function skyTexture({ top, horizon, hills }) {
  const random = randomizer(97);
  // Full width around, and from the horizon (bottom) to straight up (top)
  return paint(2048, 512, (g, w, h) => {
    const fade = g.createLinearGradient(0, 0, 0, h);
    fade.addColorStop(0, rgb(top)); fade.addColorStop(0.72, rgb(top.map((v, i) => mix(v, horizon[i], 0.6)))); fade.addColorStop(1, rgb(horizon));
    g.fillStyle = fade; g.fillRect(0, 0, w, h);
    const puff = (x, y, r, alpha) => {
      for (const at of [x - w, x, x + w]) { // meets itself at the seam
        if (at + r * 2 < 0 || at - r * 2 > w) continue;
        const soft = g.createRadialGradient(0, 0, 0, 0, 0, r);
        soft.addColorStop(0, `rgba(255,255,255,${alpha})`); soft.addColorStop(1, 'rgba(255,255,255,0)');
        g.save(); g.translate(at, y); g.scale(2, 0.62); g.fillStyle = soft; g.fillRect(-r, -r, r * 2, r * 2); g.restore();
      }
    };
    for (let cloud = 0; cloud < 22; cloud++) {
      const x = random() * w, y = h * (0.42 + random() * 0.46), scale = 0.35 + (1 - y / h) * 1.5;
      for (let i = 0; i < 26; i++) puff(x + (random() - 0.5) * 210 * scale, y + (random() - 0.7) * 30 * scale, (14 + random() * 30) * scale, 0.13);
    }
    // Far tree lines, paler with distance
    hills.forEach(([color, height, rough], n) => {
      g.fillStyle = rgb(color); g.beginPath(); g.moveTo(0, h);
      for (let x = 0; x <= w; x += 2) {
        const a = (x / w) * Math.PI * 2, roll = Math.sin(a * (3 + n) + n * 2) * 0.35 + Math.sin(a * (7 + n * 2)) * 0.2;
        g.lineTo(x, h - height * (1 + roll) - random() * rough);
      }
      g.lineTo(w, h); g.fill();
    });
  });
}

function skyDome(look) {
  const dome = new THREE.Mesh(new THREE.SphereGeometry(100, 48, 16, 0, Math.PI * 2, 0, Math.PI / 2),
    new THREE.MeshBasicMaterial({ map: skyTexture(look), side: THREE.BackSide, fog: false, depthTest: false, depthWrite: false }));
  dome.renderOrder = -1000; // behind everything, at any distance
  dome.frustumCulled = false;
  return dome;
}

/** Seamless speckled ground: thousands of short strokes for grass, or grit for pavement. */
function groundTexture({ base, strokes, length, marks = [] }) {
  const random = randomizer(7), size = 1024;
  return paint(size, size, (g) => {
    g.fillStyle = rgb(base); g.fillRect(0, 0, size, size);
    const wrapped = (x, y, reach, draw) => {
      for (const dx of [0, x < reach ? size : x > size - reach ? -size : null]) for (const dy of [0, y < reach ? size : y > size - reach ? -size : null]) {
        if (dx !== null && dy !== null) draw(x + dx, y + dy);
      }
    };
    for (let i = 0; i < 90; i++) {
      const r = 60 + random() * 120, dark = random() < 0.5;
      wrapped(random() * size, random() * size, 180, (x, y) => {
        const soft = g.createRadialGradient(x, y, 0, x, y, r);
        soft.addColorStop(0, dark ? 'rgba(0,0,0,.05)' : 'rgba(255,255,230,.05)'); soft.addColorStop(1, 'rgba(0,0,0,0)');
        g.fillStyle = soft; g.fillRect(x - r, y - r, r * 2, r * 2);
      });
    }
    for (let i = 0; i < strokes; i++) {
      const color = rgb(base, 0.72 + random() * 0.5), angle = random() * 6.283, reach = length * (0.5 + random());
      g.strokeStyle = color; g.lineWidth = 1 + random();
      wrapped(random() * size, random() * size, 12, (x, y) => { g.beginPath(); g.moveTo(x, y); g.lineTo(x + Math.cos(angle) * reach, y + Math.sin(angle) * reach); g.stroke(); });
    }
    for (const [color, count, r] of marks) for (let i = 0; i < count; i++) {
      g.fillStyle = rgb(color, 0.75 + random() * 0.45);
      wrapped(random() * size, random() * size, 12, (x, y) => { g.beginPath(); g.ellipse(x, y, r, r * 0.6, angle(i), 0, 6.3); g.fill(); });
    }
  }, { tile: true });
}
const angle = (i) => (i * 2.4) % 6.283;

function groundPlane(texture, feet, radius = 3000) {
  const geometry = new THREE.CircleGeometry(radius, 48);
  geometry.rotateX(-Math.PI / 2);
  const { position, uv } = geometry.attributes;
  for (let i = 0; i < uv.count; i++) uv.setXY(i, position.getX(i) / feet, position.getZ(i) / feet);
  const mesh = new THREE.Mesh(geometry, new THREE.MeshLambertMaterial({ map: texture }));
  mesh.position.y = -0.02;
  mesh.receiveShadow = true;
  return mesh;
}

/** Real blades near the building, drawn thousands at a time with GPU instancing. Kept off the building's floor. */
function grassBlades(color, count = 9000, reach = 42) {
  const blade = new THREE.BufferGeometry();
  const at = [], up = [];
  for (let i = 0; i < 4; i++) {
    const a = i * 1.7, x = Math.cos(a), z = Math.sin(a), px = x * 0.05, pz = z * 0.05;
    at.push(px - z * 0.018, 0, pz + x * 0.018, px + z * 0.018, 0, pz - x * 0.018, x * 0.13, 0.2 + (i % 3) * 0.05, z * 0.13);
    up.push(0, 1, 0, 0, 1, 0, 0, 1, 0);
  }
  blade.setAttribute('position', new THREE.Float32BufferAttribute(at, 3));
  blade.setAttribute('normal', new THREE.Float32BufferAttribute(up, 3));
  const mesh = new THREE.InstancedMesh(blade, new THREE.MeshLambertMaterial({ side: THREE.DoubleSide }), count);
  const random = randomizer(5), spots = [], shade = new THREE.Color();
  for (let i = 0; i < count; i++) {
    const a = random() * 6.283, r = Math.sqrt(random()) * reach;
    spots.push([Math.cos(a) * r, Math.sin(a) * r, random() * 6.283, 0.6 + random() * 0.8, 0.78 + random() * 0.44]);
  }
  mesh.receiveShadow = true;
  mesh.frustumCulled = false;
  mesh.userData.clear = (length, width) => {
    const place = new THREE.Object3D();
    let n = 0;
    for (const [x, z, turn, size, light] of spots) {
      if (Math.abs(x) < length / 2 + 0.3 && Math.abs(z) < width / 2 + 0.3) continue;
      place.position.set(x, -0.02, z); place.rotation.y = turn; place.scale.setScalar(size); place.updateMatrix();
      mesh.setMatrixAt(n, place.matrix);
      mesh.setColorAt(n++, shade.setRGB(...color.map((v) => Math.min(1, v * light / 255)), THREE.SRGBColorSpace));
    }
    mesh.count = n;
    mesh.instanceMatrix.needsUpdate = mesh.instanceColor.needsUpdate = true;
  };
  mesh.userData.clear(16, 10);
  return mesh;
}

/* ---------- Things that stand in a yard ---------- */
/** Cedar privacy fence from one point to another, with every board its own shade. */
function privacyFence(parts, [x1, z1], [x2, z2], ground, random) {
  const length = Math.hypot(x2 - x1, z2 - z1), turn = [0, -Math.atan2(z2 - z1, x2 - x1), 0], count = Math.round(length / 0.5);
  const at = (feet, y) => {
    const x = mix(x1, x2, feet / length), z = mix(z1, z2, feet / length);
    return [x, ground(x, z) + y, z];
  };
  for (let i = 0; i < count; i++) {
    const shade = new THREE.Color('#a98a66').multiplyScalar(0.8 + random() * 0.34);
    parts.box(0.46, 5.9 + random() * 0.05, 0.07, shade, at((i + 0.5) * length / count, 3), turn);
  }
  const rise = Math.atan2(ground(x2, z2) - ground(x1, z1), length);
  parts.box(length, 0.12, 0.34, '#8f7253', at(length / 2, 6), [0, turn[1], rise]);
  parts.box(0.36, 6.5, 0.36, '#8f7253', at(0, 3.2), turn).box(0.46, 0.12, 0.46, '#7d6347', at(0, 6.5), turn);
}

function railFence(parts, [x1, z1], [x2, z2], ground, random) {
  const length = Math.hypot(x2 - x1, z2 - z1), a = -Math.atan2(z2 - z1, x2 - x1), x = (x1 + x2) / 2, z = (z1 + z2) / 2;
  parts.box(0.45, 4.2, 0.45, '#857868', [x1, ground(x1, z1) + 2.1, z1], [0, a, 0]);
  for (const y of [1.1, 2.3, 3.5]) parts.box(length, 0.3, 0.2, new THREE.Color('#968977').multiplyScalar(0.85 + random() * 0.25), [x, ground(x, z) + y, z], [0, a, (random() - 0.5) * 0.02]);
}

/** Adirondack chairs around a stone fire pit. */
function firePit(parts, x, z, random) {
  for (let i = 0; i < 14; i++) {
    const a = i / 14 * 6.283;
    for (const row of [0, 1]) parts.box(0.95, 0.5, 0.6, new THREE.Color('#9b968d').multiplyScalar(0.8 + random() * 0.35), [x + Math.cos(a + row * 0.2) * 1.9, 0.25 + row * 0.5, z + Math.sin(a + row * 0.2) * 1.9], [0, Math.PI / 2 - a - row * 0.2, 0]);
  }
  for (const [a, color] of [[2.5, '#f0eee6'], [3.7, '#3f6a78'], [5.1, '#f0eee6']]) {
    const cx = x + Math.cos(a) * 5, cz = z + Math.sin(a) * 5, face = Math.PI * 1.5 - a, c = Math.cos(face), s = Math.sin(face);
    const put = (w, h, d, dx, y, dz, tilt = 0) => parts.add(new THREE.BoxGeometry(w, h, d).rotateX(tilt), color, { at: [cx + dx * c + dz * s, y, cz - dx * s + dz * c], turn: [0, face, 0] });
    for (let i = -2; i <= 2; i++) put(0.36, 3 - Math.abs(i) * 0.22, 0.09, i * 0.41, 2.3 - Math.abs(i) * 0.1, -0.95, -0.3);
    put(2.1, 0.1, 1.7, 0, 1.15, 0, 0.12);
    for (const side of [-1, 1]) { put(0.45, 0.1, 2.3, side * 1.25, 1.95, 0.05); put(0.14, 1.9, 0.4, side * 1.2, 0.95, 0.9); }
  }
}

function flowerBed(parts, plants, x, z, length, ground, random) {
  parts.box(length, 0.5, 3, '#6b5039', [x, 0.05, z]).box(length + 0.4, 0.55, 0.3, '#8f8a80', [x, 0.2, z + 1.6]);
  for (let i = 0; i < length / 3; i++) card(plants, SHRUB, x - length / 2 + 1.5 + i * 3, z + random() * 0.8, 4.4, 3.2 + random() * 0.8, ground, 0.95 + random() * 0.15);
}

/* ---------- Backdrops ---------- */
const DAY = { top: [104, 156, 208], horizon: [219, 231, 236] };
const LOOKS = {
  fenced: { ...DAY, grass: [122, 148, 76], trees: 26, pines: 0.15, near: 62, far: 100, hills: [[[158, 178, 168], 20, 5], [[122, 146, 112], 13, 7]] },
  country: { ...DAY, grass: [136, 154, 82], trees: 9, pines: 0, near: 95, far: 150, hills: [[[170, 190, 200], 36, 2], [[146, 170, 160], 21, 3], [[118, 144, 104], 9, 5]] },
  woods: { ...DAY, top: [122, 162, 200], grass: [106, 130, 66], trees: 74, pines: 0.45, near: 40, far: 96, hills: [[[112, 134, 98], 34, 12]] },
  fall: { top: [112, 158, 206], horizon: [232, 230, 220], grass: [134, 138, 72], trees: 70, pines: 0.12, near: 42, far: 98, fall: true, hills: [[[176, 148, 110], 32, 12]] },
  yard: { ...DAY, top: [120, 160, 200], pavement: [150, 149, 144], trees: 34, pines: 0.3, near: 175, far: 225, hills: [[[150, 168, 160], 14, 5]] },
};
const SECTORS = 24;
export const SIGHT = 4000; // how far a camera has to see to take in the ground up to the horizon

/**
 * Surroundings as a group to add to a scene.
 * update(camera, target) keeps them behind the building: call it before each frame.
 */
export class Backdrop {
  constructor(id) {
    const look = this.look = LOOKS[id], random = this.random = randomizer(id.length * 97 + 11);
    this.id = id;
    this.group = new THREE.Group();
    this.group.name = 'backdrop';
    this.fog = new THREE.Color(rgb(look.hills.at(-1)[0], 1.06)); // the ground fades into the nearest hills
    this.solid = new THREE.MeshLambertMaterial({ vertexColors: true });
    this.leaves = new THREE.MeshBasicMaterial({ map: foliage(look.fall ? FALL : GREEN), vertexColors: true, alphaTest: 0.45, side: THREE.DoubleSide });
    this.sides = Array.from({ length: SECTORS }, () => ({ solid: new Parts(), plants: new Parts() }));
    this.props = [];
    this.sky = skyDome(look);
    this.group.add(this.sky);
    if (look.pavement) this.shippingYard(look, random); else this.backyard(id, look, random);
    for (const [i, { solid, plants }] of this.sides.entries()) {
      const a = (i + 0.5) / SECTORS * Math.PI * 2, meshes = [];
      if (solid.position.length) meshes.push(solid.mesh(this.solid));
      if (plants.position.length) meshes.push(plants.mesh(this.leaves));
      for (const mesh of meshes) this.prop(mesh, Math.cos(a), Math.sin(a));
    }
  }

  /** Parts are kept by direction from the middle, so the ones in front of the camera can be left out. */
  side(x, z) { return this.sides[Math.floor(((Math.atan2(z, x) / (Math.PI * 2) + 1) % 1) * SECTORS) % SECTORS]; }

  prop(mesh, x, z) {
    const far = Math.hypot(x, z);
    mesh.userData.toward = new THREE.Vector3(x / far, 0, z / far);
    this.props.push(mesh);
    this.group.add(mesh);
  }

  forest({ trees, pines, near, far }, random) {
    const spots = Array.from({ length: trees }, (_, i) => ({ a: (i + random() * 0.8) / trees * Math.PI * 2, r: mix(near, far, random()) }));
    for (const { a, r } of spots.sort((one, two) => two.r - one.r)) {
      const x = Math.cos(a) * r, z = Math.sin(a) * r, pine = random() < pines, tall = pine ? 34 + random() * 16 : 28 + random() * 14;
      card(this.side(x, z).plants, pine ? PINE : Math.floor(random() * 3), x, z, tall * (pine ? 0.8 : 1), tall, flat, 0.86 + random() * 0.22);
    }
  }

  around(halfX, halfZ, step, draw) {
    const corners = [[-halfX, -halfZ], [halfX, -halfZ], [halfX, halfZ], [-halfX, halfZ]];
    corners.forEach(([x1, z1], i) => {
      const [x2, z2] = corners[(i + 1) % 4], n = Math.round(Math.hypot(x2 - x1, z2 - z1) / step);
      for (let k = 0; k < n; k++) {
        const from = [mix(x1, x2, k / n), mix(z1, z2, k / n)], to = [mix(x1, x2, (k + 1) / n), mix(z1, z2, (k + 1) / n)];
        draw(this.side((from[0] + to[0]) / 2, (from[1] + to[1]) / 2), from, to);
      }
    });
  }

  backyard(id, look, random) {
    const leaves = look.fall ? [[[196, 104, 40], 900, 4], [[172, 62, 38], 500, 4], [[212, 160, 60], 700, 4]] : [];
    this.group.add(groundPlane(groundTexture({ base: look.grass, strokes: 60000, length: 11, marks: leaves }), 14));
    this.group.add(this.blades = grassBlades(look.grass.map((v) => v * 1.04)));
    this.forest(look, random);
    if (id === 'fenced') {
      this.around(48, 44, 8, (side, from, to) => privacyFence(side.solid, from, to, flat, random));
      for (const [x, z, length] of [[4, -41.5, 24], [-28, 41.5, 18], [30, 41.5, 18]]) flowerBed(this.side(x, z).solid, this.side(x, z).plants, x, z, length, flat, random);
      firePit(this.side(34, -30).solid, 34, -30, random);
    } else if (id === 'country') {
      this.around(64, 58, 10, (side, from, to) => railFence(side.solid, from, to, flat, random));
      for (const [x, z] of [[-60, -112], [-20, -130], [66, -98], [112, 20], [-104, 60], [30, 120]]) {
        this.side(x, z).solid.add(new THREE.CylinderGeometry(2.6, 2.6, 5, 20), '#c2a868', { at: [x, 2.6, z], turn: [Math.PI / 2, 0, random() * 3] });
      }
      for (let i = 0; i < 16; i++) { const a = random() * 6.283, r = 70 + random() * 14; card(this.side(Math.cos(a), Math.sin(a)).plants, SHRUB, Math.cos(a) * r, Math.sin(a) * r, 9, 6, flat); }
    } else {
      for (let i = 0; i < 46; i++) { // undergrowth
        const a = (i + random()) / 46 * 6.283, r = look.near - 4 + random() * 14, x = Math.cos(a) * r, z = Math.sin(a) * r;
        card(this.side(x, z).plants, SHRUB, x, z, 8 + random() * 5, 4 + random() * 3, flat, 0.75 + random() * 0.2);
      }
    }
  }

  shippingYard(look, random) {
    const paving = groundPlane(groundTexture({ base: look.pavement, strokes: 52000, length: 2.5, marks: [[[160, 158, 150], 2600, 1.8], [[92, 92, 92], 2200, 1.8]] }), 22);
    this.group.add(paving);
    const lines = new Parts(), white = '#d9d9d2', yellow = '#d2ab3c';
    const stripe = (w, d, color, x, z) => lines.box(w, 0.02, d, color, [x, 0, z]);
    for (const z of [-9, 9]) stripe(96, 0.4, yellow, 0, z);
    for (let x = -72; x <= 72; x += 12) { stripe(0.4, 30, white, x, -61); stripe(0.4, 26, white, x, 72); }
    this.group.add(lines.mesh(this.solid));
    // Darker under the trailer, since loads are drawn without shadows
    const under = new THREE.Mesh(new THREE.PlaneGeometry(72, 17), new THREE.MeshBasicMaterial({ transparent: true, depthWrite: false, map: paint(256, 64, (g, w, h) => {
      g.filter = 'blur(7px)'; g.fillStyle = 'rgba(20,22,26,.55)'; g.fillRect(26, 16, w - 52, h - 32);
    }) }));
    under.rotation.x = -Math.PI / 2; under.position.y = 0.03;
    this.group.add(under);
    this.forest(look, random);
    this.warehouse();
    // A second row of finished sheds, lumber and pallets on the other side
    const row = [['#8d4a3b', '#4a4c4e'], ['#d8d2c2', '#5b4a3d'], ['#6d7f86', '#3d4043'], ['#5c6b52', '#4a4c4e'], ['#c9b48e', '#5b4a3d']];
    row.forEach(([wall, roof], i) => this.finishedShed(-54 + i * 24, 72, wall, roof));
    for (const [x, z, layers, wood] of [[-70, 44, 5, '#c9a671'], [-61, 46, 3, '#b99561'], [72, -40, 5, '#c9a671'], [81, -42, 4, '#a7b18a'], [70, 42, 4, '#c9a671']]) {
      const { solid } = this.side(x, z);
      for (let n = 0; n < layers; n++) {
        for (const at of [-4, 0, 4]) solid.box(0.35, 0.35, 4, '#8c7452', [x + at, 0.18 + n * 1.35, z]);
        for (let b = 0; b < 4; b++) solid.box(12, 0.92, 0.9, new THREE.Color(wood).multiplyScalar(0.85 + random() * 0.28), [x + (random() - 0.5) * 0.3, 0.83 + n * 1.35, z - 1.5 + b]);
      }
    }
    for (const [x, z] of [[-84, -46], [84, -56], [-84, 58], [84, 58]]) {
      this.side(x, z).solid.box(0.6, 30, 0.6, '#8b9298', [x, 15, z]).box(6, 0.4, 1.1, '#c3c8cb', [x - Math.sign(x) * 2.5, 30, z]).box(2, 3, 2, '#b9b6ac', [x, 1.5, z]);
    }
    this.chainLink(128, 112);
  }

  warehouse() {
    const p = new Parts(), z = -118, width = 150, tall = 24, depth = 50;
    p.box(width, tall, depth, '#cfd2cf', [0, tall / 2, z]).box(width + 0.4, 3.6, depth + 0.4, '#8b8f8d', [0, 1.8, z]).box(width + 1.6, 1.4, depth + 1.6, '#2f5d46', [0, tall + 0.4, z]);
    const face = z + depth / 2;
    for (let x = -width / 2 + 1; x < width / 2; x += 2) p.box(0.2, tall - 4, 0.16, '#bcc0bd', [x, tall / 2 + 1.7, face + 0.06]);
    for (let i = 0; i < 6; i++) {
      const x = -60 + i * 24;
      p.box(12, 13, 0.4, '#5d6467', [x, 9.6, face + 0.2]).box(10, 11.5, 0.3, '#eceeea', [x, 9.4, face + 0.4]);
      for (let k = 1; k < 5; k++) p.box(10, 0.12, 0.1, '#c0c4c1', [x, 3.7 + k * 2.3, face + 0.58]);
      p.box(1.2, 11.5, 1.2, '#34383a', [x - 6, 9.4, face + 0.6]).box(1.2, 11.5, 1.2, '#34383a', [x + 6, 9.4, face + 0.6]).box(13.2, 1.4, 1.2, '#34383a', [x, 15.8, face + 0.6]);
      p.box(1, 2, 1, '#22262a', [x - 4, 2.8, face + 0.5]).box(1, 2, 1, '#22262a', [x + 4, 2.8, face + 0.5]);
      p.box(1.6, 0.7, 1.4, '#3a3f42', [x, 18.4, face + 0.7]).box(1.2, 0.2, 1, '#fff3cf', [x, 18, face + 0.8]);
      for (const side of [-7.4, 7.4]) p.box(0.7, 4, 0.7, '#d2ab3c', [x + side, 2, face + 3]);
    }
    for (const x of [-48, 0, 48]) p.box(3.6, 7.4, 0.3, '#2f5d46', [x, 3.7, face + 0.35]).box(5, 0.3, 3, '#5d6467', [x, 8.3, face + 1.6]);
    for (let x = -60; x <= 60; x += 30) p.box(9, 4, 7, '#a9aeb0', [x, tall + 3, z + 6]).add(new THREE.CylinderGeometry(2, 2, 0.6, 16), '#6b7174', { at: [x, tall + 5.2, z + 6] });
    this.prop(p.mesh(this.solid), 0, -1);
  }

  finishedShed(x, z, wall, roof) {
    const p = this.side(x, z).solid, gable = new THREE.Shape([[-5.2, 0], [5.2, 0], [0, 3.2]].map(([a, b]) => new THREE.Vector2(a, b)));
    const face = z - 5;
    p.box(14, 6.8, 10, wall, [x, 4, z]).box(14, 0.6, 9.6, '#4a4038', [x, 0.3, z]);
    p.add(new THREE.ExtrudeGeometry(gable, { depth: 14, bevelEnabled: false }), wall, { at: [x - 7, 7.4, z], turn: [0, Math.PI / 2, 0] });
    for (const side of [-1, 1]) p.box(15, 0.3, 6.5, roof, [x, 8.95, z + side * 2.85], [side * 0.55, 0, 0]);
    p.box(5, 6, 0.2, '#efeee8', [x, 3.8, face - 0.08]).box(4.5, 5.6, 0.22, wall, [x, 3.8, face - 0.12]).box(0.2, 5.8, 0.24, '#efeee8', [x, 3.8, face - 0.14]);
    for (const side of [-4.7, 4.7]) p.box(2.2, 3, 0.2, '#efeee8', [x + side, 4.8, face - 0.06]).box(1.7, 2.5, 0.22, '#39444c', [x + side, 4.8, face - 0.1]);
  }

  chainLink(halfX, halfZ) {
    const wire = new THREE.MeshBasicMaterial({ side: THREE.DoubleSide, transparent: true, depthWrite: false, map: paint(64, 64, (g) => {
      g.strokeStyle = 'rgba(150,158,162,.8)'; g.lineWidth = 3;
      for (const [a, b] of [[0, 64], [64, 0]]) for (const shift of [-64, 0, 64]) { g.beginPath(); g.moveTo(a + shift, 0); g.lineTo(b + shift, 64); g.stroke(); }
    }, { tile: true }) });
    const mesh = new Map();
    this.around(halfX, halfZ, 16, (side, [x1, z1], [x2, z2]) => {
      const length = Math.hypot(x2 - x1, z2 - z1), a = -Math.atan2(z2 - z1, x2 - x1), x = (x1 + x2) / 2, z = (z1 + z2) / 2;
      side.solid.box(0.25, 8.4, 0.25, '#a7adb0', [x1, 4.2, z1]).box(length, 0.16, 0.16, '#a7adb0', [x, 8, z], [0, a, 0]);
      const panel = new THREE.PlaneGeometry(length, 8), uv = panel.attributes.uv;
      for (let i = 0; i < uv.count; i++) uv.setXY(i, uv.getX(i) * length / 0.7, uv.getY(i) * 8 / 0.7);
      if (!mesh.has(side)) mesh.set(side, new Parts());
      mesh.get(side).add(panel, '#ffffff', { at: [x, 4, z], turn: [0, a, 0] });
    });
    for (const [side, parts] of mesh) {
      const a = (this.sides.indexOf(side) + 0.5) / SECTORS * Math.PI * 2;
      this.prop(parts.mesh(wire), Math.cos(a), Math.sin(a));
    }
  }

  /** Keep grass out of a building this size. */
  clear(length, width) {
    const key = `${length}|${width}`;
    if (key === this.cleared) return;
    this.cleared = key;
    this.blades?.userData.clear(length, width);
  }

  /** Leave out whatever stands between the camera and the building. */
  update(camera, target) {
    this.sky.position.copy(camera.position);
    this.sky.position.y -= 2; // tuck the horizon below the far edge of the ground
    const x = camera.position.x - target.x, z = camera.position.z - target.z, flatDistance = Math.hypot(x, z) || 1;
    for (const prop of this.props) {
      const { toward } = prop.userData;
      prop.visible = (toward.x * x + toward.z * z) / flatDistance < 0.45;
    }
  }

  dispose() {
    this.group.removeFromParent();
    this.group.traverse((o) => { if (o.isMesh) { o.geometry.dispose(); o.material.map?.dispose(); o.material.dispose(); o.dispose?.(); } });
  }
}

/** Distance haze. Far enough back that it never reaches the building, and switched off by moving it away. */
export function setHaze(scene, backdrop, distance) {
  scene.fog ??= new THREE.Fog('#ffffff', 1e5, 1e6); // always present, so turning it on needs no new shaders
  if (!backdrop) { scene.fog.near = 1e5; scene.fog.far = 1e6; return; }
  scene.fog.color.copy(backdrop.fog);
  scene.fog.near = distance + 60;
  scene.fog.far = distance + 700;
}

/** A fence, shrubs and trees behind the site prep model, standing on its sloping lawn. `ground` gives height at x. */
export function slopeYard(ground, { back = -15, reach = 56 } = {}) {
  const random = randomizer(29), solid = new Parts(), plants = new Parts(), group = new THREE.Group(), at = (x) => ground(x);
  for (let x = -reach; x < reach; x += 8) privacyFence(solid, [x, back], [x + 8, back], at, random);
  for (let i = 0; i < 26; i++) {
    const x = -reach + 4 + (i + random() * 0.7) * (reach * 2 - 8) / 26, tall = 20 + random() * 10;
    card(plants, random() < 0.12 ? PINE : Math.floor(random() * 3), x, back - 5 - random() * 12, tall, tall, at, 0.86 + random() * 0.2, 0);
  }
  for (const x of [-34, -30, -26, -13, -9.5, 13, 17, 30, 34]) card(plants, SHRUB, x, back + 1.6 + random(), 5, 3.4 + random(), at, 1, 0);
  slopeYard.leaves ??= new THREE.MeshBasicMaterial({ map: foliage(GREEN), vertexColors: true, alphaTest: 0.45, side: THREE.DoubleSide });
  slopeYard.wood ??= new THREE.MeshLambertMaterial({ vertexColors: true });
  group.add(solid.mesh(slopeYard.wood), plants.mesh(slopeYard.leaves));
  group.name = 'backdrop';
  return group;
}

// The browser's shed geometry, checked against known sizes and against the drawn 3D model.
import assert from 'node:assert/strict';
import { fileURLToPath, pathToFileURL } from 'node:url';
const root = fileURLToPath(new URL('../../greenacres/static/shed_designer/', import.meta.url));
const mod = file => import(pathToFileURL(`${root}/${file}`).href);
globalThis.document = { createElement: () => {
  const ctx = new Proxy({ createImageData: (w, h) => ({ data: new Uint8ClampedArray(w * h * 4) }), createLinearGradient: () => ({ addColorStop() {} }) },
    { get: (o, k) => k in o ? o[k] : () => {}, set: (o, k, v) => (o[k] = v, true) });
  return { width: 0, height: 0, getContext: () => ctx };
} };
const catalogPeaks = JSON.parse(process.argv[2]); // { style: { width: inches } }
const { shedGeometry } = await mod('geometry.js');
const { STYLES } = await mod('data.js');
const { wallHeights } = await mod('settings.js');
const { hasGarage } = await mod('openings.js');
const { buildShed } = await mod('shed.js');
const THREE = await mod('vendor/three.module.min.js');
const near = (actual, expected, by = 1e-9, note = '') => assert(Math.abs(actual - expected) <= by, `${note} ${actual} should be ${expected}`);
const config = (id, width, extra = {}) => {
  const { wallRaise = 0, ...rest } = extra;
  const h = wallHeights(id, hasGarage(rest.walls), width);
  return { style: STYLES.find(s => s.id === id).profile, width, length: 20,
    wallFront: h.front + wallRaise / 12, wallBack: h.back + wallRaise / 12, ...rest };
};

// 6'6" wall + 8 5/8" floor + 5 ft of run at 5/12, plus the roof deck.
const aFrame = shedGeometry(config('a-frame', 10));
near(aFrame.bounds.height, 6.5 + 8.625 / 12 + 5 * 5 / 12 + 0.22 * Math.hypot(1, 5 / 12));
near(aFrame.surface[1][0], 0);
near(shedGeometry(config('a-frame', 10, { wallRaise: 12 })).bounds.height - aFrame.bounds.height, 1);

// Quaker: ridge toward the taller front wall, 15" front overhang.
const quaker = shedGeometry(config('quaker', 10));
near(quaker.surface.at(-1)[0], 5 + 1.25);
assert(quaker.surface[0][0] > -5.5 && quaker.surface[1][0] > 0);

// Cupolas ship unmounted. A ridge vent does not.
const cupola = shedGeometry(config('a-frame', 10, { vents: { cupola: 'medium' } }));
near(cupola.bounds.height, aFrame.bounds.height);
assert(cupola.protrusions[0].top > aFrame.bounds.height + 2);
assert(shedGeometry(config('a-frame', 10, { vents: { ridge: true } })).bounds.height > aFrame.bounds.height);

for (const [id, peaks] of Object.entries(catalogPeaks)) for (const [width, inches] of Object.entries(peaks)) {
  near(shedGeometry(config(id, +width)).bounds.height * 12, inches, 0.5, `${id} ${width}`);
}

// Signature: 5.5 in from the nominal size to the edge of the shingles, as measured. New England Deluxe reaches further.
// A hip roof has eaves on every side at either trim level.
for (const { id, profile, wide } of STYLES) {
  const reach = trimLevel => shedGeometry(config(id, wide ? 20 : 10, { trimLevel })).ends.right * 12;
  near(reach('newengland'), 7.2, 1e-9, `${id} Deluxe`);
  near(reach('signature'), profile === 'hip' ? 7.2 : 5.5, 1e-9, `${id} Signature`);
}

// Roof edges as photographed. Signature: a thin drip edge in the trim color with siding color below it. Deluxe: the drip
// edge over wide trim boards, and no frieze board on the wall. Both have siding-colored boxed soffits.
{
  const paint = { siding: '#112233', trim: '#ffffff', roof: '#333333', door: '#112233', shutter: '#112233' };
  const build = (id, trimLevel) => buildShed({ ...config(id, 10, { trimLevel }), colors: paint, siding: 'panel', roof: 'shingles' });
  const named = (shed, name) => { const found = []; shed.traverse(m => { if (m.name === name) found.push(m); }); return found; };
  for (const { id, profile, wide } of STYLES) if (!wide && profile !== 'hip') {
    const shed = build(id, 'signature'), size = new THREE.Box3().setFromObject(shed);
    near((size.max.x - 10) * 12, 5.5, 0.2, `${id} edge past nominal`);
    const fascia = named(shed, 'signature-fascia'), soffits = named(shed, 'soffit');
    assert.equal(fascia.length, 2, id);
    assert.equal(soffits.length, id === 'quaker' ? 1 : 2, id); // the deep Quaker front has its own
    for (const m of [...fascia, ...soffits]) assert.equal(m.material.color.getHexString(), '112233', id);
    // No trim-colored board along the eaves is deeper than the drip edge.
    shed.traverse(m => {
      const p = m.geometry?.parameters;
      if (p?.width > 20 && m.material.color.getHexString() === 'ffffff') assert(p.height < 4 / 12, `${id} trim board ${p.height * 12}`);
    });
  }
  // Corner boards stop under the soffit at either trim level.
  for (const [trimLevel, width] of [['signature', 1.5], ['newengland', 4.5]]) {
    const shed = build('a-frame', trimLevel), level = named(shed, 'soffit')[0].position.y;
    let corners = 0;
    shed.traverse(m => {
      const p = m.geometry?.parameters;
      if (p?.width === width / 12 && p.depth === 0.08) { near(m.position.y + p.height / 2, level); corners++; }
    });
    assert.equal(corners, 4);
  }
  const deluxe = build('cape-cod', 'newengland'), drips = named(deluxe, 'drip-edge');
  assert.equal(named(deluxe, 'signature-fascia').length, 0);
  assert.equal(drips.length, 2);
  for (const m of drips) assert.equal(m.material.color.getHexString(), 'ffffff');
  for (const m of named(deluxe, 'soffit')) assert.equal(m.material.color.getHexString(), '112233');
  const boards = [];
  deluxe.traverse(m => { const p = m.geometry?.parameters; if (p?.width >= 20 && m.name !== 'drip-edge' && m.material.color.getHexString() === 'ffffff') boards.push(m); });
  assert.equal(boards.length, 2, 'only the two fascia boards, no frieze');
  for (const m of boards) assert(m.geometry.parameters.height > 5 / 12);
  // Nothing in the siding color comes through the face of the Deluxe fascia or rake boards.
  const face = new THREE.Box3().setFromObject(boards[0]).union(new THREE.Box3().setFromObject(boards[1]));
  deluxe.traverse(m => {
    if (!m.isMesh || m.material.color.getHexString() !== '112233') return;
    const b = new THREE.Box3().setFromObject(m);
    assert(b.max.z < face.max.z - 0.05 && b.min.z > face.min.z + 0.05 && b.max.x < face.max.x - 0.05 && b.min.x > face.min.x + 0.05);
  });
  // With no frieze above it, a Deluxe long-wall door has its own head casing.
  const door = buildShed({ ...config('cape-cod', 10, { trimLevel: 'newengland' }), colors: paint, siding: 'panel', roof: 'shingles', walls: { front: [{ type: 'double6', x: 0 }] } });
  let heads = 0;
  door.traverse(m => { const p = m.geometry?.parameters; if (m.userData.wall === 'front' && p && Math.abs(p.width - (6 + 5 / 12)) < 1e-6 && p.height === 2.5 / 12) heads++; });
  assert.equal(heads, 1);
}

// What is drawn is the size the geometry says.
const colors = Object.fromEntries(['siding', 'trim', 'roof', 'door', 'shutter'].map(k => [k, '#888888']));
let models = 0;
for (const { id, wide } of STYLES) for (const width of wide ? [20, 24] : [8, 10, 12]) {
  for (const trimLevel of ['signature', 'newengland']) for (const extra of [{}, { wallRaise: 12, vents: { ridge: true, cupola: 'large' } }, { porch: true }]) {
    const cfg = config(id, width, { ...extra, trimLevel });
    const { bounds, protrusions } = shedGeometry(cfg);
    const size = new THREE.Box3().setFromObject(buildShed({ ...cfg, colors, siding: 'panel', roof: 'metal' }));
    const top = Math.max(bounds.height, ...protrusions.map(p => p.top)); // the drawing has the cupola in place
    // Decorative caps and ridge trim are left out on purpose.
    near(bounds.length, size.max.x - size.min.x, 0.12, `${id} ${width} length`);
    near(bounds.width, size.max.z - size.min.z, 0.12, `${id} ${width} width`);
    near(top, size.max.y, 0.12, `${id} ${width} height`);
    models++;
  }
}
console.log(`PASS: ${models} drawn models match the shed geometry`);

import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { findSpot, fits, fitWalls, openingWidth } from '../../greenacres/static/shed_designer/openings.js';
import { clean, getSettings, saveSettings } from '../../greenacres/static/shed_designer/settings.js';
import { placementProblem, prepareImport } from '../../greenacres/static/shed_designer/import-placement.js';
globalThis.localStorage = { setItem() {} };
const empty = () => ({ front: [], back: [], left: [], right: [] });
const bare = { type: 'win18x27', windowTrim: false, shutters: false };
// Synthetic bare-window case isolates the grid bug; the real trimmed case is below.
// This feasible 10-foot-wall interval has no half-foot-grid position.
const door = { type: 'double5', x: 0 };
const settings = getSettings();
saveSettings({ ...settings, openingRules: { ...settings.openingRules, gap: 2 } });
let list = [door];
for (const near of [-4, 4]) {
  const x = findSpot(list, bare, 10, false, near);
  assert.notEqual(x, null);
  assert(Math.abs(x * 2 - Math.round(x * 2)) > 0.01);
  const opening = { ...bare, x };
  assert(fits(list, opening, 10, false));
  list.push(opening);
}
assert.equal(findSpot(list, bare, 10, false), null);
assert.equal(findSpot([], bare, 10, false, 0.123456), 0.123456);
const resized = fitWalls({ ...empty(), front: list }, 10, 8, false);
assert.equal(resized.dropped, 0);
assert.deepEqual(resized.walls.front, list);
assert.equal(fitWalls({ ...empty(), front: list }, 6, 8, false).walls.front.length, 3);
assert(fitWalls({ ...empty(), front: list }, 6, 8, false).dropped > 0);
// Per-opening options survive re-placement (global shutters must not override false).
const moved = fitWalls({ ...empty(), front: [{ ...bare, x: 5 }] }, 10, 8, true);
assert.equal(moved.dropped, 0);
assert.equal(moved.walls.front[0].shutters, false);
assert(fits([], moved.walls.front[0], 10, true));
assert(openingWidth({ ...bare, shutters: true }, 10, false) > openingWidth(bare, 10, true));
saveSettings(settings);
// Conservative defaults reject decorative interference; explicit review permits
// only nominally feasible layouts, preserving height and style checks.
// LS254169 establishes the trimmed configuration; coordinates and decorative
// envelopes in this fixture are explicit model assumptions, not photo measurements.
const fixture = JSON.parse(readFileSync(new URL('../fixtures/designer_ls254169.json', import.meta.url)));
const state = structuredClone(fixture.configuration);
const right = state.walls.front.pop();
assert.equal(fixture.serial, 'LS254169');
assert.equal(right.windowTrim, true);
assert.equal(right.shutters, false);
assert(Math.abs(openingWidth(right, 10, false) * 12 - 28.08) < 1e-6);
assert(Math.abs(openingWidth(door, 10, false) * 12 - 65) < 1e-6);
assert(placementProblem(state, 'front', right));
state.tightFitWalls = ['front'];
assert.equal(placementProblem(state, 'front', right), '');
assert(placementProblem(state, 'front', { ...right, x: 2.9 }));
assert(placementProblem(state, 'front', { ...right, x: 4.3 }));
assert.match(placementProblem({ ...state, style: 'mini-barn' }, 'front', right), /gable/);
assert.match(placementProblem({ ...state, style: 'a-frame', width: 12, walls: empty() }, 'front', { type: 'single', x: 0, finish: 'fiberglass', hung: 'ph80' }), /tall/);
const config = { ...state, walls: { ...state.walls, front: [...state.walls.front, right] } };
assert.deepEqual(JSON.parse(JSON.stringify(config)), config);
const options = config.walls.front.map((o, i) => ({ name: o.type, assignment_id: i + 1, mapping: 'opening', designer_type: o.type, quantity: 1, opening_details: o, occurrences: [{ index: 1, placement: { wall: 'front', x: o.x } }] }));
const imported = prepareImport({ configuration: config, fallback_configuration: config, options, exceptions: [] }, {});
assert.equal(imported.unplaced.length, 0);
assert.equal(imported.walls.front.length, 3);
assert.equal(imported.walls.front.filter(o => o.windowTrim && !o.shutters).length, 2);
const conservativeImport = prepareImport({ configuration: { ...config, tightFitWalls: [] }, fallback_configuration: { ...config, tightFitWalls: [] }, options, exceptions: [] }, {});
assert.equal(conservativeImport.unplaced.length, 2);
assert(conservativeImport.unplaced.every(item => item.opening.windowTrim && !item.opening.shutters));
assert.deepEqual(imported.tightFitWalls, ['front']);
// User-reported as-built Quaker. Trim/spacing are unmeasured, so cover both
// bare and trimmed windows without treating either decorative envelope as approved.
const quakerFixture = JSON.parse(readFileSync(new URL('../fixtures/designer_quaker_10x10.json', import.meta.url)));
for (const windowTrim of [false, true]) {
  const q = structuredClone(quakerFixture.configuration);
  q.walls.front = [q.walls.front[0]];
  const window = { type: 'win18x27', windowTrim, shutters: false };
  assert.equal(findSpot(q.walls.front, window, 10, false), null);
  q.tightFitWalls = ['front'];
  for (const near of [-3.5, 3.5]) {
    const x = findSpot(q.walls.front, window, 10, false, near, true);
    assert.notEqual(x, null);
    const candidate = { ...window, x };
    assert.equal(placementProblem(q, 'front', candidate), '');
    q.walls.front.push(candidate);
  }
  assert.equal(q.walls.front.length, 3);
  q.walls.front.forEach((opening, i) => assert.equal(placementProblem(q, 'front', opening, i), ''));
  assert(placementProblem(q, 'front', { ...window, x: 2.9 }, 2));
  assert(placementProblem(q, 'front', { ...window, x: 4.3 }, 2));
  const fitted = fitWalls(q.walls, 10, 10, false, q.tightFitWalls);
  assert.equal(fitted.dropped, 0);
  assert.deepEqual(fitted.walls, q.walls);
  const reopened = JSON.parse(JSON.stringify(q));
  reopened.walls.front.forEach((opening, i) => assert.equal(placementProblem(reopened, 'front', opening, i), ''));
}
const bad = clean({ openingRules: { gap: -1, edge: Infinity, doorTrim: '2', windowSill: 100, windowTrim: 0 } });
assert.equal(bad.openingRules.gap, 3);
assert.equal(bad.openingRules.edge, 4.8);
assert.equal(bad.openingRules.doorTrim, 2.5);
assert.equal(bad.openingRules.windowSill, 2.4);
assert.equal(bad.openingRules.windowTrim, 0);
assert.equal(clean({}).openingRules.gap, 3);
console.log('Exact opening clearance checks passed');

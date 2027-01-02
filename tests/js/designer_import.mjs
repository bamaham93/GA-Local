import assert from 'node:assert/strict';
import { prepareImport, suggestedPlacement, placementProblem, recheckImportedWalls } from '../../greenacres/static/shed_designer/import-placement.js';
const walls = () => ({ front: [], back: [], left: [], right: [] });
const defaults = { siding: 'panel', roof: 'metal', shutters: false, wallRaise: 0, porch: false, vents: { ridge: false }, interior: [], flooring: 'standard' };
const option = (id, type, placements, preference = null) => ({ name: type, assignment_id: id, mapping: 'opening', designer_type: type, quantity: placements.length, occurrences: placements.map((placement, i) => ({ index: i + 1, placement, preferred_wall: preference })) });
const payload = (options, config = {}) => ({ source: { shed_id: 1, serial: 'LS123456' }, configuration: { style: 'a-frame', width: 12, length: 20, trimLevel: 'signature', colors: { roof: 'roof:DBla' }, walls: walls(), ...config }, options, exceptions: [] });
const setting = key => ({ name: key, mapping: 'setting', quantity: 1, setting: { key, value: true } });

// Saved off-center positions take priority over missing occurrences, without standard duplicates.
const source = payload([option(1, 'win18x27', [{ wall: 'front', x: -6 }, { wall: 'front', x: 5 }, null]), setting('shutters')]);
const original = JSON.stringify(source);
let s = prepareImport(source, defaults);
assert.equal(JSON.stringify(source), original);
assert.deepEqual(s.walls.front.map(o => o.x), [-6, 5]);
assert(s.walls.front.every(o => o.shutters));
assert.equal(s.unplaced.length, 1);
assert.equal(s.unplaced[0].index, 3);
let p = suggestedPlacement(s, s.unplaced[0]);
assert.equal(p.wall, 'front');
assert.equal(p.x, 0);
s.walls[p.wall].push({ ...s.unplaced.pop().opening, x: p.x });
s.walls.front[0].shutters = false;
recheckImportedWalls(s);
assert.equal(s.unplaced.length, 0);
assert.equal(s.walls.front.filter(o => o.shutters).length, 2);

// Saved gable positions are reserved before missing side features.
s = prepareImport(payload([option(1, 'win18x27', [null]), option(2, 'single', [{ wall: 'left', x: 2 }])]), defaults);
assert.equal(s.walls.left[0].x, 2);
assert.equal(s.unplaced.length, 1);

// Front/left adjacency, including exterior widths. A valid right gable is preferred.
s = prepareImport(payload([],{ width: 8, length: 10 }), defaults);
s.walls.front.push({ type: 'single', x: -2.65 }); // finished edge 0.642 feet from left corner
assert.equal(placementProblem(s, 'front', s.walls.front[0], 0), '');
const gableItem = { preferredWall: 'left', opening: { type: 'double6' } };
assert.match(placementProblem(s, 'left', { ...gableItem.opening, x: 0 }), /adjacent corner/);
assert.deepEqual(suggestedPlacement(s, gableItem), { wall: 'right', x: 0 });
// Every corner uses wall-local orientation (opposite walls reverse their offsets).
for (const [wall, x, other, otherX] of [['front', -2.65, 'left', 1.65], ['front', 2.65, 'right', -1.65], ['back', -2.65, 'right', 1.65], ['back', 2.65, 'left', -1.65]]) {
  const t = prepareImport(payload([], { width: 8, length: 10 }), defaults);
  t.walls[wall].push({ type: 'single', x });
  assert.match(placementProblem(t, other, { type: 'single', x: otherX }), /adjacent corner/);
}

// A saved illegal Mini Barn side placement becomes pending, never disappears.
s = prepareImport(payload([option(1, 'win18x27', [{ wall: 'front', x: 0 }])], { style: 'mini-barn', width: 6, length: 10 }), defaults);
assert.equal(s.walls.front.length, 0);
assert.equal(s.unplaced.length, 1);
assert.match(s.unplaced[0].reason, /gable/);
p = suggestedPlacement(s, s.unplaced[0]);
assert(['left', 'right'].includes(p.wall));
assert.equal(placementProblem(s, p.wall, { ...s.unplaced[0].opening, x: p.x }), '');
assert.equal(placementProblem(s, 'left', { type: 'single', x: 0 }), '');
assert.match(placementProblem(s, 'left', { type: 'garage', x: 0 }), /at least 11/);

// Full shed: keep the complete feature pending, then retry after space is freed.
s = prepareImport(payload([], { style: 'mini-barn', width: 6, length: 10 }), defaults);
s.walls.left = [{ type: 'single', x: 0 }];
s.walls.right = [{ type: 'single', x: 0 }];
const pending = { name: 'Extra window', quantity: 1, index: 1, opening: { type: 'win18x27', assignment_id: 9, index: 1, shutters: true } };
s.unplaced.push(pending);
assert.equal(suggestedPlacement(s, pending), null);
assert.equal(s.unplaced[0].opening.assignment_id, 9);
s.walls.right = [];
assert.equal(suggestedPlacement(s, pending).wall, 'right');

// Applying new trim/shutters or reducing size retains displaced features and their identity.
s = prepareImport(payload([option(5, 'win30x36', [{ wall: 'front', x: -6 }, { wall: 'front', x: 6 }])]), defaults);
s.length = 10;
recheckImportedWalls(s);
assert.equal(s.unplaced.length, 2);
assert(s.unplaced.every(i => i.opening.assignment_id === 5));
assert.equal(s.sourceImport.options[0].quantity, 2);
assert.match(placementProblem(s, 'front', { type: 'single', x: NaN }), /valid/);

// Exterior casing and shutters can invalidate an otherwise valid saved location.
s = prepareImport(payload([option(1, 'win30x36', [{ wall: 'front', x: -7.75 }]), setting('shutters')]), defaults);
assert.equal(s.unplaced.length, 1);
assert.equal(s.unplaced[0].opening.shutters, true);

// Material, custom/unmatched metadata and non-catalog dimensions stay intact.
const special = payload([{ name: 'Customer special shelf', mapping: 'text', quantity: 2 }, setting('vents.ridge')], { length: 19, roof: null, siding_material: 'vinyl', colors: { siding: null } });
s = prepareImport(special, defaults);
assert.equal(s.length, 19);
assert.equal(s.roof, null);
assert.equal(s.colors.siding, null);
assert.equal(s.sidingMaterial, 'vinyl');
assert(s.vents.ridge);
assert.equal(s.sourceImport.options[0].name, 'Customer special shelf');
console.log('Designer import placement checks passed');

// Quaker, Monterey and Studio take a standard shed door on every wall wide enough for it, at every size and trim level.
const { STYLES, sizesFor } = await import('../../greenacres/static/shed_designer/data.js');
const { WALLS, wallLength, openingWidth, normalizeDoor } = await import('../../greenacres/static/shed_designer/openings.js');
const { saveSettings, resetSettings } = await import('../../greenacres/static/shed_designer/settings.js');
const standardDoors = ['single', 'double5', 'double6', 'double8'].map(type => normalizeDoor({ type }));
standardDoors.push(normalizeDoor({ type: 'single', finish: 'fiberglass', hung: 'slab' }));
const checkDoorsOnEveryWall = (id) => {
  for (const [width, length] of sizesFor(STYLES.find(st => st.id === id))) for (const trimLevel of ['signature', 'newengland']) {
    const t = prepareImport(payload([], { style: id, width, length, trimLevel }), defaults);
    for (const { id: wall } of WALLS) for (const door of standardDoors.filter(d => d.finish === 'wood')) {
      const len = wallLength(wall, length, width), reach = len / 2 - 0.4 - openingWidth(door, len, false) / 2;
      if (reach < 0) continue;
      for (const x of [-reach, 0, reach]) {
        assert.equal(placementProblem(t, wall, { ...door, x }), '', `${id} ${width}x${length} ${trimLevel} ${wall} ${door.type} at ${x}`);
      }
      const spot = suggestedPlacement(t, { preferredWall: wall, opening: door });
      assert.equal(spot.wall, wall);
    }
  }
};
checkDoorsOnEveryWall('quaker');
checkDoorsOnEveryWall('studio');
checkDoorsOnEveryWall('monterey');
// A door saved on the 6' back wall of a CrossCut Quaker opens in place instead of as unplaced.
s = prepareImport(payload([option(1, 'double6', [{ wall: 'back', x: 0 }])], { style: 'quaker' }), defaults);
assert.equal(s.unplaced.length, 0);
assert.equal(s.walls.back[0].type, 'double6');
// Pre-hung doors have a fixed height, so they still need a taller wall or a raise.
const prehung = { ...normalizeDoor({ type: 'single', finish: 'fiberglass', hung: 'ph76' }), x: 0 };
assert.match(placementProblem(s, 'back', { ...prehung, x: -7 }), /too tall/);
s.wallRaise = 12;
assert.equal(placementProblem(s, 'back', { ...prehung, x: -7 }), '');
// EBMS SOD36X76 and SOD5: the 76" pre-hungs need walls raised 6" in a side wall, or a dormer over it.
const sod5 = { ...normalizeDoor({ type: 'double5', finish: 'fiberglass', hung: 'ph76' }), x: 0 };
assert.equal(sod5.hung, 'ph76');
const sod36 = { ...prehung, x: 0 };
assert.equal(normalizeDoor({ ...sod5, lite: '9lite' }).hung, 'slab');
for (const door of [sod36, sod5]) for (const trimLevel of ['signature', 'newengland']) {
  const plain = { ...prepareImport(payload([], { style: 'cape-cod', width: 12, length: 20, trimLevel }), defaults), dormer: 'none' };
  for (const wall of ['front', 'back']) {
    assert.match(placementProblem(plain, wall, door), /too tall/);
    assert.equal(placementProblem({ ...plain, wallRaise: 6 }, wall, door), '');
  }
  assert.equal(placementProblem(plain, 'left', door), '');
  const dormered = { ...plain, dormer: 'transom' };
  assert.equal(placementProblem(dormered, 'front', door), '');
  assert.match(placementProblem(dormered, 'front', { ...door, x: 5 }), /too tall/);
  assert.match(placementProblem(dormered, 'back', door), /too tall/);
}
// A 36x76 already recorded on an unraised side wall stays there; the truck drawings use this too.
const recorded = option(77, 'single', [{ wall: 'front', x: 0 }]);
recorded.opening_details = { type: 'single', finish: 'fiberglass', lite: 'standard', hung: 'ph76' };
s = prepareImport(payload([recorded], { style: 'cape-cod', width: 12, length: 20, trimLevel: 'signature' }), defaults);
assert.equal(s.unplaced.length, 0);
assert.equal(s.walls.front[0].hung, 'ph76');
assert.match(placementProblem(s, 'front', { ...s.walls.front[0], assignment_id: undefined }, 0), /too tall/);
// A Mini Barn never takes a door on its low side walls.
s = prepareImport(payload([], { style: 'mini-barn' }), defaults);
for (const wall of ['front', 'back']) for (const door of standardDoors) {
  assert.match(placementProblem(s, wall, { ...door, x: 0 }), /gable end/);
}
// Browsers with the earlier Monterey heights saved (6' front, 7' back) are covered too.
globalThis.localStorage = { getItem: () => null, setItem() {}, removeItem() {} };
saveSettings({ styleWalls: { monterey: { front: 6, back: 7 }, 'a-frame': { front: 6, back: 6 } } });
checkDoorsOnEveryWall('monterey');
await resetSettings();

// Wood doors are made shorter to fit any wall, with a warning. Fiberglass doors come in fixed sizes.
const { shortenedDoors } = await import('../../greenacres/static/shed_designer/import-placement.js');
const slab = normalizeDoor({ type: 'single', finish: 'fiberglass', hung: 'slab' });
const classic = (inches, trimLevel) => {
  saveSettings({ styleWalls: { classic: { front: inches / 12, back: inches / 12 } } });
  return prepareImport(payload([], { style: 'classic', width: 12, length: 20, trimLevel }), defaults);
};
for (const [inches, trimLevel, made] of [[78, 'newengland', null], [77, 'newengland', 71], [76, 'newengland', 70], [69, 'newengland', 63], [78, 'signature', null], [69, 'signature', 64.5]]) {
  for (const wall of ['front', 'back']) for (const door of standardDoors.filter(d => d.finish === 'wood')) {
    const t = classic(inches, trimLevel), label = `${inches}" ${trimLevel} ${wall} ${door.type}`;
    assert.equal(placementProblem(t, wall, { ...door, x: 0 }), '', label);
    t.walls[wall] = [{ ...door, x: 0 }];
    assert.deepEqual(shortenedDoors(t).map(d => [d.wall, d.inches, d.standard]), made ? [[wall, made, 72]] : [], label);
  }
}
let low = classic(76, 'newengland');
assert.match(placementProblem(low, 'front', { ...slab, x: 0 }), /fiberglass slab door is too tall.*can't be cut down/);
low.walls.front = [{ ...slab, x: 0 }];
assert.deepEqual(shortenedDoors(low), []);
assert.equal(placementProblem({ ...low, wallRaise: 6, walls: walls() }, 'front', { ...slab, x: 0 }), '');
// There is still a limit: nobody gets a door under 5' without asking.
assert.match(placementProblem(classic(60, 'signature'), 'front', { ...standardDoors[0], x: 0 }), /too tall/);
await resetSettings();
// A Quaker's 6' back wall takes a shorter wood door but not a new fiberglass slab. One already ordered stays put.
s = prepareImport(payload([], { style: 'quaker', width: 10, length: 16 }), defaults);
assert.match(placementProblem(s, 'back', { ...slab, x: 0 }), /too tall/);
const orderedSlab = option(78, 'single', [{ wall: 'back', x: 0 }]);
orderedSlab.opening_details = { type: 'single', finish: 'fiberglass', lite: 'standard', hung: 'slab' };
s = prepareImport(payload([orderedSlab], { style: 'quaker', width: 10, length: 16 }), defaults);
assert.equal(s.walls.back.length, 1);
// Mini Barn doors always follow the gable, so there is nothing to warn about.
s = prepareImport(payload([], { style: 'mini-barn' }), defaults);
s.walls.left = [{ ...standardDoors[0], x: 0 }];
assert.deepEqual(shortenedDoors(s), []);

// Exact option mapping restores fiberglass details and accessory variants rather
// than resetting them to standard wood doors and generic lofts.
const mappedDoor = option(12, 'single', [{ wall: 'left', x: 0 }]);
mappedDoor.opening_details = { type: 'single', finish: 'fiberglass', lite: '15lite', hung: 'slab' };
const exactSetting = (key, value) => ({
  name: key, mapping: 'setting', quantity: 1, setting: { key, value }
});
s = prepareImport(payload([
  mappedDoor,
  exactSetting('interior', 'loft4_2x6'),
  exactSetting('vents.cupola', 'medium'),
  exactSetting('vents.copper', true),
  exactSetting('garageDoor.style', 'homestead'),
  exactSetting('garageDoor.windows', 'cascade'),
  exactSetting('wallRaise', 12),
]), { ...defaults, garageDoor: { style: 'standard', windows: 'none' } });
assert.equal(s.walls.left[0].finish, 'fiberglass');
assert.equal(s.walls.left[0].lite, '15lite');
assert.deepEqual(s.interior, ['loft4_2x6']);
assert.equal(s.vents.cupola, 'medium');
assert.equal(s.vents.copper, true);
assert.equal(s.garageDoor.style, 'homestead');
assert.equal(s.garageDoor.windows, 'cascade');
assert.equal(s.wallRaise, 12);

const dormer = { ...setting('dormer'), setting: {key:'dormer', value:'country'} };
const withDormer = prepareImport(payload([dormer,option(42,'win18x36',[{wall:'right',x:0}])],{style:'classic'}), defaults);
assert.equal(withDormer.dormer, 'country');
assert.equal(withDormer.walls.right[0].type, 'win18x36');

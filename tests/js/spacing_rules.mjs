// Room between neighbors on a load, checked from the real roof ends.
import assert from 'node:assert/strict';
import { fileURLToPath, pathToFileURL } from 'node:url';
const root = fileURLToPath(new URL('../../greenacres/static/', import.meta.url));
const mod = file => import(pathToFileURL(root + file).href);
globalThis.document = {};
const { shedGeometry } = await mod('shed_designer/geometry.js');
const { STYLES } = await mod('shed_designer/data.js');
const { wallHeights } = await mod('shed_designer/settings.js');
const { checkSpacing } = await mod('delivery/spacing_rules.js');
const near = (a, b, why) => assert(Math.abs(a - b) < 0.05, `${why ?? ''} ${a} should be ${b}`);

let next = 1;
const sheds = {};
/** `eaves` undefined: NED at 7 in. null: Signature, not measured. A number: Signature, measured. */
function shed(label, style, width, { eaves, clamps = false, front = 'right', kit = false, porch = false, planned, shape = true } = {}) {
  const id = next++, h = wallHeights(style, false, width);
  const config = { style: STYLES.find(s => s.id === style).profile, width, length: 12, wallFront: h.front, wallBack: h.back, porch, trimLevel: eaves === undefined ? 'newengland' : 'signature' };
  const geometry = shedGeometry(config);
  sheds[id] = shape ? { config, loading: { front_of_shed: front }, ...geometry } : { reason: 'No style' };
  const inches = kit ? 0 : eaves === undefined ? 7 : eaves ?? 0;
  return { shed_id: id, id, kind: 'shed', label, length: 12, is_kit: kit, front_eaves_inches: inches, rear_eaves_inches: inches, eaves_known: eaves !== null,
    is_signature: eaves !== undefined, clamp_inches: clamps ? 6 : 0, clamps_reviewed: true, shed_height_inches: planned ?? geometry.bounds.height * 12, has_height_override: false };
}
const cargo = label => ({ id: next++, kind: 'extra item', label, length: 4, front_eaves_inches: 0, rear_eaves_inches: 0, eaves_known: true, clamp_inches: 0 });
/** Lays items out as the planner does. */
function check({ top = [], lower = [] }, { margin = 6, heights = [54, 36], lengths = [120, 516] } = {}) {
  let spill = 0;
  const decks = [['top', top], ['lower', lower]].map(([name, items], d) => {
    let used = name === 'lower' && items.length ? spill + Math.max(margin, 6) : 0;
    const boxes = items.map((item, i) => {
      const box = { ...item, margin_inches: i < items.length - 1 ? margin : 0, front_clearance_inches: name === 'lower' && !i ? Math.max(margin, 6) : 0 };
      used += item.length * 12 + item.front_eaves_inches + item.rear_eaves_inches + item.clamp_inches + box.margin_inches;
      return box;
    });
    if (name === 'top') spill = Math.max(0, used - lengths[d]);
    return { name, height_inches: heights[d], remaining_inches: lengths[d] - used, boxes };
  });
  return checkSpacing({ decks, margin_allowance_inches: margin, clamp_allowance_inches: 6 }, id => sheds[id]);
}
const statuses = result => result.rows.map(row => row.status);

{ // NED eaves, the gap and the clamps on the leading eave are all counted once.
  const { rows: [row], rear } = check({ lower: [shed('A', 'a-frame', 10), shed('B', 'a-frame', 10, { clamps: true })] });
  assert.equal(row.status, 'ok');
  assert.deepEqual([row.planned, row.clamp, row.margin], [26, 6, 6]);
  near(row.needed, 26.4);
  assert.equal(row.closer, 0, 'a clamped roof is never packed closer');
  assert.equal(rear.status, 'ok');
}
{ // The clamps belong to the shed behind. Clamps on the shed ahead add nothing between these two.
  const { rows: [row] } = check({ lower: [shed('A', 'a-frame', 10, { clamps: true }), shed('B', 'a-frame', 10)] });
  assert.deepEqual([row.planned, row.clamp], [20, 0]);
}
{ // Signature eaves: unmeasured asks for a measurement, with or without clamps. A measured figure settles it.
  for (const clamps of [false, true]) {
    const { rows: [row], rear } = check({ lower: [shed('A', 'a-frame', 10, { eaves: null }), shed('B', 'a-frame', 10, { eaves: null, clamps })] });
    assert.equal(row.status, 'measure');
    assert.deepEqual(row.unmeasured, ['A', 'B']);
    near(row.short, 14.4); near(row.room, 0);
    assert.equal(rear.status, 'ok');
  }
  const { rows: [mixed] } = check({ lower: [shed('A', 'a-frame', 10), shed('B', 'a-frame', 10, { eaves: null })] });
  assert.deepEqual([mixed.status, mixed.unmeasured], ['measure', ['B']]);
  const { rows: [measured] } = check({ lower: [shed('A', 'a-frame', 10, { eaves: 2 }), shed('B', 'a-frame', 10, { eaves: 2, clamps: true })] });
  assert.equal(measured.status, 'ok');
  near(measured.needed, 16);
}
{ // Too little room, then none. A lower roof under a higher one is short of room but does not touch it.
  const a = () => shed('A', 'a-frame', 10), low = shed('MINI', 'mini-barn', 8);
  const small = { ...a(), front_eaves_inches: 5, rear_eaves_inches: 5 };
  assert.deepEqual(statuses(check({ lower: [small, { ...small }] })), ['short']);
  assert.deepEqual(statuses(check({ lower: [a(), a()] }, { margin: 0 })), ['touch']);
  assert.deepEqual(statuses(check({ lower: [shed('TALL', 'classic', 12), low] }, { margin: 0 })), ['short']);
  const none = { front_eaves_inches: 0, rear_eaves_inches: 0 };
  assert.deepEqual(statuses(check({ lower: [{ ...a(), ...none }, { ...a(), ...none }] })), ['touch']);
  const nested = check({ lower: [{ ...a(), ...none }, { ...low, ...none }] }, { margin: 9 });
  assert.deepEqual(statuses(nested), ['short']);
}
{ // Roofs at different heights can sit closer, never by giving up the gap.
  const tall = shed('TALL', 'classic', 12), low = shed('MINI', 'mini-barn', 8);
  const { rows: [row] } = check({ lower: [tall, low] });
  assert.equal(row.status, 'ok');
  assert(row.closer > 0 && row.closer <= 8, `closer ${row.closer}`);
  assert.equal(check({ lower: [shed('A', 'a-frame', 10), shed('B', 'a-frame', 10)] }).rows[0].closer, 0);
  // Undecided clamps, no known shape and unmeasured eaves all rule it out.
  for (const other of [{ ...low, clamps_reviewed: false }, shed('KIT', 'mini-barn', 8, { kit: true }), shed('ODD', 'mini-barn', 8, { shape: false }), shed('SIG', 'mini-barn', 8, { eaves: null })]) {
    assert.equal(check({ lower: [tall, other] }).rows[0].closer, 0, other.label);
  }
}
{ // From one deck to the next: room left on the top deck counts, and so does a shed hanging over the step.
  const far = check({ top: [shed('T', 'a-frame', 8, { eaves: 0 })].map(s => ({ ...s, length: 8 })), lower: [shed('L', 'a-frame', 10)] });
  assert.equal(far.rows[0].planned, 24 + 6 + 7);
  const over = check({ top: [shed('T', 'a-frame', 8)], lower: [shed('L', 'a-frame', 10)] });
  assert.equal(over.rows[0].planned, 20);
  assert.equal(over.rows[0].status, 'ok');
}
{ // The rear: eaves nobody measured, and clamps ahead of the last shed, push its roof back.
  const fits = [shed('A', 'a-frame', 10, { eaves: null })];
  assert.equal(check({ lower: fits }, { lengths: [120, 151] }).rear.status, 'measure');
  assert.equal(check({ lower: [shed('A', 'a-frame', 10, { clamps: true })] }, { lengths: [120, 168] }).rear.status, 'over');
  assert.equal(check({ lower: [shed('A', 'a-frame', 10)] }, { lengths: [120, 168] }).rear.status, 'ok');
  assert.equal(check({ top: fits }).rear, null);
}
{ // A porch is on the left gable. Facing decides which neighbor it matters to, and unknown facing assumes it does.
  const plain = () => shed('A', 'a-frame', 10), porch = front => shed('P', 'a-frame', 10, { porch: true, front });
  assert.deepEqual(statuses(check({ lower: [plain(), porch('left')] })), ['touch']);
  assert.deepEqual(statuses(check({ lower: [plain(), porch('right')] })), ['ok']);
  assert.equal(check({ lower: [plain(), porch(null)] }).rows[0].status, 'touch');
}
{ // Cargo and kits use the planner's own figures.
  assert.deepEqual(statuses(check({ lower: [cargo('Chairs'), shed('A', 'a-frame', 10), shed('KIT', 'a-frame', 8, { kit: true })] })), ['ok', 'ok']);
  assert.deepEqual(check({}), { rows: [], rear: null, widest: null });
  const { widest } = check({ lower: [shed('A', 'a-frame', 8), shed('WIDE', 'a-frame', 12)] });
  assert.equal(widest.box.label, 'WIDE');
  assert(widest.width > 144);
}
{ // The rake board hangs below the roof, and NED boards hang lower.
  const cfg = { style: 'gable', width: 10, length: 12, wallFront: 6.5, wallBack: 6.5 };
  const sig = shedGeometry({ ...cfg, trimLevel: 'signature' }), ned = shedGeometry({ ...cfg, trimLevel: 'newengland' });
  for (const z of [-4, 0, 4]) assert(ned.rakeBottom(z) < sig.rakeBottom(z) && sig.rakeBottom(z) < 6.5 + 0.72 + (5 - Math.abs(z)) * 5 / 12);
}
console.log('PASS: spacing between neighbors');

// Clamp suggestions, checked against docs/shed-loading-policy.md.
import assert from 'node:assert/strict';
import { fileURLToPath, pathToFileURL } from 'node:url';
const root = fileURLToPath(new URL('../../greenacres/static/', import.meta.url));
const mod = file => import(pathToFileURL(root + file).href);
globalThis.document = {}; // the color list looks for one, and none is needed here
const { shedGeometry } = await mod('shed_designer/geometry.js');
const { STYLES } = await mod('shed_designer/data.js');
const { wallHeights } = await mod('shed_designer/settings.js');
const { exposure, suggestClamps } = await mod('delivery/clamp_rules.js');
const DRAFT = { version: 'test', approved: false }, APPROVED = { version: 'test', approved: true };

let next = 1;
const sheds = {};
/** A shed on a load. `planned` is the planner's height in inches; by default it is the drawn height. */
function shed(label, style, width, { roof = 'shingles', front = 'right', planned, kit = false, reason, dormer, entered = false } = {}) {
  const id = next++, h = wallHeights(style, false, width);
  const config = { style: STYLES.find(s => s.id === style).profile, width, length: 12, wallFront: h.front, wallBack: h.back, roof, dormer };
  const { bounds, surface } = shedGeometry(config);
  sheds[id] = reason ? { reason } : { config, bounds, surface, loading: { front_of_shed: front } };
  return { shed_id: id, id, kind: 'shed', label, is_kit: kit, shed_height_inches: planned ?? bounds.height * 12, has_height_override: entered };
}
const cargo = label => ({ id: next++, kind: 'extra item', label });
function suggest({ top = [], lower = [] }, policy = DRAFT, heights = [54, 36]) {
  const plan = { decks: [{ name: 'top', height_inches: heights[0], boxes: top }, { name: 'lower', height_inches: heights[1], boxes: lower }] };
  const found = suggestClamps(plan, id => sheds[id], policy);
  return box => found.get(String(box.shed_id));
}
const is = (result, status, ...words) => {
  assert.equal(result.status, status, result.reason);
  for (const word of words) assert(result.reason.includes(word), `"${result.reason}" should mention "${word}"`);
};

{ // The policy's own example. Both need clamps.
  const lead = shed('LS264170', 'a-frame', 8), wide = shed('LS264169', 'monterey', 10);
  const by = suggest({ lower: [lead, wide] });
  is(by(lead), 'required', 'nothing ahead');
  is(by(wide), 'required', 'LS264170', 'past each side', "1' 0\"");
  assert(by(wide).parts.length >= 1);
  // Swapped, the narrow shed is behind and below, and the wide one leads.
  const swapped = suggest({ lower: [wide, lead] });
  is(swapped(wide), 'required', 'nothing ahead');
  is(swapped(lead), 'review', 'Looks sheltered');
  assert.deepEqual(swapped(lead).parts, []);
}
{ // Top deck shingles always need them, even behind a bigger shed.
  const big = shed('BIG', 'classic', 12), small = shed('SMALL', 'a-frame', 8);
  is(suggest({ top: [big, small] })(small), 'required', 'top deck');
}
{ // The last top-deck shed shields the first lower one, and deck height counts.
  const top = shed('TOP', 'a-frame', 10), low = shed('LOW', 'a-frame', 10);
  is(suggest({ top: [top], lower: [low] })(low), 'review', 'Looks sheltered behind TOP');
  is(suggest({ top: [top], lower: [low] }, DRAFT, [36, 40])(low), 'required', 'rises', '4"');
}
{ // "Not required" needs an approved policy.
  const front = shed('FRONT', 'classic', 12), back = shed('BACK', 'a-frame', 8);
  is(suggest({ lower: [front, back] })(back), 'review', 'Confirm the approved roof procedure');
  is(suggest({ lower: [front, back] }, APPROVED)(back), 'not_required', 'Sheltered behind FRONT');
  const dormer = shed('DORMER', 'a-frame', 8, { dormer: 'transom' });
  // A shingled dormer always gets clamps, however well the main roof is sheltered.
  for (const policy of [DRAFT, APPROVED]) is(suggest({ lower: [front, dormer] }, policy)(dormer), 'required', 'dormer always');
  is(suggest({ lower: [shed('ODD', 'a-frame', 12, { reason: 'No style' }), dormer] })(dormer), 'required', 'dormer always');
  is(suggest({ lower: [dormer] })(dormer), 'required', 'nothing ahead', 'Clamp the dormer too');
  const metal = shed('METAL', 'a-frame', 8, { dormer: 'transom', roof: 'metal' });
  is(suggest({ lower: [front, metal] })(metal), 'review', 'Metal');
}
{ // Missing or uncertain facts go to review, never to "no clamps".
  const front = shed('FRONT', 'classic', 12);
  for (const [options, word] of [[{ roof: 'metal' }, 'Metal'], [{ roof: null }, 'roof material'], [{ kit: true }, 'kit'], [{ reason: 'The Designer has no matching style' }, 'no matching style']]) {
    for (const policy of [DRAFT, APPROVED]) is(suggest({ lower: [front, shed('X', 'a-frame', 8, options)] }, policy).call(null, { shed_id: next - 1 }), 'review', word);
  }
  const unknown = shed('ODD', 'a-frame', 12, { reason: 'No style' }), behind = shed('BEHIND', 'a-frame', 8);
  is(suggest({ lower: [unknown, behind] }, APPROVED)(behind), 'review', 'ODD');
}
{ // A kit or loose cargo shelters nothing. A metal shed ahead does.
  const kit = shed('KIT', 'classic', 12, { kit: true }), a = shed('A', 'a-frame', 8), b = shed('B', 'a-frame', 8);
  is(suggest({ lower: [kit, a] })(a), 'required', 'KIT');
  is(suggest({ lower: [cargo('Furniture'), b] })(b), 'required', 'Furniture');
  const metal = shed('METAL', 'classic', 12, { roof: 'metal' }), c = shed('C', 'a-frame', 8);
  is(suggest({ lower: [metal, c] })(c), 'review', 'Looks sheltered');
}
{ // Planned and drawn heights disagree about the answer. A measured height settles it.
  const front = shed('FRONT', 'a-frame', 10), high = shed('HIGH', 'a-frame', 10);
  high.shed_height_inches += 5;
  is(suggest({ lower: [front, high] }, APPROVED)(high), 'review', 'Too close to call');
  const measured = shed('MEASURED', 'a-frame', 10, { entered: true });
  measured.shed_height_inches += 5;
  is(suggest({ lower: [front, measured] }, APPROVED)(measured), 'required', 'rises', '5"');
}
{ // A lopsided roof depends on which way it faces.
  const line = [[-5, 7], [1.25, 10], [5, 8]], flipped = line.map(([x, y]) => [-x, y]).reverse();
  assert.equal(exposure(line, line).exposed, false);
  const turned = exposure(line, flipped);
  assert.equal(turned.exposed, true);
  assert.deepEqual([turned.driver, turned.passenger], [0, 0]);
  const front = shed('FRONT', 'monterey', 10, { front: 'left' }), same = shed('SAME', 'monterey', 10, { front: 'left' });
  is(suggest({ lower: [front, same] }, APPROVED)(same), 'not_required');
  const other = shed('OTHER', 'monterey', 10, { front: 'right' });
  is(suggest({ lower: [front, other] }, APPROVED)(other), 'required', 'rises');
  const unsure = shed('UNSURE', 'monterey', 10, { front: null });
  is(suggest({ lower: [front, unsure] }, APPROVED)(unsure), 'review', 'direction');
}
{ // One side only.
  const result = exposure([[-4, 8], [0, 10], [5, 8]], [[-4.5, 9], [0, 12], [4, 9]]);
  assert(result.exposed && result.driver === 0 && Math.abs(result.passenger - 1) < 1e-9);
  assert.equal(result.parts.length, 1);
  assert(result.parts[0][0] > 3.9 && result.parts[0][1] === 5);
}
console.log('PASS: clamp suggestions follow the draft policy');

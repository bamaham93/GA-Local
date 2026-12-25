// Suggests roof clamps from the real roof shapes, following docs/shed-loading-policy.md.
//
// Two separate steps: `exposure` measures how one roof sits against the shed directly ahead, and
// `suggestClamps` applies the policy to it. Nothing here saves or changes a choice. A roof sheltered in this
// geometry is not certified as sheltered from wind, and clamps are separate from cargo securement.
import { heightAt } from '../shed_designer/geometry.js';
import { gap } from './load_shed.js';

const ROUNDING = 1 / 12; // planned heights are whole inches, so closer than this is the same
const STEPS = 96;

/** Roof line across the trailer as [feet to the passenger side, feet above ground], for a shed facing `front`. */
function roofLine(shed, front, lift) {
  const side = front === 'left' ? -1 : 1; // the front wall faces the driver's side with the left gable at the hitch
  return shed.surface.map(([z, y]) => [side * z, y + lift]).sort((a, b) => a[0] - b[0]);
}

/** Every way this shed could sit: the gable at the hitch, and feet its base is lifted. Drawn and planned heights can differ, and its direction may be unknown. */
export function poses({ shed, box, deckHeight }) {
  const planned = box.shed_height_inches / 12 - shed.bounds.height;
  const lifts = box.has_height_override || Math.abs(planned) < 1e-9 ? [planned] : [planned, 0];
  const fronts = shed.loading.front_of_shed ? [shed.loading.front_of_shed] : ['left', 'right'];
  return fronts.flatMap((front) => lifts.map((lift) => ({ front, lift: lift + deckHeight / 12 })));
}
const roofLines = (item) => poses(item).map(({ front, lift }) => roofLine(item.shed, front, lift));

/** How far one roof line sticks out past and above the one ahead, in feet, and the parts that do. */
export function exposure(own, ahead) {
  const start = own[0][0], end = own.at(-1)[0], ends = ahead && [ahead[0][0], ahead.at(-1)[0]];
  const across = Array.from({ length: STEPS + 1 }, (_, i) => start + ((end - start) * i) / STEPS)
    .concat(own.map(([x]) => x), ahead ? ahead.map(([x]) => x).filter((x) => x > start && x < end) : []).sort((a, b) => a - b);
  let above = 0;
  const parts = [];
  let part = null;
  for (const x of across) {
    const other = ahead ? heightAt(ahead, x, null) : null;
    const rise = other === null ? Infinity : heightAt(own, x, 0) - other;
    if (Number.isFinite(rise)) above = Math.max(above, rise);
    const outside = ends ? Math.max(ends[0] - x, x - ends[1]) : Infinity;
    if (other === null ? outside > ROUNDING : rise > ROUNDING) {
      if (part) part[1] = x; else parts.push(part = [x, x]);
    } else part = null;
  }
  const driver = ends ? Math.max(0, ends[0] - start) : 0, passenger = ends ? Math.max(0, end - ends[1]) : 0;
  return { exposed: !ahead || driver > ROUNDING || passenger > ROUNDING || above > ROUNDING, driver, passenger, above, parts };
}

function describe({ driver, passenger, above }, name) {
  const sides = [];
  const d = Math.round(driver * 12), p = Math.round(passenger * 12);
  const pastDriver = driver > ROUNDING, pastPassenger = passenger > ROUNDING;
  if (pastDriver && pastPassenger && Math.abs(d - p) <= 1) sides.push(`sticks out ${gap(Math.max(d, p))} past each side of ${name}`);
  else {
    if (pastDriver) sides.push(`sticks out ${gap(d)} past the driver's side of ${name}`);
    if (pastPassenger) sides.push(`sticks out ${gap(p)} past the passenger side of ${name}`);
  }
  if (above > ROUNDING) sides.push(`rises up to ${gap(above * 12)} above ${sides.length ? 'its' : `${name}'s`} roof line`);
  return sides.join(' and ');
}

/**
 * Suggestions by shed ID: { status, reason, parts }. `status` is required, review, not_required or not_applicable.
 * `parts` are the exposed stretches of the leading roof edge, for the drawing.
 * shedOf(id) gives shedDesign()'s result, or { reason } when the shed has no known shape.
 */
export function suggestClamps(plan, shedOf, policy) {
  const results = new Map();
  let ahead = null;
  for (const deck of plan.decks) for (const box of deck.boxes) {
    const shed = box.shed_id ? shedOf(String(box.shed_id)) : null;
    const item = { box, shed, deckHeight: deck.height_inches };
    if (shed) results.set(String(box.shed_id), suggest(item, ahead, deck.name, policy));
    ahead = item;
  }
  return results;
}

function suggest(own, ahead, deck, policy) {
  const review = (reason) => ({ status: 'review', reason, parts: [] });
  const { box, shed } = own;
  if (box.is_kit) return review('A kit. Check how its roof material is packed.');
  if (!shed.surface) return review(`${shed.reason}, so its roof cannot be checked.`);
  const { roof } = shed.config;
  if (!roof) return review('No roof material is recorded.');
  if (roof === 'metal') return review('Metal roof. The draft policy has no clamp rule for metal.');

  const lines = roofLines(own), whole = exposure(lines[0], null).parts;
  // A dormer stands clear of the roof it is on, so nothing ahead shelters it well enough (Green Acres, December 2026).
  const dormer = shed.config.dormer && shed.config.dormer !== 'none';
  const required = (reason, parts = whole) => ({ status: 'required', reason: dormer ? `${reason} Clamp the dormer too.` : reason, parts });
  if (deck === 'top') return required('Shingle roof on the top deck.');
  if (!ahead) return required('Shingle roof with nothing ahead of it.');
  const name = ahead.box.label;
  if (!ahead.shed || ahead.box.is_kit) return required(`Shingle roof, and ${name} directly ahead is not a built shed.`);
  if (!ahead.shed.surface) return dormer ? { status: 'required', reason: 'A shingled dormer always needs clamps.', parts: [] } : review(`${name} ahead has no known roof shape to compare with.`);

  const checks = lines.flatMap((line) => roofLines(ahead).map((other) => exposure(line, other)));
  if (checks.every((check) => check.exposed)) return required(`Shingle roof that ${describe(checks[0], name)}.`, checks[0].parts);
  if (dormer) return { status: 'required', reason: 'A shingled dormer always needs clamps.', parts: [] };
  if (checks.some((check) => check.exposed)) {
    const turned = !shed.loading.front_of_shed || !ahead.shed.loading.front_of_shed;
    return review(`Too close to call against ${name}. ${turned ? 'The heights or the direction a shed faces' : 'The planned and drawn heights'} give different answers. Measure both roofs.`);
  }
  if (!policy.approved) return review(`Looks sheltered behind ${name}: no wider and no taller. Confirm the approved roof procedure before choosing No clamps.`);
  return { status: 'not_required', reason: `Sheltered behind ${name}: no wider and no taller.`, parts: [] };
}

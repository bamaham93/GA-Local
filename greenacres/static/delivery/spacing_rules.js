// Checks the room between neighbors on the trailer from the real roof ends. See docs/shed-loading-policy.md.
//
// Every part of a shed keeps the minimum gap clear around it: ahead, behind, above and below. This asks whether
// the planned allowances are enough for that with the roofs as drawn, whether two parts would touch, and where
// roofs at different heights leave room to spare.
// Clamps sit on the leading eave, so a shed's clamps need room between it and the item ahead of it.
import { heightAt } from '../shed_designer/geometry.js';
import { poses } from './clamp_rules.js';

const ROUNDING = 1;  // inches. Allowances are whole inches.
const STEPS = 96;

/** Inches the roof, its trim and any porch reach past the wall: the planned eaves, or more if more is drawn. */
function reach({ box, shed }, end) {
  const planned = end === 'front' ? box.front_eaves_inches : box.rear_eaves_inches;
  if (!shed?.ends || box.is_kit) return planned;
  // The left gable is at the hitch when the front wall faces the driver's side.
  const gables = { left: ['left', 'right'], right: ['right', 'left'] }[shed.loading.front_of_shed];
  const ends = gables ? [gables[end === 'front' ? 0 : 1]] : ['left', 'right'];
  const plain = shed.ends.right * 12, porch = Math.max(...ends.map((gable) => shed.ends[gable])) * 12 - plain; // porches are on the left gable
  return Math.max(planned, plain) + porch;
}

/** What a shed has at one distance across the trailer, as [bottom, top] in feet: its walls and its roof edge. */
function section(shed, { front, lift }, across) {
  const z = front === 'left' ? -across : across;
  let top = heightAt(shed.surface, z, null);
  if (top === null) return [];
  const bottom = shed.rakeBottom(z) + lift;
  // A ridge vent runs close to the ends.
  if (Math.abs(top - Math.max(...shed.surface.map(([, y]) => y))) < 0.5) top = Math.max(top, ...shed.protrusions.map((p) => p.top));
  const roof = { roof: true, from: bottom, to: top + lift };
  return Math.abs(z) <= shed.width / 2 ? [roof, { roof: false, from: lift, to: top + lift }] : [roof];
}

/** Wall-to-wall inches at which two sheds would first come within `room` inches of each other's height. */
function contact(ahead, own, ends, room) {
  if (!ahead.shed?.surface || !own.shed?.surface || ahead.box.is_kit || own.box.is_kit) return ends[0] + ends[1];
  const edge = Math.max(...[ahead, own].flatMap(({ shed }) => shed.surface.map(([z]) => Math.abs(z))));
  let most = 0;
  for (const a of poses(ahead)) for (const b of poses(own)) for (let i = 0; i <= STEPS; i++) {
    const z = -edge + (2 * edge * i) / STEPS;
    for (const shift of room ? [-room / 12, 0, room / 12] : [0]) {
      for (const p of section(ahead.shed, a, z)) for (const q of section(own.shed, b, z + shift)) {
        if (p.from < q.to + room / 12 && q.from < p.to + room / 12) most = Math.max(most, (p.roof ? ends[0] : 0) + (q.roof ? ends[1] : 0));
      }
    }
  }
  return most;
}

function between(ahead, own, planned, margin) {
  const rear = reach(ahead, 'rear'), front = reach(own, 'front'), clamp = own.box.clamp_inches;
  const needed = rear + front + margin + clamp;
  const row = { ahead: ahead.box, box: own.box, planned, needed, rear, front, clamp, margin, short: Math.max(0, needed - planned), closer: 0 };
  if (planned - contact(ahead, own, [rear, front], 0) < ROUNDING / 2) return { ...row, status: 'touch' };
  if (row.short >= ROUNDING) return { ...row, status: 'short' };
  // Only where nothing is open: a clamp's own size is not recorded, so a clamped roof is never packed closer.
  if (own.box.kind === 'shed' && own.box.clamps_reviewed && !clamp && !own.box.is_kit && !ahead.box.is_kit) {
    row.closer = Math.max(0, Math.floor(rear + front - contact(ahead, own, [rear, front], margin) + 1e-6));
  }
  return { ...row, status: 'ok' };
}

/** { rows, rear, widest }. shedOf(id) gives shedDesign()'s result, or { reason }. Lengths are inches. */
export function checkSpacing(plan, shedOf) {
  const rows = [], margin = Math.max(plan.margin_allowance_inches, plan.minimum_gap_inches);
  let ahead = null, widest = null, last = null, onTop = 0;
  for (const deck of plan.decks) {
    let moved = 0; // extra room the rows on this deck need, which pushes the rest back
    deck.boxes.forEach((box, i) => {
      const own = { box, shed: box.shed_id ? shedOf(String(box.shed_id)) : null, deckHeight: deck.height_inches };
      if (own.shed?.bounds && !box.is_kit && !(widest?.width >= own.shed.bounds.width * 12)) widest = { box, width: own.shed.bounds.width * 12 };
      if (ahead) {
        const spacing = i ? deck.boxes[i - 1].margin_inches : box.front_clearance_inches + Math.max(0, plan.decks[0].remaining_inches - onTop);
        const row = between(ahead, own, ahead.box.rear_eaves_inches + spacing + box.front_eaves_inches + box.clamp_inches, i ? margin : Math.max(margin, box.front_clearance_inches));
        rows.push(row);
        moved += row.short;
      }
      ahead = own;
    });
    if (deck.name === 'top') onTop = moved;
    if (deck.name === 'lower' && deck.boxes.length) last = { item: ahead, deck, moved };
  }
  let rear = null;
  if (last) {
    const { item, deck, moved } = last, past = reach(item, 'rear') - item.box.rear_eaves_inches - deck.remaining_inches + moved;
    rear = { box: item.box, past, status: past >= ROUNDING ? 'over' : 'ok' };
  }
  return { rows, rear, widest };
}

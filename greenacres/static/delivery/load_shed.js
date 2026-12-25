// One shed on a load, worked out from the server's facts. No drawing code, so it also runs without 3D.
import { shedGeometry } from '../shed_designer/geometry.js';
import { prepareImport, suggestedPlacement } from '../shed_designer/import-placement.js';
import { DEFAULT_DESIGN, modelConfigOf } from '../shed_designer/model-config.js';

/** Doors and windows with no saved position go where the Designer suggests. */
export function shedDesign({ design, loading, door_walls: doorWalls }) {
  const s = prepareImport(design, DEFAULT_DESIGN);
  let guessed = 0, left = 0;
  for (const item of s.unplaced) {
    const { assignment_id: id, index } = item.opening;
    const wall = doorWalls[`${id}:${index}`];
    const spot = suggestedPlacement(s, { ...item, preferredWall: wall || item.preferredWall });
    if (spot) { s.walls[spot.wall].push({ ...item.opening, x: spot.x }); guessed++; } else left++;
  }
  // Cupolas ship unmounted, so they are not on the shed on the truck.
  const config = modelConfigOf({ ...s, vents: { ...s.vents, cupola: 'none' } });
  const { bounds, surface, ends, rakeBottom, width, protrusions } = shedGeometry(config);
  return { config, loading, guessed, left, bounds, surface, ends, rakeBottom, width, protrusions };
}

/** Looks up a shed's design by ID, or { reason } when it has no known shape. */
export function designsOf(facts) {
  const known = new Map();
  return (id) => {
    if (!known.has(id)) {
      const shed = facts.sheds[id];
      let result = { reason: shed?.reason || 'This shed is not on the load' };
      if (shed?.design) {
        try { result = shedDesign(shed); } catch (error) { console.error(error); result = { reason: 'The Designer could not read this shed' }; }
      }
      known.set(id, result);
    }
    return known.get(id);
  };
}

/** Inches as feet and inches: 129 -> 10' 9" */
export const measure = (inches) => {
  const n = Math.round(Math.abs(inches));
  return `${Math.floor(n / 12)}' ${n % 12}"`;
};
/** The same, without the feet when there are none: 4 -> 4" */
export const gap = (inches) => (Math.round(Math.abs(inches)) < 12 ? `${Math.round(Math.abs(inches))}"` : measure(inches));

const boxesOf = (plan) => plan.decks.flatMap((deck) => deck.boxes).filter((box) => box.shed_id);
const matches = (facts, plan) => boxesOf(plan).every((box) => facts.sheds[box.shed_id]
  && boxesOf(facts.plan).some((other) => other.shed_id === box.shed_id && other.clamp_conditions === box.clamp_conditions));
let kept = null, asking = null;

/** The server's facts for the plan on screen, asked for once and again only when the plan changes. */
export async function factsFor(url, plan) {
  if (kept && matches(kept, plan)) return kept;
  asking ??= (async () => {
    const response = await fetch(url, { cache: 'no-store', headers: { Accept: 'application/json' } });
    if (!response.ok || response.redirected) throw new Error('The load could not be read');
    return response.json();
  })().finally(() => { asking = null; });
  kept = await asking;
  return kept;
}
/** Whether these facts still describe the plan on screen. */
export const isCurrent = matches;

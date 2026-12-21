// CrossCut working copies. This module never writes to CrossCut or browser storage.
import { STYLES } from './data.js';
import { roofProfile } from './shed.js';
import { wallHeights } from './settings.js';
import { OPENING_TYPES, WALLS, fits, wallLength, openingWidth, isWindow, isPrehung, doorHeight, normalizeDoor } from './openings.js';

const emptyWalls = () => Object.fromEntries(WALLS.map(({ id }) => [id, []]));
const styleOf = s => STYLES.find(st => st.id === s.style);
// Finished trim/shutters near a corner need a 12-inch return on at least one wall.
const CORNER_RETURN = 1;
const corners = [
  ['front', -1, 'left', 1], ['front', 1, 'right', -1],
  ['back', -1, 'right', 1], ['back', 1, 'left', -1],
];

function heightAt(s, wall, x) {
  const base = wallHeights(s.style, Object.values(s.walls).some(list => list.some(o => o.type === 'garage')), s.width);
  const front = base.front + (s.wallRaise || 0) / 12, back = base.back + (s.wallRaise || 0) / 12;
  if (wall === 'front') return front;
  if (wall === 'back') return back;
  const z = wall === 'left' ? x : -x;
  const profile = roofProfile(styleOf(s).profile, s.width, back, front);
  for (let i = 1; i < profile.length; i++) {
    const [a, h] = profile[i - 1], [b, k] = profile[i];
    if (z >= a - 1e-6 && z <= b + 1e-6) return h + (k - h) * (z - a) / (b - a || 1);
  }
  return 0;
}

export function placementProblem(s, wall, opening, ignore = -1) {
  const spec = OPENING_TYPES[opening.type], style = styleOf(s);
  if (!spec || !style || !WALLS.some(w => w.id === wall) || !Number.isFinite(opening.x)) return 'Choose a valid wall and position.';
  if (style.sideOpenings === false && ['front', 'back'].includes(wall)) return 'Mini Barn openings must be on a gable end.';
  const len = wallLength(wall, s.length, s.width);
  // Imported garage doors keep their specified 9-foot opening, rather than shrinking to fit.
  if (opening.type === 'garage' && len < 11) return 'This 9-foot garage door needs a wall at least 11 feet wide.';
  if (!fits(s.walls[wall] || [], opening, len, s.shutters, ignore)) return 'Allow room for the opening, trim, shutters, corner boards and neighboring features.';
  const half = openingWidth(opening, len, s.shutters) / 2;
  const head = s.trimLevel === 'newengland' && ['front', 'back'].includes(wall) ? 0.47 : spec.kind === 'door' ? 0.12 : 0.35;
  const top = Math.min(heightAt(s, wall, opening.x - half), heightAt(s, wall, opening.x + half));
  // Wood Mini Barn doors follow the gable cut, as in the standard Mini Barn model.
  const height = isPrehung(opening) ? doorHeight(opening) : style.id === 'mini-barn' && spec.kind === 'door' ? 4.5 : spec.h;
  if (height + head > top + 1e-6) return 'The opening is too tall here. Use a taller wall, smaller opening or a position closer to the gable center.';
  for (const [a, as, b, bs] of corners) {
    const ownSide = wall === a ? as : wall === b ? bs : null;
    if (ownSide === null) continue;
    const other = wall === a ? b : a, otherSide = wall === a ? bs : as;
    const ownGap = len / 2 - ownSide * opening.x - half;
    if (ownGap >= CORNER_RETURN - 1e-6) continue;
    const otherLen = wallLength(other, s.length, s.width);
    if ((s.walls[other] || []).some(o => otherLen / 2 - otherSide * o.x - openingWidth(o, otherLen, s.shutters) / 2 < CORNER_RETURN - 1e-6)) {
      return 'This feature conflicts with an opening around the adjacent corner. Move it inward or choose another wall.';
    }
  }
  return '';
}

export function suggestedPlacement(s, item) {
  const preferred = item.preferredWall || (styleOf(s).sideOpenings === false || item.opening.type === 'garage' ? 'left' : 'front');
  const gable = ['left', 'right'].includes(preferred);
  const order = [...new Set([preferred, ...(gable ? ['right', 'left', 'front', 'back'] : ['front', 'back', 'left', 'right'])])];
  // Try the center of the other gable first if a front feature blocks the left corner.
  if (preferred === 'left' && placementProblem(s, 'left', { ...item.opening, x: 0 }).includes('adjacent corner') && !placementProblem(s, 'right', { ...item.opening, x: 0 })) return { wall: 'right', x: 0 };
  for (const wall of order) {
    const len = wallLength(wall, s.length, s.width);
    const half = openingWidth(item.opening, len, s.shutters) / 2;
    const candidates = new Set([0, -len / 2 + 0.4 + half, len / 2 - 0.4 - half, -len / 2 + CORNER_RETURN + half, len / 2 - CORNER_RETURN - half]);
    for (const o of s.walls[wall] || []) {
      const clearance = half + openingWidth(o, len, s.shutters) / 2 + 0.25;
      candidates.add(o.x - clearance); candidates.add(o.x + clearance);
    }
    for (let x = -len / 2; x <= len / 2; x += 0.125) candidates.add(x);
    for (const x of [...candidates].sort((a, b) => Math.abs(a) - Math.abs(b) || b - a)) {
      if (!placementProblem(s, wall, { ...item.opening, x })) return { wall, x };
    }
  }
  return null;
}

export function prepareImport(payload, defaults) {
  const config = payload.configuration;
  if (!STYLES.some(st => st.id === config.style)) throw new Error('Review the source style before opening in 3D.');
  const fallbackConfiguration = payload.fallback_configuration;
  const importSource = structuredClone(payload);
  delete importSource.fallback_configuration;
  const s = { ...structuredClone(defaults), ...config, walls: emptyWalls(), colors: { ...config.colors },
    sourceImport: importSource, unplaced: [], windowOptionsVersion: 2 };
  // The current renderer uses panel geometry for both materials; retain the material for its palette.
  s.sidingMaterial = config.siding_material;
  for (const option of payload.options) {
    const setting = option.setting;
    if (!setting || option.quantity <= 0) continue;
    if (['vents.ridge', 'vents.gable', 'vents.cupola', 'vents.copper'].includes(setting.key)) {
      s.vents = { ...s.vents, [setting.key.split('.')[1]]: setting.value };
    } else if (['garageDoor.style', 'garageDoor.panel', 'garageDoor.windows', 'garageDoor.color'].includes(setting.key)) {
      s.garageDoor = { ...s.garageDoor, [setting.key.split('.')[1]]: setting.value };
    }
    else if (setting.key === 'interior') { if (!s.interior.includes(setting.value)) s.interior.push(setting.value); }
    else if (['dormer', 'flooring', 'shutters', 'windowTrim', 'porch', 'buildOnSite', 'wallRaise', 'siding', 'roof'].includes(setting.key)) s[setting.key] = setting.value;
  }
  const all = payload.options.filter(o => o.mapping === 'opening').flatMap(option => option.occurrences.map(occurrence => ({
    name: option.name, quantity: option.quantity, index: occurrence.index,
    preferredWall: occurrence.preferred_wall || occurrence.placement?.wall,
    savedPlacement: occurrence.placement,
    opening: normalizeDoor({ type: option.designer_type, ...option.opening_details, assignment_id: option.assignment_id, index: occurrence.index,
      ...(isWindow(option.designer_type) ? { shutters: !!s.shutters, windowTrim: s.windowTrim ?? styleOf(s).windowTrimDefault !== false } : {}) }),
  })));
  const fallbackWalls = Object.fromEntries(Object.entries(fallbackConfiguration?.walls || {}).map(([wall, openings]) => [wall, [...openings]]));
  // Reserve every usable saved location before suggesting anything missing. Side wins ties.
  all.sort((a, b) => Number(!['front', 'back'].includes(a.savedPlacement?.wall)) - Number(!['front', 'back'].includes(b.savedPlacement?.wall)));
  for (const item of all) {
    const p = item.savedPlacement;
    let savedOpening = null;
    if (p) {
      const candidates = fallbackWalls[p.wall] || [];
      const matchIndex = candidates.findIndex(saved => saved.type === item.opening.type && Math.abs(Number(saved.x) - Number(p.x)) < 0.0001);
      if (matchIndex >= 0) [savedOpening] = candidates.splice(matchIndex, 1);
      if (savedOpening) {
        for (const key of ['shutters', 'windowTrim']) {
          if (Object.hasOwn(savedOpening, key)) item.opening[key] = savedOpening[key];
        }
      }
    }
    if (p && !placementProblem(s, p.wall, { ...item.opening, x: p.x })) {
      s.walls[p.wall].push({ ...item.opening, x: p.x });
    } else { item.reason = p ? placementProblem(s, p.wall, { ...item.opening, x: p.x }) : 'No saved location.'; s.unplaced.push(item); }
  }
  // Missing side features are placed before missing gable features, without displacing saved ones.
  s.unplaced.sort((a, b) => Number(['left', 'right'].includes(a.preferredWall) || a.opening.type === 'garage') - Number(['left', 'right'].includes(b.preferredWall) || b.opening.type === 'garage'));
  return s;
}

export function recheckImportedWalls(s) {
  const old = s.walls;
  s.walls = emptyWalls();
  for (const { id } of WALLS) {
    for (const opening of old[id] || []) {
      const reason = placementProblem(s, id, opening);
      if (!reason) s.walls[id].push(opening);
      else {
        const source = s.sourceImport?.options.find(o => o.assignment_id === opening.assignment_id);
        s.unplaced.push({ opening, preferredWall: id, name: source?.name || OPENING_TYPES[opening.type].name, index: opening.index || 1, quantity: source?.quantity || 1, reason });
      }
    }
  }
}

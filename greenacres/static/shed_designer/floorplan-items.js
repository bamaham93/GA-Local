// Floorplan items the Designer has no 3D model for (issue #616).
//
// The Designer replaces the legacy Floorplan Editor. Locatable CrossCut options
// that are not drawn as 3D doors or windows (a ramp, an outlet, an unmapped
// door, an interior workbench) are listed here with a wall or interior
// position, so staff can still place them. Positions are sent with Update shed
// or Save layout; nothing is saved from this module.
import { WALLS } from './openings.js';

const $ = (sel, root = document) => root.querySelector(sel);
const esc = (v) => String(v ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const round = (v) => Math.round(v * 100) / 100;

function wallLength(wall, s) {
  return ['front', 'back'].includes(wall) ? s.length : s.width;
}

/** Problem with one row's position, or ''. */
export function itemProblem(row, s) {
  const p = row.placement;
  if (!p || !p.wall) return '';
  const inRange = (v, max) => Number.isFinite(v) && v >= 0 && v <= max;
  if (p.wall === 'interior') {
    if (row.wall_only) return 'Doors and windows must be placed on a wall.';
    return inRange(p.from_left, s.length) && inRange(p.from_front, s.width) ? '' : 'Keep interior items inside the shed.';
  }
  return inRange(p.along, wallLength(p.wall, s)) ? '' : `Use 0 to ${wallLength(p.wall, s)} ft along this wall.`;
}

export function initFloorplanItems(binding, getState) {
  const host = $('#floorplan-items');
  const rows = (binding?.floorplan_items || []).map(row => ({ ...row, touched: false }));
  if (!host || !rows.length) {
    if (host) host.hidden = true;
    return { entries: () => undefined, problem: () => '', replace: () => {} };
  }
  let open = rows.some(r => !r.placement);

  function render() {
    const s = getState();
    const placed = rows.filter(r => r.placement?.wall).length;
    host.hidden = false;
    host.innerHTML = `<details${open ? ' open' : ''}><summary>Floorplan items · ${placed} of ${rows.length} placed</summary>
      <p class="fp-note">These options have no 3D model. Give each a wall position (feet from the wall's left corner, seen from outside) or an interior position. Unplaced items get a CrossCut reminder when you save.</p>
      ${rows.map((row, i) => {
        const p = row.placement || {};
        const wall = p.wall || '';
        const walls = WALLS.map(w => `<option value="${w.id}"${w.id === wall ? ' selected' : ''}>${w.name}</option>`).join('');
        const fields = wall === 'interior'
          ? `<label>Feet from left gable <input type="number" step="any" min="0" max="${s.length}" data-field="from_left" value="${esc(round(p.from_left ?? s.length / 2))}"></label>
             <label>Feet from front wall <input type="number" step="any" min="0" max="${s.width}" data-field="from_front" value="${esc(round(p.from_front ?? s.width / 2))}"></label>`
          : wall
            ? `<label>Feet from left corner <input type="number" step="any" min="0" max="${wallLength(wall, s)}" data-field="along" value="${esc(round(p.along ?? wallLength(wall, s) / 2))}"></label>`
            : '';
        const problem = row.unreadable && !row.touched
          ? 'Its saved position cannot be shown here. It is kept unless you change it.'
          : itemProblem(row, s);
        return `<div class="fp-row" data-row="${i}">
          <b>${esc(row.name)}</b> · ${row.index} of ${row.quantity}${row.note ? ` · ${esc(row.note)}` : ''}
          <label>Location <select data-field="wall" aria-label="Location of ${esc(row.name)} ${row.index}">
            <option value=""${wall ? '' : ' selected'}>Not placed</option>${walls}
            ${row.wall_only ? '' : `<option value="interior"${wall === 'interior' ? ' selected' : ''}>Interior</option>`}
          </select></label>
          ${fields}
          <p class="fp-problem" role="status">${esc(problem)}</p>
        </div>`;
      }).join('')}</details>`;
  }

  host.addEventListener('toggle', (event) => { if (event.target.tagName === 'DETAILS') open = event.target.open; }, true);
  host.addEventListener('change', (event) => {
    const el = event.target, box = el.closest('[data-row]');
    if (!box) return;
    const row = rows[Number(box.dataset.row)], s = getState();
    row.touched = true;
    if (el.dataset.field === 'wall') {
      const wall = el.value;
      row.placement = !wall ? null
        : wall === 'interior' ? { wall, from_left: s.length / 2, from_front: s.width / 2 }
          : { wall, along: wallLength(wall, s) / 2 };
    } else if (row.placement) {
      row.placement = { ...row.placement, [el.dataset.field]: el.value === '' ? NaN : Number(el.value) };
    }
    render();
  });
  render();

  return {
    /** Rows to save. Untouched rows with an unreadable saved position are left out, so they keep it. */
    entries: () => rows.filter(r => r.touched || !r.unreadable).map(r => ({
      assignment_id: r.assignment_id, index: r.index, wall: r.placement?.wall || '',
      along: r.placement?.along, from_left: r.placement?.from_left, from_front: r.placement?.from_front,
    })),
    problem: () => {
      const s = getState();
      const bad = rows.find(r => (r.touched || !r.unreadable) && itemProblem(r, s));
      return bad ? `${bad.name} ${bad.index} of ${bad.quantity}: ${itemProblem(bad, s)}` : '';
    },
    /** Refresh from the server's saved rows after a layout save. */
    replace: (fresh) => {
      rows.splice(0, rows.length, ...(fresh || []).map(row => ({ ...row, touched: false })));
      render();
    },
  };
}

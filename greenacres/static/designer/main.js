import { ICONS, hydrateIcons } from './icons.js';
import { actualWidth, defaultWallHeight, CATEGORIES, DORMERS, SIDING, TRIM, PORCH, HEIGHTS, ROOFS, FRAMES, SIZES, COLORS, INTERIOR, FLOORING } from './data.js';
import { OPENING_TYPES, dormerSpec, WALLS, wallLength, fits, findSpot, fitWalls, defaultWalls, hasGarage, positionText } from './openings.js';

const CFG = JSON.parse(document.getElementById('designer-config').textContent);
const $ = (sel, root = document) => root.querySelector(sel);
const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));

/* ---------- State ---------- */
const DEFAULT = {
  kind: 'shed', category: 'lantz', style: 'classic', width: 10, length: 20, dormer: null,
  siding: 'panel', trim: 'aluminum', porch: false, wallH: 6 + 1 / 3, roof: 'shingles', buildOnSite: false, frame: '2x4',
  shutters: false,
  walls: defaultWalls(20, actualWidth(10), false, false),
  colors: { siding: '#737985', trim: '#c6cad0', roof: '#34373d', door: 'match', shutter: '#1d2025' },
  interior: [], flooring: 'standard', notes: '',
};
const allStyles = CATEGORIES.flatMap((c) => c.styles.map((s) => ({ ...s, category: c.id })));
const styleOf = (id) => allStyles.find((s) => s.id === id) || allStyles[0];

/** Fill in anything missing from older saved designs or links (they had no per-wall openings). */
function normalize(s) {
  const out = { ...structuredClone(DEFAULT), ...s };
  if (!out.walls) out.walls = defaultWalls(out.length, actualWidth(out.width), !!styleOf(out.style).garage, out.shutters);
  delete out.door; delete out.windows;
  const LEGACY = { single: 'door3', double: 'door5' };
  for (const list of Object.values(out.walls)) for (const o of list) if (LEGACY[o.type]) o.type = LEGACY[o.type];
  return out;
}

let state = loadFromHash() || structuredClone(DEFAULT);
const undoStack = [];
const open = new Set(['style']);
let zip = localStorage.getItem('shed.zip') || '';
let selectedWall = 'front';

function change(patch, quiet = false) {
  const prevWallH = defaultWallHeight(state.style, state.width);
  undoStack.push(structuredClone(state));
  if (undoStack.length > 50) undoStack.shift();
  Object.assign(state, patch);
  // A style or size change moves the sidewall to its new default unless the customer chose a different one
  if (!('wallH' in patch) && ('style' in patch || 'width' in patch) && state.wallH === prevWallH) state.wallH = defaultWallHeight(state.style, state.width);
  if (state.dormer && (!supportsDormer(styleOf(state.style)) || dormerSpec(state.dormer.windows).width > state.length - 1)) {
    state.dormer = null;
    if (!quiet) toast('The dormer was removed because it does not fit this style or size');
  }
  if ('width' in patch || 'length' in patch || 'shutters' in patch || 'style' in patch) {
    const { walls, dropped } = fitWalls(state.walls, state.length, actualWidth(state.width), state.shutters);
    state.walls = walls;
    if (dropped && !quiet) toast(dropped === 1 ? 'One door or window no longer fit and was removed' : `${dropped} doors or windows no longer fit and were removed`);
  }
  render();
}

/* ---------- Model config derived from state ---------- */
function modelConfig() {
  const st = styleOf(state.style);
  const sidingColor = state.colors.siding;
  return {
    style: st.flat ? 'low' : st.profile,
    pitch: st.pitch || null,
    dormer: state.dormer,
    width: actualWidth(state.width), length: state.length,
    wallH: st.garage || hasGarage(state.walls) ? Math.max(8, state.wallH) : state.wallH,
    siding: state.siding, trim: state.trim, porch: state.porch, roof: state.roof,
    walls: state.walls, shutters: state.shutters,
    highlight: open.has('doors') ? selectedWall : null,
    colors: {
      siding: sidingColor, trim: state.colors.trim, roof: state.colors.roof,
      door: state.colors.door === 'match' ? sidingColor : state.colors.door,
      shutter: state.colors.shutter,
      garage: state.colors.door === 'match' ? '#f2f2f2' : state.colors.door,
    },
  };
}

/* ---------- Style thumbnails (drawn) ---------- */
function styleIcon(st) {
  const vinyl = st.family === 'vinyl';
  const wall = vinyl ? '#d8cfbb' : '#7a808b';
  const line = vinyl ? '#bfb59e' : '#646a74';
  const roof = '#33363c';
  const wide = st.wide;
  const x0 = wide ? 14 : 22, x1 = wide ? 98 : 90, base = 80, eave = st.profile === 'barn' ? 52 : 46;
  const mid = (x0 + x1) / 2;
  let roofPts;
  switch (st.flat ? 'low' : st.profile) {
    case 'gambrel': roofPts = [[x0 - 4, eave], [x0 + 10, 28], [mid, 20], [x1 - 10, 28], [x1 + 4, eave]]; break;
    case 'barn': roofPts = [[x0 - 4, eave], [x0 + 12, 34], [mid, 28], [x1 - 12, 34], [x1 + 4, eave]]; break;
    case 'cape': roofPts = [[x0 - 4, eave], [mid, 14], [x1 + 4, eave]]; break;
    case 'quaker': roofPts = [[x0 - 4, eave + 2], [mid - 8, 20], [x1 + 4, eave]]; break;
    case 'lean': roofPts = [[x0 - 4, 32], [x1 + 4, eave]]; break;
    case 'low': roofPts = [[x0 - 4, eave], [mid, st.flat ? 34 : 30], [x1 + 4, eave]]; break;
    default: roofPts = [[x0 - 4, eave], [mid, st.pitch ? eave - ((x1 - x0) / 2) * (st.pitch / 12) * 1.3 : 22], [x1 + 4, eave]];
  }
  const wallPts = [[x0, base], ...roofPts.map(([x, y]) => [Math.min(Math.max(x, x0), x1), y + 3]), [x1, base]];
  const pts = (a) => a.map((p) => p.join(',')).join(' ');
  const lines = [];
  if (vinyl) for (let y = eave + 6; y < base; y += 5) lines.push(`<line x1="${x0}" y1="${y}" x2="${x1}" y2="${y}" stroke="${line}" stroke-width=".7"/>`);
  else for (let x = x0 + 5; x < x1; x += 5) lines.push(`<line x1="${x}" y1="${eave}" x2="${x}" y2="${base}" stroke="${line}" stroke-width=".7"/>`);
  const doorW = st.garage ? 34 : 18, doorH = st.garage ? 26 : 24;
  const door = `<rect x="${mid - doorW / 2}" y="${base - doorH}" width="${doorW}" height="${doorH}" fill="${st.garage ? '#eeeeee' : wall}" stroke="#f4f4f4" stroke-width="2"/>` +
    (st.garage ? [1, 2, 3].map((k) => `<line x1="${mid - doorW / 2}" y1="${base - doorH + k * 6.5}" x2="${mid + doorW / 2}" y2="${base - doorH + k * 6.5}" stroke="#c9c9c9" stroke-width="1"/>`).join('')
      : `<line x1="${mid}" y1="${base - doorH}" x2="${mid}" y2="${base}" stroke="#f4f4f4" stroke-width="1.4"/><path d="M${mid - 9} ${base - 11}L${mid} ${base}M${mid} ${base - 11}L${mid - 9} ${base}M${mid} ${base - 11}L${mid + 9} ${base}M${mid + 9} ${base - 11}L${mid} ${base}" stroke="#f4f4f4" stroke-width="1.2"/>`);
  const win = (x) => `<rect x="${x - 3}" y="${base - 23}" width="3" height="11" fill="#1d2025"/><rect x="${x}" y="${base - 23}" width="8" height="11" fill="#2b3038" stroke="#f4f4f4" stroke-width="1.2"/><rect x="${x + 8}" y="${base - 23}" width="3" height="11" fill="#1d2025"/>`;
  return `<svg viewBox="0 0 112 96" aria-hidden="true">
    <ellipse cx="${mid}" cy="${base + 3}" rx="${(x1 - x0) / 2 + 8}" ry="4" fill="#00000014"/>
    ${st.greenhouse ? `<polygon points="${pts(wallPts)}" fill="#dfeef0" stroke="#9fb6bc"/>` : `<polygon points="${pts(wallPts)}" fill="${wall}"/>${lines.join('')}`}
    ${st.garage ? '' : win(x0 + 7)}${st.garage || wide ? '' : ''}
    ${door}
    ${wide && !st.garage ? win(x1 - 18) : ''}
    <polyline points="${pts(roofPts)}" fill="none" stroke="${roof}" stroke-width="6" stroke-linejoin="round"/>
    <rect x="${x0}" y="${base}" width="${x1 - x0}" height="3" fill="#41454c"/>
  </svg>`;
}

const iconCache = new Map();
function iconURL(st) {
  if (!iconCache.has(st.id)) iconCache.set(st.id, 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(styleIcon(st).replace('<svg ', '<svg xmlns="http://www.w3.org/2000/svg" ')));
  return iconCache.get(st.id);
}

/* ---------- Panel rendering ---------- */
const radio = (on) => (on ? ICONS.radioOn : ICONS.radioOff);
const check = (on) => (on ? ICONS.checkOn : ICONS.checkOff);
const label = (text, value) => `<p class="g-label">${text}${value != null ? ` <span>${esc(value)}</span>` : ''}</p>`;
const radios = (key, list, cur, attr = 'set') =>
  `<div class="opts">${list.map((o) => `<button class="opt${o.id === cur ? ' sel' : ''}" data-${attr}="${key}" data-val='${JSON.stringify(o.id)}' role="radio" aria-checked="${o.id === cur}">${radio(o.id === cur)}<span>${esc(o.name)}</span></button>`).join('')}</div>`;
const swatches = (key, list, cur) =>
  `<div class="swatches">${list.map((o) => `<button class="swatch${o.id === cur ? ' sel' : ''}" data-set="${key}" data-val='${JSON.stringify(o.id)}' aria-pressed="${o.id === cur}"><span class="sw-img" style="background:${o.swatch}"></span><span class="sw-name">${esc(o.name)}</span></button>`).join('')}</div>`;
const colors = (key, list, cur) =>
  `<div class="colors">${list.map(([n, c]) => `<button class="color${c === cur ? ' sel' : ''}" data-color="${key}" data-val="${c}" title="${esc(n)}" aria-label="${esc(n)}" style="background:${c === 'match' ? 'linear-gradient(135deg,' + state.colors.siding + ' 50%,#fff 50%)' : c}"></button>`).join('')}</div>`;
const nameOf = (list, id) => (list.find((o) => o.id === id) || {}).name;
const colorName = (key, c) => (COLORS[key].find(([, v]) => v === c) || ['Custom'])[0];

function section(id, title, body) {
  const isOpen = open.has(id);
  return `<section class="acc${isOpen ? ' open' : ''}" data-acc="${id}">
    <button class="acc-head" data-toggle="${id}" aria-expanded="${isOpen}"><span>${title}</span><i>${isOpen ? ICONS.minus : ICONS.plus}</i></button>
    <div class="acc-body">${body}</div>
  </section>`;
}

const supportsDormer = (st) => !!(st.dormers && st.dormers.length);

/** Build the state patch for a dormer with n windows (0 removes it); null when it will not fit. */
function dormerPatch(n) {
  if (!n) return { dormer: null };
  const spec = dormerSpec(n);
  if (spec.width > state.length - 1) return null;
  const next = (state.walls.front || []).filter((o) => !(o.type === 'window' && Math.abs(o.x) <= spec.width / 2 + 1));
  for (const x of spec.xs) {
    const cand = { type: 'window', x };
    if (!fits(next, cand, state.length, false)) return null;
    next.push(cand);
  }
  // Matching windows go on the wall below the dormer; shutters would not fit between them
  return { dormer: { type: 'country', windows: n }, shutters: false, walls: { ...state.walls, front: next } };
}

function renderSections() {
  const st = styleOf(state.style);
  const cat = CATEGORIES.find((c) => c.id === state.category) || CATEGORIES[0];
  const style = `
    <p class="desc">Select your preferred shed style below. Let us know if you have a custom style in mind, and we’ll be happy to work with you on it.</p>
    <div class="group">
      ${label('Show available styles by category')}
      ${radios('category', CATEGORIES, state.category, 'cat')}
      ${label('Styles:', st.name)}
      <div class="tiles">${cat.styles.map((s) => `<button class="tile${s.id === state.style ? ' sel' : ''}" data-style="${s.id}" aria-pressed="${s.id === state.style}"><span class="tile-img"><img src="${iconURL(s)}" alt="" width="112" height="96"></span><span class="tile-name">${esc(s.name)}</span></button>`).join('')}</div>
    </div>
    <div class="group">${label('Siding:', nameOf(SIDING, state.siding))}${swatches('siding', SIDING, state.siding)}</div>
    <div class="group">${label('Trim:', nameOf(TRIM, state.trim))}${radios('trim', TRIM, state.trim)}</div>
    <div class="group">${label('Porch:', nameOf(PORCH, state.porch))}${radios('porch', PORCH, state.porch)}</div>
    <div class="group">${label('Sidewall Height:', nameOf(HEIGHTS, state.wallH))}${radios('wallH', HEIGHTS, state.wallH)}</div>
    <div class="group">${label('Roofing:', nameOf(ROOFS, state.roof))}${swatches('roof', ROOFS, state.roof)}</div>
    <div class="group">${label('Additional Options')}<div class="opts"><button class="opt${state.buildOnSite ? ' sel' : ''}" data-flag="buildOnSite" role="checkbox" aria-checked="${state.buildOnSite}">${check(state.buildOnSite)}<span>Build on Site</span></button></div></div>
    <div class="group">${label('Wall Frame:', nameOf(FRAMES, state.frame))}${radios('frame', FRAMES, state.frame)}</div>`;

  const sizeList = st.wide ? SIZES.wide : SIZES.normal;
  const size = `<div class="group">${label('Size:', `${state.width}×${state.length}`)}
    <div class="sizes">${sizeList.map(([w, l]) => `<button class="size${w === state.width && l === state.length ? ' sel' : ''}" data-size="${w}x${l}">${w}×${l}</button>`).join('')}</div></div>`;

  const wallName = (id) => WALLS.find((w) => w.id === id).name;
  const onWall = state.walls[selectedWall] || [];
  const countText = (n) => (n ? `${n} item${n > 1 ? 's' : ''}` : 'Empty');
  const doors = `<p class="desc">Click a wall on the 3D model, or pick one below, then add, move or remove its doors and windows.</p>
    <div class="group">
      ${label('Wall:', wallName(selectedWall))}
      <div class="wall-tabs" role="tablist">${WALLS.map((w) => `<button class="wall-tab${w.id === selectedWall ? ' sel' : ''}" data-wall="${w.id}" role="tab" aria-selected="${w.id === selectedWall}">${w.name}<small>${countText((state.walls[w.id] || []).length)}</small></button>`).join('')}</div>
      ${label('On this wall')}
      ${onWall.length ? `<div class="op-list">${onWall.map((o, i) => `<div class="op-row">
        <span class="op-name">${OPENING_TYPES[o.type].name}<small>${positionText(o.x)}</small></span>
        <button class="op-btn" data-move="-1" data-idx="${i}" aria-label="Move left" title="Move left">‹</button>
        <button class="op-btn" data-move="1" data-idx="${i}" aria-label="Move right" title="Move right">›</button>
        <button class="op-btn del" data-remove="${i}" aria-label="Remove" title="Remove">×</button>
      </div>`).join('')}</div>` : '<p class="desc">No doors or windows on this wall yet.</p>'}
      ${label('Add to this wall')}
      <div class="add-grid">${Object.entries(OPENING_TYPES).map(([id, t]) => `<button class="add-btn" data-add="${id}">+ ${t.name}</button>`).join('')}</div>
    </div>
    <div class="group"><div class="opts"><button class="opt${state.shutters ? ' sel' : ''}" data-flag="shutters" role="checkbox" aria-checked="${state.shutters}">${check(state.shutters)}<span>Window Shutters</span></button></div></div>`;

  const dormerOn = !!state.dormer;
  const dormer = supportsDormer(st) ? `<p class="desc">A dormer adds a row of windows above the front wall, with a matching row of windows below it.</p>
    <div class="group">${label('Dormer:', dormerOn ? DORMERS[0].name : 'None')}
      <div class="opts">
        <button class="opt${dormerOn ? '' : ' sel'}" data-dormer="0" role="radio" aria-checked="${!dormerOn}">${radio(!dormerOn)}<span>None</span></button>
        <button class="opt${dormerOn ? ' sel' : ''}" data-dormer="${DORMERS[0].defaultWindows}" role="radio" aria-checked="${dormerOn}">${radio(dormerOn)}<span>${DORMERS[0].name}</span></button>
      </div></div>
    ${dormerOn ? `<div class="group">${label('Windows in each row:', state.dormer.windows)}<div class="add-grid"><button class="add-btn" data-dormer-n="-1">− Fewer</button><button class="add-btn" data-dormer-n="1">+ More</button></div></div>` : ''}` : '';

  const colorBody = ['siding', 'trim', 'roof', 'door', 'shutter'].map((k) =>
    `<div class="group">${label(`${k[0].toUpperCase() + k.slice(1)}${k === 'door' ? ' Color' : ' Color'}:`, colorName(k, state.colors[k]))}${colors(k, COLORS[k], state.colors[k])}</div>`).join('');

  const interior = `<div class="group">${label('Interior Options')}<div class="opts">${INTERIOR.map((o) => {
    const on = state.interior.includes(o.id);
    return `<button class="opt${on ? ' sel' : ''}" data-interior="${o.id}" role="checkbox" aria-checked="${on}">${check(on)}<span>${esc(o.name)}</span></button>`;
  }).join('')}</div></div>`;

  const flooring = `<div class="group">${label('Flooring:', nameOf(FLOORING, state.flooring))}${radios('flooring', FLOORING, state.flooring)}</div>`;

  const details = `<div class="group">${specList()}</div>
    <div class="group">${label('Notes for our team')}<textarea class="notes" id="notes" placeholder="Anything else we should know?">${esc(state.notes)}</textarea></div>`;

  $('#sections').innerHTML =
    section('style', 'Style', style) + section('size', 'Size', size) + section('doors', 'Doors &amp; Windows', doors) +
    (dormer ? section('dormer', 'Dormer', dormer) : '') + section('colors', 'Colors', colorBody) + section('interior', 'Interior', interior) + section('flooring', 'Flooring', flooring) +
    section('details', 'Details', details);
}

function specRows() {
  const st = styleOf(state.style);
  return [
    ['Style', st.name], ['Size', `${state.width}' × ${state.length}'`], ['Siding', nameOf(SIDING, state.siding)],
    ['Siding Color', colorName('siding', state.colors.siding)], ['Trim', nameOf(TRIM, state.trim)], ['Porch', nameOf(PORCH, state.porch)],
    ['Sidewall Height', nameOf(HEIGHTS, state.wallH)], ['Dormer', state.dormer ? `${DORMERS[0].name} (${state.dormer.windows} windows)` : 'None'], ['Roofing', nameOf(ROOFS, state.roof)], ['Roof Color', colorName('roof', state.colors.roof)],
    ...WALLS.map((w) => [w.name, wallSummary(state.walls[w.id] || [])]), ['Wall Frame', nameOf(FRAMES, state.frame)],
    ['Flooring', nameOf(FLOORING, state.flooring)], ['Interior', state.interior.map((i) => nameOf(INTERIOR, i)).join(', ') || 'None'],
    ['Build on Site', state.buildOnSite ? 'Yes' : 'No'], ['Delivery ZIP', zip || 'Not entered'],
  ];
}
function wallSummary(list) {
  if (!list.length) return 'Plain';
  const counts = {};
  for (const o of list) counts[o.type] = (counts[o.type] || 0) + 1;
  return Object.entries(counts).map(([t, n]) => `${n > 1 ? `${n} ` : ''}${OPENING_TYPES[t].name}${n > 1 ? 's' : ''}`).join(', ');
}
const specList = () => `<dl class="spec">${specRows().map(([k, v]) => `<dt>${k}</dt><dd>${esc(v)}</dd>`).join('')}</dl>`;

let lastShapeKey = '';
function render() {
  const st = styleOf(state.style);
  $('#title').innerHTML = `<b>${esc(st.name)}</b> (${state.width}x${state.length})`;
  const panel = $('#panel'), top = panel.scrollTop;
  renderSections();
  panel.scrollTop = top;
  $('#zipLink').textContent = zip || 'Enter zip code';
  $('#favBtn').classList.toggle('on', isFavorite());
  if (viewer) {
    const key = `${state.style}|${state.width}|${state.length}|${state.porch}`;
    viewer.setDesign(modelConfig());
    if (key !== lastShapeKey) viewer.resetView();
    lastShapeKey = key;
  }
  saveHash();
}

/* ---------- Panel events ---------- */
$('#sections').addEventListener('click', (e) => {
  const b = e.target.closest('button');
  if (!b) return;
  const d = b.dataset;
  if (d.toggle) { open.has(d.toggle) ? open.delete(d.toggle) : open.add(d.toggle); refreshUI(); return; }
  if (d.wall) { selectedWall = d.wall; refreshUI(); return; }
  if (d.dormer !== undefined) {
    const patch = dormerPatch(+d.dormer);
    if (!patch) { toast('There is no room for the dormer on this size'); return; }
    change(patch); return;
  }
  if (d.dormerN !== undefined) {
    const n = (state.dormer ? state.dormer.windows : 0) + +d.dormerN;
    if (n < 1) return;
    const patch = dormerPatch(n);
    if (!patch) { toast('No room for more windows'); return; }
    change(patch); return;
  }
  if (d.add) { addOpening(d.add); return; }
  if (d.move) { moveOpening(+d.idx, +d.move); return; }
  if (d.remove) {
    const list = state.walls[selectedWall].filter((_, i) => i !== +d.remove);
    change({ walls: { ...state.walls, [selectedWall]: list } });
    return;
  }
  if (d.cat) {
    const cat = CATEGORIES.find((c) => c.id === JSON.parse(d.val));
    change({ category: cat.id, ...styleDefaults(cat.styles[0]) });
    return;
  }
  if (d.style) { change(styleDefaults(styleOf(d.style))); return; }
  if (d.set) { change({ [d.set]: JSON.parse(d.val) }); return; }
  if (d.flag) { change({ [d.flag]: !state[d.flag] }); return; }
  if (d.color) { change({ colors: { ...state.colors, [d.color]: d.val } }); return; }
  if (d.size) { const [w, l] = d.size.split('x').map(Number); change({ width: w, length: l }); return; }
  if (d.interior) {
    const has = state.interior.includes(d.interior);
    change({ interior: has ? state.interior.filter((i) => i !== d.interior) : [...state.interior, d.interior] });
  }
});
$('#sections').addEventListener('input', (e) => { if (e.target.id === 'notes') { state.notes = e.target.value; saveHash(); } });

/* ---------- Doors & windows on the selected wall ---------- */
const wallLabel = (id) => WALLS.find((w) => w.id === id).name.toLowerCase();

function addOpening(type) {
  const list = state.walls[selectedWall] || [];
  const len = wallLength(selectedWall, state.length, actualWidth(state.width));
  const x = findSpot(list, type, len, state.shutters);
  if (x === null) { toast(`No room for a ${OPENING_TYPES[type].name.toLowerCase()} on the ${wallLabel(selectedWall)}`); return; }
  const patch = { walls: { ...state.walls, [selectedWall]: [...list, { type, x }] } };
  if (type === 'garage' && state.wallH < 8) { patch.wallH = 8; toast(`Sidewalls raised to 8' to fit the garage door`); }
  change(patch);
}

function moveOpening(i, dir) {
  const list = state.walls[selectedWall];
  const len = wallLength(selectedWall, state.length, actualWidth(state.width));
  const o = list[i];
  // Step 1 ft; hop over a neighbour if the next free spot is past it
  for (let step = 1; step <= len; step += 0.5) {
    const x = Math.round((o.x + dir * step) * 2) / 2;
    if (Math.abs(x) > len / 2) break;
    if (fits(list, { ...o, x }, len, state.shutters, i)) {
      const next = list.map((p, k) => (k === i ? { ...p, x } : p));
      change({ walls: { ...state.walls, [selectedWall]: next } });
      return;
    }
  }
  toast(`It can't move any further ${dir < 0 ? 'left' : 'right'}`);
}

/** Re-draw the panel and the model without recording an undo step (selection and open sections only). */
function refreshUI() {
  const panel = $('#panel'), top = panel.scrollTop;
  renderSections();
  panel.scrollTop = top;
  if (viewer) viewer.setDesign(modelConfig());
}

function selectWallFromModel(wall) {
  selectedWall = wall;
  open.add('doors');
  refreshUI();
  const sec = $('[data-acc="doors"]');
  if (sec) $('#panel').scrollTo({ top: sec.offsetTop - $('#panel').offsetTop, behavior: 'smooth' });
  toast(`${WALLS.find((w) => w.id === wall).name} selected`);
}

function styleDefaults(st) {
  const patch = { style: st.id };
  if (st.garage && !hasGarage(state.walls)) {
    const len = wallLength('left', state.length, actualWidth(state.width));
    const left = (state.walls.left || []).filter((o) => o.type === 'window');
    const x = findSpot(left, 'garage', len, state.shutters);
    patch.walls = { ...state.walls, left: x === null ? [{ type: 'garage', x: 0 }] : [...left, { type: 'garage', x }] };
    if (state.wallH < 8) patch.wallH = 8;
  }
  const vinylNow = styleOf(state.style).family === 'vinyl';
  if (st.family === 'vinyl' && !vinylNow) Object.assign(patch, { siding: 'lap', colors: { ...state.colors, siding: '#cdbf9f', trim: '#f4f4f2' } });
  if (st.family === 'painted' && vinylNow) Object.assign(patch, { siding: 'panel', colors: { ...state.colors, siding: DEFAULT.colors.siding, trim: DEFAULT.colors.trim } });
  if (st.roof) patch.roof = st.roof;
  if (st.greenhouse) patch.roof = 'translucent';
  const wide = !!st.wide;
  const list = wide ? SIZES.wide : SIZES.normal;
  if (!list.some(([w, l]) => w === state.width && l === state.length)) { const [w, l] = wide ? list[1] : [10, 16]; patch.width = w; patch.length = l; }
  return patch;
}

/* ---------- Saved designs, favorites, sharing ---------- */
const saved = () => JSON.parse(localStorage.getItem('shed.saved') || '[]');
const putSaved = (list) => localStorage.setItem('shed.saved', JSON.stringify(list));
const designKey = () => JSON.stringify({ ...state, notes: '' });
const isFavorite = () => saved().some((s) => s.fav && s.key === designKey());

function saveDesign(fav = false) {
  const list = saved();
  const key = designKey();
  const existing = list.find((s) => s.key === key);
  if (existing) { if (fav) existing.fav = !existing.fav; else existing.time = Date.now(); }
  else list.unshift({ key, state: structuredClone(state), name: `${styleOf(state.style).name} (${state.width}×${state.length})`, time: Date.now(), fav });
  putSaved(list);
  $('#favBtn').classList.toggle('on', isFavorite());
  toast(fav ? (isFavorite() ? 'Added to your favorites' : 'Removed from favorites') : 'Design saved on this device');
}

function saveHash() {
  try { window.history.replaceState(null, '', '#d=' + btoa(unescape(encodeURIComponent(JSON.stringify(state))))); } catch { /* ignore */ }
}
function loadFromHash() {
  const m = location.hash.match(/#d=(.+)$/);
  if (!m) return null;
  try { return normalize(JSON.parse(decodeURIComponent(escape(atob(m[1]))))); } catch { return null; }
}

/* ---------- Dialogs ---------- */
function dialog(title, html, onReady) {
  $('#dlgTitle').textContent = title;
  $('#dlgBody').innerHTML = html;
  $('#dialog').hidden = false;
  hydrateIcons($('#dialog'));
  onReady?.($('#dlgBody'));
}
function closeDialog() { $('#dialog').hidden = true; }
$('#dialog').addEventListener('click', (e) => { if (e.target.id === 'dialog' || e.target.closest('[data-close]')) closeDialog(); });
document.addEventListener('keydown', (e) => { if (e.key === 'Escape') { closeDialog(); $('#drawer').hidden = true; } });

let toastTimer;
function toast(msg) {
  const t = $('#toast');
  t.textContent = msg; t.classList.add('show');
  clearTimeout(toastTimer); toastTimer = setTimeout(() => t.classList.remove('show'), 2400);
}

function contactLine() {
  const c = CFG.contact || {};
  const bits = [];
  if (c.phone) bits.push(`call <a href="tel:${esc(c.phone_digits)}">${esc(c.phone)}</a>`);
  if (c.email) bits.push(`email <a href="mailto:${esc(c.email)}">${esc(c.email)}</a>`);
  return bits.length ? `<p>Questions? Please ${bits.join(' or ')}.</p>` : `<p>Questions? Ask our ${esc(c.location || 'Green Acres')} team.</p>`;
}

const ACTIONS = {
  help: () => dialog('How can we help?', `<p>Rotate the building by dragging it, and zoom with the scroll wheel or the buttons under the picture.</p><p>Click any wall of the building to select it, then add, move or remove its doors and windows under “Doors &amp; Windows”.</p><p>Choose a style, size, colors and options on the right. Your design updates as you go.</p>${contactLine()}`),
  details: () => dialog('Design Details', specList()),
  saved: () => {
    const list = saved();
    dialog('Saved Designs', list.length ? list.map((s, i) => `<div class="saved-row"><div class="grow">${s.fav ? '♥ ' : ''}${esc(s.name)}<small>${new Date(s.time).toLocaleString()}</small></div><button class="mini" data-load="${i}">Open</button><button class="mini" data-del="${i}">Remove</button></div>`).join('') : '<p>You have no saved designs yet. Press “Save Design” to keep this one.</p>', (body) => {
      body.addEventListener('click', (e) => {
        const l = e.target.closest('[data-load]'), d = e.target.closest('[data-del]');
        if (l) { undoStack.push(structuredClone(state)); state = normalize(saved()[+l.dataset.load].state); render(); closeDialog(); viewer?.resetView(); }
        if (d) { const arr = saved(); arr.splice(+d.dataset.del, 1); putSaved(arr); ACTIONS.saved(); render(); }
      });
    });
  },
  login: () => {
    if (CFG.staff) { dialog('Signed in', `<p>Signed in as <b>${esc(CFG.userName)}</b>.</p><a class="btn-start" href="${esc(CFG.homeUrl)}">Back to CrossCut</a>`); return; }
    window.location.href = `${CFG.loginUrl}?next=${encodeURIComponent(window.location.pathname)}`;
  },
  install: () => dialog('Installation Requirements', `<p>Your site should be level within 6 inches across the footprint, with 2 feet of clear space on every side.</p><p>Our delivery truck needs a path at least 12 feet wide and 14 feet high to reach the spot. If you’re unsure, choose “Build on Site” and we’ll assemble it in place.</p>`),
  ar: () => toast('Viewing in your space works on phones with augmented reality.'),
  camera: () => downloadImage(),
  planner: () => { viewer?.setMode('top'); setViewToggle('top'); },
  share: async () => {
    try { await navigator.clipboard.writeText(location.href); toast('Link to this design copied'); } catch { toast('Copy the address bar to share this design'); }
  },
  quote: () => dialog('Submit For Quote', `<p>We’ll email a quote for your ${esc(styleOf(state.style).name)} (${state.width}×${state.length}).</p><input class="field" placeholder="Name" aria-label="Name"><input class="field" placeholder="Email" aria-label="Email"><input class="field" placeholder="Phone" aria-label="Phone"><button class="btn-start" id="sendQuote">Send Request</button>`, (body) => {
    $('#sendQuote', body).addEventListener('click', () => { closeDialog(); toast('Thanks! Your quote request is on its way.'); });
  }),
  zip: () => dialog('Delivery ZIP Code', `<input class="field" id="zipInput" placeholder="Delivery ZIP Code" inputmode="numeric" value="${esc(zip)}" aria-label="Delivery ZIP Code"><button class="btn-start" id="zipSave">Save</button>`, (body) => {
    $('#zipSave', body).addEventListener('click', () => { setZip($('#zipInput', body).value); closeDialog(); });
  }),
};

function setZip(v) {
  zip = (v || '').trim();
  localStorage.setItem('shed.zip', zip);
  $('#zipLink').textContent = zip || 'Enter zip code';
}

document.addEventListener('click', (e) => {
  const a = e.target.closest('[data-action]');
  if (a && ACTIONS[a.dataset.action]) { $('#drawer').hidden = true; ACTIONS[a.dataset.action](); }
});
$('#saveBtn').addEventListener('click', () => saveDesign(false));
$('#favBtn').addEventListener('click', () => saveDesign(true));
$('#quoteBtn').addEventListener('click', ACTIONS.quote);
$('#zipLink').addEventListener('click', ACTIONS.zip);
$('#burger').addEventListener('click', () => { $('#drawer').hidden = false; });
$('#drawer').addEventListener('click', (e) => { if (e.target.id === 'drawer' || e.target.closest('[data-close]')) $('#drawer').hidden = true; });
$('#logo').addEventListener('click', (e) => { e.preventDefault(); viewer?.resetView(); });

/* ---------- Welcome form ---------- */
$('#welcomeForm').addEventListener('submit', (e) => {
  e.preventDefault();
  const f = e.target;
  const name = f['lead-name'].value.trim();
  const email = f['lead-email'].value.trim();
  f['lead-name'].classList.toggle('bad', !name);
  f['lead-email'].classList.toggle('bad', !/^\S+@\S+\.\S+$/.test(email));
  if (f.querySelector('.bad')) { toast('Please enter your name and a valid email'); return; }
  localStorage.setItem('shed.lead', JSON.stringify({ email, name }));
  $('#welcome').hidden = true;
});
if (CFG.staff || localStorage.getItem('shed.lead')) $('#welcome').hidden = true;

/* ---------- Viewer & toolbar ---------- */
let viewer = null;
function setViewToggle(mode) {
  document.querySelectorAll('.vt-btn').forEach((b) => { const on = b.dataset.view === mode; b.classList.toggle('on', on); b.setAttribute('aria-selected', on); });
}
document.querySelectorAll('.vt-btn').forEach((b) => b.addEventListener('click', () => { setViewToggle(b.dataset.view); viewer?.setMode(b.dataset.view); }));

function downloadImage() {
  if (!viewer) return;
  const a = document.createElement('a');
  a.href = viewer.snapshot();
  a.download = 'my-shed-design.png';
  a.click();
}

let showDims = false;
$('.toolbar').addEventListener('click', (e) => {
  const b = e.target.closest('[data-tool]');
  if (!b || !viewer) return;
  switch (b.dataset.tool) {
    case 'reset': viewer.resetView(); break;
    case 'image': downloadImage(); break;
    case 'left': viewer.rotate(-45); break;
    case 'right': viewer.rotate(45); break;
    case 'zin': viewer.zoom(0.8); break;
    case 'zout': viewer.zoom(1.25); break;
    case 'undo':
      if (undoStack.length) { state = undoStack.pop(); render(); } else toast('Nothing to undo');
      break;
    case 'spin': viewer.spin = !viewer.spin; b.classList.toggle('on', viewer.spin); break;
    case 'dims': showDims = !showDims; b.classList.toggle('on', showDims); $('#dims').hidden = !showDims; break;
  }
});

async function startViewer() {
  try {
    const { ShedViewer } = await import('./shed.js');
    const THREE = await import('./vendor/three.module.min.js');
    viewer = new ShedViewer($('#stage'));
    viewer.setDesign(modelConfig(), true);
    viewer.onPick = selectWallFromModel;
    lastShapeKey = `${state.style}|${state.width}|${state.length}|${state.porch}`;
    const dims = $('#dims');
    viewer.onFrame = () => {
      if (!showDims || !viewer.shed) return;
      const { L, W } = viewer.shed.userData;
      const pts = [
        [new THREE.Vector3(0, 0.1, W / 2 + 1.2), `${state.length}'`],
        [new THREE.Vector3(-L / 2 - 1.2, 0.1, 0), `${state.width}'`],
      ];
      dims.innerHTML = pts.map(([v, t]) => { const p = viewer.project(v); return `<span class="dim-label" style="left:${p.x}px;top:${p.y}px">${t}</span>`; }).join('');
    };
  } catch (err) {
    console.warn('3D view unavailable', err);
    $('#stage').innerHTML = `<div class="fallback">${styleIcon(styleOf(state.style))}</div>`;
  }
}

/* ---------- Boot ---------- */
$('#logo').innerHTML = `<img src="${esc(CFG.logoUrl)}" alt="Green Acres Outdoor Living" width="174" height="59">`;
hydrateIcons();
render();
startViewer();

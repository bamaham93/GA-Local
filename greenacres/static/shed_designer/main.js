import { ICONS, hydrateIcons } from './icons.js';
import { CATEGORIES, DEFAULT_STYLE, SIDING, TRIM_LEVELS, PORCH, WALL_RAISES, ROOFS, sizesFor, INTERIOR, FLOORING, GARAGE_STYLES, GARAGE_PANELS, GARAGE_WINDOWS, GARAGE_COLORS, GABLE_VENTS, CUPOLAS } from './data.js';
import { loadSettings, getSettings, saveSettings, resetSettings, settingsSource, wallHeights, feetText, wallText, OPENING_RULES, clean as cleanSettings } from './settings.js';
import { STYLES } from './data.js';
import { initSitePanel } from './site-panel.js';
import { BACKYARDS, Backdrop, PLAIN, backdropChoice, plainWhilePrinting } from './backdrops.js';
import { initSourceSave } from './source-save.js';
import { initDeliveryEstimate } from './delivery-estimate.js';
import { prepareImport, placementProblem, suggestedPlacement, recheckImportedWalls, shortenedDoors } from './import-placement.js';
import { PARTS, AVAILABILITY, SIDING_MATERIAL_OPTIONS, ROOF_TYPE_OPTIONS, loadCatalog, getCatalog, saveCatalog, recoverCatalog, exportCatalog, catalogSource, availableColors, colorNameOf, colorValueOf, colorIdOf, isCustomColor, clean } from './colors.js';
import { OPENING_TYPES, WALLS, wallLength, placementCandidates, findSpot, fitWalls, defaultWalls, hasGarage, positionText, isWindow, migrateType,
  finishOptions, FIBERGLASS_DOORS, liteOptions, hangOptions, isDoor, isPrehung, prehungWallHeight, normalizeDoor, doorDetails, DOOR_HEAD_ROOM,
  miniBarnDefaultWalls, miniBarnWallsForSize, isMiniBarnDefaultWalls } from './openings.js';
import { DEFAULT_DESIGN as DEFAULT, designWalls, modelConfigOf } from './model-config.js';
import { initReport } from './report.js';

const $ = (sel, root = document) => root.querySelector(sel);
const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));

/* ---------- State ---------- */
const offers = JSON.parse($('#designer-offers').textContent);
const dormersFor = style => offers.dormers.filter(d => d.styles.includes(style));
const selectedDormer = () => dormersFor(state.style).find(d => d.id === state.dormer);

const allStyles = CATEGORIES.flatMap((c) => c.styles.map((s) => ({ ...s, category: c.id })));
const styleOf = (id) => allStyles.find((s) => s.id === id) || allStyles.find((s) => s.id === DEFAULT_STYLE);

// Styles from earlier versions of the designer, mapped to the current line-up
const OLD_STYLES = {
  'a-frame': 'a-frame', dutch: 'dutch-barn', 'mini-barn': 'mini-barn', cape: 'cape-cod', quaker: 'quaker', 'lean-to': 'studio',
  'a-frame-garage': 'a-frame-garage', 'dutch-garage': 'dutch-barn-garage', 'cape-garage': 'cape-cod-garage',
};
function currentStyleId(id) {
  if (allStyles.some((s) => s.id === id)) return id;
  return OLD_STYLES[String(id).replace(/^(painted|vinyl)-/, '')] || DEFAULT_STYLE;
}

/** Fill in anything missing from older saved designs or links (they had no per-wall openings). */
function normalize(s) {
  const out = { ...structuredClone(DEFAULT), ...s };
  out.style = currentStyleId(out.style);
  if (out.sidingMaterial !== 'vinyl') out.sidingMaterial = 'paint';
  out.category = 'all';
  // Shared links and browser saves are untrusted. Validate before any render.
  for (const dimension of ['width', 'length']) {
    if (typeof out[dimension] !== 'number' || !Number.isFinite(out[dimension]) || out[dimension] <= 0) {
      out[dimension] = DEFAULT[dimension];
    }
  }
  if (!out.sourceImport) [out.width, out.length] = closestSize(styleOf(out.style), out.width, out.length);
  if (!out.walls) out.walls = styleOf(out.style).id === 'mini-barn'
    ? miniBarnDefaultWalls(out.width)
    : defaultWalls(out.length, out.width, !!styleOf(out.style).garage, out.shutters, styleOf(out.style).windowTrimDefault !== false);
  // Older designs: generic 'window' becomes the 24x36; preserve their previous trim/shutter defaults.
  const legacyWindowOptions = !s.windowOptionsVersion;
  const defaultWindowTrim = styleOf(out.style).windowTrimDefault !== false;
  out.walls = Object.fromEntries(Object.entries(out.walls).map(([w, list]) => [w,
    (list || []).map((o) => {
      const item = { ...o, type: migrateType(o.type) };
      if (isWindow(item.type)) {
        if (item.windowTrim == null) item.windowTrim = defaultWindowTrim;
        if (item.shutters == null) item.shutters = legacyWindowOptions && item.type !== 'win18x27' ? !!(s.shutters ?? true) : false;
      }
      return item;
    }).filter((o) => OPENING_TYPES[o.type]).map(normalizeDoor)]));
  out.windowOptionsVersion = 2;
  out.tightFitWalls = Array.isArray(s.tightFitWalls) ? s.tightFitWalls.filter(w => WALLS.some(({ id }) => id === w)) : [];
  if (s.trim === 'ne' && !s.trimLevel) out.trimLevel = 'newengland'; // older designs had a corner-board choice
  if (!TRIM_LEVELS.some((t) => t.id === out.trimLevel)) out.trimLevel = 'signature';
  const style = styleOf(out.style);
  if (style.nedUnavailable && out.trimLevel === 'newengland') out.trimLevel = 'signature';
  if (!out.sourceImport && style.sideOpenings === false) out.walls = { ...out.walls, front: [], back: [] };
  if (!WALL_RAISES.some((r) => r.id === out.wallRaise)) out.wallRaise = 0;
  // Garage door choices, and options that are no longer offered
  const gd = { ...DEFAULT.garageDoor, ...(s.garageDoor || {}) };
  if (!GARAGE_STYLES.some((o) => o.id === gd.style)) gd.style = 'standard';
  if (!GARAGE_PANELS.some((o) => o.id === gd.panel)) gd.panel = 'sp';
  if (!GARAGE_WINDOWS.some((o) => o.id === gd.windows && o.panels.includes(gd.panel))) gd.windows = 'none';
  if (!GARAGE_COLORS.some((o) => o.id === gd.color)) gd.color = 'white';
  out.garageDoor = gd;
  const v = { ...DEFAULT.vents, ...(s.vents || {}) };
  if (!GABLE_VENTS.some((o) => o.id === v.gable)) v.gable = 'none';
  if (!CUPOLAS.some((o) => o.id === v.cupola)) v.cupola = 'none';
  v.ridge = !!v.ridge; v.copper = !!v.copper && v.cupola !== 'none';
  out.vents = v;
  out.interior = (out.interior || []).filter((i) => INTERIOR.some((o) => o.id === i));
  if (!FLOORING.some((o) => o.id === out.flooring)) out.flooring = 'standard';
  delete out.frame;
  delete out.door; delete out.windows; delete out.trim; delete out.wallH; // replaced by settings + wall raise
  return out;
}

let state = loadFromHash() || structuredClone(DEFAULT);
const importPayload = $('#designer-import') ? JSON.parse($('#designer-import').textContent) : null;
const undoStack = [];
const open = new Set(['style']);
let zip = localStorage.getItem('shed.zip') || '';
let selectedWall = 'front';

const currentWalls = (s = state) => designWalls(s);

/** Siding types and colours offered at the chosen trim level. */
const sidingChoices = (s = state) => SIDING.filter(o => s.sidingMaterial === 'vinyl'
  ? o.id === 'lap' : !o.nedOnly || s.trimLevel === 'newengland');

/** Keep painted lap on Deluxe and filter colors for the selected material. */
function fixChoices(s) {
  const style = styleOf(s.style);
  // Imported values are source facts. Keep unrecognized colors/sizes visible for review.
  if (s.sourceImport) return '';
  if ((style.nedOnly || (offers.requireDeluxe && dormersFor(s.style).some(d => d.id === s.dormer))) && s.trimLevel !== 'newengland') s.trimLevel = 'newengland';
  if (style.nedUnavailable && s.trimLevel === 'newengland') s.trimLevel = 'signature';
  if (style.sideOpenings === false) s.walls = { ...s.walls, front: [], back: [] };
  if (!ROOFS.some((r) => r.id === s.roof)) s.roof = ROOFS[0].id; // removed roof types fall back to shingles
  [s.width, s.length] = closestSize(styleOf(s.style), s.width, s.length); // only sizes offered for the style
  if (!sidingChoices(s).some((o) => o.id === s.siding)) s.siding = sidingChoices(s)[0].id;
  const colorTypes = { siding: s.sidingMaterial, roof: s.roof };
  for (const [part] of PARTS) {
    if (part === 'door' && s.colors.door === 'match') continue;
    s.colors = { ...s.colors, [part]: colorIdOf(s.colors[part], part) };
    const list = availableColors(part, s.trimLevel, colorTypes);
    if (!list.length) continue;
    if (!list.some(([, id]) => id === s.colors[part]) && !isCustomColor(s.colors[part])) {
      s.colors = { ...s.colors, [part]: part === 'door' ? 'match' : list[0][1] };
    }
  }
  return fitPrehungDoors(s);
}

/* Pre-hung doors have fixed heights (76" or 80"), so the wall has to be tall enough: on the standard
   6'6" wall an 80" door still needs a raise. Raise the walls to the smallest raise that fits, or
   switch the door back to a slab if even the biggest raise isn't enough. Returns a note for the visitor. */
function fitPrehungDoors(s) {
  const level = s.trimLevel === 'newengland' ? 'newengland' : 'signature';
  const noRaise = currentWalls({ ...s, wallRaise: 0 });
  let needIn = 0;
  const tooTall = [];
  for (const [wall, list] of Object.entries(s.walls || {})) {
    const wallH = wall === 'front' ? noRaise.front : wall === 'back' ? noRaise.back : Math.min(noRaise.front, noRaise.back);
    const head = (wall === 'front' || wall === 'back') ? DOOR_HEAD_ROOM[level] : DOOR_HEAD_ROOM.signature;
    list.forEach((o, i) => {
      if (!isPrehung(o)) return;
      const need = Math.max(0, (prehungWallHeight(o, wall, s, head) - wallH) * 12); // inches of raise needed
      if (need > WALL_RAISES[WALL_RAISES.length - 1].id + 1e-6) tooTall.push([wall, i]);
      else needIn = Math.max(needIn, need);
    });
  }
  let note = '';
  if (tooTall.length) {
    s.walls = structuredClone(s.walls);
    for (const [wall, i] of tooTall) s.walls[wall][i].hung = 'slab';
    note = 'That pre-hung door is too tall for these walls, so it was changed to a slab door';
  }
  const raise = WALL_RAISES.find((r) => r.id + 1e-6 >= needIn);
  if (raise && raise.id > (s.wallRaise || 0)) {
    s.wallRaise = raise.id;
    note = note || `Pre-hung doors need taller walls: wall raise set to ${raise.name.replace(' Wall Raise', '')}`;
  }
  return note;
}

/** Check a door as if it were being added now, even when CrossCut already has it recorded. */
const asNew = (o) => ({ ...o, assignment_id: undefined });

/** On an imported shed, removing a dormer or changing trim can leave a pre-hung door too tall. Raise the walls for it. */
function keepPrehungDoors(s, before) {
  if (!s.sourceImport) return '';
  const current = s.wallRaise || 0;
  for (const [wall, list] of Object.entries(s.walls)) list.forEach((o, i) => {
    if (!isPrehung(o) || placementProblem({ ...before, walls: s.walls }, wall, asNew(o), i)) return;
    s.wallRaise = raiseForDoor(s, wall, o, i) ?? s.wallRaise;
  });
  return (s.wallRaise || 0) > current ? raiseNote(s.wallRaise) : '';
}

function change(patch, quiet = false) {
  undoStack.push(structuredClone(state));
  if (undoStack.length > 50) undoStack.shift();
  const previous = structuredClone(state);
  Object.assign(state, patch);
  if (patch.style && state.dormer !== 'none' && !selectedDormer()) {
    state.dormer = 'none';
    toast('The previous dormer is unavailable on this style and was removed.');
  }
  const note = fixChoices(state) || keepPrehungDoors(state, previous);
  if (note && !quiet) toast(note);
  if ('width' in patch || 'length' in patch || 'shutters' in patch || 'style' in patch || 'walls' in patch) {
    if (state.sourceImport) recheckImportedWalls(state);
    else {
      const { walls, dropped } = fitWalls(state.walls, state.length, state.width, state.shutters, state.tightFitWalls);
      if (dropped) { state = previous; undoStack.pop(); toast('This change leaves openings without enough room. Move them, adjust their options or review tight fit first. All openings were kept.'); render(); return; }
      state.walls = walls;
    }
  }
  render();
}

/* ---------- Model config derived from state ---------- */
const modelConfig = () => modelConfigOf({ ...state, dormer: selectedDormer()?.id }, open.has('doors') ? selectedWall : null);

// Resolve alongside the module so static URL prefixes work on every Designer route.
function stylePhoto(style) {
  return new URL('./styles/' + style.id + '.webp', import.meta.url).href;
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
  `<div class="colors">${list.map(([n, c]) => `<button class="color${c === cur ? ' sel' : ''}" data-color="${key}" data-val="${c}" title="${esc(n)}" aria-label="${esc(n)}" style="background:${c === 'match' ? 'linear-gradient(135deg,' + colorValueOf(state.colors.siding) + ' 50%,#fff 50%)' : colorValueOf(c)}"></button>`).join('')}</div><label class="custom-color-picker"><span>Custom</span><input type="color" data-custom-color="${key}" value="${colorValueOf(cur === 'match' ? state.colors.siding : cur)}" aria-label="Custom ${esc(key)} color"></label>`;
const nameOf = (list, id) => (list.find((o) => o.id === id) || {}).name;
const colorName = (key, c) => (key === 'door' && c === 'match' ? 'Standard' : colorNameOf(c));

function section(id, title, body) {
  const isOpen = open.has(id);
  return `<section class="acc${isOpen ? ' open' : ''}" data-acc="${id}">
    <button class="acc-head" data-toggle="${id}" aria-expanded="${isOpen}"><span>${title}</span><i>${isOpen ? ICONS.minus : ICONS.plus}</i></button>
    <div class="acc-body">${body}</div>
  </section>`;
}

function dormerOptions() {
  const choices = dormersFor(state.style);
  if (!choices.length && state.dormer === 'none') return '';
  const selected = selectedDormer();
  const warning = !selected && state.dormer !== 'none';
  const detail = {
    transom: 'Two transom windows.',
    country: '8′ dormer with three 24×24 upper windows and three 24×36 wall windows.',
    country_doors: '8′ dormer with three 18×18 upper windows, double doors and two 18×27 wall windows.',
    frontier: '8′ dormer with three 18×18 picture windows.',
    reverse_gable: 'Reverse gable with a 3′ door.',
  };
  return `<div class="group">
    ${label('Dormer', warning ? 'Review selection' : selected?.name)}
    ${warning ? '<p class="desc note">This dormer is unavailable. Review your selection before saving.</p>' : ''}
    ${offers.requireDeluxe ? '<p class="desc note">Choosing a dormer includes New England Deluxe trim.</p>' : ''}
    ${radios('dormer', [{ id: 'none', name: 'No dormer' }], state.dormer)}
    <div class="tiles dormer-tiles">${choices.map(d =>
      `<button class="tile${d === selected ? ' sel' : ''}" data-set="dormer" data-val='${JSON.stringify(d.id)}' aria-pressed="${d === selected}">
        <span class="tile-img"><img src="${new URL('./dormers/' + d.id + '.webp', import.meta.url).href}" alt="" decoding="async"></span>
        <span class="tile-name">${esc(d.name)}</span>
      </button>`).join('')}</div>
    ${selected ? `<p class="desc note">${detail[selected.id]} The roof preview leaves wall openings unchanged. Confirm door and window placement under Doors &amp; Windows.</p>` : ''}
  </div>`;
}

function renderSections() {
  const st = styleOf(state.style);
  const cat = CATEGORIES.find((c) => c.id === state.category) || CATEGORIES[0];
  const style = `
    <p class="desc">Photos show example buildings and may include upgrades.</p>
    <div class="group">
      ${label('Styles:', st.name)}
      <div class="tiles">${cat.styles.map((s) => `<button class="tile${s.id === state.style ? ' sel' : ''}" data-style="${s.id}" aria-pressed="${s.id === state.style}"><span class="tile-img"><img src="${stylePhoto(s)}" alt="" width="448" height="280" decoding="async"></span><span class="tile-name">${esc(s.name)}${s.nedOnly ? '<small class="tile-tag">New England Deluxe only</small>' : ''}</span></button>`).join('')}</div>
    </div>
    <div class="group">${label('Siding material')}
      <div class="switch" role="radiogroup" aria-label="Siding material">${[['paint', 'Painted'], ['vinyl', 'Vinyl']].map(([id, title]) =>
        `<button class="switch-opt${id === state.sidingMaterial ? ' sel' : ''}" data-set="sidingMaterial" data-val='${JSON.stringify(id)}' role="radio" aria-checked="${id === state.sidingMaterial}">${title}</button>`).join('')}</div>
      ${state.sidingMaterial === 'vinyl' ? '<p class="desc note">Vinyl lap siding</p>' :
        `${label('Siding:', nameOf(SIDING, state.siding))}${swatches('siding', sidingChoices(), state.siding)}${state.trimLevel === 'newengland' ? '' : '<p class="desc note">Painted lap siding requires New England Deluxe trim.</p>'}`}
    </div>
    <div class="group">${label('Trim Level:', nameOf(TRIM_LEVELS, state.trimLevel))}
      <div class="switch" role="radiogroup" aria-label="Trim level">${TRIM_LEVELS.filter((t) => !st.nedUnavailable || t.id !== 'newengland').map((t) => `<button class="switch-opt${t.id === state.trimLevel ? ' sel' : ''}${st.nedOnly && t.id !== 'newengland' ? ' locked' : ''}"${st.nedOnly && t.id !== 'newengland' ? ' aria-disabled="true"' : ''} data-set="trimLevel" data-val='${JSON.stringify(t.id)}' role="radio" aria-checked="${t.id === state.trimLevel}">${esc(t.name)}</button>`).join('')}</div></div>
    <div class="group">${label('Porch:', nameOf(PORCH, state.porch))}${radios('porch', PORCH, state.porch)}</div>
    <div class="group">${label('Wall Raise:', nameOf(WALL_RAISES, state.wallRaise))}${radios('wallRaise', WALL_RAISES, state.wallRaise)}
      <p class="desc note">Wall height: ${esc(wallText(currentWalls()))}. <button class="link-btn" data-wall-settings>Wall height settings</button></p></div>
    <div class="group">${label('Roofing:', nameOf(ROOFS, state.roof))}${swatches('roof', ROOFS, state.roof)}</div>
    ${dormerOptions()}
    ${ventingOptions(st)}
    <div class="group">${label('Additional Options')}<div class="opts"><button class="opt${state.buildOnSite ? ' sel' : ''}" data-flag="buildOnSite" role="checkbox" aria-checked="${state.buildOnSite}">${check(state.buildOnSite)}<span>Build on Site</span></button></div></div>`;

  // Sizes offered for this style, grouped by width
  const sizeList = sizesFor(st);
  const widths = [...new Set(sizeList.map(([w]) => w))];
  const size = `<div class="group">${label('Size:', `${state.width}×${state.length}`)}
    ${widths.map((wd) => `<p class="desc size-head">${wd}' wide</p><div class="sizes">${sizeList.filter(([w]) => w === wd).map(([w, l]) =>
      `<button class="size${w === state.width && l === state.length ? ' sel' : ''}" data-size="${w}x${l}">${w}×${l}</button>`).join('')}</div>`).join('')}</div>`;

  const wallName = (id) => WALLS.find((w) => w.id === id).name;
  const onWall = state.walls[selectedWall] || [];
  const sideUnavailable = styleOf(state.style).sideOpenings === false && ['front', 'back'].includes(selectedWall);
  const countText = (n) => (n ? `${n} item${n > 1 ? 's' : ''}` : 'Empty');
  const doors = `<p class="desc">Click a wall on the 3D model, or pick one below, then add, move or remove its doors and windows.</p>
    ${shortenedDoors(state).length ? `<div class="short-doors" role="status"><strong>Shortened doors: confirm the height before ordering</strong>${shortenedDoors(state).map((door) => `<p data-short-door>${esc(shortDoorText(door))}</p>`).join('')}</div>` : ''}
    <div class="group">
      ${label('Wall:', wallName(selectedWall))}
      <div class="wall-tabs" role="tablist">${WALLS.map((w) => `<button class="wall-tab${w.id === selectedWall ? ' sel' : ''}" data-wall="${w.id}" role="tab" aria-selected="${w.id === selectedWall}">${w.name}<small>${countText((state.walls[w.id] || []).length)}</small></button>`).join('')}</div>
      ${label('On this wall')}
      ${document.body.dataset.canManageColors === 'true' ? `<label class="desc"><input type="checkbox" data-tight-fit ${state.tightFitWalls?.includes(selectedWall) ? 'checked' : ''}> Review tight fit on this wall</label>` : ''}
      ${state.tightFitWalls?.includes(selectedWall) ? '<p class="desc note">Tight fit: nominal openings only. Trim, shutters and corner clearances need staff review before ordering. This is not construction approval.</p>' : ''}
      ${onWall.some((o, i) => placementProblem(state, selectedWall, o, i)) ? '<p class="desc note">Existing placements need review under the current rules. Edit their positions or options; they have been retained.</p>' : ''}
      ${onWall.some((o, i) => isPrehung(o) && !placementProblem(state, selectedWall, o, i) && placementProblem(state, selectedWall, asNew(o), i)) ? '<p class="desc note">This pre-hung door needs walls raised 6" in a side wall, or a dormer over it. Check the wall raise before ordering.</p>' : ''}
      ${onWall.length ? `<div class="op-list">${onWall.map((o, i) => `<div class="op-row">
        <span class="op-name">${OPENING_TYPES[o.type].name}<small>${positionText(o.x)}</small><label class="desc">Inches from center<input class="field" type="number" step="any" data-opening-offset="${i}" aria-label="Opening ${i + 1} inches from center" value="${Number((o.x * 12).toFixed(6))}"></label>${isDoor(o.type) ? doorOptions(o, i) : isWindow(o.type) ? windowOptionPicker(o, i) : ''}</span>
        <button class="op-btn" data-move="-1" data-idx="${i}" aria-label="Move left" title="Move left">‹</button>
        <button class="op-btn" data-move="1" data-idx="${i}" aria-label="Move right" title="Move right">›</button>
        <button class="op-btn del" data-remove="${i}" aria-label="Remove" title="Remove">×</button>
      </div>`).join('')}</div>` : '<p class="desc">No doors or windows on this wall yet.</p>'}
      ${sideUnavailable ? '<p class="desc note">Mini Barns do not allow doors or windows on the side walls. Use either gable end.</p>' : `${label('Add to this wall')}<div class="add-grid">${Object.entries(OPENING_TYPES).filter(([id]) => id !== 'win18x36' || offers.win18x36).map(([id, t]) => `<button class="add-btn" data-add="${id}" title="Add a ${esc(t.name)}">+ ${esc(t.short)}</button>`).join('')}</div>
      ${label('Fiberglass & pre-hung doors')}<div class="add-grid">${FIBERGLASS_DOORS.map((d) => `<button class="add-btn" data-add-door="${d.id}" title="Add a ${esc(doorDetails({ ...d, finish: 'fiberglass', lite: 'standard' }))} door">+ ${esc(d.short)}</button>`).join('')}</div>`}
    </div>
    <p class="desc note">Choose trim and shutters separately for each window.</p>${garageOptions()}`;

  const colorTitles = { siding: 'Siding Color', trim: 'Trim Color', roof: 'Roof Color', door: 'Door Color', shutter: 'Shutter Color' };
  const colorBody = PARTS.map(([k]) => {
    const list = availableColors(k, state.trimLevel, { siding: state.sidingMaterial, roof: state.roof });
    const offered = k === 'door' ? [['Standard', 'match'], ...list] : list;
    if (!offered.length) return '';
    return `<div class="group">${label(`${colorTitles[k]}:`, colorName(k, state.colors[k]))}${colors(k, offered, state.colors[k])}</div>`;
  }).join('') + (document.body.dataset.canManageColors === 'true' ? `<div class="group"><button class="link-btn" data-manage-colors>Manage available colors</button></div>` : '');

  const interior = `<div class="group">${label('Interior Options')}${state.interior.includes('loft') ? '<p>Select the exact storage loft variant below.</p>' : ''}<div class="opts">${INTERIOR.filter((o) => !o.legacy).map((o) => {
    const on = state.interior.includes(o.id);
    return `<button class="opt${on ? ' sel' : ''}" data-interior="${o.id}" role="checkbox" aria-checked="${on}">${check(on)}<span>${esc(o.name)}</span></button>`;
  }).join('')}</div></div>`;

  const flooring = `<div class="group">${label('Flooring:', nameOf(FLOORING, state.flooring))}${radios('flooring', FLOORING, state.flooring)}</div>`;

  const details = `<div class="group">${specList()}</div>
    <div class="group">${label('Notes for our team')}<textarea class="notes" id="notes" placeholder="Anything else we should know?">${esc(state.notes)}</textarea></div>
    ${document.body.dataset.reportUrl ? '<div class="group"><button class="btn btn-outline" style="padding:0 20px" data-sheet>Customer Sheet</button><p class="desc note">One page for the customer to take home.</p><button class="link-btn" data-report>Download PDF report</button></div>' : ''}`;

  $('#sections').innerHTML =
    section('size', 'Size', size) + section('style', 'Style', style) + section('doors', 'Doors &amp; Windows', doors) +
    section('colors', 'Colors', colorBody) + section('interior', 'Interior', interior) + section('flooring', 'Flooring', flooring) +
    section('details', 'Details', details);
}

function specRows() {
  const st = styleOf(state.style);
  return [
    ['Style', st.name],
    ...(shortenedDoors(state).length ? [['Shortened doors, confirm height', shortenedDoors(state).map(({ wallName, opening, inches }) => `${wallName} ${OPENING_TYPES[opening.type].name}, ${inches}" tall`).join('; ')]] : []),
    ...((state.tightFitWalls || []).length ? [['Tight fit review required', state.tightFitWalls.map(w => WALLS.find(({ id }) => id === w)?.name).join(', ')]] : []), ['Size', `${state.width}' × ${state.length}'`], ['Siding', state.sidingMaterial === 'vinyl' ? 'Vinyl lap siding' : 'Painted ' + nameOf(SIDING, state.siding)],
    ['Siding Color', colorName('siding', state.colors.siding)], ['Trim Level', nameOf(TRIM_LEVELS, state.trimLevel)], ['Porch', nameOf(PORCH, state.porch)],
    ['Wall Raise', nameOf(WALL_RAISES, state.wallRaise)], ['Wall Height', wallText(currentWalls())], ['Roofing', nameOf(ROOFS, state.roof)], ['Roof Color', colorName('roof', state.colors.roof)],
    ...WALLS.map((w) => [w.name, wallSummary(state.walls[w.id] || [])]),
    ...(hasGarage(state.walls) ? [['Garage Door', garageSummary()]] : []),
    ...(state.dormer === 'none' ? [] : [['Dormer', selectedDormer()?.name || 'Review selection']]),
    ['Venting', ventSummary()],
    ['Wall Framing', '2x4'],
    ['Flooring', nameOf(FLOORING, state.flooring)], ['Interior', state.interior.map((i) => nameOf(INTERIOR, i)).join(', ') || 'None'],
    ['Build on Site', state.buildOnSite ? 'Yes' : 'No'], ['Delivery ZIP', zip || 'Not entered'],
    ...(state.sourceImport ? [['CrossCut Shed', state.sourceImport.source.serial], ['Unplaced Features', (state.unplaced || []).map(i => `${i.name} #${i.index}`).join(', ') || 'None'], ['Imported Options', state.sourceImport.options.map(o => `${o.name} × ${o.quantity}${o.note ? ` (${o.note})` : ''}`).join('; ')]] : []),
  ];
}

const shortDoorText = ({ wallName, opening, inches, standard }) => `${wallName}: this ${OPENING_TYPES[opening.type].name.toLowerCase()} is made ${inches}" tall instead of ${standard}" to fit under the wall.`;

/** Details for the page a customer takes home: every chosen color, without staff notes on imported options. */
function sheetRows() {
  const imported = state.sourceImport?.options.map((o) => `${o.name}${o.quantity > 1 ? ` × ${o.quantity}` : ''}`).join('; ');
  const openings = Object.values(state.walls).flat();
  return [
    ...specRows().filter(([k, v]) => !(k === 'Unplaced Features' && v === 'None') && !(k === 'Delivery ZIP' && !zip)).map(([k, v]) => [k, k === 'Imported Options' ? imported || 'None' : v]),
    ['Trim Color', colorName('trim', state.colors.trim)],
    ...(openings.some((o) => isDoor(o.type)) ? [['Door Color', colorName('door', state.colors.door)]] : []),
    ...(openings.some((o) => o.shutters) ? [['Shutter Color', colorName('shutter', state.colors.shutter)]] : []),
  ];
}
/* Venting: gable vents (not on hip roofs), ridge vent and cupola (need a ridge: not on lean-to roofs) */
function ventingOptions(st) {
  const v = state.vents;
  const hip = st.profile === 'hip', lean = st.profile === 'lean';
  const pick = (key, list, cur) => `<div class="opts">${list.map((o) => `<button class="opt${o.id === cur ? ' sel' : ''}" data-vent="${key}" data-val="${o.id}" role="radio" aria-checked="${o.id === cur}">${radio(o.id === cur)}<span>${esc(o.name)}</span></button>`).join('')}</div>`;
  const toggle = (key, text) => `<div class="opts"><button class="opt${v[key] ? ' sel' : ''}" data-vent="${key}" data-val="toggle" role="checkbox" aria-checked="${v[key]}">${check(v[key])}<span>${text}</span></button></div>`;
  return `<div class="group">${label('Venting')}
    ${hip ? '<p class="desc">Hip roofs have no gables, so gable vents aren’t available.</p>' : `${label('Gable Vents:', nameOf(GABLE_VENTS, v.gable))}${pick('gable', GABLE_VENTS, v.gable)}`}
    ${lean ? '<p class="desc note">Ridge vents and cupolas need a roof ridge, so they aren’t available on this style.</p>' : `
      <div class="vent-gap">${toggle('ridge', 'Ridge Vent')}</div>
      ${label('Cupola:', nameOf(CUPOLAS, v.cupola))}${pick('cupola', CUPOLAS, v.cupola)}
      ${v.cupola !== 'none' ? `<div class="vent-gap">${toggle('copper', 'Copper Cupola Roof')}</div>` : ''}`}
  </div>`;
}
function ventSummary() {
  const v = state.vents, st = styleOf(state.style);
  const parts = [];
  if (v.gable !== 'none' && st.profile !== 'hip') parts.push(nameOf(GABLE_VENTS, v.gable));
  if (st.profile !== 'lean') {
    if (v.ridge) parts.push('Ridge Vent');
    if (v.cupola !== 'none') parts.push(nameOf(CUPOLAS, v.cupola) + (v.copper ? ', copper roof' : ''));
  }
  return parts.join('; ') || 'None';
}

/* Garage door choices, shown once the design has a garage door */
const garageWindowsFor = (panel) => GARAGE_WINDOWS.filter((w) => w.panels.includes(panel));
function garageSummary() {
  const gd = state.garageDoor;
  const parts = [nameOf(GARAGE_STYLES, gd.style), nameOf(GARAGE_PANELS, gd.panel)];
  if (gd.style === 'homestead' && gd.windows !== 'none') parts.push(`${nameOf(GARAGE_WINDOWS, gd.windows)} windows`);
  parts.push(nameOf(GARAGE_COLORS, gd.color));
  return parts.join(', ');
}
function garageOptions() {
  if (!hasGarage(state.walls)) return '';
  const gd = state.garageDoor;
  const pick = (key, list, cur) => `<div class="opts">${list.map((o) => `<button class="opt${o.id === cur ? ' sel' : ''}" data-garage="${key}" data-val="${o.id}" role="radio" aria-checked="${o.id === cur}">${radio(o.id === cur)}<span>${esc(o.name)}</span></button>`).join('')}</div>`;
  const color = GARAGE_COLORS.find((c) => c.id === gd.color) || GARAGE_COLORS[0];
  const colorRow = (tier) => `<p class="desc">${tier} colors</p><div class="colors">${GARAGE_COLORS.filter((c) => c.tier === tier).map((c) =>
    `<button class="color${c.id === gd.color ? ' sel' : ''}" data-garage="color" data-val="${c.id}" title="${esc(c.name)}" aria-label="${esc(c.name)}" style="background:${c.hex}"></button>`).join('')}</div>`;
  return `<div class="group">${label('Garage Door:', nameOf(GARAGE_STYLES, gd.style))}${pick('style', GARAGE_STYLES, gd.style)}
      ${label('Panels:', nameOf(GARAGE_PANELS, gd.panel))}${pick('panel', GARAGE_PANELS, gd.panel)}
      ${gd.style === 'homestead' ? `${label('Windows:', nameOf(GARAGE_WINDOWS, gd.windows))}<div class="chips">${garageWindowsFor(gd.panel).map((w) =>
        `<button class="chip${w.id === gd.windows ? ' sel' : ''}" data-garage="windows" data-val="${w.id}" aria-pressed="${w.id === gd.windows}">${esc(w.name)}</button>`).join('')}</div>` : ''}
      ${label('Garage Door Color:', `${color.name} (${color.tier})`)}${colorRow('Standard')}${colorRow('Premium')}
      <p class="desc note">Garage doors are 9' × 7' for now; more sizes are coming.</p></div>`;
}

function wallSummary(list) {
  if (!list.length) return 'Plain';
  const counts = {};
  for (const o of list) {
    const d = doorDetails(o);
    const windowOptions = isWindow(o.type) ? ` (${o.windowTrim ? 'Trim' : ''}${o.windowTrim && o.shutters ? ' + ' : ''}${o.shutters ? 'Shutters' : ''}${!o.windowTrim && !o.shutters ? 'No trim or shutters' : ''})` : '';
    const label = OPENING_TYPES[o.type].name + (d ? ` (${d})` : '') + windowOptions;
    counts[label] = (counts[label] || 0) + 1;
  }
  return Object.entries(counts).map(([t, n]) => `${n > 1 ? `${n} × ` : ''}${t}`).join(', ');
}
const specList = () => `<dl class="spec">${specRows().map(([k, v]) => `<dt>${k}</dt><dd>${esc(v)}</dd>`).join('')}</dl>`;

let lastShapeKey = '';
function renderImportNotice() {
  let notice = $('#importNotice');
  if (!state.sourceImport) { if (notice) notice.hidden = true; return; }
  if (!notice) { notice = document.createElement('div'); notice.id = 'importNotice'; notice.className = 'import-notice'; $('#app').prepend(notice); }
  notice.hidden = false;
  const payload = state.sourceImport;
  const count = state.unplaced?.length || 0;
  notice.innerHTML = `<b>${esc(payload.source.serial)}</b> · Working copy. CrossCut is unchanged.
    ${count ? `<button class="mini" data-action="placement">Place ${count} remaining feature${count === 1 ? '' : 's'}</button>` : ''}
    <a href="/inventory/edit_shed/${Number(payload.source.shed_id)}">Back to shed</a>
    <details><summary>Imported options${payload.exceptions.length ? ' · review needed' : ''}</summary>
    <ul>${payload.options.map(o => `<li>${esc(o.name)} × ${esc(o.quantity)}${o.color ? ` · ${esc(o.color)}` : ''}${o.window_grid_color ? ` · grid ${esc(o.window_grid_color)}` : ''}${o.note ? ` · ${esc(o.note)}` : ''}</li>`).join('')}</ul>
    ${payload.exceptions.map(e => `<p>${esc(e.value)}: ${esc(e.reason)}</p>`).join('')}
    ${!state.roof ? '<p>Roof material needs review. The preview uses neutral placeholder geometry.</p>' : ''}
    ${(state.unplaced || []).map(i => `<p>Unplaced: ${esc(i.name)} · ${i.index} of ${i.quantity}. ${esc(i.reason || '')}</p>`).join('')}</details>`;
}

function openPlacementGuide() {
  const queue = [...(state.unplaced || [])];
  let cursor = 0;
  function next() {
    const item = queue[cursor++];
    if (!item) { closeDialog(); render(); return; }
    const proposal = suggestedPlacement(state, item);
    const proposedWall = proposal?.wall || item.preferredWall || (styleOf(state.style).sideOpenings === false ? 'left' : 'front');
    const problem = proposal ? item.reason : 'No legal location is available. Free wall space, remove shutters/trim, choose a smaller opening or increase the shed size. This feature will stay in the design as unplaced.';
    dialog(`${item.name} · ${item.index} of ${item.quantity}`, `
      <p>${esc(problem || 'Confirm the proposed location or choose another.')}</p>
      <form id="placementForm">
        <label>Wall<select class="field" id="placementWall" aria-label="Placement wall">${WALLS.filter(w => styleOf(state.style).sideOpenings !== false || ['left', 'right'].includes(w.id)).map(w => `<option value="${w.id}"${w.id === proposedWall ? ' selected' : ''}>${w.name}</option>`).join('')}</select></label>
        <label>Feet from center (negative = left, positive = right)<input class="field" id="placementOffset" aria-label="Placement offset" type="number" step="any" value="${proposal?.x ?? 0}" required></label>
        <p id="placementProblem" role="status" aria-live="polite"></p>
        <button type="submit" class="btn-start" id="placementAccept">Accept placement</button>
        <button type="button" class="mini" id="placementDefer">Keep unplaced</button>
        <a href="/inventory/edit_shed/${Number(state.sourceImport.source.shed_id)}">Cancel import</a>
      </form>`, body => {
      const wall = $('#placementWall', body), offset = $('#placementOffset', body);
      const validate = () => {
        const opening = { ...item.opening, x: offset.value === '' ? NaN : Number(offset.value) };
        const reason = placementProblem(state, wall.value, opening);
        $('#placementProblem', body).textContent = reason || `${WALLS.find(w => w.id === wall.value).name} · ${positionText(opening.x)}`;
        $('#placementAccept', body).disabled = !!reason;
        return reason;
      };
      wall.addEventListener('change', () => {
        const suggested = suggestedPlacement(state, { ...item, preferredWall: wall.value });
        if (suggested?.wall === wall.value) offset.value = suggested.x;
        validate();
      });
      offset.addEventListener('input', validate);
      $('#placementForm', body).addEventListener('submit', event => {
        event.preventDefault();
        if (validate()) return;
        undoStack.push(structuredClone(state));
        state.walls[wall.value].push({ ...item.opening, x: Number(offset.value) });
        state.unplaced = state.unplaced.filter(i => i !== item);
        selectedWall = wall.value;
        render(); next();
      });
      $('#placementDefer', body).addEventListener('click', () => { item.reason = problem; render(); next(); });
      validate(); wall.focus();
    });
  }
  next();
}

function renderFallback() {
  const fallback = $('#stage .fallback');
  if (!fallback) return;
  const style = styleOf(state.style);
  $('img', fallback).src = stylePhoto(style);
  $('figcaption', fallback).textContent = `${style.name} example · 3D preview unavailable`;
}

function render() {
  renderFallback();
  renderImportNotice();
  const st = styleOf(state.style);
  const titleStyle = document.createElement('b');
  titleStyle.textContent = st.name;
  $('#title').replaceChildren(titleStyle, document.createTextNode(` (${state.width}x${state.length})`));
  const panel = $('#panel'), top = panel.scrollTop;
  renderSections();
  panel.scrollTop = top;
  $('#zipLink').textContent = zip || 'Enter zip code';
  refreshDelivery();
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
  if ('manageColors' in d) { openColorManager(); return; }
  if ('wallSettings' in d) { openWallSettings(); return; }
  if (d.toggle) { open.has(d.toggle) ? open.delete(d.toggle) : open.add(d.toggle); refreshUI(); return; }
  if (d.wall) { selectedWall = d.wall; refreshUI(); return; }
  if (d.add) { addOpening(d.add); return; }
  if (d.addDoor) {
    const { type, hung } = FIBERGLASS_DOORS.find((door) => door.id === d.addDoor);
    addOpening(type, { finish: 'fiberglass', hung });
    return;
  }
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
  if (d.set === 'sidingMaterial') {
    const sidingMaterial = JSON.parse(d.val);
    if (sidingMaterial === state.sidingMaterial) return;
    const list = availableColors('siding', state.trimLevel, { siding: sidingMaterial });
    const current = state.colors.siding;
    const color = list.some(([, id]) => id === current) || isCustomColor(current) ? current : list[0]?.[1];
    if (!color) { toast('Set up the siding colors before switching materials.'); return; }
    change({ sidingMaterial, siding: sidingMaterial === 'vinyl' ? 'lap' : 'panel', colors: { ...state.colors, siding: color } });
    return;
  }
  if (d.set === 'dormer') {
    const dormer = JSON.parse(d.val);
    const upgrade = offers.requireDeluxe && dormer !== 'none' && state.trimLevel !== 'newengland';
    change({ dormer, ...(upgrade ? { trimLevel: 'newengland' } : {}) });
    if (upgrade) toast('New England Deluxe trim selected for this dormer.');
    return;
  }
  if (d.set === 'trimLevel') {
    // Preserve per-window treatments when changing trim.
    const level = JSON.parse(d.val);
    if (level !== 'newengland' && offers.requireDeluxe && selectedDormer()) {
      toast('Remove the dormer before switching to Signature trim.');
      return;
    }
    if (level !== 'newengland' && styleOf(state.style).nedOnly) {
      toast(`The ${styleOf(state.style).name} is only available with New England Deluxe trim`);
      return;
    }
    if (level !== state.trimLevel) change({ trimLevel: level });
    return;
  }
  if (d.windowOption) {
    const [windowTrim, shutters] = ({ none: [false, false], trim: [true, false], shutters: [false, true], both: [true, true] })[d.val];
    const list = (state.walls[selectedWall] || []).map((o, i) => i === +d.idx ? { ...o, windowTrim, shutters } : o);
    change({ walls: { ...state.walls, [selectedWall]: list } }); return;
  }
  if (d.set) { change({ [d.set]: JSON.parse(d.val) }); return; }
  if (d.flag) { change({ [d.flag]: !state[d.flag] }); return; }
  if (d.color) { change({ colors: { ...state.colors, [d.color]: d.val } }); return; }
  if (d.size) {
    const [w, l] = d.size.split('x').map(Number);
    const st = styleOf(state.style);
    let walls = state.walls;
    if (!state.sourceImport && st.id === 'mini-barn' && isMiniBarnDefaultWalls(walls, state.width)) {
      walls = miniBarnWallsForSize(w, walls);
    } else if (!state.sourceImport && st.id !== 'mini-barn' && hasStandardLayout(state)) {
      walls = defaultWalls(l, w, st.garage, state.shutters, st.windowTrimDefault !== false);
    }
    change({ width: w, length: l, walls }); return;
  }
  if (d.vent) {
    const v = { ...state.vents };
    if (d.val === 'toggle') v[d.vent] = !v[d.vent];
    else v[d.vent] = d.val;
    if (v.cupola === 'none') v.copper = false;
    change({ vents: v });
    return;
  }
  if (d.garage) {
    const gd = { ...state.garageDoor, [d.garage]: d.val };
    if (!garageWindowsFor(gd.panel).some((w) => w.id === gd.windows)) gd.windows = 'none';
    change({ garageDoor: gd });
    return;
  }
  if (d.interior) {
    const has = state.interior.includes(d.interior);
    const remaining = state.interior.filter((i) => d.interior.startsWith('loft') ? !i.startsWith('loft') : i !== d.interior);
    change({ interior: has ? remaining : [...remaining, d.interior] });
  }
});
$('#sections').addEventListener('input', (e) => { if (e.target.id === 'notes') { state.notes = e.target.value; saveHash(); } });

/* Per-door choices: wood or fiberglass, glass design, slab or pre-hung */
function doorOptions(o, i) {
  const sel = (opt, list, cur, aria) => `<select class="door-sel" data-door-opt="${opt}" data-idx="${i}" aria-label="${aria}">${list.map((x) => `<option value="${x.id}"${x.id === cur ? ' selected' : ''}>${esc(x.name)}</option>`).join('')}</select>`;
  const fg = o.finish === 'fiberglass';
  const finishes = finishOptions(o.type);
  if (finishes.length < 2) return '';
  return `<span class="door-opts">${sel('finish', finishes, o.finish, 'Door material')}${fg ? sel('lite', liteOptions(o.type, o.hung), o.lite, 'Glass design') + sel('hung', hangOptions(o.type, o.lite), o.hung, 'Slab or pre-hung') : ''}</span>`;
}
function windowOptionPicker(o, i) {
  const current = o.windowTrim ? (o.shutters ? 'both' : 'trim') : (o.shutters ? 'shutters' : 'none');
  const choices = [['none', 'None'], ['trim', 'Trim'], ['shutters', 'Shutters'], ['both', 'Both']];
  return `<span class="window-options" role="radiogroup" aria-label="${esc(OPENING_TYPES[o.type].name)} options">${choices.map(([id, name]) =>
    `<button class="window-option${current === id ? ' sel' : ''}" data-window-option="1" data-idx="${i}" data-val="${id}" role="radio" aria-checked="${current === id}">${name}</button>`).join('')}</span>`;
}

$('#sections').addEventListener('change', (e) => {
  if (e.target.matches('[data-tight-fit]')) {
    if (document.body.dataset.canManageColors !== 'true') return;
    if (e.target.checked && !confirm('Review tight fit? Only nominal opening collisions and wall limits will be checked horizontally on this wall. Trim, shutters and corners need staff review before ordering.')) { e.target.checked = false; return; }
    change({ tightFitWalls: [...(state.tightFitWalls || []).filter(w => w !== selectedWall), ...(e.target.checked ? [selectedWall] : [])], walls: state.walls }); return;
  }
  if (e.target.matches('[data-opening-offset]')) {
    const i = Number(e.target.dataset.openingOffset), list = state.walls[selectedWall];
    const opening = { ...list[i], x: e.target.value === '' ? NaN : Number(e.target.value) / 12 };
    const problem = placementProblem(state, selectedWall, opening, i);
    if (problem) { toast(problem); render(); return; }
    change({ walls: { ...state.walls, [selectedWall]: list.map((o, k) => k === i ? opening : o) } }); return;
  }
  const custom = e.target.closest('[data-custom-color]');
  if (custom) { change({ colors: { ...state.colors, [custom.dataset.customColor]: custom.value } }); return; }
  const s = e.target.closest('[data-door-opt]');
  if (!s) return;
  const i = +s.dataset.idx;
  const door = normalizeDoor({ ...state.walls[selectedWall][i], [s.dataset.doorOpt]: s.value });
  const patch = { walls: { ...state.walls, [selectedWall]: state.walls[selectedWall].map((o, k) => (k === i ? door : o)) } };
  // An imported shed takes openings that don't fit off the wall, so make room for the chosen door first.
  if (state.sourceImport && isPrehung(door)) {
    const raise = raiseForDoor(state, selectedWall, door, i);
    if (raise === null) { toast(placementProblem(state, selectedWall, door, i)); render(); return; }
    raiseWalls(patch, raise);
  }
  // Going from a shortened wood door to fiberglass, which can't be cut down
  if (s.dataset.doorOpt === 'finish' && !isPrehung(door)) {
    const problem = placementProblem(state, selectedWall, asNew(door), i);
    if (problem.includes('too tall')) { toast(problem); render(); return; }
  }
  change(patch);
});
/* ---------- Doors & windows on the selected wall ---------- */
const wallLabel = (id) => WALLS.find((w) => w.id === id).name.toLowerCase();

/** Smallest wall raise (never below the current one) that lets a door go here, or null if none does. */
function raiseForDoor(s, wall, door, ignore = -1) {
  const raise = WALL_RAISES.find((r) => r.id >= (s.wallRaise || 0) && !placementProblem({ ...s, wallRaise: r.id }, wall, asNew(door), ignore));
  return raise ? raise.id : null;
}

const raiseNote = (raise) => `Pre-hung doors need taller walls: wall raise set to ${raise}"`;

/** Add a needed wall raise to a change and say so: the raise is a priced option. */
function raiseWalls(patch, raise) {
  if (raise <= (state.wallRaise || 0)) return;
  patch.wallRaise = raise;
  toast(raiseNote(raise));
}

function addOpening(type, doorChoice = {}) {
  if (styleOf(state.style).sideOpenings === false && ['front', 'back'].includes(selectedWall)) {
    toast('Mini Barns do not allow doors or windows on the side walls. Use either gable end.');
    return;
  }
  const list = state.walls[selectedWall] || [];
  const len = wallLength(selectedWall, state.length, state.width);
  const windowOptions = isWindow(type) ? { windowTrim: styleOf(state.style).windowTrimDefault !== false, shutters: false } : {};
  const wanted = normalizeDoor({ type, ...windowOptions, ...doorChoice });
  const prehung = isPrehung(wanted);
  // Pre-hung doors have fixed heights, so look for a spot at each wall raise, smallest first.
  const raises = prehung ? WALL_RAISES.map((r) => r.id).filter((r) => r >= (state.wallRaise || 0)) : [state.wallRaise];
  let x = null;
  if (state.sourceImport) {
    for (const wallRaise of raises) {
      const suggestion = suggestedPlacement({ ...state, wallRaise }, { opening: wanted, preferredWall: selectedWall });
      if (suggestion?.wall === selectedWall) { x = suggestion.x; break; }
    }
  } else x = findSpot(list, wanted, len, state.shutters, 0, state.tightFitWalls?.includes(selectedWall));
  if (x === null) { toast(`No room with the current clearances for a ${OPENING_TYPES[type].name.toLowerCase()} on the ${wallLabel(selectedWall)}. Review trim/shutters or ask staff to review tight fit.`); return; }
  const opening = { ...wanted, x };
  const candidateState = type === 'garage' ? { ...state, walls: { ...state.walls, [selectedWall]: [...list, opening] } } : state;
  const raise = prehung ? raiseForDoor(state, selectedWall, opening) : null;
  const problem = raise === null ? placementProblem(candidateState, selectedWall, opening, type === 'garage' ? list.length : -1) : '';
  if (problem) { toast(problem); return; }
  const patch = { walls: { ...state.walls, [selectedWall]: [...list, opening] } };
  if (prehung) raiseWalls(patch, raise);
  const short = shortenedDoors({ ...state, ...patch }).find((door) => door.opening === opening);
  if (short) toast(`Door shortened to ${short.inches}" to fit under this wall. Confirm the height before ordering.`);
  if (type === 'garage' && !hasGarage(state.walls)) {
    const before = currentWalls();
    const after = currentWalls({ ...state, walls: { ...state.walls, front: [...(state.walls.front || []), { type: 'garage', x: 0 }] } });
    if (after.front > before.front + 1e-6 || after.back > before.back + 1e-6) toast(`Walls raised to ${feetText(Math.min(after.front, after.back))} to fit the garage door`);
  }
  change(patch);
}

function moveOpening(i, dir) {
  const list = state.walls[selectedWall];
  const len = wallLength(selectedWall, state.length, state.width);
  const o = list[i];
  // Convenient six-inch nudge, with exact boundaries available in tight spaces.
  const others = list.filter((_, k) => k !== i);
  const near = o.x + dir * 0.5;
  const candidates = placementCandidates(others, o, len, state.shutters, near, state.tightFitWalls?.includes(selectedWall));
  for (const x of candidates) {
    if (dir * (x - o.x) <= 1e-6 || placementProblem(state, selectedWall, { ...o, x }, i)) continue;
    change({ walls: { ...state.walls, [selectedWall]: list.map((p, k) => k === i ? { ...p, x } : p) } });
    return;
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

function hasStandardLayout(s) {
  const st = styleOf(s.style);
  const standard = defaultWalls(s.length, s.width, st.garage, s.shutters, st.windowTrimDefault !== false);
  return JSON.stringify(s.walls) === JSON.stringify(standard);
}

function styleDefaults(st) {
  const patch = { style: st.id };
  if (state.sourceImport) {
    // Trim that comes with one style must not become a paid option on another.
    const trim = st.windowTrimDefault !== false;
    if (trim !== (styleOf(state.style).windowTrimDefault !== false)) {
      const withTrim = (o) => isWindow(o.type) ? { ...o, windowTrim: trim } : o;
      patch.walls = Object.fromEntries(Object.entries(state.walls).map(([wall, list]) => [wall, list.map(withTrim)]));
      patch.unplaced = (state.unplaced || []).map((item) => ({ ...item, opening: withTrim(item.opening) }));
    }
    return patch;
  }
  if (st.nedOnly && state.trimLevel !== 'newengland') {
    Object.assign(patch, { trimLevel: 'newengland', shutters: false });
    toast(`The ${st.name} comes with New England Deluxe trim`);
  } else if (st.nedUnavailable && state.trimLevel === 'newengland') {
    Object.assign(patch, { trimLevel: 'signature' });
  }
  const [w, l] = closestSize(st, state.width, state.length);
  const prev = styleOf(state.style);
  if (st.id === 'mini-barn') {
    patch.walls = miniBarnDefaultWalls(w);
    selectedWall = 'left';
  } else if (prev.id === 'mini-barn' || (hasStandardLayout(state) &&
    (!!st.garage !== !!prev.garage || !!st.wide !== !!prev.wide))) {
    patch.walls = defaultWalls(l, w, st.garage, state.shutters, st.windowTrimDefault !== false);
    selectedWall = st.garage ? 'left' : 'front';
  } else if (st.garage && !hasGarage(state.walls)) {
    const left = [...state.walls.left];
    const x = findSpot(left, 'garage', w, state.shutters);
    if (x !== null) patch.walls = { ...state.walls, left: [...left, { type: 'garage', x }] };
    else toast('Make room on a gable to add the garage door.');
  }
  if (st.wide && !prev.wide) patch.vents = { ...state.vents, ridge: true };
  if (st.roof) patch.roof = st.roof;
  if (w !== state.width || l !== state.length) { patch.width = w; patch.length = l; }
  return patch;
}

/** The offered size nearest to w x l for a style (same size when it's offered). */
function closestSize(st, w, l) {
  const list = sizesFor(st);
  if (list.some(([a, b]) => a === w && b === l)) return [w, l];
  let best = list[0], bestD = Infinity;
  for (const [a, b] of list) {
    const d = Math.abs(a - w) * 3 + Math.abs(b - l); // keep the width if possible
    if (d < bestD) { bestD = d; best = [a, b]; }
  }
  return best;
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
  try { window.history.replaceState(null, '', (state.sourceImport ? '/designer/' : '') + '#d=' + btoa(unescape(encodeURIComponent(JSON.stringify(state))))); } catch { /* ignore */ }
}
function loadFromHash() {
  const m = location.hash.match(/#d=(.+)$/);
  if (!m) return null;
  try { return normalize(JSON.parse(decodeURIComponent(escape(atob(m[1]))))); } catch { return null; }
}

/* ---------- Dialogs ---------- */
/* ---------- Manage Colors window ---------- */
function openColorManager() {
  if (document.body.dataset.canManageColors !== 'true') return;
  let rows = getCatalog();
  let editorRevision = exportCatalog().revision;
  const previousBrowserColors = () => {
    try { return clean(JSON.parse(localStorage.getItem('shed.colors.v1'))); }
    catch { return []; }
  };
  const rowHtml = (c, i) => `<div class="cm-row" data-cm-index="${i}" data-cm-id="${esc(c.id)}">
    <button class="cm-drag op-btn" draggable="true" aria-label="Move ${esc(c.name)}" title="Drag to reorder; use arrow keys to move">↕</button>
    <input type="color" class="cm-hex" value="${c.hex || '#888888'}" data-unset="${!c.hex}" title="${c.hex || 'Preview value not set'}" aria-label="Color for ${esc(c.name)}">
    <input class="field cm-name" value="${esc(c.name)}" aria-label="Color name" readonly title="${c.hex ? 'Name from the Shed model' : 'Preview value not set; choose a color swatch'}">
    ${PARTS.map(([p, n]) => `<label class="cm-use"><span>${n}</span><select data-part="${p}" aria-label="${n}"${c.parts?.includes(p) ? '' : ' disabled'}>${AVAILABILITY.map(([v, t]) => `<option value="${v}"${c.use[p] === v ? ' selected' : ''}>${t}</option>`).join('')}</select></label>`).join('')}
    <label class="cm-use"><span>Siding type</span><select data-category="siding_materials" aria-label="Siding type"${c.parts?.includes('siding') ? '' : ' disabled'}>${SIDING_MATERIAL_OPTIONS.map(([v, t]) => `<option value="${v}"${(c.siding_materials || []).join(',') === v ? ' selected' : ''}>${t}</option>`).join('')}</select></label>
    <label class="cm-use"><span>Roof type</span><select data-category="roof_types" aria-label="Roof type"${c.parts?.includes('roof') ? '' : ' disabled'}>${ROOF_TYPE_OPTIONS.map(([v, t]) => `<option value="${v}"${(c.roof_types || []).join(',') === v ? ' selected' : ''}>${t}</option>`).join('')}</select></label>
    <span title="Shed model color">${c.hex ? '' : '—'}</span>
  </div>`;
  const draw = (body) => { $('.cm-list', body).innerHTML = rows.map(rowHtml).join(''); };
  const read = (body) => {
    rows = [...body.querySelectorAll('.cm-row')].map((r) => ({
      ...getCatalog().find(c => c.id === r.dataset.cmId),
      id: r.dataset.cmId,
      name: $('.cm-name', r).value,
      hex: $('.cm-hex', r).dataset.unset === 'true' ? null : $('.cm-hex', r).value,
      use: Object.fromEntries([...r.querySelectorAll('select[data-part]')].map((s) => [s.dataset.part, s.value])),
      ...Object.fromEntries([...r.querySelectorAll('select[data-category]')].map((s) => [s.dataset.category, s.value.split(',').filter(Boolean)])),
    }));
  };
  const downloadList = (list) => {
    const a = document.createElement('a');
    a.href = URL.createObjectURL(new Blob([JSON.stringify(list, null, 2)], { type: 'application/json' }));
    a.download = 'shed-color-settings.json';
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  };
  dialog('Manage Colors', `
    <p class="desc">Color names come from the Shed model. Set their preview values and order here. Unset previews appear gray until configured; saved settings persist across deployments.</p>
    <div class="cm-head" aria-hidden="true"><span></span><span>Color</span><span>Name</span>${PARTS.map(([, n]) => `<span>${n}</span>`).join('')}<span>Siding type</span><span>Roof type</span><span></span></div>
    <div class="cm-list"></div>
    <div class="cm-actions">
      <button class="mini" data-cm-export>Download list</button>
      ${previousBrowserColors().length ? '<button class="mini" data-cm-browser>Load previous browser colors</button>' : ''}
      <label class="mini cm-import">Load list…<input type="file" accept=".json,application/json" hidden></label>
    </div>
    <button class="btn-start" data-cm-save>Save colors</button>
    <p class="desc cm-foot">Drag the handles to reorder colors, or focus a handle and use the arrow keys. Save to apply this order for everyone, across all color selectors.</p>`, (body) => {
    draw(body);
    body.addEventListener('input', (e) => { if (e.target.matches('.cm-hex')) e.target.dataset.unset = 'false'; });
    let dragged = null;
    const move = (from, to) => {
      read(body);
      rows.splice(to, 0, rows.splice(from, 1)[0]);
      draw(body);
      body.querySelectorAll('.cm-drag')[to]?.focus();
    };
    body.addEventListener('dragstart', (e) => {
      const handle = e.target.closest('.cm-drag');
      if (!handle) return;
      dragged = +handle.closest('.cm-row').dataset.cmIndex;
      e.dataTransfer.effectAllowed = 'move';
      e.dataTransfer.setData('text/plain', String(dragged));
    });
    body.addEventListener('dragover', (e) => {
      if (dragged !== null && e.target.closest('.cm-row')) {
        e.preventDefault(); e.dataTransfer.dropEffect = 'move';
      }
    });
    body.addEventListener('drop', (e) => {
      const target = e.target.closest('.cm-row');
      if (dragged === null || !target) return;
      e.preventDefault();
      move(dragged, +target.dataset.cmIndex);
      dragged = null;
    });
    body.addEventListener('dragend', () => { dragged = null; });
    body.addEventListener('keydown', (e) => {
      if (!e.target.matches('.cm-drag') || !['ArrowUp', 'ArrowDown'].includes(e.key)) return;
      e.preventDefault();
      const from = +e.target.closest('.cm-row').dataset.cmIndex;
      const to = from + (e.key === 'ArrowUp' ? -1 : 1);
      if (to >= 0 && to < rows.length) move(from, to);
    });
    body.addEventListener('click', async (e) => {
      if (e.target.closest('[data-cm-browser]')) {
        try { await recoverCatalog(previousBrowserColors()); rows = getCatalog(); editorRevision = exportCatalog().revision; draw(body); afterCatalogChange(); toast('Previous colors recovered without replacing saved values'); }
        catch (err) { toast(err.message); }
        return;
      }
      if (e.target.closest('[data-cm-export]')) { read(body); downloadList({ ...exportCatalog(), colors: clean(rows) }); return; }
      if (e.target.closest('[data-cm-save]')) {
        read(body);
        const list = clean(rows);
        if (!list.length) { toast('Add at least one color'); return; }
        const save = e.target.closest('[data-cm-save]');
        save.disabled = true;
        try {
          await saveCatalog(list, editorRevision);
          closeDialog(); afterCatalogChange();
          toast('Colors saved');
        } catch (err) { toast(err.message); save.disabled = false; }
      }
    });
    $('.cm-import input', body).addEventListener('change', async (e) => {
      const file = e.target.files[0];
      e.target.value = '';
      if (!file) return;
      try {
        const imported = JSON.parse(await file.text());
        await recoverCatalog(Array.isArray(imported) ? imported : [...(imported.colors || []), ...(imported.legacy_colors || [])]);
        rows = getCatalog(); editorRevision = exportCatalog().revision; draw(body); afterCatalogChange();
        toast('Saved values recovered; existing configured colors were kept');
      } catch { toast('That file isn’t a color list'); }
    });
  }, true);
}

function afterCatalogChange() { fixChoices(state); render(); }

/* ---------- Wall Height Settings window ---------- */
// Heights are typed as feet + inches. A blank style row uses the standard height.
function openWallSettings() {
  const s = getSettings();
  const split = (v) => (v == null ? ['', ''] : [Math.floor(v + 1e-6), Math.round((v - Math.floor(v + 1e-6)) * 12)]);
  const ftIn = (name, v, placeholder) => {
    const [f, i] = split(v);
    const [pf, pi] = placeholder == null ? ['', ''] : split(placeholder);
    return `<span class="ws-ftin" data-h="${name}">
      <input class="field ws-ft" type="number" min="3" max="14" step="1" value="${f}" placeholder="${pf}" aria-label="${name} feet"><small>ft</small>
      <input class="field ws-in" type="number" min="0" max="11" step="1" value="${i}" placeholder="${pi}" aria-label="${name} inches"><small>in</small>
    </span>`;
  };
  const readFtIn = (el) => {
    const f = el.querySelector('.ws-ft').value.trim(), i = el.querySelector('.ws-in').value.trim();
    if (f === '' && i === '') return undefined;
    return (Number(f) || 0) + (Number(i) || 0) / 12;
  };
  const rowsHtml = () => STYLES.map((st) => {
    const w = s.styleWalls[st.id] || {};
    return `<div class="ws-row" data-style="${st.id}">
      <span class="ws-name">${esc(st.name)}</span>
      ${st.id === 'studio' ? '<span class="ws-cell">3/12 pitch</span>' : `<label class="ws-cell"><span>Front</span>${ftIn('Front', w.front, s.wallDefault)}</label>`}
      <label class="ws-cell"><span>Back</span>${ftIn('Back', w.back, s.wallDefault)}</label>
      <button class="mini ws-clear" data-ws-clear="${st.id}" title="Use the standard height">Standard</button>
    </div>`;
  }).join('');
  dialog('Designer Settings', `
    <p class="desc">Every style uses the standard wall height unless you enter its own front and back heights below (leave them blank to use the standard). The customer's wall raise is added on top. Now using the settings from ${esc(settingsSource())}.</p>
    <div class="ws-top">
      <label class="ws-cell"><span>Standard wall height</span>${ftIn('Standard', s.wallDefault)}</label>
      <label class="ws-cell"><span>Minimum when a garage door is added</span>${ftIn('Garage minimum', s.garageMinWall)}</label>
    </div>
    <div class="ws-list">${rowsHtml()}</div>
    ${document.body.dataset.canManageColors === 'true' ? `<h3>Opening clearances</h3><p class="desc">Decorative allowances in inches (shutters use percent). Nominal opening sizes cannot be reduced. Existing designs are retained for review when settings change.</p>${Object.entries(OPENING_RULES).map(([key, rule]) => `<label class="ws-cell"><span>${esc(rule.label)}</span><input class="field" data-opening-rule="${key}" type="number" min="0" max="${rule.max || 24}" step="any" required value="${s.openingRules[key]}"></label>`).join('')}` : ''}
    <div class="cm-actions">
      <button class="mini" data-ws-export>Download settings</button>
      <label class="mini cm-import">Load settings…<input type="file" accept=".json,application/json" hidden></label>
      <button class="mini" data-ws-reset>Reset</button>
    </div>
    <button class="btn-start" data-ws-save>Save settings</button>
    <p class="desc cm-foot">Saved settings apply in this browser. To give everyone the same settings, press “Download settings” and put the <b>settings.json</b> file next to the designer's other files.</p>`, (body) => {
    const collect = () => {
      const top = body.querySelectorAll('.ws-top .ws-ftin');
      const out = { wallDefault: readFtIn(top[0]), garageMinWall: readFtIn(top[1]), styleWalls: {}, openingRules: { ...s.openingRules } };
      body.querySelectorAll('[data-opening-rule]').forEach(input => { out.openingRules[input.dataset.openingRule] = Number(input.value); });
      body.querySelectorAll('.ws-row').forEach((r) => {
        const [fEl, bEl] = r.querySelectorAll('.ws-ftin');
        if (r.dataset.style === 'studio') {
          out.styleWalls.studio = { back: readFtIn(fEl) };
          return;
        }
        const front = readFtIn(fEl), back = readFtIn(bEl);
        if (front !== undefined || back !== undefined) out.styleWalls[r.dataset.style] = { front, back };
      });
      return out;
    };
    body.addEventListener('click', async (e) => {
      if (e.target.closest('[data-ws-save], [data-ws-export]') && [...body.querySelectorAll('[data-opening-rule]')].some(input => !input.reportValidity())) return;
      const clr = e.target.closest('[data-ws-clear]');
      if (clr) { e.preventDefault(); clr.closest('.ws-row').querySelectorAll('input').forEach((i) => { i.value = ''; }); return; }
      if (e.target.closest('[data-ws-export]')) {
        const a = document.createElement('a');
        a.href = URL.createObjectURL(new Blob([JSON.stringify(cleanSettings(collect()), null, 2)], { type: 'application/json' }));
        a.download = 'settings.json'; a.click();
        setTimeout(() => URL.revokeObjectURL(a.href), 1000);
        return;
      }
      if (e.target.closest('[data-ws-reset]')) {
        if (!confirm('Discard the wall heights saved in this browser and go back to the shared settings?')) return;
        await resetSettings(); closeDialog(); render(); toast('Designer settings reset');
        return;
      }
      if (e.target.closest('[data-ws-save]')) {
        saveSettings(collect()); closeDialog(); render(); toast('Designer settings saved');
      }
    });
    $('.cm-import input', body).addEventListener('change', async (e) => {
      const file = e.target.files[0];
      e.target.value = '';
      if (!file) return;
      try { saveSettings(JSON.parse(await file.text())); closeDialog(); render(); toast('Settings loaded and saved'); }
      catch { toast('That file isn’t a settings file'); }
    });
  }, true);
}

function dialog(title, html, onReady, wide = false) {
  $('#dialog .dlg').classList.toggle('wide', wide);
  $('#dlgTitle').textContent = title;
  // Each dialog session needs a fresh body so delegated listeners cannot accumulate.
  const previousBody = $('#dlgBody');
  const body = previousBody.cloneNode(false);
  body.innerHTML = html;
  previousBody.replaceWith(body);
  $('#dialog').hidden = false;
  hydrateIcons($('#dialog'));
  onReady?.(body);
}
function closeDialog() { $('#dialog').hidden = true; }
$('#dialog').addEventListener('click', (e) => { if (e.target.id === 'dialog' || e.target.closest('[data-close]')) closeDialog(); });
document.addEventListener('keydown', (e) => { if (e.key === 'Escape') { closeDialog(); $('#drawer').hidden = true; } });

let toastTimer;
function toast(msg) {
  const t = $('#toast');
  t.textContent = msg; t.classList.add('show');
  clearTimeout(toastTimer); toastTimer = setTimeout(() => t.classList.remove('show'), Math.max(2400, msg.length * 55)); // longer messages stay up long enough to read
}

function openDesignSubmission(action) {
  let lead = {};
  try { lead = JSON.parse(localStorage.getItem('shed.lead') || '{}'); } catch { /* ignore invalid saved data */ }
  const isQuote = action === 'quote';
  const formHtml =
    '<p>' + (isQuote
      ? 'Enter your contact information to send this design to you and our Marietta Sales team.'
      : 'Enter your email so our Marietta Sales team can follow up about this saved design.') + '</p>' +
    '<form id="designSubmissionForm">' +
      '<input class="field" id="designName" name="name" placeholder="Name (optional)" aria-label="Name" value="' + esc(lead.name || '') + '" maxlength="120">' +
      '<input class="field" id="designEmail" name="email" placeholder="Email" aria-label="Email" type="email" value="' + esc(lead.email || '') + '" required>' +
      '<input class="field" id="designZip" name="zip" placeholder="Delivery ZIP Code (optional)" aria-label="Delivery ZIP Code" value="' + esc(zip) + '" maxlength="10">' +
      '<div style="position:absolute;left:-10000px" aria-hidden="true"><label>Leave this field empty<input id="designWebsite" name="website" tabindex="-1" autocomplete="off"></label></div>' +
      '<button class="btn-start" type="submit">' + (isQuote ? 'Send Quote Request' : 'Email Saved Design') + '</button>' +
    '</form>';
  dialog(isQuote ? 'Submit for Quote' : 'Save Design', formHtml, (body) => {
    const form = $('#designSubmissionForm', body);
    form.addEventListener('submit', async (event) => {
      event.preventDefault();
      const email = $('#designEmail', body).value.trim();
      if (/^\S+@\S+\.\S+$/.test(email) === false) {
        $('#designEmail', body).classList.add('bad');
        toast('Enter a valid email address');
        return;
      }
      if (!viewer) {
        toast('The design image is not ready yet. Please try again.');
        return;
      }
      const snapshot = viewer.snapshot();
      if (!snapshot || !snapshot.startsWith('data:image/png;base64,')) {
        toast('Could not create the design image. Please try again.');
        return;
      }
      const submit = $('button[type="submit"]', form);
      submit.disabled = true;
      setZip($('#designZip', body).value);
      try {
        const imageResponse = await fetch(snapshot);
        const imageBlob = await imageResponse.blob();
        if (imageBlob.size > 8 * 1024 * 1024) {
          throw new Error('The design image is too large to email. Please try again.');
        }
        const formData = new FormData();
        formData.append('action', action);
        formData.append('name', $('#designName', body).value.trim());
        formData.append('email', email);
        formData.append('notes', state.notes || '');
        formData.append('details', JSON.stringify(specRows()));
        formData.append('website', $('#designWebsite', body).value);
        formData.append('image', imageBlob, 'shed-design.png');
        const csrfCookie = document.cookie.split('; ').find((item) => item.startsWith('csrftoken='));
        const csrfToken = csrfCookie ? decodeURIComponent(csrfCookie.split('=').slice(1).join('=')) : '';
        const response = await fetch('/designer/submit/', {
          method: 'POST',
          headers: csrfToken ? { 'X-CSRFToken': csrfToken } : {},
          body: formData,
          credentials: 'same-origin',
        });
        if (!response.ok) {
          throw new Error('Email could not be sent right now. Please try again later.');
        }
        localStorage.setItem('shed.lead', JSON.stringify({
          email,
          name: $('#designName', body).value.trim(),
        }));
        closeDialog();
        toast(action === 'save'
          ? 'Design emailed to Marietta Sales'
          : 'Quote request emailed to you and Marietta Sales');
      } catch (error) {
        toast(error.message || 'Email could not be sent right now. Please try again later.');
      } finally {
        submit.disabled = false;
      }
    });
  });
}

const ACTIONS = {
  placement: () => openPlacementGuide(),
  help: () => dialog('How can we help?', `<p>Rotate the building by dragging it, and zoom with the scroll wheel or the buttons under the picture.</p><p>Click any wall of the building to select it, then add, move or remove its doors and windows under “Doors &amp; Windows”.</p><p>Choose a style, size, colors and options on the right. Your design updates as you go.</p><p>Questions? Call <a href="tel:6108103380">(610) 810-3380</a> or email <a href="mailto:sheds@greenacres.info">sheds@greenacres.info</a>.</p>`),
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
  install: () => dialog('Installation Requirements', `<p>Your site should be level within 6 inches across the footprint, with 2 feet of clear space on every side.</p><p>Our delivery truck needs a path at least 12 feet wide and 14 feet high to reach the spot. If you’re unsure, choose “Build on Site” and we’ll assemble it in place.</p>`),
  ar: () => toast('Viewing in your space works on phones with augmented reality.'),
  camera: () => downloadImage(),
  planner: () => { viewer?.setMode('top'); setViewToggle('top'); },
  share: async () => {
    try { await navigator.clipboard.writeText(location.href); toast('Link to this design copied'); } catch { toast('Copy the address bar to share this design'); }
  },
  quote: () => openDesignSubmission('quote'),
  zip: () => dialog('Delivery ZIP Code', `<input class="field" id="zipInput" placeholder="Delivery ZIP Code" inputmode="numeric" value="${esc(zip)}" aria-label="Delivery ZIP Code"><button class="btn-start" id="zipSave">Save</button>`, (body) => {
    $('#zipSave', body).addEventListener('click', () => { setZip($('#zipInput', body).value); closeDialog(); });
  }),
};

function setZip(v) {
  zip = (v || '').trim();
  localStorage.setItem('shed.zip', zip);
  $('#zipLink').textContent = zip || 'Enter zip code';
  refreshDelivery();
}

document.addEventListener('click', (e) => {
  const a = e.target.closest('[data-action]');
  if (a && ACTIONS[a.dataset.action]) { $('#drawer').hidden = true; ACTIONS[a.dataset.action](); }
});
$('#saveBtn').addEventListener('click', () => { saveDesign(false); openDesignSubmission('save'); });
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
  const z = f.zip.value.trim();
  const email = f['lead-email'].value.trim();
  f.zip.classList.toggle('bad', !!z && !/^\d{5}(-\d{4})?$/.test(z));
  f['lead-email'].classList.toggle('bad', !!email && !/^\S+@\S+\.\S+$/.test(email));
  if (f.querySelector('.bad')) { toast('Please check the highlighted fields'); return; }
  if (z) setZip(z);
  if (email || f['lead-name'].value.trim()) localStorage.setItem('shed.lead', JSON.stringify({ email, name: f['lead-name'].value.trim() }));
  $('#welcome').hidden = true;
});

const refreshDelivery = initDeliveryEstimate(() => ({ zip, width: state.width, length: state.length, buildOnSite: !!state.buildOnSite }));

const createPanel = $('#inventory-create');
function createRequestId() {
  if (typeof crypto.randomUUID === 'function') return crypto.randomUUID();
  // randomUUID is restricted to secure contexts; retain UUID idempotency over HTTP.
  const bytes = new Uint8Array(16);
  crypto.getRandomValues(bytes);
  bytes[6] = (bytes[6] & 0x0f) | 0x40;
  bytes[8] = (bytes[8] & 0x3f) | 0x80;
  const hex = Array.from(bytes, byte => byte.toString(16).padStart(2, '0')).join('');
  return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`;
}
let lastCreate = null;
let creating = false;
createPanel?.addEventListener('click', async event => {
  const button = event.target.closest('button[data-stage]');
  if (!button || creating) return;
  const error = $('#create-error');
  error.hidden = true;
  const store = $('#create-store');
  if (store && !store.value) {
    error.textContent = 'Select the store for this shed.';
    error.hidden = false;
    store.focus();
    return;
  }
  const configuration = structuredClone(state);
  delete configuration.sourceImport;
  const body = { stage: button.dataset.stage, store_id: store?.value || null, configuration };
  const fingerprint = JSON.stringify(body);
  creating = true;
  const buttons = createPanel.querySelectorAll('button');
  buttons.forEach(b => { b.disabled = true; });
  try {
    if (lastCreate?.fingerprint !== fingerprint) {
      lastCreate = { fingerprint, key: createRequestId() };
    }
    const response = await fetch(createPanel.dataset.url, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-CSRFToken': createPanel.querySelector('[name=csrfmiddlewaretoken]').value },
      body: JSON.stringify({ ...body, request_id: lastCreate.key }),
    });
    const result = await response.json();
    if (!response.ok) throw new Error(result.error);
    window.location.assign(result.url);
  } catch (err) {
    error.textContent = err.message || 'Creation could not be confirmed. Retry this design.';
    error.hidden = false;
    creating = false;
    buttons.forEach(b => { b.disabled = false; });
  }
});

/* ---------- Viewer & toolbar ---------- */
let viewer = null;
function setViewToggle(mode) {
  $('.plan-options').hidden = mode !== 'top';
  if (mode === 'top') toggleScenery(false);
  sitePanel.show(mode === 'site');
  document.querySelectorAll('.vt-btn').forEach((b) => { const on = b.dataset.view === mode; b.classList.toggle('on', on); b.setAttribute('aria-selected', on); });
}
document.querySelectorAll('.vt-btn').forEach((b) => b.addEventListener('click', () => { setViewToggle(b.dataset.view); viewer?.setMode(b.dataset.view); }));

initReport({
  dialog, closeDialog, toast, esc,
  getViewer: () => viewer, getRows: specRows, getSheetRows: sheetRows, getState: () => state,
});

function downloadImage() {
  if (!viewer) return;
  const a = document.createElement('a');
  a.href = viewer.snapshot();
  a.download = 'my-shed-design.png';
  a.click();
}

/* ---------- Background: a backyard on screen, plain in pictures and PDFs unless asked for ---------- */
const scenery = backdropChoice('shed.backdrop', BACKYARDS.map((b) => b.id));
const sceneryPanel = $('#scenery'), sceneryTool = $('[data-tool="scenery"]');
$('#sceneryChoice').innerHTML = [...BACKYARDS, { id: PLAIN, name: 'Plain' }].map((b) => `<option value="${b.id}">${esc(b.name)}</option>`).join('');
function toggleScenery(open = sceneryPanel.hidden) {
  sceneryPanel.hidden = !open;
  sceneryTool.classList.toggle('on', open);
  sceneryTool.setAttribute('aria-expanded', open);
}
function applyScenery() {
  $('#sceneryChoice').value = scenery.id;
  $('#sceneryPictures').checked = scenery.pictures;
  $('#sceneryPictures').disabled = scenery.id === PLAIN;
  if (!viewer) return;
  viewer.backdropInPictures = scenery.pictures;
  if ((viewer.backdrop?.id ?? PLAIN) === scenery.id) return;
  try {
    viewer.setBackdrop(scenery.id === PLAIN ? null : new Backdrop(scenery.id));
  } catch (err) {
    console.warn('Background unavailable', err);
    viewer.setBackdrop(null); // the shed matters more than its surroundings
  }
}
$('#sceneryChoice').addEventListener('change', (e) => { scenery.set({ id: e.target.value }); applyScenery(); if (viewer && viewer.mode === 'top') { setViewToggle('3d'); viewer.setMode('3d'); } });
$('#sceneryPictures').addEventListener('change', (e) => { scenery.set({ pictures: e.target.checked }); applyScenery(); });
plainWhilePrinting(() => viewer?.setPrinting(true), () => viewer?.setPrinting(false));

const sitePanel = initSitePanel(() => viewer);

let showDims = false;
$('#doorSwings').addEventListener('change', (e) => viewer?.setDoorSwings(e.target.checked));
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
    case 'site': { const next = viewer.mode === 'site' ? '3d' : 'site'; setViewToggle(next); viewer.setMode(next); break; }
    case 'scenery': if (viewer.mode === 'top') { setViewToggle('3d'); viewer.setMode('3d'); } toggleScenery(); break;
    case 'dims': showDims = !showDims; b.classList.toggle('on', showDims); $('#dims').hidden = !showDims; viewer.invalidate(); break;
  }
});

async function startViewer() {
  try {
    const { ShedViewer } = await import('./shed.js');
    const THREE = await import('./vendor/three.module.min.js');
    viewer = new ShedViewer($('#stage'));
    viewer.setDesign(modelConfig(), true);
    applyScenery();
    viewer.onPick = selectWallFromModel;
    lastShapeKey = `${state.style}|${state.width}|${state.length}|${state.porch}`;
    const dims = $('#dims');
    if (new URLSearchParams(location.search).get('view') === 'site') { setViewToggle('site'); viewer.setMode('site'); }
    viewer.onFrame = () => {
      sitePanel.measure();
      if (!showDims || !viewer.shed) return;
      const { L, W } = viewer.shed.userData;
      const pts = [
        [new THREE.Vector3(0, 0.1, W / 2 + 1.2), `${state.length}'`],
        [new THREE.Vector3(-L / 2 - 1.2, 0.1, 0), `${state.width}'`],
      ];
      dims.innerHTML = pts.map(([v, t]) => { const p = viewer.project(v); return `<span class="dim-label" style="left:${p.x}px;top:${p.y}px">${esc(t)}</span>`; }).join('');
    };
  } catch (err) {
    console.warn('3D view unavailable', err);
    $('#stage').innerHTML = '<figure class="fallback"><img alt=""><figcaption></figcaption></figure>';
    renderFallback();
  }
}

/* ---------- Boot ---------- */
$('#logo').innerHTML = `<img src="${new URL('./logo.png', import.meta.url).href}" alt="Green Acres Outdoor Living" width="174" height="59">`;
hydrateIcons();
async function boot() {
  await Promise.all([loadCatalog().catch(err => toast(err.message)), loadSettings()]);
  const savedState = $('#designer-saved-state');
  if (savedState) {
    state = loadFromHash() || normalize(JSON.parse(savedState.textContent));
    $('#welcome').hidden = true;
  } else if (importPayload) {
    state = prepareImport(importPayload, DEFAULT);
    $('#welcome').hidden = true;
    open.add('doors');
  } else {
    fixChoices(state);
    if (state.sourceImport) $('#welcome').hidden = true;
  }
  render();
  initSourceSave(() => state);
  startViewer();
  if (importPayload && state.unplaced.length) openPlacementGuide();
}
boot().catch(err => { toast(err.message); console.error(err); });

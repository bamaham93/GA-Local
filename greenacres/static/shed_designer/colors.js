// Names and stable IDs come from Shed fields. Only preview values, availability and order are edited here.
export const PARTS = [['siding', 'Siding'], ['trim', 'Trim'], ['roof', 'Roof'], ['door', 'Doors'], ['shutter', 'Shutters']];
export const AVAILABILITY = [['off', '—'], ['all', 'All'], ['ned', 'NED only']];
export const SIDING_MATERIAL_OPTIONS = [['', '—'], ['vinyl', 'Vinyl'], ['paint', 'Paint'], ['vinyl,paint', 'Both']];
export const ROOF_TYPE_OPTIONS = [['', '—'], ['shingles', 'Shingles'], ['metal', 'Metal'], ['shingles,metal', 'Both']];
const HEX = /^#[0-9a-f]{6}$/i;
const endpoint = () => document.body.dataset.colorsUrl;
let catalog = [], revision = null, legacy = [];
export const DEFAULT_CATALOG = []; // No deployable color list: Shed is the source of choices.

export function clean(list) {
  if (!Array.isArray(list)) return [];
  return list.filter(c => c && typeof c === 'object').map(c => ({
    ...(typeof c.id === 'string' ? { id: c.id } : {}),
    name: String(c.name || '').trim().slice(0, 60),
    parts: Array.isArray(c.parts) ? [...c.parts] : PARTS.filter(([p]) => c.use?.[p] !== 'off').map(([p]) => p),
    hex: typeof c.hex === 'string' && HEX.test(c.hex) ? c.hex.toLowerCase() : null,
    use: Object.fromEntries(PARTS.map(([p]) => [p, ['all', 'ned'].includes(c.use?.[p]) ? c.use[p] : 'off'])),
    ...(Array.isArray(c.siding_materials) ? { siding_materials: [...new Set(c.siding_materials.filter(v => ['vinyl', 'paint'].includes(v)))] } : {}),
    ...(Array.isArray(c.roof_types) ? { roof_types: [...new Set(c.roof_types.filter(v => ['shingles', 'metal'].includes(v)))] } : {}),
  }));
}
function accept(payload) {
  catalog = clean(payload.colors);
  revision = payload.revision ?? null;
  legacy = payload.legacy_colors || [];
  const embedded = document.getElementById?.('designer-color-catalog');
  if (embedded) embedded.textContent = JSON.stringify(payload);
}
/** Use a palette the page fetched itself. */
export const useCatalog = accept;
function initial() {
  const embedded = document.getElementById?.('designer-color-catalog');
  if (embedded) accept(JSON.parse(embedded.textContent));
}
initial();
export const getCatalog = () => catalog.map(c => ({ ...c, use: { ...c.use } }));
export const catalogSource = () => 'Shed model and saved preview settings';
export const exportCatalog = () => ({ colors: getCatalog(), revision, legacy_colors: legacy });

async function write(payload) {
  if (!endpoint()) throw new Error('Shared color storage is unavailable');
  const cookie = document.cookie.split('; ').find(c => c.startsWith('csrftoken='));
  const csrf = cookie ? decodeURIComponent(cookie.slice('csrftoken='.length)) : '';
  const res = await fetch(endpoint(), { method: 'POST', headers: {
    'Content-Type': 'application/json', 'X-CSRFToken': csrf, Accept: 'application/json',
  }, body: JSON.stringify(payload) });
  if (!res.ok || res.redirected) {
    let message = 'Unable to save colors. Your changes have not been applied.';
    try { message = (await res.json()).error || message; } catch { /* Non-JSON error response. */ }
    throw new Error(message);
  }
  accept(await res.json());
}
export async function recoverCatalog(list) {
  const previous = clean(list).filter(c => c.hex && c.name);
  if (!previous.length) throw new Error('No saved color values found');
  await write({ legacy: previous });
}
export async function loadCatalog() {
  const embedded = document.getElementById?.('designer-color-catalog');
  if (embedded) accept(JSON.parse(embedded.textContent));
  else if (endpoint()) {
    const res = await fetch(endpoint(), { cache: 'no-store', headers: { Accept: 'application/json' } });
    if (!res.ok || res.redirected) throw new Error('Unable to load Shed color choices');
    accept(await res.json());
  }
  // Recover the previous browser list once, filling only missing previews on the server.
  if (document.body.dataset.canManageColors === 'true') {
    try {
      const raw = localStorage.getItem('shed.colors.v1');
      if (raw && raw !== localStorage.getItem('shed.colors.recovered.v2')) {
        await recoverCatalog(JSON.parse(raw));
        localStorage.setItem('shed.colors.recovered.v2', raw);
      }
    } catch (error) { console.warn('Previous browser colors remain available for recovery', error); }
    // A previously deployed shared JSON file is also a legacy source, never the active catalog.
    try {
      const res = await fetch(new URL('./colors.json', import.meta.url), { cache: 'no-store' });
      if (res.ok && !res.redirected) {
        const saved = await res.json();
        const rows = Array.isArray(saved) ? saved : [...(saved.colors || []), ...(saved.legacy_colors || [])];
        const raw = JSON.stringify(rows);
        if (rows.length && raw !== localStorage.getItem('shed.colors.file-recovered.v2')) {
          await recoverCatalog(rows);
          localStorage.setItem('shed.colors.file-recovered.v2', raw);
        }
      }
    } catch (error) { console.warn('Previous shared color file was not imported', error); }
  }
}
export async function saveCatalog(list, expectedRevision = revision) {
  await write({ revision: expectedRevision, colors: clean(list).map(({id, hex, use, siding_materials, roof_types}) => ({id, hex, use, siding_materials, roof_types})) });
}
export function colorValueOf(value) {
  if (typeof value === 'string' && HEX.test(value)) return value;
  return catalog.find(c => c.id === value)?.hex || '#888888';
}
/** A shade from the Custom swatch, or CrossCut's Custom choice with no shade recorded. */
export const isCustomColor = value => typeof value === 'string' && (HEX.test(value) || /^(paint|roof):custom$/.test(value));
export function colorIdOf(value, part) {
  if (catalog.some(c => c.id === value && c.use[part] !== 'off')) return value;
  return catalog.find(c => c.hex && c.hex === value && c.use[part] !== 'off')?.id || value;
}
export function availableColors(part, trimLevel, type = {}) {
  return catalog.filter(c => {
    const available = c.use[part] === 'all' || (c.use[part] === 'ned' && trimLevel === 'newengland');
    if (!available) return false;
    if (part === 'siding' && type.siding && !c.siding_materials.includes(type.siding)) return false;
    if (part === 'roof' && type.roof && !c.roof_types.includes(type.roof)) return false;
    if (['trim', 'door', 'shutter'].includes(part) && !c.siding_materials.includes('paint')) return false;
    return true;
  }).map(c => [c.name, c.id]);
}
export function colorNameOf(value) {
  return catalog.find(c => c.id === value || (c.hex && c.hex === value))?.name || 'Custom';
}

// The colour catalogue: which colours exist and where each may be used.
//
// Every colour has a name, a hex value and, for each part of the building, one of:
//   'all'  available on every trim level
//   'ned'  available only with New England Deluxe trim
//   'off'  not offered for that part
//
// The server stores one shared order. Part availability only filters that order.
// A shared colors.json or the built-in list supplies defaults before the first save.

export const PARTS = [
  ['siding', 'Siding'],
  ['trim', 'Trim'],
  ['roof', 'Roof'],
  ['door', 'Doors'],
  ['shutter', 'Shutters'],
];
export const AVAILABILITY = [
  ['off', '—'],
  ['all', 'All'],
  ['ned', 'NED only'],
];

const use = (siding = 'off', trim = 'off', roof = 'off', door = 'off', shutter = 'off') => ({ siding, trim, roof, door, shutter });

export const DEFAULT_CATALOG = [
  { name: 'Slate Gray', hex: '#737985', use: use('all') },
  { name: 'Burnished Slate', hex: '#57534e', use: use('all', 'ned') },
  { name: 'Barn Red', hex: '#8b2f2a', use: use('all', 'off', 'off', 'all', 'all') },
  { name: 'Hunter Green', hex: '#355b3e', use: use('all', 'off', 'off', 'off', 'all') },
  { name: 'Navy', hex: '#2f3d55', use: use('all') },
  { name: 'Charcoal', hex: '#43474f', use: use('all') },
  { name: 'Clay', hex: '#cdbf9f', use: use('all', 'all') },
  { name: 'Tan', hex: '#b49d78', use: use('all') },
  { name: 'Sky Blue', hex: '#8ea9bf', use: use('all') },
  { name: 'White', hex: '#f4f4f2', use: use('all', 'all', 'off', 'all', 'all') },
  { name: 'Light Gray', hex: '#c6cad0', use: use('off', 'all') },
  { name: 'Black', hex: '#26292e', use: use('off', 'all', 'off', 'all') },
  { name: 'Shutter Black', hex: '#1d2025', use: use('off', 'off', 'off', 'off', 'all') },
  { name: 'Charcoal Shingle', hex: '#34373d', use: use('off', 'off', 'all') },
  { name: 'Onyx Black Shingle', hex: '#1f2124', use: use('off', 'off', 'all') },
  { name: 'Weathered Wood', hex: '#5d4c3d', use: use('off', 'off', 'all') },
  { name: 'Forest Green Shingle', hex: '#2f4a3a', use: use('off', 'off', 'all') },
  { name: 'Colonial Red Shingle', hex: '#7a2b26', use: use('off', 'off', 'all') },
  { name: 'Pewter', hex: '#6c7077', use: use('off', 'off', 'all') },
];

const endpoint = () => document.body.dataset.colorsUrl;
let catalog = clean(DEFAULT_CATALOG);
let source = 'built-in';

/** Tidy a list from storage or a file: valid hex, known parts, sensible names. */
export function clean(list) {
  if (!Array.isArray(list)) return [];
  const out = [];
  for (const c of list) {
    const hex = String(c?.hex || '').trim().toLowerCase();
    if (!/^#[0-9a-f]{6}$/.test(hex)) continue;
    const u = {};
    for (const [p] of PARTS) u[p] = ['all', 'ned'].includes(c?.use?.[p]) ? c.use[p] : 'off';
    out.push({ name: String(c.name || hex).trim().slice(0, 60) || hex, hex, use: u });
  }
  return out;
}

export async function loadCatalog() {
  catalog = clean(DEFAULT_CATALOG);
  source = 'built-in';
  const embedded = document.getElementById?.('designer-color-catalog');
  let shared;
  if (embedded) {
    // The designer can be public; its JSON snapshot avoids an authenticated API read.
    shared = JSON.parse(embedded.textContent);
  } else if (endpoint()) {
    const res = await fetch(endpoint(), { cache: 'no-store', headers: { Accept: 'application/json' } });
    if (!res.ok || res.redirected) throw new Error('Unable to load shared colors');
    shared = (await res.json()).colors;
  }
  if (Array.isArray(shared) && clean(shared).length) {
    catalog = clean(shared); source = 'shared catalog'; return;
  }
  try {
    const res = await fetch(new URL('./colors.json', import.meta.url), { cache: 'no-cache' });
    if (res.ok) {
      const list = clean(await res.json());
      if (list.length) { catalog = list; source = 'shared file'; }
    }
  } catch { /* no shared file: keep the built-in list */ }
}

export const getCatalog = () => catalog.map((c) => ({ ...c, use: { ...c.use } }));
export const catalogSource = () => source;

async function writeCatalog(method, list) {
  const url = endpoint();
  if (!url) throw new Error('Shared color storage is unavailable');
  const token = document.cookie.split('; ').find((c) => c.startsWith('csrftoken='));
  const csrf = token ? decodeURIComponent(token.slice('csrftoken='.length)) : '';
  const res = await fetch(url, {
    method,
    headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrf, Accept: 'application/json' },
    ...(list ? { body: JSON.stringify(list) } : {}),
  });
  if (!res.ok || res.redirected) throw new Error('Unable to save shared colors. Check your staff access and try again.');
}

export async function saveCatalog(list) {
  const next = clean(list);
  await writeCatalog('POST', next);
  catalog = next;
  const embedded = document.getElementById?.('designer-color-catalog');
  if (embedded) embedded.textContent = JSON.stringify(next);
  source = 'shared catalog';
}

export async function resetCatalog() {
  await writeCatalog('DELETE');
  const embedded = document.getElementById?.('designer-color-catalog');
  if (embedded) embedded.textContent = 'null';
  await loadCatalog();
}

/** Colours offered for a part at a trim level, as [name, hex] pairs. */
export function availableColors(part, trimLevel) {
  return catalog
    .filter((c) => c.use[part] === 'all' || (c.use[part] === 'ned' && trimLevel === 'newengland'))
    .map((c) => [c.name, c.hex]);
}

export function colorNameOf(hex) {
  const c = catalog.find((x) => x.hex === String(hex).toLowerCase());
  return c ? c.name : 'Custom';
}


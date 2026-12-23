// Designer settings: wall heights.
//
// Every style uses the standard wall height unless it has its own front/back heights here.
// Where the settings come from, in order:
//   1. edits saved in this browser with the Wall Height Settings window (localStorage)
//   2. a shared settings.json placed next to this file (download it from that window)
//   3. the built-in values below
import { STYLES } from './data.js';

const ft = (f, i = 0) => f + i / 12;

export const DEFAULT_SETTINGS = {
  wallDefault: ft(6, 6),          // Lantz 2026, p. 3
  garageMinWall: ft(7, 4),           // walls are raised to at least this when a garage door is added
  styleWalls: {
    'mini-barn': { front: ft(4), back: ft(4) },
    quaker: { front: ft(7), back: ft(6) },
    monterey: { front: ft(6, 6), back: ft(7, 9) },
    studio: { back: ft(6) },
    ...Object.fromEntries(STYLES.filter((s) => s.garage).map((s) => [s.id, { front: ft(7, 4), back: ft(7, 4) }])),
    'classic-garage': { front: ft(6, 4), back: ft(6, 4) }, // checked on a 12' wide one, December 2026
  },
};

const STORE = 'shed.settings.v1';
const MIN = 3, MAX = 14;
const okHeight = (v) => typeof v === 'number' && Number.isFinite(v) && v >= MIN && v <= MAX;

let settings = clean(DEFAULT_SETTINGS);
let source = 'built-in';

/** Tidy settings from storage or a file. Unknown styles and out-of-range heights are dropped. */
export function clean(s) {
  const out = {
    wallDefault: okHeight(s?.wallDefault) ? s.wallDefault : DEFAULT_SETTINGS.wallDefault,
    garageMinWall: okHeight(s?.garageMinWall) ? s.garageMinWall : DEFAULT_SETTINGS.garageMinWall,
    styleWalls: {},
  };
  for (const st of STYLES) {
    const w = s?.styleWalls?.[st.id];
    if (!w) continue;
    const entry = {};
    if (okHeight(w.front)) entry.front = w.front;
    if (okHeight(w.back)) entry.back = w.back;
    if (Object.keys(entry).length) out.styleWalls[st.id] = entry;
  }
  return out;
}

export async function loadSettings() {
  try {
    const saved = localStorage.getItem(STORE);
    if (saved) { settings = clean(JSON.parse(saved)); source = 'this browser'; return; }
  } catch { /* ignore broken storage */ }
  try {
    const res = await fetch(new URL('./settings.json', import.meta.url), { cache: 'no-cache' });
    if (res.ok) { settings = clean(await res.json()); source = 'shared file'; }
  } catch { /* no shared file: keep the built-in values */ }
}

export const getSettings = () => JSON.parse(JSON.stringify(settings));
export const settingsSource = () => source;

export function saveSettings(s) {
  settings = clean(s);
  localStorage.setItem(STORE, JSON.stringify(settings));
  source = 'this browser';
}

export async function resetSettings() {
  localStorage.removeItem(STORE);
  settings = clean(DEFAULT_SETTINGS);
  source = 'built-in';
  await loadSettings();
}

/** Front and back wall heights (feet) for a style; raised for a garage door when there is one. */
export function wallHeights(styleId, hasGarageDoor = false, width = 10) {
  const w = settings.styleWalls[styleId] || {};
  const defaults = DEFAULT_SETTINGS.styleWalls[styleId] || {};
  let front = w.front ?? defaults.front ?? settings.wallDefault;
  let back = w.back ?? defaults.back ?? settings.wallDefault;
  // Garage styles always have a garage door, so their own height already allows for it.
  if (hasGarageDoor && !STYLES.find((s) => s.id === styleId)?.garage) { front = Math.max(front, settings.garageMinWall); back = Math.max(back, settings.garageMinWall); }
  if (styleId === 'studio') front = back + width * (3 / 12);
  return { front, back };
}

/** 6.333 -> 6' 4" */
export function feetText(v) {
  let f = Math.floor(v + 1e-6);
  let i = Math.round((v - f) * 12);
  if (i === 12) { f += 1; i = 0; }
  return i ? `${f}' ${i}"` : `${f}'`;
}

export function wallText(h) {
  return Math.abs(h.front - h.back) < 1e-6 ? feetText(h.front) : `${feetText(h.front)} front / ${feetText(h.back)} back`;
}

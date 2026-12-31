// Line icons (24x24 grid, stroke = currentColor)
const s = (body, vb = '0 0 24 24') =>
  `<svg viewBox="${vb}" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${body}</svg>`;

export const ICONS = {
  menu: s('<path d="M3 5h18M3 12h18M3 19h18"/>'),
  close: s('<path d="M6 6l12 12M18 6L6 18"/>'),
  zoomIn: s('<circle cx="10.5" cy="10.5" r="7.5"/><path d="M21 21l-5.2-5.2M10.5 7v7M7 10.5h7"/>'),
  zoomOut: s('<circle cx="10.5" cy="10.5" r="7.5"/><path d="M21 21l-5.2-5.2M7 10.5h7"/>'),
  heart: s('<path d="M12 20.5s-8.5-5.1-8.5-11A4.8 4.8 0 0 1 12 6.6a4.8 4.8 0 0 1 8.5 2.9c0 5.9-8.5 11-8.5 11z"/>'),
  user: s('<circle cx="12" cy="7.5" r="4.5"/><path d="M4 21.5c0-4.4 3.6-7.5 8-7.5s8 3.1 8 7.5"/>'),
  help: s('<circle cx="12" cy="12" r="9.5"/><path d="M9.3 9.3a2.8 2.8 0 0 1 5.4 1c0 1.9-2.7 2.3-2.7 4"/><circle cx="12" cy="17.6" r=".6" fill="currentColor"/>'),
  share: s('<circle cx="18" cy="5.5" r="2.8"/><circle cx="6" cy="12" r="2.8"/><circle cx="18" cy="18.5" r="2.8"/><path d="M8.5 10.7l7-3.9M8.5 13.3l7 3.9"/>'),
  cube: s('<path d="M12 3.5l7 4v8l-7 4-7-4v-8z"/><path d="M5 7.5l7 4 7-4M12 11.5v8"/><path d="M2.5 6V3.5H5M19 3.5h2.5V6M21.5 18v2.5H19M5 20.5H2.5V18"/>'),
  camera: s('<path d="M3 8.5A1.5 1.5 0 0 1 4.5 7h2.8l1.7-2.5h6l1.7 2.5h2.8A1.5 1.5 0 0 1 21 8.5v10a1.5 1.5 0 0 1-1.5 1.5h-15A1.5 1.5 0 0 1 3 18.5z"/><circle cx="12" cy="13" r="3.8"/>'),
  layout: s('<rect x="3.5" y="3.5" width="17" height="17" rx="1.5"/><path d="M3.5 10h9V3.5M12.5 14v6.5"/>'),
  resetView: s('<path d="M4.5 12a7.5 7.5 0 1 0 2.2-5.3L4 9.4"/><path d="M4 4.5v4.9h4.9"/><circle cx="12" cy="12" r="1.3" fill="currentColor"/>'),
  image: s('<rect x="3.5" y="4" width="17" height="16" rx="1.5"/><circle cx="9" cy="9.5" r="1.8"/><path d="M3.5 17.5l5-5 4 4 3-3 5 5"/>'),
  rotL: s('<path d="M7.5 4.8L4.5 7.5l3.4 2.2"/><path d="M4.8 7.5H13a6.5 6.5 0 1 1-6.3 8.2" stroke-dasharray="2.4 2.6"/>'),
  rotR: s('<path d="M16.5 4.8l3 2.7-3.4 2.2"/><path d="M19.2 7.5H11a6.5 6.5 0 1 0 6.3 8.2" stroke-dasharray="2.4 2.6"/>'),
  undo: s('<path d="M8.5 7.5L4 11.5l4.5 4"/><path d="M4.5 11.5h10a5.5 5.5 0 0 1 5.5 5.5v.5"/>'),
  refresh: s('<path d="M19.5 12a7.5 7.5 0 1 1-2.2-5.3l2.2 2.2"/><path d="M20 4.5v4.6h-4.6"/>'),
  ruler: s('<path d="M3.5 4.5v15M20.5 4.5v15"/><path d="M3.5 12h17M6.5 9.5L3.5 12l3 2.5M17.5 9.5l3 2.5-3 2.5"/><path d="M9 4.5h6"/>'),
  slope: s('<path d="M2.5 9.5L21.5 20H2.5z"/><path d="M8 8.5V4.5h8v8"/>'),
  tree: s('<path d="M12 3l5 6.5h-2.6l4 5.5H5.6l4-5.5H7z"/><path d="M12 15v6M3.5 21h17"/>'),
  calendar: s('<rect x="3.5" y="5" width="17" height="15" rx="1.5"/><path d="M3.5 9.5h17M8 3v4M16 3v4"/>'),
  badge: s('<path d="M12 2.8l2.2 1.6 2.7-.1.9 2.6 2.2 1.6-.8 2.6.8 2.6-2.2 1.6-.9 2.6-2.7-.1L12 21.2l-2.2-1.6-2.7.1-.9-2.6-2.2-1.6.8-2.6-.8-2.6 2.2-1.6.9-2.6 2.7.1z"/><path d="M8.8 12.2l2.2 2.1 4.2-4.4"/>'),
  plus: s('<path d="M2 12h20M12 2v20"/>', '0 0 24 24'),
  minus: s('<path d="M1 12h22"/>', '0 0 24 24'),
  radioOn: '<svg viewBox="0 0 20 20" aria-hidden="true"><circle cx="10" cy="10" r="9" fill="none" stroke="#006a51" stroke-width="1.6"/><circle cx="10" cy="10" r="5.2" fill="#006a51"/></svg>',
  radioOff: '<svg viewBox="0 0 20 20" aria-hidden="true"><circle cx="10" cy="10" r="9" fill="none" stroke="#323b4bb3" stroke-width="1.6"/></svg>',
  checkOn: '<svg viewBox="0 0 20 20" aria-hidden="true"><rect x="1" y="1" width="18" height="18" rx="4" fill="#006a51" stroke="#006a51" stroke-width="1.6"/><path d="M5.5 10.3l3 2.9 6-6.2" fill="none" stroke="#fff" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>',
  checkOff: '<svg viewBox="0 0 20 20" aria-hidden="true"><rect x="1" y="1" width="18" height="18" rx="4" fill="none" stroke="#323b4bb3" stroke-width="1.6"/></svg>',
};

export function hydrateIcons(root = document) {
  root.querySelectorAll('[data-icon]').forEach((el) => {
    if (el.dataset.hydrated) return;
    const svg = ICONS[el.dataset.icon];
    if (svg) { el.insertAdjacentHTML('afterbegin', svg); el.dataset.hydrated = '1'; }
  });
}

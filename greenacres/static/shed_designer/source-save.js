// Save a Designer launch back to its CrossCut source shed (issue #615).
//
// A launch from CrossCut renders a signed source token into the page. The
// token is kept in this tab's sessionStorage so a reload keeps the binding,
// but it never goes into a URL: a shared link opened elsewhere can only make
// a copy (the Create in Wishlist / To Order actions).
//
// Issue #616: sheds past To Order offer Save layout, which saves door, window
// and floorplan item positions only. Floorplan items without a 3D model are
// edited in floorplan-items.js and sent with either save.
import { initFloorplanItems } from './floorplan-items.js';

// Captured at module load, before the Designer rewrites the URL hash.
const launchedFromLink = /#d=/.test(location.hash);
const KEY = 'designer.source';
const $ = (sel) => document.querySelector(sel);

function stored() {
  try { return JSON.parse(sessionStorage.getItem(KEY)); } catch { return null; }
}
function remember(binding) {
  try { sessionStorage.setItem(KEY, JSON.stringify(binding)); } catch { /* private mode */ }
}

/** The source this tab may update, or null. */
export function sourceBinding(state) {
  const el = $('#designer-source');
  const page = el ? JSON.parse(el.textContent) : null;
  if (page && !launchedFromLink) { remember(page); return page; }
  const saved = stored();
  const shedId = page?.shed_id ?? state?.sourceImport?.source?.shed_id;
  if (saved?.token && shedId != null && Number(saved.shed_id) === Number(shedId)) return saved;
  return null;
}

export function initSourceSave(getState) {
  const panel = $('#inventory-source');
  const binding = panel && sourceBinding(getState());
  if (!binding) return;
  const update = $('#source-update'), error = $('#source-error'), reload = $('#source-reload');
  const layout = $('#source-layout'), done = $('#source-done');
  const items = initFloorplanItems(binding, getState);
  const canLayout = !binding.can_update && !!binding.can_layout && !!binding.layout_url;
  const label = `${binding.serial || 'this shed'} (${binding.status_label})`;
  $('#source-summary').textContent = binding.can_update
    ? `Opened from ${label}. Update shed saves this design to that record.`
    : canLayout
      ? `Opened from ${label}. Save layout saves door, window and floorplan item positions only; any other save makes a copy, and this shed's design stays unchanged.`
      : `Opened from ${label}. Saving makes a copy; this shed stays unchanged.`;
  $('#source-copy-note').textContent = binding.can_update
    ? 'To keep the original, use Create in Wishlist or Create in To Order to save a copy.'
    : '';
  update.hidden = !binding.can_update;
  if (layout) layout.hidden = !canLayout;
  panel.hidden = false;

  const fail = (message, stale = false) => {
    error.textContent = message || 'The save could not be confirmed. Reload the shed before trying again.';
    error.hidden = false;
    if (done) done.hidden = true;
    reload.hidden = !stale;
    update.hidden = stale || !binding.can_update;
    update.disabled = false;
    if (layout) { layout.hidden = stale || !canLayout; layout.disabled = false; }
  };

  async function send(url, button) {
    if (button.disabled) return null;
    error.hidden = true;
    if (done) done.hidden = true;
    const problem = items.problem();
    if (problem) { fail(problem); return null; }
    button.disabled = true;
    const configuration = structuredClone(getState());
    delete configuration.sourceImport;
    try {
      const response = await fetch(url, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'X-CSRFToken': panel.querySelector('[name=csrfmiddlewaretoken]').value },
        body: JSON.stringify({ source_token: binding.token, configuration, floorplan_items: items.entries() }),
      });
      const result = await response.json();
      if (!response.ok) { fail(result.error, !!result.stale); return null; }
      binding.token = result.source_token;
      remember({ ...binding, token: result.source_token });
      return result;
    } catch {
      fail();
      return null;
    }
  }

  update.addEventListener('click', async () => {
    const result = await send(binding.update_url, update);
    if (result) window.location.assign(result.url);
  });

  layout?.addEventListener('click', async () => {
    const result = await send(binding.layout_url, layout);
    if (!result) return;
    items.replace(result.floorplan_items);
    binding.floorplan_items = result.floorplan_items;
    remember({ ...binding });
    layout.disabled = false;
    if (done) { done.textContent = result.message || 'Layout saved.'; done.hidden = false; }
  });

  reload.addEventListener('click', () => {
    if (!window.confirm('Reloading discards the changes in this tab. Continue?')) return;
    try { sessionStorage.removeItem(KEY); } catch { /* ignore */ }
    window.location.assign(`/inventory/sheds/${Number(binding.shed_id)}/designer/`);
  });
}

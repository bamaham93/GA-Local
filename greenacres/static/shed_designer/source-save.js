// Save a Designer launch back to its CrossCut source shed (issue #615).
//
// A launch from CrossCut renders a signed source token into the page. The
// token is kept in this tab's sessionStorage so a reload keeps the binding,
// but it never goes into a URL: a shared link opened elsewhere can only make
// a copy (the Create in Wishlist / To Order actions).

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
  const label = `${binding.serial || 'this shed'} (${binding.status_label})`;
  $('#source-summary').textContent = binding.can_update
    ? `Opened from ${label}. Update shed saves this design to that record.`
    : `Opened from ${label}. Saving makes a copy; this shed stays unchanged.`;
  $('#source-copy-note').textContent = binding.can_update
    ? 'To keep the original, use Create in Wishlist or Create in To Order to save a copy.'
    : '';
  update.hidden = !binding.can_update;
  panel.hidden = false;

  const fail = (message, stale = false) => {
    error.textContent = message || 'The update could not be confirmed. Reload the shed before trying again.';
    error.hidden = false;
    reload.hidden = !stale;
    update.hidden = stale || !binding.can_update;
    update.disabled = false;
  };

  update.addEventListener('click', async () => {
    if (update.disabled) return;
    error.hidden = true;
    update.disabled = true;
    const configuration = structuredClone(getState());
    delete configuration.sourceImport;
    try {
      const response = await fetch(binding.update_url, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'X-CSRFToken': panel.querySelector('[name=csrfmiddlewaretoken]').value },
        body: JSON.stringify({ source_token: binding.token, configuration }),
      });
      const result = await response.json();
      if (!response.ok) { fail(result.error, !!result.stale); return; }
      remember({ ...binding, token: result.source_token });
      window.location.assign(result.url);
    } catch {
      fail();
    }
  });

  reload.addEventListener('click', () => {
    if (!window.confirm('Reloading discards the changes in this tab. Continue?')) return;
    try { sessionStorage.removeItem(KEY); } catch { /* ignore */ }
    window.location.assign(`/inventory/sheds/${Number(binding.shed_id)}/designer/`);
  });
}

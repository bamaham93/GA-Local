// Staff-only delivery and site-prep prices for the current ZIP and shed size.
// Prices come from the CrossCut calculator; nothing is calculated here, and
// they are never added to the customer's design details or emails.

/** Returns a function that refreshes the panel when the ZIP, size or build-on-site choice changes. */
export function initDeliveryEstimate(getInputs) {
  const panel = document.querySelector('#delivery-estimate');
  if (!panel) return () => {};
  const results = panel.querySelector('[data-results]'), full = panel.querySelector('[data-full-calculator]');
  let current = null, timer = null, request = null;

  async function load(query, key) {
    request = new AbortController();
    try {
      const response = await fetch(`${panel.dataset.url}?${query}`, { cache: 'no-store', signal: request.signal });
      if (!response.ok || response.redirected) throw new Error('Unavailable');
      const html = await response.text();
      if (key === current) results.innerHTML = html;
    } catch {
      if (key !== current) return; // A newer choice replaced this one.
      current = null; // Let the next change retry.
      results.innerHTML = '<p class="desc">Prices could not be loaded. Open the full calculator instead.</p>';
    }
  }

  return () => {
    const { zip, width, length, buildOnSite } = getInputs();
    // Rates are stored by five-digit ZIP; the Designer also accepts ZIP+4.
    const query = new URLSearchParams({ zip: zip.slice(0, 5), width, length });
    full.href = `${full.dataset.base}?${query}`;
    if (buildOnSite) query.set('build_on_site', '1');
    const key = query.toString();
    if (key === current) return;
    current = key;
    clearTimeout(timer);
    request?.abort();
    results.innerHTML = zip ? '<p class="desc">Updating prices…</p>' : '<p class="desc">Enter the delivery ZIP code above to see prices.</p>';
    if (zip) timer = setTimeout(load, 250, query, key);
  };
}

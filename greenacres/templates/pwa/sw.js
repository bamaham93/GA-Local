{% autoescape off %}
// Service Worker for CrossCut PWA
// Version is bumped whenever the precache URL list changes so that all
// clients pick up the new assets on next activation.
const VERSION = '{{ cache_version }}';
const CACHE_NAME = `crosscut-v${VERSION}`;
const OFFLINE_URL = '/offline/';
const NETWORK_ONLY_PATH_PREFIXES = [
  '/webtools/email-test/',
  '/webtools/email-credentials/',
];

// ---------------------------------------------------------------------------
// Precache list
// Static asset URLs are injected by the Django view so they reflect the
// WhiteNoise content-hashed filenames for the current build.
// Bootstrap, HTMX and sortable are served from static/vendor/, in folders
// named for their version.
// ---------------------------------------------------------------------------
const PRECACHE_URLS = [
  '/',
  OFFLINE_URL,
  // Local app stylesheet (WhiteNoise content-hashed URL)
  '{{ css_url }}',
  // Icons needed for the installed app shell
  '{{ icon_192_url }}',
  '{{ icon_512_url }}',
  // Front-end libraries, so the app shell works offline.
{% for url in vendor_urls %}  '{{ url }}',
{% endfor %}];

// ---------------------------------------------------------------------------
// Install -- cache precache URLs
// ---------------------------------------------------------------------------
self.addEventListener('install', (event) => {
  event.waitUntil(
    caches.open(CACHE_NAME)
      .then((cache) => cache.addAll(PRECACHE_URLS))
      .then(() => self.skipWaiting())
      .catch((error) => {
        console.error('SW install: precache failed:', error);
        // Don't block install on a failed download; log and continue.
      })
  );
});

// ---------------------------------------------------------------------------
// Activate -- evict stale caches and claim all clients
// ---------------------------------------------------------------------------
self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys()
      .then((cacheNames) =>
        Promise.all(
          cacheNames
            .filter((name) => name !== CACHE_NAME)
            .map((name) => caches.delete(name))
        )
      )
      .then(() => self.clients.claim())
  );
});

// ---------------------------------------------------------------------------
// Fetch -- routing strategies
// ---------------------------------------------------------------------------
self.addEventListener('fetch', (event) => {
  // Only handle GET requests; let mutations pass through unmodified.
  if (event.request.method !== 'GET') return;

  const url = new URL(event.request.url);

  // Skip cross-origin requests; everything we cache is served by CrossCut.
  if (url.origin !== self.location.origin) return;

  // Skip sensitive paths -- always go to network; never serve stale auth data.
  const isSensitive =
    url.pathname.startsWith('/admin/') ||
    url.pathname.startsWith('/api/') ||
    url.pathname.includes('/auth/') ||
    NETWORK_ONLY_PATH_PREFIXES.some((path) => url.pathname.startsWith(path));
  if (isSensitive) return;

  event.respondWith(handleFetch(event.request));
});

async function handleFetch(request) {
  const url = new URL(request.url);

  // ----- Navigation requests (HTML pages) -- network-first -----
  const isNavigate =
    request.mode === 'navigate' ||
    (request.headers.get('accept') || '').includes('text/html');

  if (isNavigate) {
    try {
      const networkResponse = await fetch(request);
      if (networkResponse.ok) {
        const cache = await caches.open(CACHE_NAME);
        cache.put(request, networkResponse.clone());
      }
      return networkResponse;
    } catch (_err) {
      const cached = await caches.match(request);
      if (cached) return cached;
      // Return the dedicated offline page as a last resort.
      return caches.match(OFFLINE_URL);
    }
  }

  // ----- Our own scripts and styles -- network-first -----
  // Their URLs do not change between deploys, so a cached copy could be out
  // of date for good. `no-cache` makes the browser check its own copy too.
  if (url.pathname.startsWith('/static/') && !url.pathname.startsWith('/static/vendor/')) {
    try {
      const networkResponse = await fetch(request, { cache: 'no-cache' });
      if (networkResponse.ok) {
        const cache = await caches.open(CACHE_NAME);
        cache.put(request, networkResponse.clone());
      }
      return networkResponse;
    } catch (_err) {
      const cached = await caches.match(request);
      if (cached) return cached;
      return new Response('Asset unavailable offline', {
        status: 503,
        headers: { 'Content-Type': 'text/plain' },
      });
    }
  }

  // ----- Vendored libraries and icons -- cache-first, fall back to network -----
  const isStatic =
    url.pathname.startsWith('/static/') ||
    request.url.match(/\.(css|js|png|jpg|jpeg|gif|svg|ico|woff|woff2)$/);

  if (isStatic) {
    const cached = await caches.match(request);
    if (cached) return cached;
    try {
      const networkResponse = await fetch(request);
      if (networkResponse.ok) {
        const cache = await caches.open(CACHE_NAME);
        cache.put(request, networkResponse.clone());
      }
      return networkResponse;
    } catch (_err) {
      return new Response('Asset unavailable offline', {
        status: 503,
        headers: { 'Content-Type': 'text/plain' },
      });
    }
  }

  // ----- Everything else -- network only -----
  return fetch(request);
}
{% endautoescape %}

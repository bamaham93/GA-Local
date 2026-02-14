// Service Worker for CrossCut PWA
const VERSION = '1';
const CACHE_NAME = `crosscut-v${VERSION}`;
const urlsToCache = [
  '/',
];

// Install event - cache essential assets
self.addEventListener('install', (event) => {
  event.waitUntil(
    caches.open(CACHE_NAME)
      .then((cache) => {
        console.log('Opened cache');
        return cache.addAll(urlsToCache);
      })
      .then(() => {
        console.log('Cache installation complete');
        return self.skipWaiting();
      })
      .catch((error) => {
        console.error('Cache installation failed:', error);
        throw error;
      })
  );
});

// Activate event - clean up old caches
self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys()
      .then((cacheNames) => {
        return Promise.all(
          cacheNames.map((cacheName) => {
            if (cacheName !== CACHE_NAME) {
              console.log('Deleting old cache:', cacheName);
              return caches.delete(cacheName);
            }
          })
        );
      })
      .then(() => {
        console.log('Claiming clients');
        return self.clients.claim();
      })
  );
});

// Fetch event - serve from cache or network
self.addEventListener('fetch', (event) => {
  event.respondWith(
    (async () => {
      const { request } = event;
      
      // Network-first strategy for HTML pages
      const acceptHeader = request.headers.get('accept');
      if (request.mode === 'navigate' || 
          (acceptHeader && acceptHeader.includes('text/html'))) {
        try {
          const networkResponse = await fetch(request);
          // Cache successful responses, excluding sensitive paths
          const url = new URL(request.url);
          const isSensitive = url.pathname.startsWith('/admin/') || 
                             url.pathname.startsWith('/api/') ||
                             url.pathname.includes('/auth/');
          
          if (networkResponse && networkResponse.status === 200 && !isSensitive) {
            const cache = await caches.open(CACHE_NAME);
            cache.put(request, networkResponse.clone());
          }
          return networkResponse;
        } catch (error) {
          console.log('Network request failed, trying cache:', error);
          const cachedResponse = await caches.match(request);
          if (cachedResponse) {
            return cachedResponse;
          }
          // Return a basic offline page if available
          return caches.match('/');
        }
      }
      
      // Cache-first strategy for static assets
      const cachedResponse = await caches.match(request);
      if (cachedResponse) {
        return cachedResponse;
      }
      
      try {
        const networkResponse = await fetch(request);
        // Cache successful responses for static assets
        if (networkResponse && networkResponse.status === 200 && 
            (request.url.includes('/static/') || 
             request.url.match(/\.(css|js|png|jpg|jpeg|gif|svg|woff|woff2)$/))) {
          const cache = await caches.open(CACHE_NAME);
          cache.put(request, networkResponse.clone());
        }
        return networkResponse;
      } catch (error) {
        console.log('Network request failed for static asset:', error);
        return new Response('Network error', {
          status: 408,
          headers: { 'Content-Type': 'text/plain' }
        });
      }
    })()
  );
});

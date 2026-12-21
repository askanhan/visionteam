/* Vision Team service worker: offline shell + web push.
   Bump VERSION after every deploy so phones pick up the new files. */
const VERSION = '{{V}}';
const SHELL = ['./', 'index.html', 'js/api.js?v={{V}}', 'js/app.js?v={{V}}', 'vendor/alpine.min.js', 'css/app.css?v={{V}}',
  'fonts/nunito-latin-400-normal.woff2', 'fonts/nunito-latin-700-normal.woff2', 'fonts/nunito-latin-800-normal.woff2', 'fonts/playfair-display-latin-700-normal.woff2'];

self.addEventListener('install', e => { e.waitUntil(caches.open(VERSION).then(c => c.addAll(SHELL)).then(() => self.skipWaiting())); });
self.addEventListener('activate', e => {
  e.waitUntil(caches.keys().then(keys => Promise.all(keys.filter(k => k !== VERSION).map(k => caches.delete(k)))).then(() => self.clients.claim()));
});
self.addEventListener('fetch', e => {
  const url = new URL(e.request.url);
  const brandImg = /^\/api\/brand\/[a-z0-9-]+\.png$/.test(url.pathname);   // public logo/icons: fine to keep offline
  if (e.request.method !== 'GET' || url.origin !== location.origin || (url.pathname.startsWith('/api/') && !brandImg)) return; // never cache API / private data
  if (e.request.mode === 'navigate') {
    e.respondWith(fetch(e.request).catch(() => caches.match('index.html')));
    return;
  }
  // static files: cache first, refresh in background
  e.respondWith(caches.match(e.request).then(hit => {
    const net = fetch(e.request).then(r => { if (r.ok) { const copy = r.clone(); caches.open(VERSION).then(c => c.put(e.request, copy)); } return r; }).catch(() => hit);
    return hit || net;
  }));
});

/* Push: backend sends JSON {title, body, url, tag} */
self.addEventListener('push', e => {
  let d = {}; try { d = e.data ? e.data.json() : {}; } catch (x) { d = { body: e.data && e.data.text() }; }
  e.waitUntil(self.registration.showNotification(d.title || 'Vision Team', {
    body: d.body || '', tag: d.tag, renotify: !!d.tag, icon: '/api/brand/icon-192.png', badge: '/api/brand/favicon.png', data: { url: d.url || '/#agenda' }
  }));
});
self.addEventListener('notificationclick', e => {
  e.notification.close();
  const target = new URL((e.notification.data && e.notification.data.url) || '/', self.location.origin).href;
  e.waitUntil(self.clients.matchAll({ type: 'window', includeUncontrolled: true }).then(list => {
    for (const c of list) if (c.url.startsWith(self.location.origin)) { c.navigate(target); return c.focus(); }
    return self.clients.openWindow(target);
  }));
});

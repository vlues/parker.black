/* parker.black: keeps the clay pages fast on repeat visits.
   Static files (runtime, fonts, icons) come from cache and refresh in the background.
   Pages try the network first (so updates show), and fall back to the saved copy if the network is slow or offline.
   Everything else (admin, agents, the live server) is left alone. */
const V = 'pb-clay-1';
const CORE = ['/vendor/preact.module.js', '/fonts/Arcilla.woff2'];
const PAGES = /^\/(clay\/|text\/|connect\/|in\/|linkedin\/)?(index\.html)?$/;
const STATIC = /^\/(vendor\/|fonts\/|og\.jpg$|favicon|icon-|apple-touch-icon\.png$|site\.webmanifest$)/;

self.addEventListener('install', (e) => {
  e.waitUntil(caches.open(V).then((c) => c.addAll(CORE)).catch(() => {}).then(() => self.skipWaiting()));
});
self.addEventListener('activate', (e) => {
  e.waitUntil(caches.keys().then((ks) => Promise.all(ks.filter((k) => k.startsWith('pb-clay-') && k !== V).map((k) => caches.delete(k)))).then(() => self.clients.claim()));
});

const fresh = (c, req) => fetch(req).then((res) => { if (res && (res.ok || res.type === 'opaque')) c.put(req, res.clone()); return res; });

self.addEventListener('fetch', (e) => {
  const req = e.request;
  if (req.method !== 'GET') return;
  const u = new URL(req.url);
  if (u.origin === self.location.origin && STATIC.test(u.pathname)) {
    e.respondWith(caches.open(V).then((c) => c.match(req).then((hit) => { const net = fresh(c, req).catch(() => hit); if (hit) { e.waitUntil(net); return hit; } return net; })));
    return;
  }
  if (u.origin === self.location.origin && req.mode === 'navigate' && PAGES.test(u.pathname)) {
    e.respondWith(caches.open(V).then((c) => {
      const net = fresh(c, req);
      const slow = new Promise((ok) => setTimeout(ok, 2500));
      return Promise.race([net, slow]).then((res) => res || c.match(req, { ignoreSearch: true }).then((hit) => hit || net))
        .catch(() => c.match(req, { ignoreSearch: true }).then((hit) => hit || Response.error()));
    }));
    return;
  }
  if (u.hostname === 'fonts.googleapis.com' || u.hostname === 'fonts.gstatic.com') {
    e.respondWith(caches.open(V).then((c) => c.match(req).then((hit) => hit || fresh(c, req))));
  }
});

// Service worker: caches the app files (so it opens offline too) and shows notifications.
// On every load the files are requested from the network first; the cached copy is used only when there is no network. Data (/api) is not cached.
const CACHE = 'pano-4';
const SHELL = ['/', '/css/app.css', '/css/fonts.css', '/fonts/Barlow-400-latin-ext.woff2', '/fonts/Barlow-400-latin.woff2', '/fonts/Barlow-500-latin-ext.woff2', '/fonts/Barlow-500-latin.woff2', '/fonts/Barlow-600-latin-ext.woff2', '/fonts/Barlow-600-latin.woff2', '/fonts/Barlow-700-latin-ext.woff2', '/fonts/Barlow-700-latin.woff2', '/fonts/BarlowSemiCondensed-600-latin-ext.woff2', '/fonts/BarlowSemiCondensed-600-latin.woff2', '/fonts/BarlowSemiCondensed-700-latin-ext.woff2', '/fonts/BarlowSemiCondensed-700-latin.woff2', '/ikon-192.png', '/ikon.svg', '/js/api.js', '/js/app.js', '/js/bom.js', '/js/chat.js', '/js/dom.js', '/js/drawing-lists.js', '/js/drawing-store.js', '/js/drawing.js', '/js/history.js', '/js/i18n.js', '/js/notify.js', '/js/records.js', '/js/richtext.js', '/js/routing.js', '/js/status.js', '/js/symbols.js', '/js/xlsx.js', '/locales/de.json', '/locales/es.json', '/locales/fr.json', '/locales/tr.json', '/manifest.webmanifest'];
self.addEventListener('install', e => e.waitUntil(caches.open(CACHE).then(c => c.addAll(SHELL)).then(() => self.skipWaiting())));
self.addEventListener('activate', e => e.waitUntil(caches.keys().then(k => Promise.all(k.filter(x => x !== CACHE).map(x => caches.delete(x)))).then(() => self.clients.claim())));
self.addEventListener('fetch', e => {
  const u = new URL(e.request.url);
  if (e.request.method !== 'GET' || u.origin !== location.origin || /^\/(api|auth|ws)(\/|$)/.test(u.pathname)) return;
  e.respondWith(fetch(e.request).then(r => {
    if (r.ok) { const copy = r.clone(); caches.open(CACHE).then(c => c.put(u.pathname, copy)); }
    return r;
  }).catch(() => caches.match(e.request.mode === 'navigate' ? '/' : u.pathname).then(r => r || Response.error())));
});
self.addEventListener('push', e => {
  let d = {}; try { d = e.data.json(); } catch { /* empty notification */ }
  e.waitUntil(self.registration.showNotification(d.title || 'Loomboard', { body: d.body || '', tag: d.pid || 'pano', renotify: true, icon: '/ikon-192.png', badge: '/ikon-192.png', data: { pid: d.pid || '' } }));
});
self.addEventListener('notificationclick', e => {
  e.notification.close(); const pid = e.notification.data?.pid || '';
  e.waitUntil(self.clients.matchAll({ type: 'window', includeUncontrolled: true }).then(list => {
    const c = list[0]; if (c) { c.postMessage({ open: pid }); return c.focus(); }
    return self.clients.openWindow('/' + (pid ? '?p=' + encodeURIComponent(pid) : ''));
  }));
});

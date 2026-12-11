// Service worker: lets the site install as an app and keeps the icons available offline.
// Trading data is always loaded fresh from the server, never from the cache.
const CACHE = "gbpusd-v1";
const FILES = ["/icons/icon-192.png", "/icons/icon-512.png", "/manifest.webmanifest"];

self.addEventListener("install", e => {
  e.waitUntil(caches.open(CACHE).then(c => c.addAll(FILES)));
  self.skipWaiting();
});

self.addEventListener("activate", e => {
  e.waitUntil(caches.keys().then(keys => Promise.all(keys.filter(k => k !== CACHE).map(k => caches.delete(k)))));
  self.clients.claim();
});

self.addEventListener("fetch", e => {
  const url = new URL(e.request.url);
  if (e.request.method !== "GET" || url.origin !== location.origin) return;
  if (FILES.includes(url.pathname)) {
    e.respondWith(caches.match(e.request).then(r => r || fetch(e.request)));
    return;
  }
  if (e.request.mode === "navigate") {
    e.respondWith(fetch(e.request).catch(() => new Response(
      "<meta name=viewport content='width=device-width'><body style='background:#0f1419;color:#e6e9ec;font-family:sans-serif;padding:24px'>" +
      "<h2>You are offline</h2><p>Connect to the internet and reopen the app to see live signals.</p></body>",
      {headers: {"Content-Type": "text/html"}})));
  }
});

const cacheName = "growth-shell-v1";
const shell = ["/", "/style.css", "/app.js", "/icons.svg"];
self.addEventListener("install", e => e.waitUntil(
  caches.open(cacheName).then(cache => cache.addAll(shell)).then(()=>self.skipWaiting())
));
self.addEventListener("activate", e=>e.waitUntil(self.clients.claim()));
self.addEventListener("fetch", e => {
  const url = new URL(e.request.url);
  if (url.origin !== location.origin || !shell.includes(url.pathname)) return;
  e.respondWith(fetch(e.request).then(async response => {
    if (response.ok) await (await caches.open(cacheName)).put(url.pathname,response.clone());
    return response;
  }).catch(()=>caches.match(url.pathname)));
});

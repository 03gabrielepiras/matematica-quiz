const CACHE = "sgnl-v1";
const STATIC = ["/", "/styles.css", "/app.js", "/manifest.json"];

self.addEventListener("install", evt => {
  evt.waitUntil(
    caches.open(CACHE).then(c => c.addAll(STATIC)).then(() => self.skipWaiting())
  );
});

self.addEventListener("activate", evt => {
  evt.waitUntil(
    caches.keys().then(keys =>
      Promise.all(keys.filter(k => k !== CACHE).map(k => caches.delete(k)))
    ).then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", evt => {
  const url = new URL(evt.request.url);

  // API e WebSocket: sempre rete, mai cache
  if (url.pathname.startsWith("/api") || url.pathname.startsWith("/ws")) return;

  evt.respondWith(
    caches.match(evt.request).then(cached => {
      const network = fetch(evt.request).then(res => {
        if (res.ok) {
          const clone = res.clone();
          caches.open(CACHE).then(c => c.put(evt.request, clone));
        }
        return res;
      });
      return cached || network;
    })
  );
});

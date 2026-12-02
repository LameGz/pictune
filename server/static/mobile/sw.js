// The build inserts the exact local file list and release identifier.
const prefix = "PicTune-Pocket:" + self.registration.scope + ":";
const cacheName = prefix + __RELEASE__;
const files = __PRECACHE__;
self.addEventListener("install", (event) =>
  event.waitUntil(
    (async () => {
      const cache = await caches.open(cacheName);
      for (let i = 0; i < files.length; i += 4) {
        const urls = files.slice(i, i + 4).map((path) => path.split("/").map(encodeURIComponent).join("/"));
        await cache.addAll(urls.map((url) => new Request(url, { cache: "reload" })));
      }
      await self.skipWaiting();
    })(),
  ),
);
self.addEventListener("activate", (event) =>
  event.waitUntil(
    (async () => {
      for (const key of await caches.keys())
        if (key.startsWith(prefix) && key !== cacheName) await caches.delete(key);
      await self.clients.claim();
    })(),
  ),
);
self.addEventListener("fetch", (event) => {
  if (event.request.method !== "GET" || !event.request.url.startsWith(self.registration.scope)) return;
  event.respondWith(
    (async () => {
      const cache = await caches.open(cacheName);
      return (
        (await cache.match(event.request)) ||
        (event.request.mode === "navigate" && (await cache.match("index.html"))) ||
        fetch(event.request)
      );
    })(),
  );
});

"use strict";
importScripts("./sw-assets.js");
const prefix = "pictune:" + self.registration.scope + ":",
  cacheName = prefix + "composer-v4" + (self.pictuneExtraFiles.length ? "-gear" : "");
const core = [
  "./",
  "index.html",
  "studio.css",
  "studio.js",
  "workbench.js",
  "exif_frame.js",
  "composer/editor.js",
  "composer/render.js",
  "composer/looks.js",
  "composer/spread.js",
  "composer/Open-SCRL-LICENSE.txt",
  "composer/film.js",
  "composer/media.js",
  "composer/panels.js",
  "composer/tiff.js",
  "composer/editor.css",
  "composer/catalog.json",
  "np3_browser.js",
  "offline_engine.js",
  "offline_manifest.json",
  "manifest.json",
  "icon.svg",
  "icon-192.png",
  "icon-512.png",
];
self.addEventListener("install", (event) =>
  event.waitUntil(
    (async () => {
      const cache = await caches.open(cacheName);
      const res = await fetch("./offline_manifest.json", { cache: "reload" });
      if (!res.ok) throw Error("无法读取离线资源清单");
      const m = await res.json();
      const assets = [...m.film_luts, ...m.nikon_recipes, ...Object.values(m.styles)].map((a) => a.path);
      // Leave connections available for the first page and its backend health probe.
      const files = [...core, ...assets, ...Object.values(m.samples), ...m.credits, ...self.pictuneExtraFiles];
      for (let index = 0; index < files.length; index += 3) {
        await cache.addAll(
          files
            .slice(index, index + 3)
            .map((path) => new Request(new URL(path, self.registration.scope), { cache: "reload" })),
        );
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
self.addEventListener("message", (event) => {
  if (!event.ports[0] || !event.data?.health) return;
  event.waitUntil(
    (async () => {
      let ok = false;
      try {
        const url = new URL(event.data.health);
        if (url.pathname === "/api/health") {
          const res = await fetch(url, { cache: "no-store", signal: AbortSignal.timeout(1500) });
          ok = res.ok && (await res.json()).backend === "fast";
        }
      } catch {}
      event.ports[0].postMessage(ok);
    })(),
  );
});
self.addEventListener("fetch", (event) => {
  const req = event.request,
    url = new URL(req.url);
  if (
    req.method !== "GET" ||
    url.pathname.startsWith("/api/") ||
    !url.href.startsWith(self.registration.scope)
  )
    return;
  event.respondWith(
    (async () => {
      const cache = await caches.open(cacheName);
      const hit = await cache.match(req, { ignoreSearch: true });
      if (hit) return hit;
      try {
        return await fetch(req);
      } catch (e) {
        if (req.mode === "navigate")
          return (await cache.match(new URL("index.html", self.registration.scope))) || Response.error();
        throw e;
      }
    })(),
  );
});

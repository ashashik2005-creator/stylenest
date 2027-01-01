/* StyleNest Service Worker - Cosmic Violet Obsidian v145 */
const CACHE_NAME = "stylenest-v145";
const STATIC_ASSETS = [
  "/offline",
  "/static/css/theme.css",
  "/static/css/app.css",
  "/static/js/theme.js",
  "/static/js/app.js",
  "/static/js/motion.js",
  "/static/js/app_cosmic.js",
  "/static/js/voice_assistant.js",
  "/static/js/landing_motion.js",
  "/static/js/planner.js",
  "/static/js/studio.js",
  "/static/js/upload.js",
  "/static/img/logo.svg",
  "/static/img/icon-192.png"
];

self.addEventListener("install", (event) => {
  event.waitUntil(caches.open(CACHE_NAME).then((cache) => cache.addAll(STATIC_ASSETS)));
  self.skipWaiting();
});

self.addEventListener("activate", (event) => {
  event.waitUntil(caches.keys().then((keys) => Promise.all(keys.filter((k) => k !== CACHE_NAME).map((k) => caches.delete(k)))));
  self.clients.claim();
});

self.addEventListener("fetch", (event) => {
  const { request } = event;
  if (request.method !== "GET") return;
  const url = new URL(request.url);
  if (url.origin !== self.location.origin) return;
  if (request.mode === "navigate") {
    event.respondWith(fetch(request).catch(() => caches.match("/offline")));
    return;
  }
  if (url.pathname.startsWith("/static/")) {
    event.respondWith(
      caches.open(CACHE_NAME).then((cache) =>
        cache.match(request).then((cached) => {
          const networkFetch = fetch(request)
            .then((response) => {
              if (response && response.status === 200) cache.put(request, response.clone());
              return response;
            })
            .catch(() => cached);
          return cached || networkFetch;
        })
      )
    );
  }
});

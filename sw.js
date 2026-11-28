// AgentOrb service worker — network-only pass-through.
// Exists so the site is installable as a PWA. It deliberately caches
// nothing: mint windows, prices and contract state must always be live.
self.addEventListener("install", (event) => {
  self.skipWaiting();
});
self.addEventListener("activate", (event) => {
  event.waitUntil(self.clients.claim());
});
self.addEventListener("fetch", (event) => {
  event.respondWith(fetch(event.request));
});

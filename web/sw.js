// Retirement worker for devices which installed the old offline cache.
// New pages never register this worker, and it intercepts no network requests.
self.addEventListener("install", event => {
  event.waitUntil(self.skipWaiting());
});
self.addEventListener("activate", event => {
  event.waitUntil((async () => {
    const keys = await caches.keys();
    await Promise.all(keys.filter(key => key.startsWith("palmverify-phone-")).map(key => caches.delete(key)));
    await self.registration.unregister();
  })());
});

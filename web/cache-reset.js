// Retire the previous phone cache while keeping the home-screen manifest.
(async () => {
  if (!("serviceWorker" in navigator)) return;
  try {
    const owned = script => script && new URL(script.scriptURL).pathname === "/sw.js";
    const registrations = await navigator.serviceWorker.getRegistrations();
    const controlled = owned(navigator.serviceWorker.controller);
    await Promise.all(registrations.filter(registration =>
      [registration.active, registration.waiting, registration.installing].some(owned),
    ).map(registration => registration.unregister()));
    if ("caches" in window) {
      const keys = await caches.keys();
      await Promise.all(keys.filter(key => key.startsWith("palmverify-phone-")).map(key => caches.delete(key)));
    }
    const marker = "palmverify-cache-retired-v2";
    if (controlled && !sessionStorage.getItem(marker)) {
      sessionStorage.setItem(marker, "1"); location.reload();
    }
  } catch {
    // Browsers which restrict storage can still run the scanner over the network.
  }
})();

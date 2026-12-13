/* Service Worker：网络优先 + 离线回退缓存
   注意：采用 network-first（而非 cache-first），确保迭代发布的新前端能立即生效；
   仅在请求失败（离线）时才回退到缓存副本。*/
const CACHE = "fx-v13";
const ASSETS = [
  "/",
  "/css/app.css?v=20261128-2",
  "/js/app.js?v=20261129-3",
  "/vendor/echarts.min.js",
  "/manifest.json",
  "/favicon.svg",
];

self.addEventListener("install", (e) => {
  e.waitUntil(caches.open(CACHE).then((c) => c.addAll(ASSETS)));
  self.skipWaiting();
});

self.addEventListener("activate", (e) => {
  e.waitUntil(
    caches.keys().then((ks) => Promise.all(ks.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
  );
  self.clients.claim();
});

self.addEventListener("fetch", (e) => {
  const req = e.request;
  if (req.method !== "GET") return;
  const url = new URL(req.url);
  if (url.origin !== location.origin) return;
  if (url.pathname.startsWith("/api/")) return;

  // 统一网络优先：先尝试真实请求，失败（离线）时回退缓存
  e.respondWith(
    fetch(req)
      .then((r) => {
        const cp = r.clone();
        caches.open(CACHE).then((c) => c.put(req, cp));
        return r;
      })
      .catch(() => caches.match(req))
  );
});

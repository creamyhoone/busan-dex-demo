// 앱 틀을 기기에 저장해 두고, 인터넷이 끊겨도 마지막으로 받은 화면으로 열리게 한다.
const CACHE = 'busan-dex-v3';
const SHELL = ['./', 'index.html', 'data/real.js', 'data/map.js', 'manifest.webmanifest', 'icon.svg', 'icon-192.png'];
self.addEventListener('install', (e) => { e.waitUntil(caches.open(CACHE).then(c => c.addAll(SHELL)).then(() => self.skipWaiting())); });
self.addEventListener('activate', (e) => { e.waitUntil(caches.keys().then(ks => Promise.all(ks.filter(k => k !== CACHE).map(k => caches.delete(k)))).then(() => self.clients.claim())); });
// 화면 파일은 네트워크 먼저(새 버전 반영), 안 되면 저장본. 혼잡도 API는 건드리지 않는다.
self.addEventListener('fetch', (e) => {
  const url = new URL(e.request.url);
  if (e.request.method !== 'GET' || url.origin !== location.origin || url.pathname.includes('/api/')) return;
  e.respondWith(fetch(e.request).then(r => { const copy = r.clone(); caches.open(CACHE).then(c => c.put(e.request, copy)); return r; }).catch(() => caches.match(e.request)));
});

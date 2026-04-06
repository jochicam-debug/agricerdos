/* AgriCerdos — Service Worker: solo assets bajo /static/ (cache-first). */
/* No intercepta HTML ni rutas Flask; prioridad: datos siempre de red salvo CSS/JS/img/fuentes locales. */

const CACHE_VERSION = 'agricerdos-static-v1';
const STATIC_PATH_PREFIX = '/static/';

const STATIC_EXT = /\.(?:css|js|mjs|png|jpe?g|webp|gif|svg|ico|woff2?|ttf|eot|map)$/i;

self.addEventListener('install', function (event) {
  self.skipWaiting();
});

self.addEventListener('activate', function (event) {
  event.waitUntil(
    caches
      .keys()
      .then(function (keys) {
        return Promise.all(
          keys
            .filter(function (k) {
              return k.startsWith('agricerdos-static-') && k !== CACHE_VERSION;
            })
            .map(function (k) {
              return caches.delete(k);
            })
        );
      })
      .then(function () {
        return self.clients.claim();
      })
  );
});

function isOurStaticAsset(url) {
  if (url.origin !== self.location.origin) return false;
  var path = url.pathname;
  if (path.indexOf(STATIC_PATH_PREFIX) !== 0) return false;
  return STATIC_EXT.test(path);
}

self.addEventListener('fetch', function (event) {
  if (event.request.method !== 'GET') return;

  var url;
  try {
    url = new URL(event.request.url);
  } catch (e) {
    return;
  }

  if (!isOurStaticAsset(url)) return;

  event.respondWith(
    caches.open(CACHE_VERSION).then(function (cache) {
      return cache.match(event.request).then(function (cached) {
        if (cached) return cached;
        return fetch(event.request).then(function (response) {
          if (response && response.ok && response.type === 'basic') {
            try {
              cache.put(event.request, response.clone());
            } catch (e) {}
          }
          return response;
        });
      });
    })
  );
});


const CACHE_NAME = 'SoftStream_ADP+';
const OFFLINE_URL = '/offline';


const PRECACHE_URLS = [
  '/',
  '/static/css/custom.css',
  '/static/js/main.js',
  '/offline'
];


self.addEventListener('install', event => {
  console.log('[Service Worker] Установка...');

  event.waitUntil(
    caches.open(CACHE_NAME)
      .then(cache => {
        console.log('[ADP+ | Service Worker] Кэширование файлов...');
        return cache.addAll(PRECACHE_URLS);
      })
      .then(() => {
        console.log('[ADP+ | Service Worker] Установка завершена');
        return self.skipWaiting();
      })
      .catch(error => {
        console.error('[ADP+ | Service Worker] Ошибка установки:', error);
      })
  );
});

self.addEventListener('activate', event => {
  console.log('[ADP+ | Service Worker] Активация...');
  event.waitUntil(
    caches.keys().then(cacheNames => {
      return Promise.all(
        cacheNames.map(cacheName => {
          if (cacheName !== CACHE_NAME) {
            console.log('[ADP+ | Service Worker] Удаление старого кэша:', cacheName);
            return caches.delete(cacheName);
          }
        })
      );
    }).then(() => {
      console.log('[ADP+ | Service Worker] Активация завершена');
      return self.clients.claim();
    })
  );
});


self.addEventListener('fetch', event => {

  if (event.request.method !== 'GET' ||
      event.request.url.startsWith('chrome-extension://')) {
    return;
  }

  event.respondWith(
    fetch(event.request)
      .then(response => {
        const responseClone = response.clone();
        if (response.status === 200) {
          caches.open(CACHE_NAME).then(cache => {
            cache.put(event.request, responseClone);
          });
        }

        return response;
      })
      .catch(error => {
        console.log('[ADP+ | Service Worker] Офлайн режим, поиск в кэше:', event.request.url);


        return caches.match(event.request)
          .then(cachedResponse => {
            if (cachedResponse) {
              return cachedResponse;
            }


            if (event.request.headers.get('accept').includes('text/html')) {
              return caches.match(OFFLINE_URL)
                .then(offlineResponse => {
                  if (offlineResponse) {
                    return offlineResponse;
                  }


                  return new Response(
                    '<h1>Нет соединения</h1><p>Проверьте ваше интернет-соединение</p>',
                    {
                      headers: { 'Content-Type': 'text/html' }
                    }
                  );
                });
            }

            return new Response('Офлайн режим', {
              status: 503,
              statusText: 'Нет соединения'
            });
          });
      })
  );
});


self.addEventListener('sync', event => {
  if (event.tag === 'sync-data') {
    event.waitUntil(syncData());
  }
});

async function syncData() {
  console.log('[ADP+ | Service Worker] Синхронизация данных...');
    console.log('[ADP+ | Service Worker] Синхронизация данных - ERR');

}
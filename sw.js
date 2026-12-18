/* Офлайн-режим кассы.
   Приложение кладётся в кэш при установке и дальше открывается без интернета.
   ВАЖНО: при каждом обновлении кассы менять номер версии ниже,
   иначе на планшете останется старая копия. */

var CACHE = 'kassa-v48';

var FILES = [
  './',
  './index.html',
  './manifest.webmanifest',
  './icon-192.png',
  './icon-512.png',
  './icon-maskable.png',
  './apple-touch-icon.png',
  './lib/jsQR.js',
  './dishes/plov.jpg',
  './dishes/kazan.jpg',
  './dishes/manti.jpg',
  './dishes/kotleta.jpg',
  './dishes/chahohbili.jpg',
  './dishes/shurpa.jpg',
  './dishes/mastava.jpg',
  './dishes/lentil.jpg',
  './dishes/salat.jpg',
  './dishes/olivie.jpg',
  './dishes/lepeshka.jpg',
  './dishes/tea.jpg',
  './dishes/kefir.jpg',
  './dishes/water.jpg',
  './dishes/kurutob.jpg',
  './dishes/kurutob-meat.jpg'
];

self.addEventListener('install', function (e) {
  e.waitUntil(
    caches.open(CACHE)
      .then(function (c) { return c.addAll(FILES); })
      .then(function () { return self.skipWaiting(); })
  );
});

self.addEventListener('activate', function (e) {
  e.waitUntil(
    caches.keys().then(function (keys) {
      return Promise.all(keys.map(function (k) {
        if (k !== CACHE) return caches.delete(k);
      }));
    }).then(function () { return self.clients.claim(); })
  );
});

self.addEventListener('fetch', function (e) {
  if (e.request.method !== 'GET') return;
  // Чужие адреса (сервер заказов) не трогаем совсем. Иначе при обрыве связи
  // сюда возвращалась бы закэшированная страница вместо ответа сервера,
  // а очередь заказов оседала бы в кэше и всплывала уже закрытой.
  if (new URL(e.request.url).origin !== self.location.origin) return;
  // сеть в приоритете, чтобы обновления доезжали; нет сети — отдаём из кэша
  var fresh = e.request.mode === 'navigate' || /\.(html|js|webmanifest)$/.test(new URL(e.request.url).pathname);
  e.respondWith(
    fetch(fresh ? new Request(e.request, { cache: 'reload' }) : e.request).then(function (r) {
      var copy = r.clone();
      caches.open(CACHE).then(function (c) { c.put(e.request, copy); });
      return r;
    }).catch(function () {
      return caches.match(e.request).then(function (r) {
        return r || caches.match('./index.html');
      });
    })
  );
});

// Оповещение о заказе гостя (17.12.2026): присылает сервер plov.sledopyt.uz.
self.addEventListener('push', function (e) {
  var d = {};
  try { d = e.data ? e.data.json() : {}; } catch (x) { d = { body: e.data ? e.data.text() : '' }; }
  e.waitUntil(self.registration.showNotification(d.title || '🔔 Заказ гостя', {
    body: d.body || '', tag: d.tag || 'guest', renotify: true,
    silent: false, vibrate: [200, 100, 200, 100, 200],   // звук и вибрация — по настройкам телефона
    icon: './icon-192.png', badge: './icon-192.png'
  }));
});

// нажали на оповещение — открыть кассу (или вывести уже открытую)
self.addEventListener('notificationclick', function (e) {
  e.notification.close();
  e.waitUntil(self.clients.matchAll({ type: 'window', includeUncontrolled: true }).then(function (list) {
    for (var i = 0; i < list.length; i++) if ('focus' in list[i]) return list[i].focus();
    return self.clients.openWindow('./');
  }));
});

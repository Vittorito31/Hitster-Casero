'use strict';

// Primero la red, para que las canciones nuevas aparezcan al momento. La copia
// guardada solo se usa sin conexión. El audio nunca se guarda.
const CACHE = 'reproductor-1';
const ARCHIVOS = ['./', 'estilo.css', 'app.js', 'datos.json', 'manifest.webmanifest', 'iconos/icono-192.png', 'iconos/icono-512.png'];

self.addEventListener('install', (e) => {
  e.waitUntil(caches.open(CACHE).then((c) => c.addAll(ARCHIVOS)).then(() => self.skipWaiting()));
});

self.addEventListener('activate', (e) => {
  e.waitUntil(
    caches.keys()
      .then((claves) => Promise.all(claves.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
      .then(() => self.clients.claim()),
  );
});

self.addEventListener('fetch', (e) => {
  const url = new URL(e.request.url);
  if (e.request.method !== 'GET' || url.origin !== self.location.origin) return;
  e.respondWith((async () => {
    const cache = await caches.open(CACHE);
    const clave = url.origin + url.pathname;
    try {
      const respuesta = await fetch(e.request);
      if (respuesta.ok) e.waitUntil(cache.put(clave, respuesta.clone()));
      return respuesta;
    } catch (error) {
      const guardada = await cache.match(clave);
      if (guardada) return guardada;
      throw error;
    }
  })());
});

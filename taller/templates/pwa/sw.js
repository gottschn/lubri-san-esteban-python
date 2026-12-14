{% load static %}// Service worker de la app (PWA). Se sirve desde /sw.js para poder controlar todo el sitio.
//
// Qué guarda en el celular y qué NO:
//  - SÍ: el logo, los íconos y la página "Sin conexión" (cosas que no cambian ni son privadas).
//  - NO: ninguna pantalla con datos (clientes, deudas, ventas). Esas se piden siempre al servidor,
//    para que nunca se vea un saldo viejo ni queden datos del negocio guardados en el teléfono.
// Si no hay internet, en vez del error del navegador se muestra la página "Sin conexión".
const VERSION = "san-esteban-v2";
const ARCHIVOS = [
  "{% url 'offline' %}",
  "{% static 'taller/logo.svg' %}",
  "{% static 'taller/icono-192.png' %}",
  "{% static 'taller/icono-512.png' %}",
  // Estilos y fuentes (iguales para todos, sin datos): así "Sin conexión" se ve bien.
  "{% static 'taller/vendor/bootstrap/bootstrap.min.css' %}",
  "{% static 'taller/vendor/fuentes/fuentes.css' %}",
];

self.addEventListener("install", (evento) => {
  evento.waitUntil(caches.open(VERSION).then((cache) => cache.addAll(ARCHIVOS)));
  self.skipWaiting();
});

self.addEventListener("activate", (evento) => {
  // Borra los cachés de versiones anteriores de la app.
  evento.waitUntil(caches.keys().then((claves) =>
    Promise.all(claves.filter((c) => c !== VERSION).map((c) => caches.delete(c)))));
  self.clients.claim();
});

self.addEventListener("fetch", (evento) => {
  const pedido = evento.request;
  if (pedido.method !== "GET") return;  // formularios: siempre al servidor
  if (pedido.mode === "navigate") {
    evento.respondWith(fetch(pedido).catch(() => caches.match("{% url 'offline' %}")));
    return;
  }
  const url = new URL(pedido.url);
  if (url.origin === location.origin && url.pathname.startsWith("{% get_static_prefix %}")) {
    evento.respondWith(caches.match(pedido).then((guardado) => guardado || fetch(pedido)));
  }
});

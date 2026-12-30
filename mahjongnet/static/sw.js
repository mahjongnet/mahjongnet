"use strict";
/* Lets a table's page, the lists of patterns and the calculator open without a connection, and says so on others. Browsers only allow this over HTTPS, and on localhost. */
const CACHE = "mahjongnet-1", TABLE = /^\/(tournament\/\d+\/round\/\d+\/table\/\d+|play\/[a-z0-9]{10}|patterns\/[a-z0-9-]+|tools\/calculator\/[a-z0-9-]+)$/;
self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", event => event.waitUntil((async () => {
  for (const name of await caches.keys()) if (name !== CACHE) await caches.delete(name);
  await self.clients.claim();
})()));
async function page(request, path) {
  const cache = await caches.open(CACHE);
  try {
    const response = await fetch(request);
    if (response.ok && !response.redirected) await cache.put(path, response.clone());
    return response;
  } catch (error) {
    const kept = await cache.match(path);
    if (kept) return kept;
    throw error;
  }
}
async function other(request) {
  try { return await fetch(request); } catch (error) {
    const kept = await (await caches.open(CACHE)).match("/offline");
    if (kept) return kept;
    throw error;
  }
}
async function file(request) {                       // its address changes when it does
  const cache = await caches.open(CACHE), kept = await cache.match(request);
  if (kept) return kept;
  const response = await fetch(request);
  if (response.ok) await cache.put(request, response.clone());
  return response;
}
self.addEventListener("fetch", event => {
  const {request} = event, url = new URL(request.url);
  if (request.method !== "GET" || url.origin !== location.origin) return;
  if (request.mode === "navigate" && TABLE.test(url.pathname)) event.respondWith(page(request, url.pathname));
  else if (request.mode === "navigate") event.respondWith(other(request));
  else if (url.pathname.startsWith("/static/")) event.respondWith(file(request));
});
/* Notifications: see push.py. Browsers want each one shown. */
self.addEventListener("push", event => {
  let what = {};
  try { what = event.data.json(); } catch { /* nothing that can be read */ }
  event.waitUntil(self.registration.showNotification(what.title || "MahjongNet", {body: what.text || "", tag: what.tag || "", renotify: !!what.tag, icon: "/static/icon-192.png", badge: "/static/badge.png", data: {path: what.path || "/"}}));
});
self.addEventListener("notificationclick", event => {
  event.notification.close();
  const url = new URL(event.notification.data?.path || "/", location.origin);
  event.waitUntil((async () => {
    if (url.origin !== location.origin) return;
    for (const client of await self.clients.matchAll({type: "window", includeUncontrolled: true})) {
      try { await client.focus(); return await client.navigate(url.href); } catch { /* another one, or a new window */ }
    }
    await self.clients.openWindow(url.href);
  })());
});

"use strict";
/* Turns notifications on and off for this browser: see push.py. */
const Notify = {
  el: null,
  show(what) { for (const el of Notify.el.querySelectorAll("[data-when]")) el.hidden = el.dataset.when !== what; },
  bytes(text) { return Uint8Array.from(atob(text.replace(/-/g, "+").replace(/_/g, "/")), c => c.charCodeAt(0)); },
  text(buffer) { return btoa(String.fromCharCode(...new Uint8Array(buffer))).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, ""); },
  async send(path, body) {
    const response = await fetch(path, {method: "POST", headers: {"Content-Type": "application/json", "X-MahjongNet": "1"}, body: JSON.stringify(body), signal: Site.timeout(20000)});
    if (!response.ok) throw new Error(response.status);
  },
  async registration() {
    await navigator.serviceWorker.register("/sw.js");
    return navigator.serviceWorker.ready;
  },
  async look() {
    if (!window.isSecureContext || !navigator.serviceWorker || !window.PushManager || !window.Notification) {
      const apple = /iPhone|iPad|iPod/.test(navigator.userAgent) || navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1;
      return Notify.show(apple && !matchMedia("(display-mode: standalone)").matches ? "install" : "never");
    }
    if (Notification.permission === "denied") return Notify.show("denied");
    const has = Notification.permission === "granted" && await (await Notify.registration()).pushManager.getSubscription();
    Notify.show(has && Notify.el.dataset.known ? "on" : "off");
  },
  async on() {
    if (await Notification.requestPermission() !== "granted") return Notify.look();
    const {pushManager} = await Notify.registration();
    await (await pushManager.getSubscription())?.unsubscribe();       // it may be for a key that the server had before
    const made = await pushManager.subscribe({userVisibleOnly: true, applicationServerKey: Notify.bytes(Notify.el.dataset.key)});
    await Notify.send("/settings/notifications/on", {address: made.endpoint, key: Notify.text(made.getKey("p256dh")), auth: Notify.text(made.getKey("auth")), offset: -new Date().getTimezoneOffset()});
    Notify.el.dataset.known = "1";
    Notify.show("on");
  },
  async off() {
    await Notify.send("/settings/notifications/off", {});
    await (await (await Notify.registration()).pushManager.getSubscription())?.unsubscribe();
    Notify.el.dataset.known = "";
    Notify.show("off");
  },
};
document.addEventListener("DOMContentLoaded", () => {
  Notify.el = document.querySelector("[data-key]");
  const bad = Notify.el.querySelector("[data-bad]"), sent = Notify.el.querySelector("[data-sent]");
  const does = (name, work) => Notify.el.querySelector(`[data-${name}]`).addEventListener("click", async event => {
    const button = event.currentTarget;
    bad.hidden = sent.hidden = button.disabled = true;
    try { await work(); } catch { bad.hidden = false; }
    button.disabled = false;
  });
  does("turn-on", Notify.on);
  does("turn-off", Notify.off);
  does("test", async () => { await Notify.send("/settings/notifications/test", {}); sent.hidden = false; });
  Notify.look().catch(() => Notify.show("never"));
});

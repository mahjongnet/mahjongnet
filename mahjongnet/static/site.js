"use strict";
/* Pages that update by themselves, times in the reader's own time zone, and opening a table without a connection. */
const Site = {
  times() {
    const {lang} = document.documentElement;
    for (const el of document.querySelectorAll("time[datetime]"))
      el.textContent = "day" in el.dataset ? new Date(el.dateTime).toLocaleDateString(lang === "en" ? "en-GB" : lang, {dateStyle: "long"})
        : new Date(el.dateTime).toLocaleTimeString(lang, {hour: "2-digit", minute: "2-digit"});
  },
  busy(el) {
    const at = document.activeElement;
    return el.querySelector("details[open], input:checked") || (el.contains(at) && at.matches("input, select, textarea, button"));
  },
  /* Whether the server could be reached. `force`: also change what somebody is using. */
  async refresh(force = false) {
    const parts = [...document.querySelectorAll("[data-live]")];
    const stamped = document.querySelector("[data-stamp]");
    if (!stamped) return true;
    let response;
    try {
      response = await fetch(location.pathname, {headers: {"X-Live": force ? "all" : stamped.dataset.stamp}, signal: Site.timeout(15000)});
      if (response.status === 304 || !response.ok) return response.status < 500;
      const page = new DOMParser().parseFromString(await response.text(), "text/html");
      if (!force && parts.some(Site.busy)) return true;                // the stamp stays old, so it's tried again
      for (const part of parts) {
        const now = page.querySelector(`[data-live="${part.dataset.live}"]`);
        if (now) part.replaceWith(document.adoptNode(now));
      }
    } catch { return false; }
    Site.times();
    document.dispatchEvent(new Event("refreshed"));
    return true;
  },
  timeout(ms) {
    const stop = new AbortController();
    setTimeout(() => stop.abort(), ms);
    return stop.signal;
  },
  async wait() {
    try {
      const response = await fetch(location.pathname, {signal: Site.timeout(15000)});
      if (response.ok && response.redirected) location.href = response.url;
    } catch { /* later */ }
  },
};
/* A short name for an address, made from another field until somebody writes their own. */
function suggest(field) {
  const from = field.form.elements[field.dataset.suggest];
  let own = field.value !== "";
  field.addEventListener("input", () => { own = field.value !== ""; });
  from.addEventListener("input", () => {
    if (!own) field.value = from.value.normalize("NFD").toLowerCase().replace(/[\u0300-\u036f]/g, "").replace(/[^a-z0-9]+/g, "_").slice(0, 32).replace(/^_+|_+$/g, "");
  });
}
/* Shows what the chosen ruleset has, and picks its defaults, which come first. */
function ruleset(form) {
  let before = form.querySelector('input[name="ruleset"]:checked')?.value;
  for (const option of form.querySelectorAll('input[name="ruleset"]')) option.addEventListener("change", () => {
    for (const input of form.querySelectorAll("[data-usual]")) {
      const usual = JSON.parse(input.dataset.usual);
      if (input.value === usual[before]) input.value = usual[option.value];                               // unless somebody wrote their own
    }
    before = option.value;
    const found = new Set();
    for (const el of form.querySelectorAll("[data-only]")) el.hidden = !el.dataset.only.split(" ").includes(option.value);
    for (const input of form.querySelectorAll("label[data-only]:not([hidden]) input")) {
      if (!found.has(input.name)) input.checked = true;
      found.add(input.name);
    }
  });
}
/* A button that copies an address. */
async function copy(button) {
  const says = button.querySelector(".says"), before = button.dataset.before ||= says.textContent;
  try {
    await navigator.clipboard.writeText(button.dataset.copy);
  } catch {                                                          // without HTTPS, or if it isn't allowed: select it, and try the old way
    const range = document.createRange(), selection = getSelection();
    range.selectNodeContents(button.querySelector(".address"));
    selection.removeAllRanges();
    selection.addRange(range);
    if (!document.execCommand("copy")) return;
  }
  says.textContent = button.dataset.done;
  setTimeout(() => { says.textContent = before; }, 2500);
}
document.addEventListener("DOMContentLoaded", () => {
  const offer = document.querySelector("[data-zones]");
  if (offer) offer.hidden = !offer.dataset.zones.split(" ").includes(Intl.DateTimeFormat().resolvedOptions().timeZone);
  for (const button of document.querySelectorAll("[data-copy]")) button.addEventListener("click", () => copy(button));
  document.querySelectorAll('form:has(input[name="ruleset"])').forEach(ruleset);
  document.querySelectorAll("[data-suggest]").forEach(suggest);
  Site.times();
  if (document.querySelector("[data-stamp]")) setInterval(() => document.hidden || Site.refresh(), 10000);
  if (document.querySelector("[data-wait]")) setInterval(() => document.hidden || Site.wait(), 10000);
  document.addEventListener("visibilitychange", () => document.hidden || (document.querySelector("[data-stamp]") && Site.refresh()));
});

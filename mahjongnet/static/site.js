"use strict";
/* Pages that update by themselves, times in the reader's own time zone, and opening a table without a connection. */
const Site = {
  times() {
    for (const el of document.querySelectorAll("time[datetime]"))
      el.textContent = new Date(el.dateTime).toLocaleTimeString(document.documentElement.lang, {hour: "2-digit", minute: "2-digit"});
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
/* Choosing a ruleset also picks how it's usually ranked, and hides what only others have. */
function ruleset(form) {
  const options = [...form.querySelectorAll("[data-usual]")];
  const show = () => {
    const chosen = options.find(option => option.checked)?.value;
    for (const el of form.querySelectorAll("[data-only]")) el.hidden = el.dataset.only !== chosen;
  };
  for (const option of options) option.addEventListener("change", () => {
    const all = Object.assign({}, ...options.map(other => Object.fromEntries(Object.keys(JSON.parse(other.dataset.usual)).map(name => [name, null]))));
    for (const [name, value] of Object.entries({...all, ...JSON.parse(option.dataset.usual)}))
      form.querySelector(value ? `input[name="${name}"][value="${value}"]` : `input[name="${name}"]`).checked = true;
    show();
  });
  show();
}
document.addEventListener("DOMContentLoaded", () => {
  document.querySelectorAll("form:has([data-usual])").forEach(ruleset);
  document.querySelectorAll("[data-suggest]").forEach(suggest);
  Site.times();
  if (document.querySelector("[data-stamp]")) setInterval(() => document.hidden || Site.refresh(), 10000);
  if (document.querySelector("[data-wait]")) setInterval(() => document.hidden || Site.wait(), 10000);
  document.addEventListener("visibilitychange", () => document.hidden || (document.querySelector("[data-stamp]") && Site.refresh()));
});

"use strict";
/* Pages that update by themselves, times in the reader's own time zone, and opening a table without a connection. */
const Site = {
  times() {
    const {lang} = document.documentElement, timeZone = Site.zone();
    for (const el of document.querySelectorAll("time[datetime]"))
      el.textContent = "day" in el.dataset ? new Date(el.dateTime).toLocaleDateString(lang === "en" ? "en-GB" : lang, {dateStyle: "long", timeZone})
        : new Date(el.dateTime).toLocaleTimeString("en-GB", {hour: "2-digit", minute: "2-digit", timeZone});
  },
  device: () => Intl.DateTimeFormat().resolvedOptions().timeZone || "",
  /* The time zone that they picked in their settings, or else that of the device. */
  zone() {
    const {zone} = document.documentElement.dataset;
    try { new Date().toLocaleString("en", {timeZone: zone}); return zone; } catch { return undefined; }              // an old browser may not know it
  },
  /* Minutes that UTC is ahead of it at a moment, like getTimezoneOffset. */
  offset(at = new Date(), zone = Site.zone()) {
    return zone ? Math.round((Math.floor(at / 1000) * 1000 - new Date(`${at.toLocaleString("sv", {timeZone: zone}).replace(" ", "T")}Z`)) / 60000) : at.getTimezoneOffset();
  },
  /* For the server, which writes most days and times itself: see zones.py. */
  tellZone() {
    const said = `zone=${encodeURIComponent(Site.device())}`;
    if (Site.device() && !document.cookie.split("; ").includes(said))
      document.cookie = `${said}; path=/; max-age=31536000; samesite=lax${location.protocol === "https:" ? "; secure" : ""}`;
    for (const el of document.querySelectorAll("[data-device]")) { el.hidden = !Site.device(); el.querySelector("b").textContent = Site.device().replaceAll("_", " "); }
  },
  /* A box that's only for reading (data-keep) doesn't count: it stays open when the page updates. Nor does anything in it while it's closed. */
  busy(el) {
    const at = document.activeElement;
    return [...el.querySelectorAll("details[open]:not([data-keep]), input:checked")].some(one => !one.closest("[data-keep]:not([open])")) || (el.contains(at) && at.matches("input, select, textarea, button"));
  },
  /* Whether the server could be reached. `force`: also change what somebody is using. */
  async refresh(force = false) {
    const parts = [...document.querySelectorAll("[data-live]")];
    const stamped = document.querySelector("[data-stamp]");
    if (!stamped) return true;
    let response;
    try {
      response = await fetch(location.pathname, {headers: {"X-Live": force ? "all" : stamped.dataset.stamp}, signal: Site.timeout(15000)});
      Clock.set(response.headers.get("date"));
      if (response.status === 304 || !response.ok) return response.status < 500;
      const page = new DOMParser().parseFromString(await response.text(), "text/html");
      if (!force && parts.some(Site.busy)) {                           // the stamp stays old, so it's tried again. What's urgent doesn't wait
        const urgent = document.querySelector("[data-urgent]"), now = page.querySelector("[data-urgent]");
        if (urgent && now && !Site.busy(urgent) && urgent.dataset.calls !== now.dataset.calls) {
          const settle = Site.hold(document.elementFromPoint(innerWidth / 2, innerHeight / 2));
          urgent.replaceWith(document.adoptNode(now));
          Site.times();
          settle();
          Calls.look();
        }
        return true;
      }
      const settle = Site.hold(document.elementFromPoint(innerWidth / 2, innerHeight / 2));
      for (const part of parts) {
        const now = page.querySelector(`[data-live="${part.dataset.live}"]`);
        if (!now) continue;
        for (const box of part.querySelectorAll("[data-keep][open]")) now.querySelector(`#${box.id}`)?.setAttribute("open", "");
        part.replaceWith(document.adoptNode(now));
      }
      Site.times();
      settle();
    } catch { return false; }
    Clock.tick();
    Calls.look();
    Party.look();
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
/* Nothing moves away from under a finger. Only some browsers see to that themselves, and not always, so style.css turns theirs off. */
Object.assign(Site, {
  held: null,                                                        // what puts the page back after a tap, unless something means to scroll
  /* Where an element is on the screen. The function that's returned scrolls it back there. If it's gone by then, what was around it counts. */
  hold(el) {
    const around = [];
    for (; el && el !== document.body; el = el.parentElement) around.push([el, el.getBoundingClientRect().top]);
    return () => {
      const [found, top] = around.find(([one]) => one.isConnected && one.getClientRects().length) || [];
      const moved = found ? found.getBoundingClientRect().top - top : 0;
      if (Math.abs(moved) >= 1) scrollBy({top: moved, behavior: "instant"});
    };
  },
  tapped({target}) {
    const el = target.closest("label, button, summary, select, input, a") || target;
    if (el.closest("#so-far, .preview")) return;                     // they stay in sight anyway
    if (el.closest("a[href^='#']")) return void (Site.held = null);  // it leads to another place on the page
    const held = Site.held ||= Site.hold(el);                        // a label's tap is followed by one of its box
    const back = () => {
      if (Site.held !== held) return;
      Site.held = null;
      held();
    };
    requestAnimationFrame(back);                                     // before anything is drawn, or
    setTimeout(back);                                                // if that takes long: a later tap has a place of its own
  },
  /* A form that leads back to the same page: that opens where the reader was, instead of at its top. */
  leaving(event) {
    const form = event.target, action = form.getAttribute("action");
    if (event.defaultPrevented || form.method !== "post" || form.closest("header")) return;
    const same = [...document.querySelectorAll("form")].filter(one => one.getAttribute("action") === action);
    const place = {path: location.pathname, at: Date.now(), action, n: same.indexOf(form), top: (form.closest("details") || form).getBoundingClientRect().top, scroll: scrollY, tab: Tabs.shown()?.id, floats: Boolean(form.closest(".calling"))};
    try { sessionStorage.setItem("mahjongnet:place", JSON.stringify(place)); } catch { /* then it opens at its top */ }
  },
  arrived() {
    let place = null;
    try {
      place = JSON.parse(sessionStorage.getItem("mahjongnet:place"));
      sessionStorage.removeItem("mahjongnet:place");
    } catch { /* as above */ }
    const tab = place?.tab && place.path === location.pathname && Date.now() - place.at < 20000 && document.getElementById(place.tab);
    if (tab && !location.hash) Tabs.open(tab);
    if (!place?.scroll || place.path !== location.pathname || Date.now() - place.at > 20000 || document.querySelector("main > .flash.error:not([hidden])")) return;
    const same = [...document.querySelectorAll("form")].filter(one => one.getAttribute("action") === place.action), form = !place.floats && same[Math.min(place.n, same.length - 1)];
    const el = form && (form.closest("details") || form), kept = form && form.closest("[data-keep]");
    if (kept) kept.open = true;
    scrollTo({top: el?.getClientRects().length ? scrollY + el.getBoundingClientRect().top - place.top : place.scroll, behavior: "instant"});
    for (const says of document.querySelectorAll("main > .flash")) {  // what it says is at the top, so it's shown here too for a while
      if (says.getBoundingClientRect().bottom > 0) continue;
      const copy = says.cloneNode(true);
      copy.removeAttribute("role");
      copy.setAttribute("aria-hidden", "true");
      copy.classList.add("float");
      document.body.append(copy);
      setTimeout(() => copy.remove(), 6000);
    }
  },
});
/* What's left of a round's time. The server's clock counts, as a phone's or a TV's can be wrong. */
const Clock = {
  ahead: 0,                                                          // how far this device's clock is ahead of the server's, in ms
  before: {},                                                        // what the clock showed last
  context: null,
  set(date) {
    const ahead = Date.now() - Date.parse(date);
    if (Math.abs(ahead - Clock.ahead) > 1500) Clock.ahead = ahead;     // a date has no fractions, and may have been underway for a moment
  },
  left(el) { return el.dataset.ends ? Math.max(0, Math.ceil((Date.parse(el.dataset.ends) + Clock.ahead - Date.now()) / 1000)) : Number(el.dataset.left); },
  tick() {
    const all = document.querySelectorAll(".clock"), {ends, left: last} = Clock.before;
    for (const el of all) {
      const left = Clock.left(el), text = `${Math.floor(left / 60)}:${String(left % 60).padStart(2, "0")}`, shown = el.querySelector("strong");
      if (shown.textContent !== text) shown.textContent = text;
      el.classList.toggle("low", left > 0 && left <= 300);
      el.classList.toggle("over", !left);
      el.querySelector("[data-over]").hidden = left > 0;
    }
    const [el] = all, left = el && Clock.left(el);
    if (el?.dataset.ends && ends === el.dataset.ends && last > 0 && !left) Clock.ring();                 // not on a page that's opened later
    Clock.before = {ends: el?.dataset.ends, left};
    const bell = document.querySelector("[data-bell]");
    if (bell) {
      bell.hidden = !el && !("always" in bell.dataset);
      bell.setAttribute("aria-pressed", Clock.context?.state === "running");
    }
  },
  /* Three strokes of a bell. `strokes`: one, to hear that it's on. */
  ring(strokes = 3) {
    const {context} = Clock;
    if (context?.state !== "running") return;
    for (let n = 0; n < strokes; n++) for (const [pitch, loud] of [[660, .5], [1320, .25], [1980, .12]]) {
      const tone = context.createOscillator(), volume = context.createGain(), start = context.currentTime + n * 1.1;
      tone.frequency.value = pitch;
      volume.gain.setValueAtTime(loud, start);
      volume.gain.exponentialRampToValueAtTime(.001, start + 1.6);
      tone.connect(volume).connect(context.destination);
      tone.start(start);
      tone.stop(start + 1.7);
    }
  },
  /* Browsers only allow sound once somebody has tapped the page. */
  async sound(on) {
    if (on) { Clock.context ||= new AudioContext(); await Clock.context.resume(); } else await Clock.context?.suspend();
    Clock.tick();
  },
  watch() {
    const bell = document.querySelector("[data-bell]");
    let wanted = false;
    try { wanted = Boolean(bell) && localStorage.getItem("mahjongnet:bell") === "yes"; } catch { /* never mind */ }
    bell?.addEventListener("click", async event => {
      event.stopPropagation();
      wanted = Clock.context?.state !== "running";
      try { localStorage.setItem("mahjongnet:bell", wanted ? "yes" : "no"); } catch { /* only for this page */ }
      await Clock.sound(wanted);
      if (wanted) Clock.ring(1);
    });
    if (wanted) {
      Clock.sound(true).catch(() => {});
      document.addEventListener("click", () => wanted && Clock.sound(true));                              // it was on before the page was opened again
    }
    Clock.tick();
    setInterval(Clock.tick, 250);
  },
};
/* A long page in parts, of which one is shown at a time: each is a [data-tab], and nav[data-tabs] leads to something in it. The part is in the address, so going back leads there. */
const Tabs = {
  parts: [],
  part: hash => (hash.length > 1 && document.getElementById(hash.slice(1))?.closest("[data-tab]")) || null,
  links: () => document.querySelectorAll("[data-tabs] a"),
  open(part) {
    for (const one of Tabs.parts) one.hidden = one !== part;
    for (const link of Tabs.links()) if (Tabs.part(link.hash) === part) {
      link.setAttribute("aria-current", "true");
      link.parentElement.scrollLeft = link.offsetLeft - (link.parentElement.offsetWidth - link.offsetWidth) / 2;                 // where they don't all fit
    } else link.removeAttribute("aria-current");
  },
  shown: () => Tabs.parts.find(part => !part.hidden),
  /* To the part itself, or to something further down in it. */
  go(hash) {
    const part = Tabs.part(hash), nav = document.querySelector("[data-tabs]");
    if (!part) return;
    Tabs.open(part);
    Site.held = null;                                                // this means to scroll
    if ([...Tabs.links()].some(link => link.hash === hash)) {
      const call = document.querySelector(".calling"), above = part.getBoundingClientRect().top - nav.offsetHeight - (call ? call.offsetHeight + 8 : 0);
      if (above < 0) scrollBy({top: above, behavior: "instant"});    // it starts at its top, but the page doesn't move if that's in sight
    } else document.getElementById(hash.slice(1)).scrollIntoView({behavior: "instant"});
  },
  start() {
    Tabs.parts = [...document.querySelectorAll("[data-tab]")];
    if (!Tabs.parts.length) return;
    Tabs.open(Tabs.part(location.hash) || Tabs.parts[0]);
    if ([...Tabs.links()].some(link => link.hash === location.hash)) {                                     // to a whole part: the page starts at its top, though the browser means to scroll there
      const top = () => scrollTo({top: 0, behavior: "instant"});
      top();
      if (document.readyState !== "complete") addEventListener("load", () => requestAnimationFrame(top), {once: true});
    } else if (Tabs.part(location.hash)) Tabs.go(location.hash);
    document.addEventListener("click", event => {
      const link = event.target.closest("a[href^='#']");
      if (!link || !Tabs.part(link.hash)) return;
      event.preventDefault();
      history.replaceState(null, "", link.hash);
      Tabs.go(link.hash);
    });
    addEventListener("hashchange", () => Tabs.go(location.hash));
  },
};
/* Tables that wait for a referee, on the phones of referees and organizers. */
const Calls = {
  known: null,
  title: "",
  look() {
    const el = document.querySelector("[data-calls]");
    const now = el?.dataset.calls ? el.dataset.calls.split(" ") : [];
    Calls.title ||= document.title;
    if (Calls.known && now.some(id => !Calls.known.includes(id))) {
      Clock.ring(2);
      navigator.vibrate?.([300, 150, 300]);
    }
    if (el || Calls.known?.length) document.title = now.length ? `(${now.length}) ${Calls.title}` : Calls.title;
    Calls.known = now;
  },
};
/* The text for WhatsApp, as it is now. */
function post() {
  const box = document.getElementById("post"), text = document.querySelector("[data-text]")?.dataset.text;
  if (!box || text === undefined) return;
  box.hidden = !text;
  box.querySelector("pre").textContent = box.querySelector("[data-copy]").dataset.copy = text;
  box.querySelector("a").href = `https://wa.me/?text=${encodeURIComponent(text)}`;
}
/* A big hand: its name over the whole page, with confetti. Once on each device, and a tap ends it. */
const Party = {
  KEY: "mahjongnet:party", LASTS: 9000, COLORS: ["#e6b800", "#d64545", "#2e9e6b", "#3b82d6", "#ee7fac"],
  look() {
    const what = document.querySelector("template[data-party]"), id = what?.dataset.party;
    try {
      if (!id || localStorage.getItem(Party.KEY) === id) return;
      localStorage.setItem(Party.KEY, id);
    } catch { if (!id || Party.last === id) return; }
    Party.last = id;
    Party.start(what.content.cloneNode(true));
  },
  start(content) {
    document.querySelector(".party")?.remove();
    const el = document.createElement("div"), card = document.createElement("div"), end = () => { el.remove(); removeEventListener("keydown", end); };
    el.className = "party";
    el.setAttribute("role", "status");
    card.append(content);
    el.append(card);
    document.body.append(el);
    el.addEventListener("click", end);
    addEventListener("keydown", end);
    setTimeout(end, Party.LASTS);
    navigator.vibrate?.([80, 60, 80, 60, 250]);
    Party.fanfare();
    if (!matchMedia("(prefers-reduced-motion: reduce)").matches) Party.confetti(el);
  },
  /* Only where the bell is on. */
  fanfare() {
    const {context} = Clock;
    if (context?.state !== "running") return;
    for (const [n, pitch] of [523, 659, 784, 1047, 784, 1047].entries()) {
      const tone = context.createOscillator(), volume = context.createGain(), start = context.currentTime + n * .13, long = n === 5 ? .9 : .16;
      tone.type = "triangle";
      tone.frequency.value = pitch;
      volume.gain.setValueAtTime(.4, start);
      volume.gain.exponentialRampToValueAtTime(.001, start + long);
      tone.connect(volume).connect(context.destination);
      tone.start(start);
      tone.stop(start + long);
    }
  },
  confetti(el) {
    const canvas = document.createElement("canvas"), drawing = canvas.getContext("2d"), {innerWidth: width, innerHeight: height} = window, began = performance.now();
    canvas.width = width;
    canvas.height = height;
    el.prepend(canvas);
    const size = Math.max(8, height / 90), any = (from, to) => from + Math.random() * (to - from);
    const bits = Array.from({length: 140}, (_, i) => ({x: any(0, width), y: any(-height, 0), fall: any(.25, .55) * height, sway: any(10, 50), turn: any(2, 7), at: any(0, 7), color: Party.COLORS[i % Party.COLORS.length]}));
    const frame = now => {
      if (!canvas.isConnected) return;
      const t = (now - began) / 1000;
      drawing.clearRect(0, 0, width, height);
      for (const bit of bits) {
        drawing.save();
        drawing.translate(bit.x + Math.sin(t * 2 + bit.at) * bit.sway, bit.y + bit.fall * t);
        drawing.rotate(bit.at + t * bit.turn);
        drawing.scale(1, Math.cos(t * bit.turn + bit.at));           // it flutters
        drawing.fillStyle = bit.color;
        drawing.fillRect(-size / 2, -size / 3, size, size / 1.5);
        drawing.restore();
      }
      requestAnimationFrame(frame);
    };
    requestAnimationFrame(frame);
  },
};
/* The score graph shows the points after the hand that somebody points at or slides over. */
function point({target, clientX}) {
  const graph = target.closest?.(".graph"), svg = target.closest?.(".graph > svg");
  if (!svg) return;
  const {hands, left, right} = Object.fromEntries(Object.entries(graph.dataset).map(([key, n]) => [key, Number(n)])), box = svg.getBoundingClientRect();
  const x = (clientX - box.left) / box.width * svg.viewBox.baseVal.width, n = Math.min(hands, Math.max(0, Math.round((x - left) / (right - left) * hands)));
  const line = graph.querySelector("[data-at]"), now = graph.querySelector("[data-now]"), at = left + n / hands * (right - left);
  line.setAttribute("x1", at);
  line.setAttribute("x2", at);
  line.removeAttribute("hidden");
  now.textContent = now.dataset.after.replace("{n}", n);
  for (const el of graph.querySelectorAll("[data-values]")) el.textContent = el.dataset.values.split("|")[n];
}
/* Day and night mode and the colour change at once, and are saved in the background. Without this script the buttons are ordinary ones. */
function looks() {
  const root = document.documentElement, menu = document.querySelector(".look form");
  if (!menu) return;                                               // the page without a connection
  const {mode, color} = menu.elements;
  let last = 0;
  const bar = () => {                                              // the phone's own bar above the page
    const {backgroundColor} = getComputedStyle(document.querySelector("header.site"));
    for (const meta of document.querySelectorAll('meta[name="theme-color"]')) meta.content = backgroundColor;
  };
  async function save(what, value) {
    const turn = ++last, body = new FormData();
    body.set("csrf", menu.elements.csrf.value);
    body.set(what, value);
    let good = false;
    try { good = (await fetch("/look", {method: "POST", body, headers: {"X-Quiet": "1"}, signal: Site.timeout(15000)})).status === 204; } catch { /* offline */ }
    if (turn !== last) return;
    menu.querySelector("[data-done]").hidden = !good;
    menu.querySelector("[data-bad]").hidden = good;
    if (!good) menu.parentElement.open = true;
  }
  function light(value) {
    if (value === "auto") delete root.dataset.mode; else root.dataset.mode = value;
    mode.value = value;
    bar();
    save("mode", value);
  }
  function paint(value) {
    const old = document.querySelectorAll("link[data-color]"), link = document.createElement("link");
    link.rel = "stylesheet";
    link.dataset.color = "";
    link.href = menu.dataset.css.replace("000000", value.slice(1));
    const done = () => { old.forEach(el => el.remove()); bar(); };
    if (value === menu.querySelector("[name=preset]").value) done(); // the usual colour needs no file
    else { link.addEventListener("load", done); document.head.append(link); }
    for (const button of menu.querySelectorAll("[name=preset]")) button.toggleAttribute("aria-current", button.value === value);
  }
  menu.querySelector("[data-save]").hidden = true;
  menu.parentElement.addEventListener("toggle", () => {              // it opens at the very end of the page, so below the screen
    const {top, bottom} = menu.parentElement.getBoundingClientRect();
    if (menu.parentElement.open && bottom > innerHeight) scrollBy({top: Math.min(top, bottom - innerHeight), behavior: "instant"});
  });
  if (root.dataset.mode) bar();
  menu.addEventListener("submit", event => {
    event.preventDefault();
    const value = event.submitter?.value;
    if (!value) return;
    color.value = value;
    paint(value);
    save("color", value);
  });
  for (const form of document.querySelectorAll(".modes")) form.addEventListener("submit", event => { event.preventDefault(); light(event.submitter.value); form.querySelector("button:not([value=" + event.submitter.value + "])").focus(); });
  for (const input of mode) input.addEventListener("change", () => light(input.value));
  let wait;
  color.addEventListener("input", () => {
    clearTimeout(wait);
    wait = setTimeout(() => { paint(color.value); save("color", color.value); }, 300);
  });
}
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
/* The phone's own list of apps to send the page's address to. Where there's none, the address is copied. */
async function share(button) {
  if (!navigator.share) return copy(button);
  try {
    await navigator.share({title: document.title, url: button.dataset.copy});
  } catch (error) {
    if (error.name !== "AbortError") await copy(button);               // not if they only changed their mind
  }
}
async function copy(button) {
  const says = button.querySelector(".says"), before = button.dataset.before ||= says.textContent;
  try {
    await navigator.clipboard.writeText(button.dataset.copy);
  } catch {                                                          // without HTTPS, or if it isn't allowed: select it, and try the old way
    const shown = button.querySelector(".address") || document.querySelector(button.dataset.from), selection = getSelection();
    if (shown) {
      const range = document.createRange();
      range.selectNodeContents(shown);
      selection.removeAllRanges();
      selection.addRange(range);
      if (!document.execCommand("copy")) return;
    } else {                                                         // the page doesn't show it
      const box = document.createElement("textarea");
      box.value = button.dataset.copy;
      box.readOnly = true;
      box.className = "hidden";
      button.after(box);
      box.select();
      const good = document.execCommand("copy");
      box.remove();
      button.focus();
      if (!good) return prompt(document.title, button.dataset.copy);
    }
  }
  says.textContent = button.dataset.done;
  setTimeout(() => { says.textContent = before; }, 2500);
}
/* Installing the site as an app. Some browsers let a page ask for it; for the others /install says how.
   data-app: not in the app itself. data-install: a link that asks at once if it can. data-install-now: a button for those browsers only. */
let asking = null;
const installed = () => matchMedia("(display-mode: standalone)").matches || navigator.standalone === true;
function showInstall() {
  for (const el of document.querySelectorAll("[data-app]")) el.hidden = installed();
  for (const el of document.querySelectorAll("[data-install-now]")) el.hidden = !asking;
}
async function install(event) {
  if (!asking) return;                                               // then the link leads to /install
  event.preventDefault();
  const ask = asking;
  asking = null;                                                     // it only works once
  await ask.prompt();
  showInstall();
}
addEventListener("beforeinstallprompt", event => { event.preventDefault(); asking = event; showInstall(); });
addEventListener("appinstalled", () => {
  asking = null;
  showInstall();
  for (const el of document.querySelectorAll("[data-app]")) el.hidden = true;
  for (const el of document.querySelectorAll("[data-installed]")) el.hidden = false;
  dispatchEvent(new Event("app-installed"));
});
/* Keeps the page that's shown without a connection, in the reader's language, and what it needs. */
async function keepOffline() {
  await navigator.serviceWorker.register("/sw.js");
  await navigator.serviceWorker.ready;
  const cache = await caches.open("mahjongnet-1"), files = [...document.querySelectorAll('link[rel="stylesheet"], link[rel="icon"], script[src*="/site.js"]')].map(el => el.href || el.src);
  const kept = await cache.match("/offline"), text = kept ? await kept.text() : "";
  if (text.includes(`<html lang="${document.documentElement.lang}"`) && files.every(file => text.includes(new URL(file).pathname + new URL(file).search))) return;
  await cache.addAll(["/offline", ...files]);
}
/* The tables whose pages are on this phone. */
async function listKept(el) {
  const cache = await caches.open("mahjongnet-1"), found = [];
  for (const {url} of await cache.keys()) {
    const {pathname} = new URL(url);
    if (!/^\/(tournament\/.*\/table\/|play\/)/.test(pathname)) continue;
    const page = new DOMParser().parseFromString(await (await cache.match(url)).text(), "text/html");
    if (!page.getElementById("state")?.dataset.can) continue;          // it's over, or somebody else's
    const item = document.createElement("li"), link = document.createElement("a");
    link.href = pathname;
    link.textContent = page.title;
    item.append(link);
    found.unshift(item);
  }
  el.querySelector("ul").replaceChildren(...found.slice(0, 5));                                         // the latest
  el.hidden = !found.length;
}
/* `round`: a picture of a person, whose middle is cut out. Otherwise all of it is used.
   Makes a small PNG of the picture that's chosen, whatever its size and kind, and sends that instead. */
function logo(form) {
  const input = form.elements.logo, button = form.querySelector("button"), bad = form.querySelector("[data-bad]"), side = 256, round = form.dataset.logo === "round";
  let turn = 0;
  input.addEventListener("change", async () => {
    const [file] = input.files, now = ++turn;
    bad.hidden = true;
    if (!file) return;
    button.disabled = true;
    try {
      const picture = new Image();
      picture.src = await new Promise((done, failed) => {
        const reader = new FileReader();
        reader.onload = () => done(reader.result);
        reader.onerror = failed;
        reader.readAsDataURL(file);
      });
      await picture.decode();
      const canvas = document.createElement("canvas"), scale = side / Math[round ? "min" : "max"](picture.naturalWidth, picture.naturalHeight);
      const width = picture.naturalWidth * scale, height = picture.naturalHeight * scale;
      canvas.width = canvas.height = side;
      const drawing = canvas.getContext("2d");
      drawing.imageSmoothingQuality = "high";
      drawing.drawImage(picture, (side - width) / 2, (side - height) / 2, width, height);
      const small = await new Promise(done => canvas.toBlob(done, "image/png"));
      if (now !== turn) return;                                      // another one was chosen meanwhile
      const files = new DataTransfer();
      files.items.add(new File([small], "logo.png", {type: "image/png"}));
      input.files = files.files;
      const shown = round ? new Image(72, 72) : new Image(96, 96);
      shown.className = round ? "avatar big" : "logo";
      shown.alt = "";
      shown.src = canvas.toDataURL();
      form.querySelector("[data-preview]").replaceChildren(shown);
    } catch {
      if (now !== turn) return;
      input.value = "";
      bad.hidden = false;
    }
    button.disabled = false;
  });
}
document.addEventListener("click", Site.tapped, true);
document.addEventListener("submit", Site.leaving);
/* The menu behind somebody's name closes like other menus do. Without this it's still a button that opens and closes it. */
function menu() {
  const box = document.querySelector(".account");
  if (!box) return;
  document.addEventListener("click", event => { if (!box.contains(event.target) || event.target.closest(".menu a")) box.open = false; });
  document.addEventListener("keydown", event => { if (event.key === "Escape" && box.open) { box.open = false; box.querySelector("summary").focus(); } });
  box.addEventListener("focusout", event => { if (event.relatedTarget && !box.contains(event.relatedTarget)) box.open = false; });
  addEventListener("pageshow", () => { box.open = false; });           // after "back", too
}

document.addEventListener("DOMContentLoaded", () => {
  document.querySelectorAll("[data-logo]").forEach(logo);
  showInstall();
  for (const el of document.querySelectorAll("[data-install], [data-install-now]")) el.addEventListener("click", install);
  const kept = document.querySelector("[data-kept]");
  if (kept && window.caches) listKept(kept).catch(() => {});
  document.querySelector("[data-again]")?.addEventListener("click", () => location.pathname === "/offline" ? location.assign("/") : location.reload());
  if (!kept && navigator.serviceWorker) keepOffline().catch(() => {});
  const offer = document.querySelector("[data-zones]");
  if (offer) offer.hidden = !offer.dataset.zones.split(" ").includes(Site.device());
  for (const button of document.querySelectorAll("[data-copy]")) button.addEventListener("click", () => "share" in button.dataset ? share(button) : copy(button));
  for (const button of document.querySelectorAll("[data-share]")) button.hidden = false;
  document.querySelectorAll('form:has(input[name="ruleset"])').forEach(ruleset);
  document.querySelectorAll("[data-suggest]").forEach(suggest);
  looks();
  menu();
  Site.tellZone();
  Site.times();
  Tabs.start();
  Site.arrived();
  Calls.look();
  Party.look();
  document.addEventListener("refreshed", post);
  for (const el of document.querySelectorAll("[data-offset]")) el.value = Site.offset(new Date(`${el.dataset.offset}T12:00`));
  for (const what of ["pointermove", "pointerdown"]) document.addEventListener(what, point);
  for (const button of document.querySelectorAll("[data-peek]")) {
    const field = button.previousElementSibling;
    const show = seen => { field.type = seen ? "text" : "password"; button.setAttribute("aria-pressed", seen); };
    button.hidden = false;
    button.addEventListener("click", () => show(field.type === "password"));
    const twice = field.form.querySelector("[data-repeat]"), again = twice?.querySelector("input");
    if (twice) {                                                     // whoever sees the password doesn't have to type it twice
      const compare = () => again.setCustomValidity(again.value === field.value ? "" : again.dataset.differs);
      button.addEventListener("click", () => { twice.hidden = again.disabled = field.type === "text"; again.value = ""; compare(); });
      for (const el of [field, again]) el.addEventListener("input", compare);
      field.form.addEventListener("click", compare, true);           // a password manager may have filled them in without a word
    }
    field.form.addEventListener("submit", () => show(false));        // or the browser would remember it as an ordinary text
  }
  for (const sum of document.querySelectorAll("[data-sum]")) {        // how much a new tournament comes to. How many rounds a knockout has depends on the players
    const form = sum.closest("form"), more = JSON.parse(sum.dataset.sum), at = name => form.elements[name].value;
    const add = () => {
      const after = more[at("finals")], before = Number(at("rounds_planned")), rounds = before + after;
      sum.hidden = after === undefined || !before;
      if (sum.hidden) return;
      const each = Number(at("minutes")) || at("hands") * 8, last = at("final_minutes") === "" && at("final_hands") === "" ? each : Number(at("final_minutes")) || (at("final_minutes") === "" && Number(at("minutes"))) || (at("final_hands") || at("hands")) * 8;
      const hours = Math.max(.5, Math.round((before * each + after * last + (rounds - 1) * 10) / 30) / 2);
      sum.textContent = `${sum.dataset.rounds.replace("{n}", rounds)} ${sum.dataset.hours.replace("{n}", hours.toLocaleString(document.documentElement.lang))}`;
    };
    for (const what of ["input", "change"]) form.addEventListener(what, () => setTimeout(add));                                 // after the ruleset has put its usual numbers in
    add();
  }
  for (const button of document.querySelectorAll("[data-print]")) { button.hidden = false; button.addEventListener("click", () => print()); }
  if (document.querySelector("[data-stamp]")) {
    if (!document.body.classList.contains("screen")) setInterval(() => document.hidden || Site.refresh(), 10000);            // a big screen asks more often
    if (document.querySelector(".clock")) Site.refresh();             // for the server's time
    Clock.watch();
  }
  if (document.querySelector("[data-wait]")) setInterval(() => document.hidden || Site.wait(), 10000);
  document.addEventListener("visibilitychange", () => document.hidden || (document.querySelector("[data-stamp]") && Site.refresh()));
});

/* Boxes that are closed open by themselves for what's in them. */
function unfold(el) {
  for (let box = el && el.closest("details:not([open])"); box; box = box.parentElement.closest("details:not([open])")) box.open = true;
}
document.addEventListener("invalid", event => unfold(event.target), true);                                 // or the browser couldn't show what's wrong
function unfoldLinked() {                                            // for an address such as /settings#city
  const el = location.hash.length > 1 && document.getElementById(location.hash.slice(1));
  if (!el || !el.closest("details:not([open])")) return;
  unfold(el);
  el.scrollIntoView({block: "center", behavior: "instant"});
}
document.addEventListener("DOMContentLoaded", unfoldLinked);
addEventListener("hashchange", unfoldLinked);

/* The patterns of a game's ruleset, on top of the page, so that nobody loses their place or a hand they've begun. Without a connection, or
   if somebody wants another tab, the link is only a link. */

document.addEventListener("click", async event => {
  const link = event.target.closest("a[data-patterns]");
  if (!link || event.button || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey || !window.HTMLDialogElement) return;
  event.preventDefault();
  if (document.querySelector("dialog.patterns")) return;
  const box = document.createElement("dialog"), top = document.createElement("div"), title = document.createElement("h2"), close = document.createElement("button"), inside = document.createElement("div");
  box.className = "patterns";
  title.append(...[...link.childNodes].filter(node => !node.classList?.contains("icon") && !node.classList?.contains("hidden")).map(node => node.cloneNode(true)));
  title.id = "patterns-title";
  box.setAttribute("aria-labelledby", title.id);
  close.type = "button";
  close.className = "small quiet";
  close.textContent = link.dataset.patterns;
  close.addEventListener("click", () => box.close());
  top.append(title, close);
  box.append(top, inside);
  box.addEventListener("click", event => { if (event.target === box) box.close(); });           // beside it
  box.addEventListener("close", () => box.remove());
  document.body.append(box);
  box.showModal();
  try {
    const response = await fetch(link.href, {headers: {"X-Live": "all"}, signal: Site.timeout(15000)});
    if (!response.ok) throw new Error(response.status);
    const page = new DOMParser().parseFromString(await response.text(), "text/html"), main = page.querySelector("main");
    for (const el of main.querySelectorAll(".back, h1, nav, .flash, .share")) el.remove();
    for (const el of main.querySelectorAll("[id]")) el.removeAttribute("id");                   // the page has its own
    inside.append(...[...main.childNodes].map(node => document.adoptNode(node)));
  } catch { if (box.isConnected) location.href = link.href; }
});

/* Country, province and city: each suggests what others wrote that goes with the two others. A city that's known fills in the empty ones. */
for (const box of document.querySelectorAll("[data-towns]")) {
  const towns = JSON.parse(box.dataset.towns), fields = [...box.querySelectorAll("input")], lists = [...box.querySelectorAll("datalist")];
  const has = n => fields[n].value.trim().toLowerCase(), fits = (town, n) => !has(n) || town[n].toLowerCase() === has(n);
  const suggest = () => lists.forEach((list, n) => {
    const names = new Set(towns.filter(town => town[n] && [0, 1, 2].every(other => other === n || other > n && n < 2 || fits(town, other))).map(town => town[n]));
    list.replaceChildren(...[...names].sort((a, b) => a.localeCompare(b)).map(name => new Option("", name)));
  });
  fields.forEach((field, n) => field.addEventListener("input", () => {
    const same = n && has(n) ? towns.filter(town => [0, 1, 2].every(other => other !== n && other > n || fits(town, other))) : [];
    for (let above = 0; above < n; above++) {              // only if there's no doubt
      const names = new Set(same.map(town => town[above]));
      if (!has(above) && names.size === 1) fields[above].value = [...names][0];
    }
    suggest();
  }));
  suggest();
}

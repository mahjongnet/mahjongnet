"use strict";
/* The big screen of a tournament: shows its parts in turn, page by page, as large as they fit. Nobody has to touch it. */
document.addEventListener("DOMContentLoaded", () => {
  const TURN = 12000, ASK = 3000, SIZES = [2.4, 2, 1.7, 1.4, 1.2, 1], KEY = "mahjongnet:screen";
  const buttons = [...document.querySelectorAll("[data-show]")], full = document.querySelector("[data-full]"), pause = document.querySelector("[data-pause]");
  let choice = "all", view = "", page = 0, turning = 0, idle = 0, awake = null, paused = false;
  try { choice = localStorage.getItem(KEY) || "all"; } catch { /* never mind */ }

  const all = () => [...document.querySelectorAll("[data-view]")];
  /* What there is of what was chosen. Between rounds there's no seating, so then it's the rest. */
  function views() {
    const chosen = all().filter(el => choice === "all" || el.dataset.view === choice || choice === "board" && el.dataset.view === "second");
    return chosen.length ? chosen : all();
  }
  /* Lays out a part that's shown in the largest size with which everything fits, or else in several pages. How many. */
  function fit(section) {
    const box = section.querySelector(".fits"), items = [...box.children], down = box.classList.contains("down");
    if (!items.length) return [box, items, 1, 1];
    for (const item of items) item.hidden = false;
    let columns = 1, rows = 1;
    for (const size of SIZES) {
      box.style.fontSize = `${size}em`;
      box.style.gridTemplateColumns = box.style.gridTemplateRows = box.style.gridAutoFlow = "";
      const style = getComputedStyle(box), em = parseFloat(style.fontSize), across = parseFloat(style.columnGap) || 0, between = parseFloat(style.rowGap) || 0;
      columns = Math.max(1, Math.floor((box.clientWidth + across) / (Number(box.dataset.width) * em + across)));
      box.style.gridTemplateColumns = `repeat(${columns}, minmax(0, 1fr))`;
      const fitting = Math.floor((box.clientHeight + between) / (items[0].getBoundingClientRect().height + between));       // 0: not even one, as with a single large table
      rows = Math.max(1, fitting);
      if (columns * fitting >= items.length) break;
    }
    const each = columns * rows;
    columns = Math.min(columns, down ? Math.ceil(items.length / rows) : items.length);
    box.style.gridTemplateColumns = `repeat(${columns}, minmax(0, 1fr))`;
    if (columns === 1 && down) box.style.gridTemplateColumns = "minmax(0, 32em)";                          // or names and points are far apart
    if (down) {                                                      // the second column follows the first
      box.style.gridTemplateRows = `repeat(${Math.min(rows, items.length)}, max-content)`;
      box.style.gridAutoFlow = "column";
    }
    return [box, items, each, Math.ceil(items.length / each)];
  }
  /* Shows the current page. How many this part has. */
  function show() {
    const found = views(), section = found.find(el => el.dataset.view === view) || found[0];
    if (section.dataset.view !== view) { view = section.dataset.view; page = 0; }
    for (const el of all()) el.hidden = el !== section;
    const [, items, each, pages] = fit(section);
    page = Math.min(page, pages - 1);
    items.forEach((item, i) => { item.hidden = Math.floor(i / each) !== page; });
    section.querySelector("[data-pages]").textContent = [pages > 1 ? `${page + 1}/${pages}` : "", paused ? "❚❚" : ""].filter(Boolean).join(" ");
    for (const button of buttons) button.setAttribute("aria-pressed", button.dataset.show === choice);
    return pages;
  }
  /* To the next page, or with -1 to the one before. */
  function turn(by = 1) {
    const found = views(), at = found.findIndex(el => el.dataset.view === view), pages = show();
    if (at >= 0 && page + by >= 0 && page + by < pages) page += by;
    else { view = found[(Math.max(at, 0) + by + found.length) % found.length].dataset.view; page = by < 0 ? Infinity : 0; }                  // show() makes that the last page
    show();
  }
  function start() { clearInterval(turning); if (!paused) turning = setInterval(turn, TURN); }
  /* By hand. Unless it's paused, the page they went to gets its full time. */
  function go(by) { turn(by); start(); }
  function hold() {
    paused = !paused;
    pause.setAttribute("aria-pressed", paused);
    show();
    start();
  }
  pause.addEventListener("click", hold);
  for (const button of document.querySelectorAll("[data-turn]")) button.addEventListener("click", () => go(Number(button.dataset.turn)));

  for (const button of buttons) button.addEventListener("click", () => {
    choice = button.dataset.show;
    try { localStorage.setItem(KEY, choice); } catch { /* only for now */ }
    view = "";
    page = 0;
    show();
    start();
  });
  document.addEventListener("refreshed", () => { show(); offer(); });
  addEventListener("resize", show);
  document.fonts?.ready.then(show);

  /* The award ceremony. When the last round is over the screen waits for it, instead of telling who won. Then any key or tap goes on: a roll of
     drums, a name, and so on until the winner. */
  const box = document.getElementById("ceremony"), cover = box.querySelector("[data-cover]"), stage = box.querySelector("[data-stage]");
  const again = document.querySelector("[data-ceremony-again]"), SEEN = "mahjongnet:ceremony", ROLL = {1: 5000};
  let places = [], step = -1, rolling = 0, offered = "";
  const known = () => document.querySelector("template[data-ceremony]");
  function offer() {
    const what = known(), id = what?.dataset.ceremony;
    again.hidden = !what;
    if (!what) { if (!cover.hidden) box.hidden = true; offered = ""; return; }                             // the round was opened again
    let seen = offered;
    try { seen = localStorage.getItem(SEEN) || seen; } catch { /* only for now */ }
    if (seen !== id && offered !== id && "recent" in what.dataset) open();
    offered = id;
  }
  function open() { step = -1; stage.replaceChildren(); stage.hidden = true; cover.hidden = box.hidden = false; }
  function end() {
    clearTimeout(rolling);
    rolling = 0;
    box.hidden = true;
    box.querySelector("canvas")?.remove();
    const what = known();
    try { if (what) localStorage.setItem(SEEN, what.dataset.ceremony); } catch { /* it's offered again */ }
    choice = view = "board";
    page = 0;
    show();
    start();
  }
  async function begin() {
    const what = known();
    if (!what) return end();
    places = [...what.content.cloneNode(true).querySelectorAll("section")];
    cover.hidden = true;
    stage.hidden = false;
    try { await Clock.sound(true); } catch { /* without sound, then */ }
    next();
  }
  function next() {
    if (rolling) return;
    if (++step >= places.length) return end();
    const place = places[step], who = place.querySelector("[data-who]"), length = ROLL[place.dataset.rank] || 3000;
    who.hidden = true;
    place.classList.add("rolling");
    stage.prepend(place);
    drums(length / 1000);
    rolling = setTimeout(() => {
      rolling = 0;
      place.classList.remove("rolling");
      who.hidden = false;
      if (place.dataset.rank !== "1") return;
      Party.fanfare();
      if (!matchMedia("(prefers-reduced-motion: reduce)").matches) Party.confetti(box);
    }, length);
  }
  /* Quicker and louder strokes on a snare drum, which is mostly noise, and a cymbal at the end. */
  function drums(seconds) {
    const {context} = Clock;
    if (context?.state !== "running") return;
    const rate = context.sampleRate, sound = context.createBuffer(1, rate * (seconds + 1.2), rate), wave = sound.getChannelData(0), source = context.createBufferSource();
    for (let at = 0; at < seconds; at += .055 - .02 * at / seconds) {
      const first = Math.floor(at * rate), loud = .08 + .3 * (at / seconds) ** 2;
      for (let i = 0; i < rate * .09; i++) wave[first + i] += loud * Math.exp(-i / rate * 45) * (Math.random() * 1.4 - .7 + .5 * Math.sin(i / rate * 2 * Math.PI * 185));
    }
    for (let i = 0, first = Math.floor(seconds * rate); first + i < wave.length; i++) wave[first + i] += .5 * Math.exp(-i / rate * 4.5) * (Math.random() * 2 - 1);
    source.buffer = sound;
    source.connect(context.destination);
    source.start();
  }
  box.querySelector("[data-begin]").addEventListener("click", begin);
  box.querySelector("[data-skip]").addEventListener("click", end);
  stage.addEventListener("click", next);
  again.addEventListener("click", open);
  addEventListener("keydown", event => {
    if (box.hidden) {
      if (event.ctrlKey || event.metaKey || event.altKey) return;
      const by = {ArrowRight: 1, PageDown: 1, ArrowLeft: -1, PageUp: -1}[event.key];
      if (by) { event.preventDefault(); go(by); } else if (event.key === " " && !event.repeat && !event.target.closest("a, button")) { event.preventDefault(); hold(); }
      return;
    }
    if (event.key === "Escape") return end();
    if (stage.hidden || event.repeat || ![" ", "Enter", "ArrowRight", "ArrowDown", "PageDown"].includes(event.key)) return;         // what the buttons of a presenter send too
    event.preventDefault();
    next();
  });

  /* The buttons go away while nobody uses them. */
  function used() {
    document.body.classList.remove("idle");
    clearTimeout(idle);
    idle = setTimeout(() => document.body.classList.add("idle"), 5000);
  }
  for (const what of ["pointermove", "pointerdown", "keydown"]) addEventListener(what, used);

  full.hidden = !document.fullscreenEnabled;
  full.addEventListener("click", () => document.fullscreenElement ? document.exitFullscreen() : document.documentElement.requestFullscreen().catch(() => {}));

  /* Keeps a laptop from falling asleep. Browsers end this whenever the page is out of sight. */
  async function stayAwake() {
    try { if (!document.hidden && (!awake || awake.released)) awake = await navigator.wakeLock?.request("screen"); } catch { /* low battery, or not allowed */ }
  }
  document.addEventListener("visibilitychange", stayAwake);
  stayAwake();

  setInterval(async () => { if (!document.hidden) document.getElementById("cut-off").hidden = await Site.refresh(); }, ASK);
  used();
  show();
  offer();
  start();
});

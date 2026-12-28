"use strict";
/* The big screen of a tournament: shows its parts in turn, page by page, as large as they fit. Nobody has to touch it. */
document.addEventListener("DOMContentLoaded", () => {
  const TURN = 12000, ASK = 3000, SIZES = [2.4, 2, 1.7, 1.4, 1.2, 1], KEY = "mahjongnet:screen";
  const buttons = [...document.querySelectorAll("[data-show]")], full = document.querySelector("[data-full]");
  let choice = "all", view = "", page = 0, turning = 0, idle = 0, awake = null;
  try { choice = localStorage.getItem(KEY) || "all"; } catch { /* never mind */ }

  const all = () => [...document.querySelectorAll("[data-view]")];
  /* What there is of what was chosen. Between rounds there's no seating, so then it's the rest. */
  function views() {
    const chosen = all().filter(el => choice === "all" || el.dataset.view === choice);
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
      rows = Math.max(1, Math.floor((box.clientHeight + between) / (items[0].getBoundingClientRect().height + between)));
      if (columns * rows >= items.length) break;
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
    section.querySelector("[data-pages]").textContent = pages > 1 ? `${page + 1}/${pages}` : "";
    for (const button of buttons) button.setAttribute("aria-pressed", button.dataset.show === choice);
    return pages;
  }
  function turn() {
    const found = views(), at = found.findIndex(el => el.dataset.view === view);
    if (at >= 0 && page + 1 < show()) page++;
    else { view = found[(at + 1) % found.length].dataset.view; page = 0; }
    show();
  }
  function start() { clearInterval(turning); turning = setInterval(turn, TURN); }

  for (const button of buttons) button.addEventListener("click", () => {
    choice = button.dataset.show;
    try { localStorage.setItem(KEY, choice); } catch { /* only for now */ }
    view = "";
    page = 0;
    show();
    start();
  });
  document.addEventListener("refreshed", show);
  addEventListener("resize", show);
  document.fonts?.ready.then(show);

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
  start();
});

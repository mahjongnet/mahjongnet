"use strict";
/* The live view of a tournament on a phone: one part at a time, a search, and somebody's table on top. The pages work without it, only longer. */
document.addEventListener("DOMContentLoaded", () => {
  const awake = document.querySelector("[data-awake]");
  if (awake && navigator.wakeLock) {
    let lock = null, wanted = false;
    const hold = async () => {                                       // browsers end this whenever the page is out of sight
      try { if (wanted && !document.hidden && (!lock || lock.released)) lock = await navigator.wakeLock.request("screen"); } catch { wanted = false; }      // low battery, or not allowed
      awake.setAttribute("aria-pressed", wanted);
    };
    awake.hidden = false;
    awake.addEventListener("click", () => {
      wanted = !wanted;
      if (!wanted) { lock?.release(); lock = null; }
      hold();
    });
    document.addEventListener("visibilitychange", hold);
  }

  const live = document.getElementById("live");
  if (!live) return;
  const mine = document.getElementById("mine"), find = live.querySelector(".find"), key = `follow-${live.dataset.id}`;
  const tabs = [...live.querySelectorAll(".parts a")], names = tabs.map(tab => tab.hash.slice(1));
  const plain = text => text.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
  let pinned = live.dataset.me;
  try { pinned = localStorage.getItem(key) ?? pinned; } catch { /* a private window */ }

  function open(name) {
    live.dataset.tab = name;
    for (const [n, tab] of tabs.entries()) {
      document.getElementById(names[n]).hidden = names[n] !== name;
      if (names[n] === name) tab.setAttribute("aria-current", "true"); else tab.removeAttribute("aria-current");
    }
    search();
  }
  const asked = () => names.includes(location.hash.slice(1)) ? location.hash.slice(1) : live.dataset.first;

  function search() {
    const wanted = plain(find.querySelector("input").value.trim()), here = live.querySelector("section:not([hidden]):is(#tables, #names, #board)");
    for (const row of live.querySelectorAll("#tables [data-row], #names [data-row], #board tbody tr"))
      row.hidden = !!wanted && ![...row.querySelectorAll("[data-name], th")].some(el => plain(el.firstChild.textContent).includes(wanted));
    const rows = here ? [...here.querySelectorAll("[data-row], tbody tr")] : [];
    find.hidden = !rows.length;
    document.getElementById("nobody").hidden = !wanted || !rows.length || rows.some(row => !row.hidden);
  }

  /* Their table, their place and their name, as they stand in the lists below. */
  function pin() {
    const who = pinned && live.querySelector(`#names [data-person="${CSS.escape(pinned)}"]`);
    mine.hidden = !who;
    for (const el of live.querySelectorAll("[data-person], [data-entry]")) el.classList.toggle("me", !!who && (el.dataset.person ?? el.dataset.entry) === pinned);
    if (!who) return;
    const seat = live.querySelector(`#tables [data-entry="${CSS.escape(pinned)}"]`), row = live.querySelector(`#board tr[data-entry="${CSS.escape(pinned)}"]`);
    mine.querySelector("h2").textContent = who.querySelector("[data-name]").textContent;
    mine.querySelector(".meta").textContent = [row && mine.dataset.place.replace("{n}", row.querySelector(".rank").textContent.trim()),
      who.querySelector("[data-where]")?.textContent.trim().replace(/\s+/g, " ")].filter(Boolean).join(" · ");
    const table = seat?.closest(".table").cloneNode(true);
    if (table) table.hidden = false;
    mine.querySelector("[data-seat]").replaceChildren(...table ? [table] : []);
  }
  function choose(id) {
    pinned = id;
    try { localStorage.setItem(key, id); } catch { /* only until the page is closed */ }
    pin();
  }

  live.addEventListener("click", event => {
    const tab = event.target.closest(".parts a"), name = event.target.closest("[data-pin]");
    if (tab) {
      event.preventDefault();
      history.replaceState(null, "", tab.hash);
      open(tab.hash.slice(1));
    } else if (name) {
      choose(name.dataset.pin);
      Site.held = null;                                              // this means to scroll: see site.js
      mine.focus({preventScroll: true});
      scrollTo({top: 0, behavior: "instant"});
    } else if (event.target.closest("[data-unpin]")) choose("");
  });
  find.addEventListener("input", search);
  addEventListener("hashchange", () => open(asked()));
  document.addEventListener("refreshed", () => { pin(); search(); });
  live.classList.add("tabbed");
  pin();
  open(asked());
  if (location.hash) scrollTo({top: 0, behavior: "instant"});
});

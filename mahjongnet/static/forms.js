"use strict";
/* For the forms of events: one box for a venue or any other place, and a long form in steps. Without this file they work too, only less nicely. */

/* While somebody writes a place, the venues that fit. Whatever they write stays as it is if they don't choose one. */
function places(field) {
  const all = JSON.parse(field.dataset.venues), list = field.nextElementSibling, number = document.createElement("input"), MOST = 6;
  const plain = text => text.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
  let found = [], at = -1;
  number.type = "hidden";
  number.name = "venue";
  number.value = field.dataset.chosen;
  field.after(number);
  field.removeAttribute("list");                                     // the browser's own suggestions would cover these
  for (const [name, value] of Object.entries({role: "combobox", "aria-autocomplete": "list", "aria-controls": list.id, "aria-expanded": false, autocomplete: "off"})) field.setAttribute(name, value);

  const hide = () => { list.hidden = true; at = -1; field.setAttribute("aria-expanded", false); field.removeAttribute("aria-activedescendant"); };
  function mark(n) {
    list.children[at]?.setAttribute("aria-selected", false);
    at = n;
    list.children[at].setAttribute("aria-selected", true);
    field.setAttribute("aria-activedescendant", list.children[at].id);
  }
  function choose(venue) {
    field.value = venue.spot;
    number.value = venue.id;
    hide();
  }
  function show() {
    const words = plain(field.value).split(/[\s,]+/).filter(Boolean);
    found = all.filter(venue => words.every(word => plain(venue.spot).includes(word))).slice(0, MOST);
    if (!found.length || number.value) return hide();
    list.replaceChildren(...found.map((venue, n) => {
      const item = document.createElement("li");
      item.id = `${list.id}-${n}`;
      item.setAttribute("role", "option");
      item.setAttribute("aria-selected", false);
      item.textContent = venue.spot;
      item.addEventListener("click", () => choose(venue));
      return item;
    }));
    at = -1;
    list.hidden = false;
    field.setAttribute("aria-expanded", true);
  }
  field.addEventListener("input", () => {
    number.value = all.find(venue => plain(venue.spot) === plain(field.value.trim()))?.id ?? "";
    show();
  });
  field.addEventListener("focus", show);
  field.addEventListener("click", show);
  field.addEventListener("blur", hide);
  field.addEventListener("keydown", event => {
    if (list.hidden || event.isComposing) return;
    const {key} = event;
    if (key === "Escape") hide();
    else if (key === "ArrowDown") mark((at + 1) % found.length);
    else if (key === "ArrowUp") mark((at > 0 ? at : found.length) - 1);
    else if (key === "Enter" && at >= 0) choose(found[at]);
    else return;
    event.preventDefault();
  });
  list.addEventListener("mousedown", event => event.preventDefault());                       // so that the field stays in use
}

/* One part of the form at a time. The phone's own way back leads to the part before. */
function steps(form) {
  const parts = [...form.querySelectorAll("[data-part]")], bar = form.querySelector("[data-steps]"), where = bar.querySelector("[data-where]"), check = form.querySelector("[data-check]");
  const [back, next] = ["back", "next"].map(name => form.querySelector(`[data-${name}]`)), send = form.querySelector("[data-send]"), last = parts.length - 1, key = `form ${location.pathname}`;
  let now = 0;

  const seen = (el, top) => { for (; el !== top; el = el.parentElement) if (el.hidden || getComputedStyle(el).display === "none") return false; return true; };
  function words(node) {                                             // what somebody reads in it, without hints
    if (node.nodeType === Node.TEXT_NODE) return node.data;
    if (node.nodeType !== Node.ELEMENT_NODE || node.matches(".hint, .hidden, svg, input, textarea, ul, datalist") || getComputedStyle(node).display === "none") return "";
    return [...node.childNodes].map(words).join("");
  }
  const said = node => words(node).replace(/\s+/g, " ").trim();
  function value(field) {
    if (field.type !== "date") return field.value.trim();
    return new Date(`${field.value}T12:00`).toLocaleDateString(document.documentElement.lang, {weekday: "long", day: "numeric", month: "long", year: "numeric"});
  }
  function lines(part) {
    const found = [];
    for (const field of part.querySelectorAll("input:not([type=hidden]), textarea")) {
      const choice = field.matches("[type=radio], [type=checkbox]"), group = field.closest("fieldset");
      if (choice ? !field.checked : !field.value.trim()) continue;
      if (!seen(field, part)) continue;
      const own = said(field.labels[0]);
      found.push(choice ? [group ? said(group.querySelector("legend")) : "", own] : [own.replace(/ \([^)]*\)$/, ""), value(field)]);
    }
    const sum = part.querySelector("[data-sum]");
    if (sum && !sum.hidden) found.push(["", sum.textContent]);
    return found;
  }
  function review() {
    check.replaceChildren(...parts.slice(0, last).map((part, n) => {
      const box = document.createElement("section"), head = document.createElement("div"), title = document.createElement("h3"), change = document.createElement("button"), list = document.createElement("dl");
      title.textContent = part.querySelector("h2").textContent;
      change.type = "button";
      change.className = "plain";
      change.textContent = check.dataset.change;
      change.setAttribute("aria-label", `${check.dataset.change}: ${title.textContent}`);
      change.addEventListener("click", () => open(n));
      head.append(title, change);
      list.className = "rules";
      for (const [term, text] of lines(part)) {
        const dt = document.createElement("dt"), dd = document.createElement("dd");
        dt.textContent = term;
        dd.textContent = text;
        if (term) list.append(dt); else dd.className = "both";
        list.append(dd);
      }
      box.append(head, list);
      return box;
    }));
  }
  function show(n, move = true) {
    if (check && n === last) review();                                        // while the others can still be read
    now = n;
    parts.forEach((part, i) => { part.hidden = i !== n; });
    where.textContent = bar.dataset.steps.replace("{n}", n + 1).replace("{all}", parts.length);
    bar.querySelector("progress").value = n + 1;
    back.hidden = !n;
    next.hidden = n === last;
    send.hidden = n !== last;
    if (!move) return;
    Site.held = null;                                                // this means to scroll: see site.js
    form.scrollIntoView({block: "start", behavior: "instant"});
    parts[n].querySelector("h2").focus({preventScroll: true});
  }
  function open(n) { history.pushState({part: n}, ""); show(n); }
  function fine() {                                                  // whether this part can be left
    return [...parts[now].querySelectorAll("input, textarea")].filter(field => seen(field, parts[now]) || field.closest("details:not([open])")).every(field => field.reportValidity());
  }

  form.addEventListener("submit", event => {                         // Enter in a field goes on, too
    if (now === last) return;
    event.preventDefault();
    if (fine()) open(now + 1);
  });
  form.noValidate = true;                                            // the browser can't show what's wrong in a part that's hidden
  send.addEventListener("click", event => {
    const wrong = parts.findIndex(part => [...part.querySelectorAll("input, textarea")].some(field => !field.disabled && !field.checkValidity()));
    if (wrong < 0) return;
    event.preventDefault();
    if (wrong !== last) open(wrong);
    fine();
  });
  next.addEventListener("click", () => fine() && open(now + 1));
  back.addEventListener("click", () => history.back());
  addEventListener("popstate", event => show(Math.min(event.state?.part ?? 0, last)));

  // Whoever leaves to add a venue comes back to what they had written.
  form.querySelector("[data-away]")?.addEventListener("click", () => {
    const kept = [...new FormData(form)].filter(([name]) => !["csrf", "venue", "place"].includes(name));
    try { sessionStorage.setItem(key, JSON.stringify(kept)); } catch { /* it's full, or not allowed */ }
  });
  if (new URLSearchParams(location.search).has("venue")) {
    let kept = [];
    try { kept = JSON.parse(sessionStorage.getItem(key)) || []; sessionStorage.removeItem(key); } catch { /* nothing to put back */ }
    if (kept.length) for (const box of form.querySelectorAll("[type=checkbox]")) box.checked = false;
    kept = kept.sort(([a], [b]) => (b === "ruleset") - (a === "ruleset"));                                                  // as that changes others
    for (const [name, text] of kept) {
      const field = form.elements.namedItem(name);                        // elements.length is how many there are
      if (!field) continue;
      if (field instanceof RadioNodeList || field.matches("[type=radio], [type=checkbox]")) {
        const box = [...form.querySelectorAll(`[name="${name}"]`)].find(el => el.value === text);
        if (box) { box.checked = true; box.dispatchEvent(new Event("change", {bubbles: true})); }
      } else { field.value = text; field.dispatchEvent(new Event("input", {bubbles: true})); }
    }
  }
  form.classList.add("stepped");
  bar.hidden = false;
  history.scrollRestoration = "manual";
  history.replaceState({part: 0}, "");
  show(0, false);
}

document.addEventListener("DOMContentLoaded", () => {
  document.querySelectorAll("[data-venues]").forEach(places);
  document.querySelectorAll("[data-stepped]").forEach(steps);
});

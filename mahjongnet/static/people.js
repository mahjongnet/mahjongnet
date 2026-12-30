"use strict";
/* Suggests people with an account while their name is written, in fields with data-people: one name, or one on each line.
   Where guests can be named too, nobody is chosen before the reader says so, unless there's an @: "Bo" may be a guest, and not @bob. */
document.addEventListener("DOMContentLoaded", () => {
  const list = document.createElement("ul");
  list.className = "people"; list.id = "people"; list.hidden = true;
  list.setAttribute("role", "listbox");
  document.body.append(list);
  let field = null, found = [], at = 0, asked = 0, timer = 0;

  const only = el => "accounts" in el.dataset;                       // guests can't be meant
  /* The line that's being written: where the name in it starts and ends, what it is, and whether it's `sure` to be an account. null if it's too short. */
  function written(el) {
    const {value, selectionStart: caret} = el, start = value.lastIndexOf("\n", caret - 1) + 1, next = value.indexOf("\n", caret);
    const end = next < 0 ? value.length : next, m = /^(\s*(?:\d+\s*[.)]|[-*•])?\s*)(@?)([^@]{0,40})$/.exec(value.slice(start, end));
    if (!m || caret <= start + m[1].length) return null;
    const text = m[3].trim().toLowerCase(), sure = Boolean(m[2]) || only(el);
    return m[2] || text.length > 1 || text && (sure || text > "\x7f") ? {start: start + m[1].length, end, text, sure} : null;           // one Chinese character is a name
  }
  /* Who is in the form already, apart from what's being written. */
  function taken(el, line) {
    const others = [...el.form.querySelectorAll("[data-people]")].map(o => o === el ? el.value.slice(0, line.start) + el.value.slice(line.end) : o.value);
    return new Set([...el.dataset.taken.split(" "), ...others.join("\n").split("\n").map(s => (s.match(/@(\w+)\s*$/) || [])[1]?.toLowerCase())]);
  }

  /* Guests of earlier games, where the page has a list of them. */
  const guestsOf = new Map();
  function guests(el, line) {
    if (line.sure || !guestsOf.has(el)) return [];
    const others = new Set([...el.form.querySelectorAll("[data-people]")].filter(o => o !== el).map(o => o.value.trim().toLowerCase()));
    return guestsOf.get(el).filter(name => { const low = name.toLowerCase(); return low !== line.text && !others.has(low) && ` ${low}`.includes(` ${line.text}`); }).slice(0, 4).map(name => ({name}));
  }

  function hide() {
    clearTimeout(timer);
    asked++;                                                         // an answer that's still on its way comes too late
    list.hidden = true;
    if (field) { field.setAttribute("aria-expanded", false); field.removeAttribute("aria-activedescendant"); }
  }
  function mark(n) {
    at = n;
    [...list.children].forEach((el, i) => el.setAttribute("aria-selected", i === at));
    field.setAttribute("aria-activedescendant", `people-${at}`);
    list.children[at].scrollIntoView({block: "nearest"});
  }
  function show(line) {
    list.replaceChildren(...found.map((person, i) => {
      const el = document.createElement("li"), name = document.createElement("strong"), username = document.createElement("span");
      el.id = `people-${i}`; el.setAttribute("role", "option");
      name.textContent = person.name; username.textContent = person.username ? `@${person.username}` : field.dataset.guest; username.className = "meta";
      el.append(name, " ", username);
      el.addEventListener("click", () => choose(person));
      return el;
    }));
    if (!found.length) {
      const el = document.createElement("li");
      el.className = "nobody"; el.textContent = field.dataset.people;
      list.append(el);
    }
    const box = field.getBoundingClientRect(), style = getComputedStyle(field);
    const lines = field.value.slice(0, line.start).split("\n").length;  // under the line that's being written
    const below = field.matches("textarea") ? Math.min(box.height, parseFloat(style.paddingTop) + lines * parseFloat(style.lineHeight) - field.scrollTop) : box.height;
    list.style.top = `${box.top + scrollY + below + 4}px`; list.style.left = `${box.left + scrollX}px`; list.style.width = `${box.width}px`;
    list.hidden = false;
    field.setAttribute("aria-expanded", true);
    field.removeAttribute("aria-activedescendant");
    at = -1;
    if (found.length && line.sure) mark(0);
  }
  async function ask() {
    const line = written(field), mine = ++asked;
    if (!line) { hide(); return; }
    let people = [];
    try {
      const response = await fetch(`/people?q=${encodeURIComponent(line.text)}`);
      if (!response.ok) throw 0;
      people = await response.json();
    } catch { /* no connection: only guests */ if (line.sure) { if (mine === asked) hide(); return; } }
    if (mine !== asked) return;
    const already = taken(field, line);
    found = [...people.filter(person => !already.has(person.username)), ...guests(field, line)];
    if (!found.length && (people.length || !line.sure) || line.sure && found.length === 1 && found[0].username === line.text) { hide(); return; }      // nothing left to choose
    show(line);
  }
  function choose(person) {
    const line = written(field);
    if (!line) { hide(); return; }
    const last = field.matches("textarea") && line.end === field.value.length;                        // on to the next name
    field.setRangeText(`${person.username ? `@${person.username}` : person.name}${last ? "\n" : ""}`, line.start, line.end, "end");
    hide();
    field.focus();
  }

  for (const el of document.querySelectorAll("[data-people]")) {
    el.setAttribute("aria-autocomplete", "list"); el.setAttribute("aria-controls", "people"); el.setAttribute("aria-expanded", false);
    if (el.matches("input")) el.setAttribute("role", "combobox");
    if (el.list) {                                                   // the browser's own suggestions would cover these
      guestsOf.set(el, [...el.list.options].map(option => option.value));
      el.removeAttribute("list");
    }
    el.addEventListener("input", () => {
      field = el;
      if (!written(el)) { hide(); return; }
      clearTimeout(timer);
      timer = setTimeout(ask, 120);
    });
    el.addEventListener("keydown", event => {
      if (list.hidden || event.isComposing) return;
      const {key} = event;
      if (key === "Escape") hide();
      else if (!found.length) return;
      else if (key === "ArrowDown" || key === "ArrowUp") mark(key === "ArrowDown" ? (at + 1) % found.length : (at > 0 ? at : found.length) - 1);
      else if (at < 0) return;                                       // what was written stays
      else if (key === "Enter" || key === "Tab" && !event.shiftKey) choose(found[at]);
      else return;
      event.preventDefault();
    });
    el.addEventListener("blur", hide);
  }
  list.addEventListener("mousedown", event => event.preventDefault());   // so that the field stays in use
  addEventListener("resize", () => list.hidden || !field || hide());
});

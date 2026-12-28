"use strict";
/* Suggests people with an account after an @, in fields with data-people: one name, or one on each line. */
document.addEventListener("DOMContentLoaded", () => {
  const list = document.createElement("ul");
  list.className = "people"; list.id = "people"; list.hidden = true;
  list.setAttribute("role", "listbox");
  document.body.append(list);
  let field = null, found = [], at = 0, asked = 0, timer = 0;

  /* The line that's being written, from its @ on: where it starts and ends, and what's in it. null if there's no @. */
  function written(el) {
    const {value, selectionStart: caret} = el, start = value.lastIndexOf("\n", caret - 1) + 1, next = value.indexOf("\n", caret);
    const end = next < 0 ? value.length : next, m = /^(\s*(?:\d+\s*[.)]|[-*•])?\s*)@(.{0,40})$/.exec(value.slice(start, end));
    return m && caret > start + m[1].length ? {start: start + m[1].length, end, text: m[2].trim().toLowerCase()} : null;
  }
  /* Who is in the form already, apart from what's being written. */
  function taken(el, line) {
    const others = [...el.form.querySelectorAll("[data-people]")].map(o => o === el ? el.value.slice(0, line.start) + el.value.slice(line.end) : o.value);
    return new Set([...el.dataset.taken.split(" "), ...others.join("\n").split("\n").map(s => (s.match(/@(\w+)\s*$/) || [])[1]?.toLowerCase())]);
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
      name.textContent = person.name; username.textContent = `@${person.username}`; username.className = "meta";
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
    if (found.length) mark(0);
  }
  async function ask() {
    const line = written(field), mine = ++asked;
    if (!line) { hide(); return; }
    let people;
    try {
      const response = await fetch(`/people?q=${encodeURIComponent(line.text)}`);
      if (!response.ok) throw 0;
      people = await response.json();
    } catch { if (mine === asked) hide(); return; }
    if (mine !== asked) return;
    const already = taken(field, line);
    found = people.filter(person => !already.has(person.username));
    if (!found.length && people.length || found.length === 1 && found[0].username === line.text) { hide(); return; }      // nothing left to choose
    show(line);
  }
  function choose(person) {
    const line = written(field);
    if (!line) { hide(); return; }
    const last = field.matches("textarea") && line.end === field.value.length;                        // on to the next name
    field.setRangeText(`@${person.username}${last ? "\n" : ""}`, line.start, line.end, "end");
    hide();
    field.focus();
  }

  for (const el of document.querySelectorAll("[data-people]")) {
    el.setAttribute("aria-autocomplete", "list"); el.setAttribute("aria-controls", "people"); el.setAttribute("aria-expanded", false);
    if (el.matches("input")) el.setAttribute("role", "combobox");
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
      else if (key === "ArrowDown" || key === "ArrowUp") mark((at + (key === "ArrowDown" ? 1 : found.length - 1)) % found.length);
      else if (key === "Enter" || key === "Tab" && !event.shiftKey) choose(found[at]);
      else return;
      event.preventDefault();
    });
    el.addEventListener("blur", hide);
  }
  list.addEventListener("mousedown", event => event.preventDefault());   // so that the field stays in use
  addEventListener("resize", () => list.hidden || !field || hide());
});

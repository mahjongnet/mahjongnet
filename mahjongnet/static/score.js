"use strict";
/* The form for a hand. A new hand is first kept on the phone, then sent, and only forgotten once the server has it. */
document.addEventListener("DOMContentLoaded", () => {
  const form = document.getElementById("score"), source = document.getElementById("score-data");
  if (!form) return;
  const {path, most, rules, winds, texts} = JSON.parse(source.textContent);
  const $ = id => document.getElementById(id);
  const say = (text, values) => text.replace(/\{(\w+)\}/g, (all, key) => key in values ? values[key] : all);
  const signed = n => (n > 0 ? "+" : n < 0 ? "−" : "") + Math.abs(n);
  const checked = name => form.querySelector(`input[name="${name}"]:checked`)?.value;
  const step = name => form.querySelector(`[data-step="${name}"]`);
  let editing = null;                                                // the hand that's being corrected

  // ---- hands that haven't been sent

  const KEY = `mahjongnet:${path}`;
  let queue = [];
  try { queue = JSON.parse(localStorage.getItem(KEY)) || []; } catch { /* only kept while the page is open */ }
  function keep() {
    try { queue.length ? localStorage.setItem(KEY, JSON.stringify(queue)) : localStorage.removeItem(KEY); } catch { /* as above */ }
  }
  const done = () => Number($("state").dataset.hands);
  const canScore = () => Boolean($("state").dataset.can);

  function showQueue() {
    $("pending").replaceChildren(...queue.map((item, i) => {
      const el = $("pending-item").content.firstElementChild.cloneNode(true), n = done() + i + 1;
      el.firstElementChild.textContent = item.refused ? say(texts.refused, {n, why: item.refused}) : say(texts.waiting, {n});
      el.lastElementChild.hidden = !item.refused;
      el.addEventListener("click", event => {
        const what = event.target.dataset.do;
        if (what === "again") { delete item.refused; }
        else if (what === "drop" && confirm(texts.drop)) { queue.splice(queue.indexOf(item), 1); }
        else return;
        keep(); update(); send();
      });
      return el;
    }));
  }

  const post = (address, body) => fetch(address, {method: "POST", body: JSON.stringify(body), signal: Site.timeout(15000),
    headers: {"Content-Type": "application/json", "X-MahjongNet": "1"}});
  const why = async response => { try { return (await response.json()).error; } catch { return response.status; } };

  let sending = false;
  async function send() {
    if (sending) return;
    sending = true;
    try {
      while (queue.length && !queue[0].refused) {                    // in order, because the deal passes with each hand
        const item = queue[0];
        let response;
        try { response = await post(`${path}/hands`, item.body); } catch { response = null; }
        if (!response || response.status >= 500 || response.status === 429) { $("offline").hidden = false; break; }
        $("offline").hidden = true;
        if (response.ok) {
          queue.splice(queue.indexOf(item), 1);
          $("state").dataset.hands = done() + 1;                     // in case the connection goes before the page is updated
        }
        else item.refused = String(await why(response));
        keep();
        await Site.refresh(true);
      }
    } finally { sending = false; }
    update();
  }

  // ---- the form

  function chosen() {
    const found = {};
    for (const box of form.querySelectorAll('input[name="pattern"]:checked')) found[box.value] = 1;
    if (Number(form.honors.value)) found["value-honor"] = Number(form.honors.value);
    return found;
  }
  function choose(patterns) {
    for (const box of form.querySelectorAll('input[name="pattern"]')) box.checked = box.value in patterns;
    form.honors.value = patterns["value-honor"] || 0;
  }

  /* What's been filled in, as the server wants it. null if something is missing. */
  function result() {
    const winner = checked("winner"), how = checked("how"), responsible = checked("responsible");
    if (winner === undefined) return null;
    if (winner === "none") return {winner: null};
    if (how === undefined) return null;
    const found = {winner: Number(winner), discarder: how === "self" ? null : Number(how),
                   responsible: how === "self" ? "discarder" : /^\d$/.test(responsible) ? Number(responsible) : responsible};
    if (checked("mode") === "patterns") return {...found, patterns: chosen()};
    return form.points.value ? {...found, points: Number(form.points.value)} : null;
  }

  function hide(option, hidden) {
    option.hidden = hidden;
    const input = option.querySelector("input");
    if (hidden && input.checked) input.checked = false;
  }

  function update() {
    showQueue();
    const number = editing ? editing.number : done() + queue.length, east = number % 4;
    form.hidden = !editing && (!canScore() || number >= most);
    $("score-title").textContent = say(editing ? texts.correcting : texts.hand, {n: number + 1});
    for (const el of form.querySelectorAll("[data-wind]")) el.textContent = winds[(Number(el.dataset.wind) - east + 4) % 4];

    const winner = checked("winner"), won = winner !== undefined && winner !== "none";
    step("how").hidden = !won;
    for (const el of step("how").querySelectorAll(":scope > .picks > [data-seat]")) hide(el, el.dataset.seat === winner);
    const how = checked("how"), discard = won && how !== undefined && how !== "self";
    step("responsible").hidden = !discard;
    for (const el of step("responsible").querySelectorAll("[data-seat]")) hide(el, el.dataset.seat === winner || el.dataset.seat === how);
    if (!discard || checked("responsible") === undefined) form.querySelector('input[name="responsible"][value="discarder"]').checked = true;
    step("value").hidden = !won || how === undefined;
    const mode = checked("mode");
    for (const el of form.querySelectorAll("[data-mode]")) el.hidden = el.dataset.mode !== mode;

    const fits = key => {
      const needs = rules.patterns[key].win;
      if (needs && how !== undefined && (needs === "self-draw") !== (how === "self")) return false;
      if (key === "blessing-of-heaven" && Number(winner) !== east) return false;
      return !(key === "blessing-of-earth" && Number(how) !== east);
    };
    const boxes = [...form.querySelectorAll('input[name="pattern"]')];
    for (const box of boxes) if (box.checked && !fits(box.value)) box.checked = false;
    const have = chosen();
    for (const box of boxes) box.disabled = !box.checked && !(fits(box.value) && ZungJung.allowed(rules, have, box.value));
    const honors = ZungJung.mostHonors(rules, have);
    for (const option of form.honors.options) option.disabled = Number(option.value) > honors;

    // What it comes to
    const now = result();
    let text = "", changes = null;
    if (now && now.winner === null) { text = texts.draw; changes = [0, 0, 0, 0]; }
    else if (now) {
      const value = now.patterns ? ZungJung.value(rules, now.patterns) : {points: now.points};
      if (!now.patterns && !ZungJung.possible(rules, value.points)) text = say(texts.wrong, {n: value.points});
      else if (value.points < rules.minimum) text = say(texts.low, {n: rules.minimum});
      else { text = say(value.limit ? texts.limit : texts.value, {n: value.points}); changes = ZungJung.settle(rules, now, value.points); }
    }
    $("preview-value").textContent = text;
    $("preview").hidden = !changes || now.winner === null;
    if (changes) $("preview").querySelectorAll("strong").forEach((el, seat) => { el.textContent = signed(changes[seat]); });
    $("save").disabled = !changes;
    $("cancel").hidden = !editing;
  }

  function clear() {
    editing = null;
    form.reset();
    for (const el of form.querySelectorAll("details[open]")) el.open = false;
    $("score-error").hidden = true;
    update();
  }

  form.addEventListener("change", event => {
    const {name, value, checked: on} = event.target;
    if (name === "pattern" && on) {
      const before = chosen();
      delete before[value];
      choose(ZungJung.add(rules, before, value));
    }
    $("score-error").hidden = true;
    update();
  });
  form.points.addEventListener("input", update);
  $("cancel").addEventListener("click", clear);

  function newId() {                                                 // crypto.randomUUID needs HTTPS
    return [...crypto.getRandomValues(new Uint8Array(16))].map(n => n.toString(16).padStart(2, "0")).join("");
  }

  async function change(address, body) {
    let response = null;
    try { response = await post(address, body); } catch { /* no connection */ }
    const problem = !response ? texts.offline : response.ok ? "" : String(await why(response));
    if (!problem) clear();
    if (response) await Site.refresh(true);
    return problem;
  }

  form.addEventListener("submit", async event => {
    event.preventDefault();
    const now = result();
    if (!now || $("save").disabled) return;
    $("save").disabled = true;
    if (editing) {
      const problem = await change(`${path}/hands/${editing.id}`, {...now, revision: editing.revision});
      if (problem) { $("score-error").textContent = problem; $("score-error").hidden = false; $("save").disabled = false; }
      return;
    }
    queue.push({body: {...now, id: newId()}});
    keep();
    clear();
    window.scrollTo({top: 0});
    send();
  });

  document.addEventListener("click", async event => {
    const {correct, remove} = event.target.dataset;
    if (correct) {
      clear();
      editing = JSON.parse(correct);
      const {winner, discarder, responsible, patterns, points} = editing.result;
      const pick = (name, value) => { form.querySelector(`input[name="${name}"][value="${value}"]`).checked = true; };
      pick("winner", winner === null ? "none" : winner);
      if (winner !== null) {
        pick("how", discarder === null ? "self" : discarder);
        pick("responsible", responsible);
        step("responsible").open = responsible !== "discarder";
        pick("mode", patterns ? "patterns" : "points");
        if (patterns) choose(patterns); else form.points.value = points;
      }
      update();
      form.scrollIntoView();
    } else if (remove && confirm(texts.remove)) {
      const {id, revision} = JSON.parse(remove);
      const problem = await change(`${path}/hands/${id}/remove`, {revision});
      if (problem) alert(problem);
    }
  });

  document.addEventListener("refreshed", update);
  window.addEventListener("online", send);
  setInterval(send, 10000);
  update();
  send();

  // Keep this page for when there's no connection.
  if (navigator.serviceWorker) {
    navigator.serviceWorker.register("/sw.js").then(() => navigator.serviceWorker.ready).then(async () => {
      const cache = await caches.open("mahjongnet-1");
      const page = await fetch(path, {headers: {"X-Live": "all"}});
      if (page.ok) await cache.put(path, page);
      await cache.addAll([...document.querySelectorAll("script[src], link[href]")].map(el => el.src || el.href));
    }).catch(() => {});
  }
});

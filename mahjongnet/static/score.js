"use strict";
/* The form for a hand. A new hand is first kept on the phone, then sent, and only forgotten once the server has it. */
document.addEventListener("DOMContentLoaded", () => {
  const form = document.getElementById("score"), source = document.getElementById("score-data");
  if (!form) return;
  const {path, ruleset, most, players, seats, rules, winds, names, texts} = JSON.parse(source.textContent);
  const zungJung = ruleset === "zung-jung", orama = ruleset === "orama-108", mcr = ruleset === "mcr", riichi = ruleset === "riichi";
  const Rules = orama ? Orama : mcr ? Mcr : riichi ? Riichi : ZungJung;                               // the page only loads its own
  const $ = id => document.getElementById(id);
  const say = (text, values) => text.replace(/\{(\w+)\}/g, (all, key) => key in values ? values[key] : all);
  const signed = n => (n > 0 ? "+" : n < 0 ? "−" : "") + Math.abs(n);
  const checked = name => form.querySelector(`input[name="${name}"]:checked`)?.value;
  const step = name => form.querySelector(`[data-step="${name}"]`);
  const none = () => orama ? {hand: [], melds: [], jokers: 0, flowers: []} : {hand: [], melds: []};
  const JOKER = "0j";
  let unsure = [];                                                   // tiles that were hard to read in a photo
  let tiles = none();                                                // in the order they were picked, and `win`
  let editing = null;                                                // the hand that's being corrected

  // ---- hands that haven't been sent

  const KEY = `mahjongnet:${path}`;
  let queue = [];
  try { queue = JSON.parse(localStorage.getItem(KEY)) || []; } catch { /* only kept while the page is open */ }
  function keep() {
    try { queue.length ? localStorage.setItem(KEY, JSON.stringify(queue)) : localStorage.removeItem(KEY); } catch { /* as above */ }
  }
  const done = () => Number($("state").dataset.hands);
  /* What the next hand starts with: see scoring/deals.py. */
  const after = (state, result) => riichi ? Riichi.after(state, result) : {deals: state.deals + 1};
  const atServer = () => JSON.parse($("state").dataset.state);
  const stateNow = () => editing ? editing.state : queue.reduce((state, item) => after(state, item.body), atServer());
  const canScore = () => Boolean($("state").dataset.can);

  function showQueue() {
    for (const button of document.querySelectorAll("[data-when-sent]")) button.disabled = queue.length > 0;
    for (const el of document.querySelectorAll("[data-next-wind]")) el.textContent = winds[(Number(el.dataset.nextWind) - atServer().deals % 4 + 4) % 4];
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
          $("state").dataset.state = JSON.stringify(after(atServer(), item.body));
        }
        else item.refused = String(await why(response));
        keep();
        await Site.refresh(true);
      }
    } finally { sending = false; }
    update();
  }

  // ---- the form

  /* Which wind a seat has in this hand, from 0 for east. */
  const windOf = seat => (Number(seat) - stateNow().deals % 4 + 4) % 4;

  function chosen() {
    const found = orama ? OramaTiles.bonuses(tiles.jokers, checked("use"), tiles.flowers, windOf(checked("winner"))) : {};
    for (const box of form.querySelectorAll('input[name="pattern"]:checked')) found[box.value] = 1;
    for (const select of form.querySelectorAll("[data-times]")) if (Number(select.value)) found[select.dataset.times] = Number(select.value);
    const honors = zungJung ? form.querySelectorAll('input[name="honor"]:checked').length : 0;
    if (honors) found["value-honor"] = honors;
    return found;
  }
  /* A Riichi hand's yaku. One that isn't said to be open is concealed, so drawing the winning tile counts beside another yaku. */
  function yakuOf() {
    const found = chosen();
    if (checked("how") === "self" && !found["open-hand"] && Riichi.wins(found)) found["fully-concealed"] = 1;
    return found;
  }
  // ---- what's noted while a hand of ORAMA is played

  const NOTES = `${KEY}:notes`, deadBoxes = [...form.querySelectorAll("[data-dead]")];
  const extra = (what, seat) => form.querySelector(`[data-extra="${what}"][data-seat="${seat}"]`);
  const next = () => done() + queue.length;
  let notedAt = 0;                                                   // the hand that they're for
  function setNotes({kongs, fouls, dead} = {}) {
    for (const seat of [0, 1, 2, 3]) {
      extra("closed", seat).value = kongs?.[seat][0] || 0;
      extra("open", seat).value = kongs?.[seat][1] || 0;
      extra("fouls", seat).value = fouls?.[seat] || 0;
      deadBoxes[seat].checked = Boolean(dead?.[seat]);
    }
  }
  /* As they were noted, also if the winner's kongs are counted from the tiles. */
  function getNotes() {
    const count = what => [0, 1, 2, 3].map(seat => Number(extra(what, seat).value)), closed = count("closed"), open = count("open"), fouls = count("fouls");
    return {kongs: closed.map((n, seat) => [n, open[seat]]), fouls, dead: deadBoxes.map((box, seat) => box.checked && !fouls[seat])};
  }
  const anyNotes = ({kongs, fouls, dead}) => kongs.flat().some(Boolean) || fouls.some(Boolean) || dead.some(Boolean);
  /* If a hand was removed they're still for the next one. If one was added, on whatever phone, that was theirs. */
  function loadNotes() {
    let kept = null;
    try { kept = JSON.parse(localStorage.getItem(NOTES)); } catch { /* only kept while the page is open */ }
    const right = kept && kept.number >= next() && kept.seats === String(seats || "");
    setNotes(right ? kept : {});
    notedAt = next();
  }
  function keepNotes() {
    if (editing) return;
    if (next() > notedAt) setNotes();
    notedAt = next();
    const notes = getNotes();
    try {
      if (anyNotes(notes)) localStorage.setItem(NOTES, JSON.stringify({...notes, number: notedAt, seats: String(seats || "")}));
      else localStorage.removeItem(NOTES);
    } catch { /* as above */ }
  }
  function showNotes(winner) {
    const notes = getNotes(), any = anyNotes(notes), who = editing?.names || players;
    const text = say(texts.noted, {what: who.map((name, seat) => {
      const each = Object.entries({closed: notes.kongs[seat][0], open: notes.kongs[seat][1], fouls: notes.fouls[seat]}).filter(([, n]) => n).map(([what, n]) => `${texts.extras[what]} · ${n}`);
      if (notes.dead[seat] || notes.fouls[seat]) each.push(texts.extras.dead);
      return each.length ? `${name}: ${each.join(", ")}` : "";
    }).filter(Boolean).join("; ")});
    $("noted").hidden = !any;
    const gained = Rules.settle(rules, {winner: null, discarder: null, ...notes}, 0).map((n, seat) => n ? `${who[seat]} ${signed(n)}` : "").filter(Boolean);
    $("noted").textContent = any ? [text, ...(gained.length ? [say(texts.gained, {what: gained.join(" · ")})] : [])].join(". ") : "";
    step("asks").hidden = winner === undefined;
    $("asks").textContent = any ? text : texts.unnoted;
    deadBoxes.forEach((box, seat) => { box.disabled = box.indeterminate = notes.fouls[seat] > 0; box.closest("label").classList.toggle("implied", box.disabled); });
    for (const radio of form.querySelectorAll('input[name="winner"]')) radio.disabled = !radio.checked && Boolean(notes.dead[radio.value] || notes.fouls[radio.value]);
    const noted = /^\d$/.test(winner) && checked("mode") === "tiles" ? notes.kongs[winner] : [0, 0], counted = OramaTiles.kongs(tiles);
    $("kongs-differ").hidden = noted[0] + noted[1] === 0 || Tiles.left(tiles) !== 0 || String(noted) === String(counted);
    $("kongs-differ").textContent = say(texts.differ, {n: noted[0] + noted[1], m: counted[0] + counted[1]});
  }
  $("to-notes")?.addEventListener("click", () => { $("notes").open = true; step("extras").scrollIntoView(); });

  /* Kongs, fouls and dead hands, for each seat. */
  function extras() {
    if (!step("extras")) return {};
    const count = what => [0, 1, 2, 3].map(seat => Number(form.querySelector(`[data-extra="${what}"][data-seat="${seat}"]`)?.value || 0));
    const closed = count("closed"), open = count("open"), fouls = count("fouls"), found = {};
    if (orama && checked("mode") === "tiles" && /^\d$/.test(checked("winner"))) [closed[checked("winner")], open[checked("winner")]] = OramaTiles.kongs(tiles);
    if (closed.some(Boolean) || open.some(Boolean)) found.kongs = closed.map((n, seat) => [n, open[seat]]);
    if (fouls.some(Boolean)) found.fouls = fouls;
    const dead = deadBoxes.map((box, seat) => box.checked && !fouls[seat]);
    if (dead.some(Boolean)) found.dead = dead;
    return found;
  }
  /* What tiles don't show. Those that count several times are in it as often. */
  const lucky = () => Object.entries(chosen()).filter(([key]) => rules.patterns[key].lucky).flatMap(([key, n]) => Array(n).fill(key));
  const boxes = name => [...form.querySelectorAll(`input[name="${name}"]:checked`)].map(box => Number(box.value));
  /* Who had declared riichi. If several win, that's asked with the first. */
  const NEED_RIICHI = ["double-riichi", "ippatsu"];
  const declared = () => stateNow().same?.riichi || boxes("riichi");
  /* The patterns of the tiles, or null. */
  const patternsOfTiles = () => ofTiles()?.patterns || null;
  function ofTiles() {
    if (Tiles.left(tiles)) return null;
    const {deals} = stateNow(), winner = Number(checked("winner")), wind = windOf(winner), table = Math.floor(deals / 4) % 4, self = checked("how") === "self";
    const luck = lucky(), has = riichi && declared().includes(winner);
    const asked = JSON.stringify([tiles, wind, table, self, luck, has]);                                // it's asked several times, and some take a while
    if (asked !== before) {
      const once = luck.filter(key => key !== "dora" && key !== "flower"), more = luck.length - once.length;
      before = asked;
      if (riichi) answer = RiichiTiles.patterns(rules, tiles, wind, table, self, has, once, more);
      else {
        const patterns = orama ? OramaTiles.patterns(rules, tiles, wind, table, self) : mcr ? McrTiles.patterns(rules, tiles, wind, table, self, once, more)
          : Tiles.patterns(rules, tiles, wind, self, luck);
        answer = patterns && {patterns};
      }
    }
    return answer;
  }
  let before = "", answer = null;
  function choose(patterns) {
    const either = orama && patterns["other-dragon"] || 0;           // from before the white and green ones had buttons of their own
    if (either) patterns = {...patterns, "white-dragon": 1, ...(either > 1 && {"green-dragon": 1})};
    if (orama) $("which-dragon").hidden = either !== 1;
    for (const box of form.querySelectorAll('input[name="pattern"]')) box.checked = box.value in patterns;
    for (const select of form.querySelectorAll("[data-times]")) select.value = patterns[select.dataset.times] || 0;
    if (zungJung) form.plain.checked = !Object.keys(patterns).length;
    if (orama) form.querySelector(`input[name="use"][value="${OramaTiles.fromBonuses(patterns, 0).use}"]`).checked = true;
  }

  // ---- Zung Jung: each set of dragons, and of the winner's own wind, has a button

  const HONORS = {red: "7z", green: "6z", white: "5z"}, honorBox = value => form.querySelector(`input[name="honor"][value="${value}"]`);
  const dragonsIn = () => Object.keys(HONORS).filter(value => honorBox(value).checked).length;
  function tickDragons(n) { for (const value in HONORS) if (dragonsIn() < n) honorBox(value).checked = true; }
  /* Those in the picked tiles. */
  function honorsOfTiles() {
    const has = tile => tiles.hand.filter(t => t === tile).length >= 3 || tiles.melds.some(m => m.kind !== "sequence" && m.tile === tile);
    for (const value in HONORS) honorBox(value).checked = has(HONORS[value]);
    honorBox("wind").checked = has(`${windOf(checked("winner")) + 1}z`);
  }
  /* A hand that's corrected only says how many there were. */
  function someHonors(patterns) {
    const n = patterns["value-honor"] || 0, dragons = Math.min(n, patterns["small-three-dragons"] ? 2 : 3);
    for (const value of [...Object.keys(HONORS), "wind"]) honorBox(value).checked = false;
    tickDragons(dragons);
    honorBox("wind").checked = n > dragons;
    $("which-honors").hidden = !n || n === 4;
  }
  function honorStep(have, winner) {
    const {"value-honor": n = 0, ...others} = have, room = Rules.mostHonors(rules, others) - n;
    for (const value of [...Object.keys(HONORS), "wind"]) {
      const box = honorBox(value), dragon = value in HONORS;
      box.disabled = box.checked ? dragon && Boolean(have["big-three-dragons"]) : room < 1 || dragon && Boolean(have["small-three-dragons"]) && dragonsIn() > 1;
    }
    if (/^\d$/.test(winner)) {
      const wind = windOf(winner), use = $("own-wind").querySelector("use");
      use.setAttribute("href", use.getAttribute("href").replace(/#.*/, `#t${wind + 1}z`));
      $("own-wind").querySelector("b").textContent = say(texts.ownWind, {wind: winds[wind]});
    }
    $("no-patterns").hidden = checked("mode") !== "patterns" || Object.keys(have).length > 0;
    if (Object.keys(have).length) form.plain.checked = false;
    for (const more of form.querySelectorAll("details.patterns")) if (more.querySelector("input:checked")) more.open = true;
  }

  /* ORAMA: which tile is the joker is asked if the hand's tiles are picked. `tiles.joker` is that tile, "r" or "b" for the flowers of
     that color, "none" if the winner had none, or missing. That's also so in hands from before it was asked. */
  const NORMAL = /^\d[mpsz]$/;
  const jokerTile = () => NORMAL.test(tiles.joker) ? tiles.joker : null;
  const jokerMissing = () => orama && !tiles.joker && !tiles.jokers;
  let choosing = false;
  /* Tiles that are in the hand already become jokers, and the ones that were jokers are ordinary tiles again. */
  function setJoker(joker) {
    const flowers = /^[rb]$/, old = tiles.joker;
    if (jokerTile() && joker !== old) { tiles.hand.push(...Array(tiles.jokers).fill(old)); tiles.jokers = 0; }
    else if (joker === "none" || flowers.test(old) && !flowers.test(joker)) tiles.jokers = 0;
    tiles.joker = joker;
    if (joker !== old) while (tiles.jokers < 4 && tiles.hand.includes(joker)) { tiles.hand.splice(tiles.hand.indexOf(joker), 1); tiles.jokers++; }
    choosing = false;
    update();
  }
  function jokerStep(mode) {
    $("which-joker").hidden = mode !== "tiles";
    $("joker-count").hidden = mode === "tiles";
    if (mode === "tiles" && tiles.joker) tiles.flowers = tiles.flowers.filter(f => f[1] !== tiles.joker);
    for (const button of form.querySelectorAll("[data-flower]")) button.disabled = mode === "tiles" && button.dataset.flower[1] === tiles.joker;
    $("joker-is").hidden = !tiles.joker || choosing;
    $("jokers-are").hidden = Boolean(tiles.joker) && !choosing;
    $("joker-is").querySelector(".tiles").replaceChildren(...(jokerTile() ? [picture(tiles.joker)] : []));
    $("joker-is").querySelector("strong").textContent = texts.jokerIs[tiles.joker] || "";
    const open = tiles.melds.flatMap(inMeld);
    for (const button of form.querySelectorAll("[data-joker]")) button.disabled = open.includes(button.dataset.joker);
  }

  /* ORAMA: jokers and flowers are asked for as they are, and what they count for is shown. */
  function bonusStep(mode, self) {
    jokerStep(mode);
    const ofHand = mode === "tiles" && patternsOfTiles(), room = mode === "tiles" ? Math.max(0, tiles.jokers + Tiles.left(tiles)) : 4;
    for (const input of form.querySelectorAll('input[name="jokers"]')) {
      input.checked = Number(input.value) === tiles.jokers;
      input.disabled = !input.checked && Number(input.value) > room;
    }
    const {joker, "joker-pair": pair, "joker-triplet": triplet, ...others} = chosen();
    $("joker-use").hidden = mode !== "patterns" || tiles.jokers < 2 || tiles.jokers > 3;
    for (const input of form.querySelectorAll('input[name="use"]')) {
      hide(input.closest(".pick"), input.value === "joker-triplet" && tiles.jokers < 3);
      input.disabled = !input.checked && input.value !== "other" && !Rules.allowed(rules, others, input.value);
    }
    $("no-honors").hidden = mode !== "patterns" || tiles.flowers.length > 0;
    const all = ofHand || Rules.complete(rules, mode === "tiles" ? OramaTiles.bonuses(tiles.jokers, "other", tiles.flowers, windOf(checked("winner"))) : chosen(), self);
    const each = Object.entries(Rules.pointsOf(rules, all)).filter(([key]) => /joker|flower/.test(key));
    $("bonus").textContent = [say(texts.bonus, {n: each.reduce((sum, [, n]) => sum + n, 0)}), ...each.map(([key, n]) => `${names[key]} · ${n}`)].join("\n");
  }

  /* What's been filled in, as the server wants it. null if something is missing. */
  function result() {
    const winner = checked("winner"), how = checked("how"), responsible = checked("responsible");
    if (winner === undefined) return null;
    if (winner === "chombo") return checked("chombo") === undefined ? null : {winner: null, chombo: Number(checked("chombo"))};
    if (winner === "none") return {winner: null, ...extras(), ...(riichi && {riichi: boxes("riichi"), tenpai: [...new Set([...boxes("tenpai"), ...boxes("riichi")])]})};
    if (how === undefined) return null;
    const found = {winner: Number(winner), discarder: how === "self" ? null : Number(how),
                   responsible: how === "self" || !step("responsible") ? "discarder" : /^\d$/.test(responsible) ? Number(responsible) : responsible, ...extras()};
    if (riichi) {
      const liable = step("liable").hidden ? "none" : checked("liable");
      Object.assign(found, {riichi: declared()}, form.more.checked && {more: true}, liable !== "none" && {liable: Number(liable)});
    }
    if (orama && checked("mode") === "tiles") {
      const {joker, ...others} = tiles;
      return !jokerMissing() && patternsOfTiles() && {...found, tiles: joker && joker !== "none" ? tiles : others, lucky: lucky()};
    }
    if (checked("mode") === "tiles") return patternsOfTiles() && {...found, tiles, lucky: lucky()};
    if (zungJung && checked("mode") === "patterns" && !form.plain.checked && !Object.keys(chosen()).length) return null;
    if (riichi) {
      const fu = fuNow();
      if (!fu) return null;
      if (checked("mode") === "patterns") return {...found, patterns: yakuOf(), fu};
      return {...found, han: Number(form.han.value), fu};
    }
    if (checked("mode") === "patterns") return {...found, patterns: chosen()};
    return form.points.value ? {...found, points: Number(form.points.value)} : null;
  }

  // ---- Riichi: fu, once the han are known

  const answered = name => checked(`fu-${name}`);
  const allOf = () => Riichi.complete(rules, yakuOf(), checked("how") === "self", declared().includes(Number(checked("winner"))));
  /* Why the fu needn't be counted: "early" as there are no han yet, "pinfu", "pairs", or "han" if they make no difference. "" if they must. */
  function settled() {
    if (checked("mode") === "points") return !form.han.value ? "early" : Number(form.han.value) >= 5 ? "han" : "";
    const all = allOf();
    if (!Riichi.wins(all)) return "early";
    return all.pinfu ? "pinfu" : all["seven-pairs"] ? "pairs" : Riichi.hanOf(rules, all) >= 4 ? "han" : "";    // 4 han and 30 fu are a mangan
  }
  /* What the guide's answers come to so far. Without `fu` some are missing. */
  function guided() {
    const typed = checked("mode") === "points", self = checked("how") === "self", four = Number(form.han.value) === 4, shape = typed ? answered("shape") : "neither";
    if (typed && shape !== "neither") return shape === "pinfu" ? {fu: self ? 20 : 30} : shape === "pairs" ? {fu: 25} : {};
    if (typed && four) return {fu: 30, enough: true};
    const has = declared().includes(Number(checked("winner"))), all = typed ? {} : allOf();
    const closed = typed ? (has ? "closed" : answered("closed")) : all["open-hand"] ? "open" : "closed";
    const count = all["all-triplets"] ? 4 : answered("count"), wait = answered("wait"), pair = answered("pair");
    const sets = [...Array(Number(count || 0)).keys()].map(i => ["tiles", "kind", "held"].map(what => answered(`${what}-${i}`)));
    if (![closed, wait, pair, count].every(value => value !== undefined) || !sets.flat().every(Boolean)) return {};
    const open = sets.filter(([, , held]) => held === "open"), finished = !self && wait === "triplet" && open.length === 1 && open[0][1] === "triplet";
    if (closed === "closed" && open.length && !finished) return {clash: true};                        // only the winning discard opens a set of a concealed hand
    return Riichi.countFu({closed: closed === "closed", selfDraw: self, wait, pair, sets: sets.map(([tiles, kind, held]) => ({end: tiles === "end", kong: kind === "kong", concealed: held === "concealed"}))});
  }
  /* The hand's fu, or null as long as they aren't known. */
  function fuNow() {
    const why = settled();
    if (why === "early") return null;
    if (why) return 30;                                              // a pinfu's and seven pairs' follow from the yaku
    return checked("fu-way") === "known" ? Number(checked("fu")) || null : guided().fu || null;
  }
  /* The guide's question that waits for an answer, if it's in use. */
  function nextQuestion() {
    if ($("fu").hidden || $("fu-open").hidden || $("fu-guide").hidden) return null;
    const item = [...$("fu-guide").children].filter(el => !el.hidden && el.dataset.fu !== "sum").at(-1);
    const part = item && [...item.querySelectorAll("[data-part]")].filter(el => !el.hidden).at(-1);
    return !item || (part || item).querySelector("input:checked") ? null : {item, part};
  }
  function askNext() {
    if (checked("fu-way") === "count" && guided().clash) return texts.openSet;
    const next = nextQuestion(), title = next && next.item.querySelector("h4").firstChild.textContent.trim();
    return next ? say(texts.next, {question: next.part ? `${title} · ${next.part.querySelector("h5").textContent}` : title}) : texts.count;
  }
  /* So that the next question, or the sum, isn't hidden behind the bar at the bottom. */
  function showNext() {
    const next = nextQuestion(), sum = $("fu-guide").querySelector(".sum"), el = next ? next.part || next.item : sum.hidden ? null : sum;
    if (!el || $("fu").hidden || $("fu-open").hidden) return;
    const box = el.getBoundingClientRect(), under = box.bottom + 8 - (innerHeight - form.querySelector(".preview").offsetHeight);
    if (under > 0) scrollBy({top: Math.min(under, box.top - 8), behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth"});
  }
  function knowFu(fu) {
    form.querySelector('input[name="fu-way"][value="known"]').checked = true;
    const button = form.querySelector(`input[name="fu"][value="${fu}"]`);
    if (button) button.checked = true;
  }
  function fuStep(mode, winner) {
    const why = settled(), typed = mode === "points", way = checked("fu-way");
    $("fu").hidden = mode === "tiles" || why === "early";
    if ($("fu").hidden) return;
    $("fu-settled").hidden = !why;
    $("fu-settled").textContent = texts.settled[why] || "";
    $("fu-open").hidden = Boolean(why);
    $("fu-known").hidden = way !== "known";
    $("fu-guide").hidden = way !== "count";
    for (const n of [20, 25]) hide(form.querySelector(`input[name="fu"][value="${n}"]`).closest(".pick"), !typed);               // those have a yaku that says so
    const wind = windOf(winner), round = Math.floor(stateNow().deals / 4) % 4;
    for (const [id, n] of [["fu-own", wind], ["fu-round", round]]) {
      const use = $(id).querySelector("use");
      use.setAttribute("href", use.getAttribute("href").replace(/#.*/, `#t${n + 1}z`));
    }
    $("fu-round").parentElement.hidden = wind === round;
    const now = guided(), all = typed ? {} : allOf(), special = typed && answered("shape") !== "neither", four = Boolean(all["all-triplets"]);
    const count = four ? 4 : Number(answered("count") || 0), asked = [];
    if (typed) asked.push(["shape", answered("shape")]);
    if (!special && !now.enough) {
      if (typed && !declared().includes(Number(winner))) asked.push(["closed", answered("closed")]);
      asked.push(["wait", answered("wait")], ["pair", answered("pair")]);
      if (!four) asked.push(["count", answered("count")]);
      for (let i = 0; i < count; i++) asked.push([`set-${i}`, ["tiles", "kind", "held"].every(what => answered(`${what}-${i}`))]);
    }
    const missing = asked.findIndex(([, answer]) => !answer), shown = (missing < 0 ? asked : asked.slice(0, missing + 1)).map(([name]) => name);
    for (const el of $("fu-guide").children) el.hidden = el.dataset.fu === "sum" ? !now.fu : !shown.includes(el.dataset.fu);
    for (let i = 0; i < count; i++) {
      const [tiles, kind, held] = ["tiles", "kind", "held"].map(what => answered(`${what}-${i}`));
      const worth = tiles && kind && held ? Riichi.countFu({sets: [{end: tiles === "end", kong: kind === "kong", concealed: held === "concealed"}]}).parts.at(-1)[1] : 0;
      $("fu-guide").querySelector(`[data-fu="set-${i}"] h4 small`).textContent = worth ? `+${worth}` : "";
    }
    for (const el of $("fu-guide").querySelectorAll("[data-part]")) {                                    // one at a time: skipping one would look like being done
      const i = el.closest("li").dataset.fu.slice(4), parts = ["tiles", "kind", "held"];
      el.hidden = !parts.slice(0, parts.indexOf(el.dataset.part)).every(what => answered(`${what}-${i}`));
    }
    $("fu-sum").textContent = now.enough ? texts.settled.han : now.fu ? say(now.sum && now.sum !== now.fu ? texts.rounded : texts.fuIs, now) : "";
    $("fu-parts").replaceChildren(...(now.parts || []).map(([what, n]) => {
      const item = document.createElement("li");
      item.textContent = `${texts.fuParts[what]} · ${n}`;
      return item;
    }));
  }

  // ---- Riichi: the yaku, by category or by han. With tiles, only how it was won is asked

  function sortYaku(mode) {
    const by = mode === "tiles" ? "category" : checked("sort");
    if ($("yaku").dataset.by !== by) {
      const rows = [...form.querySelectorAll("#yaku [data-in]")].sort((a, b) => a.dataset.at - b.dataset.at);
      for (const row of rows) $("yaku").querySelector(`[data-group="${row.dataset.in.split(" ").find(group => group.startsWith(by))}"] .chips`).append(row);
      $("yaku").dataset.by = by;
    }
    for (const group of $("yaku").children) {
      group.hidden = group.dataset.sort !== by || mode === "tiles" && !("lucky" in group.dataset);
      if (group.querySelector("input:checked") || [...group.querySelectorAll("select")].some(select => Number(select.value))) group.open = true;
    }
  }

  /* A Riichi hand with its han and fu, and why it can't win if it can't. */
  function valued(now) {
    const self = now.discarder === null, at = now.tiles ? ofTiles() : null;
    if (now.han) return {...now, why: Riichi.possible(now.han, now.fu, self) ? "" : say(texts.fu, now)};
    const all = at ? at.patterns : Riichi.complete(rules, now.patterns, self, declared().includes(now.winner));
    const each = at ? all : {...now.patterns, ...all}, clash = (a, b) => rules.patterns[a].clashes.includes(b), keys = Object.keys(each);
    const [a, b] = keys.flatMap(x => keys.filter(y => x < y && clash(x, y)).map(y => [x, y]))[0] || [];
    return {...now, han: Riichi.hanOf(rules, all), fu: at ? at.fu : Riichi.fuOf(all, self, now.fu), all,
            why: a ? say(texts.clash, {a: names[a], b: names[b]}) : Riichi.wins(all) ? "" : texts.yaku};
  }
  /* What the han are made of, also those that count by themselves: "Riichi 1 · Dora 2 = 3 han". */
  function hanList(all) {
    const first = ["riichi", "double-riichi", "ippatsu", "fully-concealed"], place = key => key === "dora" ? 9 : first.includes(key) ? first.indexOf(key) : 5;
    const points = Object.entries(Riichi.pointsOf(rules, all)).filter(([, n]) => n).sort(([a], [b]) => place(a) - place(b));
    if (rules.yakuman.some(key => all[key])) return `${points.map(([key]) => names[key]).join(" · ")} = Yakuman`;
    return say(texts.hanSum, {list: points.map(([key, n]) => `${names[key]} ${n}`).join(" · "), han: Riichi.sum(points.map(([, n]) => n))});
  }
  const limitName = (han, fu) => ({2000: "Mangan", 3000: "Haneman", 4000: "Baiman", 6000: "Sanbaiman", 8000: "Yakuman"})[Riichi.base(han, fu)];

  // ---- the tile picker

  function picture(tile) {
    return document.querySelector(`#add-tiles [data-tile="${tile}"] svg`).cloneNode(true);
  }
  function tileButton(tile, label, act) {
    const button = document.createElement("button");
    button.type = "button";
    button.append(...tile.map(picture));
    button.addEventListener("click", () => { act(); update(); });
    if (label) button.className = label;
    return button;
  }
  const inMeld = m => m.kind === "sequence" ? [0, 1, 2].map(i => Number(m.tile[0]) + i + m.tile[1]) : Array(m.kind === "kong" ? 4 : 3).fill(m.tile);

  /* Whether there's room for what a tap on this tile would add. */
  function fitsIn(tile) {
    const add = checked("add"), i = Tiles.number(tile), used = Tiles.used(tiles), left = Tiles.left(tiles);
    if (tile === JOKER || tile === tiles.joker) return add === "tile" && left >= 1 && tiles.jokers < 4;
    if (add === "tile") return left >= 1 && used[i] < 4;
    if (left < 3 || add === "sequence" && jokerTile() && [0, 1, 2].some(n => i + n === Tiles.number(tiles.joker))) return false;
    if (add === "sequence") return Tiles.canStart(i) && [i, i + 1, i + 2].every(n => used[n] < 4);
    return used[i] + (add === "triplet" ? 3 : 4) <= 4;
  }
  function addTile(tile) {
    const add = checked("add");
    if (!fitsIn(tile)) return;
    if (tile === JOKER || tile === tiles.joker) tiles.jokers++;
    else if (add === "tile") {
      tiles.hand.push(tile);
      tiles.win = tile;
    } else {
      tiles.melds.push({kind: add === "closed" ? "kong" : add, tile, open: add !== "closed"});
      form.querySelector('input[name="add"][value="tile"]').checked = true;
    }
    update();
  }

  function showTiles() {
    if (orama) {                                                     // its button is for flowers that are jokers, and for jokers of which nobody knows what they were
      const button = form.querySelector(`#add-tiles [data-tile="${JOKER}"]`), use = button.querySelector("use"), flowers = /^[rb]$/.test(tiles.joker);
      use.setAttribute("href", use.getAttribute("href").replace(/#.*/, `#t${flowers ? `1${tiles.joker}` : JOKER}`));
      button.hidden = !flowers && (Boolean(tiles.joker) || !tiles.jokers);
      for (const each of form.querySelectorAll("#add-tiles button")) each.classList.toggle("joker", each === button || each.dataset.tile === tiles.joker);
    }
    const sorted = [...tiles.hand].sort((a, b) => Tiles.number(a) - Tiles.number(b));
    const kinds = [...new Set(sorted)], full = !Tiles.left(tiles), found = full && patternsOfTiles();
    $("picked").replaceChildren(
      ...tiles.melds.map(m => tileButton(inMeld(m), m.open ? "meld" : "meld closed", () => tiles.melds.splice(tiles.melds.indexOf(m), 1))),
      ...sorted.map(tile => tileButton([tile], unsure.includes(tile) ? "unsure" : "", () => {
        tiles.hand.splice(tiles.hand.lastIndexOf(tile), 1);
        if (!tiles.hand.includes(tiles.win)) tiles.win = tiles.hand.at(-1);
      })),
      ...Array(tiles.jokers || 0).fill(jokerTile() || JOKER).map(tile => {
        const button = tileButton([tile], "joker", () => { tiles.jokers--; });
        button.setAttribute("aria-label", texts.joker);
        return button;
      }));
    for (const button of form.querySelectorAll("[data-flower]")) button.setAttribute("aria-pressed", tiles.flowers.includes(button.dataset.flower));
    for (const button of form.querySelectorAll("#add-tiles button")) button.disabled = !fitsIn(button.dataset.tile);
    $("lowest").hidden = checked("add") !== "sequence";
    $("winning").hidden = !full || orama;                            // which tile won doesn't matter there
    if (full && !orama) $("winning").lastElementChild.replaceChildren(...kinds.map(tile => {
      const button = tileButton([tile], tile === tiles.win ? "win" : "", () => { tiles.win = tile; });
      button.setAttribute("aria-pressed", tile === tiles.win);
      return button;
    }));
    $("found").hidden = !found;
    const each = (orama || riichi) && found && Rules.pointsOf(rules, found);
    if (found) $("found").replaceChildren(...Object.entries(found).map(([key, n]) => {
      const item = document.createElement("li");
      const points = each ? each[key] : rules.patterns[key].points * n;
      item.textContent = !points || riichi && rules.yakuman.includes(key) ? names[key] : `${names[key]} · ${points}`;
      return item;
    }));
    if (found && !Object.keys(found).length) $("found").textContent = texts.chicken;
  }
  // ---- photos

  let reader = null;
  function says(text) { $("photo-says").textContent = text; $("photo-says").hidden = !text; }
  function forgetPhoto() { unsure = []; says(""); $("photo-shown").hidden = true; $("photo").value = ""; }
  /* What was read, as far as it fits into a hand. How many tiles didn't. */
  function take({hand, melds, win, unsure: marked, unread}) {
    const {flowers, joker} = tiles, loose = [...hand];
    tiles = {...none(), ...(orama && {flowers, joker, jokers: joker && !NORMAL.test(joker) ? tiles.jokers : 0})};
    let left = unread;
    for (const m of melds) {
      const used = Tiles.used(tiles), adds = inMeld(m);
      if (joker && adds.includes(joker)) { loose.push(...adds); continue; }                              // jokers are never in open sets
      if (Tiles.left(tiles) >= 3 && adds.every(t => used[Tiles.number(t)] + adds.filter(o => o === t).length <= 4)) tiles.melds.push(m); else left += adds.length;
    }
    for (const tile of loose) if (tile === joker) { if (Tiles.left(tiles) >= 1 && tiles.jokers < 4) tiles.jokers++; else left++; }
      else if (Tiles.left(tiles) >= 1 && Tiles.used(tiles)[Tiles.number(tile)] < 4) tiles.hand.push(tile); else left++;
    tiles.win = tiles.hand.includes(win) ? win : tiles.hand.at(-1);
    unsure = marked;
    return left;
  }
  /* The part of the photo with tiles in it, with a frame around each. */
  function showPhoto(picture, found) {
    const canvas = $("photo-shown"), pad = Math.max(...found.map(t => t.h)) * .8;
    const left = Math.max(0, Math.min(...found.map(t => t.x)) - pad), top = Math.max(0, Math.min(...found.map(t => t.y)) - pad);
    const width = Math.min(picture.width, Math.max(...found.map(t => t.x)) + pad) - left, height = Math.min(picture.height, Math.max(...found.map(t => t.y)) + pad) - top;
    canvas.width = 900; canvas.height = Math.round(900 * height / width);
    const draw = canvas.getContext("2d"), k = 900 / width;
    draw.drawImage(picture, left, top, width, height, 0, 0, canvas.width, canvas.height);
    for (const t of found) {
      draw.save();
      draw.translate((t.x - left) * k, (t.y - top) * k);
      draw.rotate(t.tilt);
      draw.lineWidth = 5;
      draw.strokeStyle = t.tile && t.sure >= .6 ? "#1fa37a" : "#e8590c";
      draw.strokeRect(-t.w * k / 2, -t.h * k / 2, t.w * k, t.h * k);
      draw.restore();
    }
    canvas.hidden = false;
  }
  $("photo").addEventListener("change", async () => {
    const [file] = $("photo").files;
    if (!file) return;
    forgetPhoto();
    says(texts.looking);
    let picture;
    try {
      const image = await createImageBitmap(file), scale = Math.min(1, 2000 / Math.max(image.width, image.height));
      picture = document.createElement("canvas");
      picture.width = Math.round(image.width * scale); picture.height = Math.round(image.height * scale);
      picture.getContext("2d").drawImage(image, 0, 0, picture.width, picture.height);
    } catch { says(texts.photo); return; }
    const {vision, model} = $("picker").dataset;
    reader ||= new Worker(vision);
    reader.onerror = () => { reader = null; says(texts.photo); };
    reader.onmessage = ({data}) => {
      if (data.error) { says(texts.photo); return; }
      if (!data.tiles.length) { says(texts.nothing); return; }
      const left = take(data);
      says([say(texts.read, {n: data.tiles.length - data.unread}), unsure.length && texts.unsure, left && say(texts.unread, {n: left})].filter(Boolean).join(" "));
      showPhoto(picture, data.tiles);
      update();
    };
    const {width, height, data} = picture.getContext("2d").getImageData(0, 0, picture.width, picture.height);
    reader.postMessage({photo: {width, height, data}, model}, [data.buffer]);
  });

  for (const button of form.querySelectorAll("[data-joker]")) button.addEventListener("click", () => setJoker(button.dataset.joker));
  $("joker-is")?.querySelector("button").addEventListener("click", () => { choosing = true; update(); });
  $("add-tiles").addEventListener("click", event => {
    const button = event.target.closest("[data-tile]");
    if (button) addTile(button.dataset.tile);
  });
  for (const button of form.querySelectorAll("[data-flower]")) button.addEventListener("click", () => {
    const flower = button.dataset.flower;
    tiles.flowers = tiles.flowers.includes(flower) ? tiles.flowers.filter(f => f !== flower) : [...tiles.flowers, flower];
    update();
  });

  function hide(option, hidden) {
    option.hidden = hidden;
    const input = option.querySelector("input");
    if (hidden && input.checked) input.checked = false;
  }

  /* What's asked before the hand itself: riichi, tenpai and chombo, and who can have won if somebody else has already. */
  function riichiSteps({same}) {
    const turns = seat => (Number(seat) - same.discarder + 4) % 4;
    $("again").hidden = !same;
    for (const input of form.querySelectorAll('input[name="winner"]'))
      hide(input.closest(".pick"), Boolean(same) && (!/^\d$/.test(input.value) || !turns(input.value) || turns(input.value) <= turns(same.winners.at(-1))));
    if (same && checked("winner") !== undefined) form.querySelector(`input[name="how"][value="${same.discarder}"]`).checked = true;
    const winner = checked("winner");
    step("chombo").hidden = winner !== "chombo";
    step("riichi").hidden = winner === undefined || winner === "chombo" || Boolean(same);
    step("tenpai").hidden = winner !== "none";
    const bets = boxes("riichi");
    for (const box of form.querySelectorAll('input[name="tenpai"]')) {
      box.disabled = bets.includes(Number(box.value));                                                  // whoever has declared riichi is
      box.closest(".pick").classList.toggle("sure", box.disabled);
    }
  }
  function riichiWin({same}, winner, how, discard, mode) {
    const last = discard && (Number(winner) - Number(how) + 4) % 4 === 3;                               // nobody is after them
    step("more").hidden = !discard || last;
    if (step("more").hidden) form.more.checked = false;
    const have = mode === "tiles" ? patternsOfTiles() : mode === "patterns" ? chosen() : null;
    const may = have ? rules.liable.some(key => have[key]) : mode === "points" && Number(form.han.value) === rules.mostHan;
    step("liable").hidden = !may;
    for (const el of step("liable").querySelectorAll("[data-seat]")) hide(el, el.dataset.seat === winner || el.dataset.seat === how);
    if (checked("liable") === undefined) form.querySelector('input[name="liable"][value="none"]').checked = true;
  }

  function update() {
    showQueue();
    if (orama) keepNotes();
    const number = editing ? editing.number : done() + queue.length, state = stateNow(), east = state.deals % 4;
    form.hidden = !editing && (!canScore() || state.deals >= most);
    for (const el of form.querySelectorAll("[data-name]")) el.textContent = (editing?.names || players)[el.dataset.name];
    $("score-title").textContent = say(editing ? texts.correcting : state.same ? texts.again : texts.hand, {n: number + 1});
    for (const el of form.querySelectorAll("[data-wind]")) el.textContent = winds[(Number(el.dataset.wind) - east + 4) % 4];

    if (riichi) riichiSteps(state);
    const winner = checked("winner"), won = /^\d$/.test(winner);
    step("how").hidden = !won;
    for (const el of step("how").querySelectorAll(":scope > .picks > [data-seat]")) hide(el, el.dataset.seat === winner || Boolean(state.same) && Number(el.dataset.seat) !== state.same.discarder);
    if (orama) showNotes(winner);
    const how = checked("how"), discard = won && how !== undefined && how !== "self";
    if (step("extras")) {
      step("extras").hidden = !orama && winner === undefined;
      for (const el of form.querySelectorAll("[data-extra]")) el.hidden = el.dataset.extra !== "fouls" && el.dataset.seat === winner && checked("mode") === "tiles";
    }
    if (step("responsible")) {
      step("responsible").hidden = !discard;
      for (const el of step("responsible").querySelectorAll("[data-seat]")) hide(el, el.dataset.seat === winner || el.dataset.seat === how);
    }
    if (step("responsible") && (!discard || checked("responsible") === undefined)) form.querySelector('input[name="responsible"][value="discarder"]').checked = true;
    step("value").hidden = !won || how === undefined;
    const mode = checked("mode");
    if (riichi) riichiWin(state, winner, how, discard, mode);
    for (const el of form.querySelectorAll("[data-mode]")) el.hidden = !el.dataset.mode.split(" ").includes(mode);

    const fits = key => {
      const needs = rules.patterns[key].win;
      if (needs && how !== undefined && (needs === "self-draw") !== (how === "self")) return false;
      if (key === "blessing-of-heaven" && Number(winner) !== east) return false;
      if (riichi && won && NEED_RIICHI.includes(key)) return declared().includes(Number(winner));
      return !(key === "blessing-of-earth" && (riichi ? Number(winner) === east : Number(how) !== east));
    };
    const patternBoxes = [...form.querySelectorAll('input[name="pattern"]')];
    for (const box of patternBoxes) if (box.checked && !fits(box.value)) box.checked = false;
    if (riichi) sortYaku(mode);
    if (riichi && won && how !== undefined) fuStep(mode, winner);
    showTiles();
    if (orama) {
      if (checked("use") === "joker-triplet" && tiles.jokers !== 3 || tiles.jokers < 2) form.querySelector('input[name="use"][value="other"]').checked = true;
      if (tiles.flowers.length) form.querySelector("#no-honors input").checked = false;
      step("bonuses").hidden = !won || how === undefined || mode === "points";
      bonusStep(mode, how === "self");
    }
    const have = mode === "tiles" ? {...patternsOfTiles(), ...Object.fromEntries(lucky().map(key => [key, 1]))} : chosen();
    if (riichi && mode === "patterns") Object.assign(have, Riichi.complete(rules, have, how === "self", declared().includes(Number(winner))));
    const {riichi: _, ...beside} = have;                             // a double riichi replaces the riichi that was declared
    for (const box of patternBoxes) {
      const may = riichi && NEED_RIICHI.includes(box.value) ? !state.same || fits(box.value) : fits(box.value);                  // ticking one declares riichi too
      box.disabled = !box.checked && !(may && Rules.allowed(rules, box.value === "double-riichi" ? beside : have, box.value));
    }
    if (zungJung) honorStep(mode === "patterns" ? have : chosen(), winner);
    for (const select of form.querySelectorAll("[data-times]")) {
      const times = Rules.most(rules, have, select.dataset.times);
      for (const option of select.options) option.disabled = Number(option.value) > times;
    }

    // What it comes to
    const now = result();
    let text = "", changes = null, hanOf = "";
    if (now?.kongs?.some(([closed, open]) => closed + open > 4)) text = texts.kongs;
    else if (now?.fouls?.[now.winner]) text = orama ? texts.dead : texts.foul;
    else if (now?.dead?.[now.winner]) text = texts.dead;
    else if (now && now.winner === null) {
      text = now.chombo === undefined ? texts.draw : texts.chombo;
      changes = riichi ? Riichi.settle(rules, now, state) : Rules.settle(rules, {...now, discarder: null}, 0);
    }
    else if (now && riichi) {
      const hand = valued(now), {han, fu} = hand;
      text = hand.why;
      if (!text) {
        const n = Riichi.sum(Riichi.payments(Riichi.base(han, fu), now.winner, now.discarder, east)), name = limitName(han, fu);
        text = name ? `${name}: ${n}` : say(texts.han, {han, fu, n});
        changes = Riichi.settle(rules, hand, state);
        if (hand.all) hanOf = hanList(hand.all);
      }
    }
    else if (now) {
      const found = now.tiles ? patternsOfTiles() : now.patterns;
      const value = found ? Rules.value(rules, found, now.discarder === null) : {points: now.points};
      if (!found && !Rules.possible(rules, value.points)) text = say(texts.wrong, {n: value.points});
      else if ((value.counted ?? value.points) < rules.minimum) text = say(texts.low, {n: rules.minimum});
      else { text = say(value.limit ? texts.limit : texts.value, {n: value.points}); changes = Rules.settle(rules, now, value.points); }
    }
    else if (won && how !== undefined && mode === "tiles") {
      const left = Tiles.left(tiles), needs = ["win-on-kong", "replacement-tile", "after-a-quad"];
      const kong = lucky().some(key => needs.includes(key)) && !tiles.melds.some(m => m.kind === "kong");
      const opened = riichi && declared().includes(Number(winner)) && tiles.melds.some(m => m.open);
      text = jokerMissing() ? texts.which : left ? say(texts.left, {n: left}) : kong ? texts.kong : opened ? texts.openRiichi : texts.no;
    }
    else if (zungJung && won && how !== undefined && mode === "patterns") text = texts.plain;
    else if (riichi && won && how !== undefined) {
      const early = settled() === "early";
      text = !early ? askNext() : mode === "patterns" ? texts.yaku : "";
      if (!early && mode === "patterns") hanOf = hanList(allOf());
    }
    if (riichi) { $("han-list").textContent = hanOf; $("han-list").hidden = !hanOf; }
    $("preview-value").textContent = text;
    $("preview").hidden = !changes || now.winner === null && !changes.some(Boolean);
    if (changes) $("preview").querySelectorAll("strong").forEach((el, seat) => { el.textContent = signed(changes[seat]); });
    $("save").disabled = !changes;
    $("cancel").hidden = !editing;
  }

  function clear() {
    editing = null;
    tiles = none();
    choosing = false;
    forgetPhoto();
    form.reset();
    try {                                                            // the way this phone was used last
      const mode = localStorage.getItem("mahjongnet:mode");
      const last = ["tiles", "patterns", "points"].includes(mode) && form.querySelector(`input[name="mode"][value="${mode}"]`);
      if (last) last.checked = true;
      if (riichi && localStorage.getItem("mahjongnet:sort") === "han") form.querySelector('input[name="sort"][value="han"]').checked = true;
    } catch { /* never mind */ }
    for (const el of form.querySelectorAll("details[open]")) el.open = false;
    if (zungJung) $("which-honors").hidden = true;
    if (orama) $("which-dragon").hidden = true;
    $("score-error").hidden = true;
    if (orama) loadNotes();
    update();
  }

  form.addEventListener("change", event => {
    const {name, value, checked: on} = event.target;
    if (name === "jokers") tiles.jokers = Number(value);
    if (name === "mode") {
      if (orama && value === "tiles" && !tiles.joker) tiles.jokers = 0;                                  // they're counted from the tiles
      if (orama && value === "tiles") while (tiles.jokers && Tiles.left(tiles) < 0) tiles.jokers--;        // the hand was full already
      try { localStorage.setItem("mahjongnet:mode", value); } catch { /* never mind */ }
      const found = value === "patterns" && patternsOfTiles();
      if (found && riichi) knowFu(ofTiles().fu);
      if (found) choose(found);
      if (found && zungJung) honorsOfTiles();
      if (found && orama) OramaTiles.kongs(tiles).forEach((n, i) => {                                   // no longer counted from the tiles
        form.querySelector(`[data-extra="${i ? "open" : "closed"}"][data-seat="${checked("winner")}"]`).value = n;
      });
    }
    if (name === "sort") try { localStorage.setItem("mahjongnet:sort", value); } catch { /* never mind */ }
    if (riichi && name === "pattern" && on && NEED_RIICHI.includes(value) && !stateNow().same) {
      const box = form.querySelector(`input[name="riichi"][value="${checked("winner")}"]`);
      if (box) box.checked = true;
    }
    if (name === "pattern" && on && checked("mode") === "patterns") {
      const before = chosen();
      delete before[value];
      choose(Rules.add(rules, before, value));
      if (zungJung) {
        tickDragons(rules.patterns[value].alwaysHonors);
        const {"value-honor": n, ...others} = chosen();
        if (n > Rules.mostHonors(rules, others)) honorBox("wind").checked = false;
      }
    }
    $("score-error").hidden = true;
    update();
    if (/^fu-(?!way)/.test(name)) showNext();
  });
  form.points?.addEventListener("input", update);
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
    queue.push({body: {...now, id: newId(), ...(seats && {seats})}});                                    // casual play: who it was
    keep();
    clear();
    window.scrollTo({top: 0});
    send();
  });

  document.addEventListener("click", async event => {
    const {correct, remove} = event.target.closest("[data-correct], [data-remove]")?.dataset || {};
    if (correct) {
      clear();
      editing = JSON.parse(correct);
      const {winner, discarder, responsible, patterns, points, tiles: kept, lucky: luck, kongs, fouls, dead, han, fu, chombo} = editing.result;
      const pick = (name, value) => { form.querySelector(`input[name="${name}"][value="${value}"]`).checked = true; };
      pick("winner", chombo !== undefined ? "chombo" : winner === null ? "none" : winner);
      if (riichi) {
        for (const name of ["riichi", "tenpai"]) for (const seat of editing.result[name] || []) pick(name, seat);
        if (chombo !== undefined) pick("chombo", chombo);
        form.more.checked = Boolean(editing.result.more);
        if (editing.result.liable !== undefined) { pick("liable", editing.result.liable); step("liable").open = true; }
        if (han) { form.han.value = han; knowFu(fu); }
      }
      if (winner !== null) {
        pick("how", discarder === null ? "self" : discarder);
        if (step("responsible")) {
          pick("responsible", responsible);
          step("responsible").open = responsible !== "discarder";
        }
        pick("mode", kept ? "tiles" : patterns ? "patterns" : "points");
        if (kept) { tiles = structuredClone(kept); if (orama && !kept.jokers) tiles.joker ||= "none"; choose((luck || []).reduce((all, key) => ({...all, [key]: (all[key] || 0) + 1}), {})); }
        else if (patterns) {
          choose(patterns);
          if (zungJung) someHonors(patterns);
          if (orama) { const {jokers, flowers} = OramaTiles.fromBonuses(patterns, windOf(winner)); Object.assign(tiles, {jokers, flowers}); }
        } else if (!riichi) form.points.value = points;
      }
      if (step("extras")) {
        for (const el of form.querySelectorAll("[data-extra]")) {
          const {extra, seat} = el.dataset;
          const counted = kept && Number(seat) === winner;           // from the tiles
          el.value = extra === "fouls" ? fouls?.[seat] || 0 : !counted && kongs?.[seat][extra === "open" ? 1 : 0] || 0;
        }
        deadBoxes.forEach((box, seat) => { box.checked = Boolean(dead?.[seat]); });
        (orama ? $("notes") : step("extras")).open = Boolean(kongs || fouls || dead);
      }
      update();
      form.scrollIntoView();
    } else if (remove && confirm(texts.remove)) {
      const {id, revision} = JSON.parse(remove);
      const problem = await change(`${path}/hands/${id}/remove`, {revision});
      if (problem) alert(problem);
    }
  });

  document.addEventListener("refreshed", () => {
    if (seats && $("state").dataset.seats !== seats.join()) location.reload();                          // the players were changed on another device
    else update();
  });
  window.addEventListener("online", send);
  setInterval(send, 10000);
  clear();
  send();

  // Keep this page for when there's no connection.
  if (navigator.serviceWorker) {
    navigator.serviceWorker.register("/sw.js").then(() => navigator.serviceWorker.ready).then(async () => {
      const cache = await caches.open("mahjongnet-1");
      const page = await fetch(path, {headers: {"X-Live": "all"}});
      if (page.ok) await cache.put(path, page);
      await cache.addAll([...document.querySelectorAll("script[src], link[href]")].map(el => el.src || el.href).concat(Object.values($("picker").dataset).filter(value => value.startsWith("/"))));
    }).catch(() => {});
  }
});

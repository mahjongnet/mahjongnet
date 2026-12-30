"use strict";
/* The hand calculator. The server says what a hand is worth, so it counts like a game does: see practice.py. */
(() => {
  const form = document.getElementById("calculator"), $ = id => document.getElementById(id), flowersAre = {r: "1r", b: "1b"};
  const tiles = {hand: [], melds: [], win: null, jokers: 0, joker: null, flowers: []};
  let turn = 0;

  const value = name => form.elements[name]?.value;
  /* The tile that stands for a joker in the picker: the red or black flowers have one of them. */
  const jokerTile = () => flowersAre[tiles.joker] || tiles.joker;
  const inMeld = m => m.kind === "sequence" ? [0, 1, 2].map(i => Number(m.tile[0]) + i + m.tile[1]) : Array(m.kind === "kong" ? 4 : 3).fill(m.tile);

  function button(shown, label, act) {
    const made = document.createElement("button");
    made.type = "button";
    made.className = label;
    made.append(...shown.map(tile => form.querySelector(`#add-tiles [data-tile="${tile}"] svg`).cloneNode(true)));
    made.addEventListener("click", () => { act(); show(); });
    return made;
  }
  /* Whether there's room for what a tap on this tile would add. */
  function fits(tile) {
    const add = value("add"), left = Tiles.left(tiles), i = Tiles.number(tile);
    if (tile === jokerTile()) return add === "tile" && left >= 1 && tiles.jokers < 4;
    if (i < 0) return false;
    const used = Tiles.used(tiles);
    if (add === "tile") return left >= 1 && used[i] < 4;
    if (left < 3) return false;
    if (add === "sequence") return Tiles.canStart(i) && [i, i + 1, i + 2].every(n => used[n] < 4 && n !== Tiles.number(tiles.joker));
    return used[i] + (add === "triplet" ? 3 : 4) <= 4;
  }
  function add(tile) {
    const kind = value("add");
    if (!fits(tile)) return;
    if (tile === jokerTile()) tiles.jokers++;
    else if (kind === "tile") {
      tiles.hand.push(tile);
      tiles.win = tile;
    } else {
      tiles.melds.push({kind: kind === "closed" ? "kong" : kind, tile, open: kind !== "closed"});
      form.elements.add.value = "tile";
    }
    show();
  }
  /* A tile that's the joker can't be an ordinary one too. */
  function chooseJoker(joker) {
    tiles.joker = joker || null;
    const now = tiles.hand.filter(tile => tile === joker).length;
    tiles.jokers = joker ? Math.min(4, tiles.jokers + now) : 0;
    tiles.hand = tiles.hand.filter(tile => tile !== joker);
    tiles.melds = tiles.melds.filter(m => !inMeld(m).includes(joker));
    tiles.flowers = tiles.flowers.filter(flower => flower[1] !== joker);
  }

  function show() {
    const sorted = [...tiles.hand].sort((a, b) => Tiles.number(a) - Tiles.number(b)), left = Tiles.left(tiles);
    $("in-hand").replaceChildren(
      ...tiles.melds.map(m => button(inMeld(m), m.open ? "meld" : "meld closed", () => tiles.melds.splice(tiles.melds.indexOf(m), 1))),
      ...sorted.map(tile => button([tile], "", () => {
        tiles.hand.splice(tiles.hand.lastIndexOf(tile), 1);
        if (!tiles.hand.includes(tiles.win)) tiles.win = tiles.hand.at(-1) || null;
      })),
      ...Array(tiles.jokers).fill(jokerTile()).map(tile => button([tile], "joker", () => { tiles.jokers--; })));
    for (const each of form.querySelectorAll("#add-tiles button")) {
      const {tile} = each.dataset;
      if (tile[1] === "r" || tile[1] === "b") each.hidden = tile !== jokerTile();
      each.classList.toggle("joker", tile === jokerTile());
      each.disabled = !fits(tile);
    }
    for (const each of form.querySelectorAll("[data-flower]")) {
      each.setAttribute("aria-pressed", tiles.flowers.includes(each.dataset.flower));
      each.disabled = each.dataset.flower[1] === tiles.joker;
    }
    $("lowest").hidden = value("add") !== "sequence";
    $("winning").hidden = Boolean(left) || Boolean(form.elements.joker);                                   // which tile won doesn't matter in ORAMA
    $("winning").lastElementChild.replaceChildren(...[...new Set(sorted)].map(tile => {
      const made = button([tile], tile === tiles.win ? "win" : "", () => { tiles.win = tile; });
      made.setAttribute("aria-pressed", tile === tiles.win);
      return made;
    }));
    count(left);
  }

  function says(text) {
    $("in-short").replaceChildren(text);
    $("worth").hidden = true;
  }
  async function count(left) {
    const now = ++turn;
    if (left) return says(form.dataset.left.replace("{n}", left));
    const times = name => Array(Number(value(name) || 0)).fill(name);
    const {hand, melds, win, jokers, joker, flowers} = tiles, orama = Boolean(form.elements.joker);
    const data = {seat: Number(value("seat")), table: Number(value("table") || 0), self_draw: value("how") === "draw", declared: Boolean(form.elements.declared?.checked),
                  lucky: [...[...form.querySelectorAll("[name=lucky]:checked")].map(box => box.value), ...times("dora"), ...times("red-five")],
                  tiles: orama ? {hand, melds, jokers, flowers, ...(joker && jokers ? {joker} : {})} : {hand, melds, win, flowers}};
    try {
      const response = await fetch(form.dataset.path, {method: "POST", headers: {"Content-Type": "application/json", "X-MahjongNet": "1"}, body: JSON.stringify(data), signal: Site.timeout(15000)});
      if (!response.ok) throw new Error(response.status);
      const page = new DOMParser().parseFromString(await response.text(), "text/html");
      if (now !== turn) return;
      const first = page.querySelector(".worth");                    // it's always in sight, and all of it is below the form
      $("in-short").replaceChildren(...first.cloneNode(true).childNodes);
      $("worth").hidden = first.classList.contains("none");
      $("worth").replaceChildren(...page.body.childNodes);
    } catch { if (now === turn) says(form.dataset.offline); }
  }

  form.addEventListener("submit", event => event.preventDefault());
  form.addEventListener("change", event => {
    if (event.target.name === "joker") chooseJoker(event.target.value);
    show();
  });
  $("add-tiles").addEventListener("click", event => { const {tile} = event.target.closest("button")?.dataset || {}; if (tile) add(tile); });
  for (const each of form.querySelectorAll("[data-flower]")) each.addEventListener("click", () => {
    const {flower} = each.dataset;
    tiles.flowers = tiles.flowers.includes(flower) ? tiles.flowers.filter(one => one !== flower) : [...tiles.flowers, flower];
    show();
  });
  $("empty").addEventListener("click", () => {
    form.reset();
    Object.assign(tiles, {hand: [], melds: [], win: null, jokers: 0, joker: null, flowers: []});
    show();
  });
  form.reset();                                                      // some browsers keep what was ticked, but not the tiles
  show();
})();

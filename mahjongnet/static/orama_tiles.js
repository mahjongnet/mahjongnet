"use strict";
/* ORAMA 108 patterns from tiles, on the phone. The same as scoring/orama_tiles.py, which explains it: tests/test_orama_tiles.py
   compares them. A set's tile is null if it's only made of jokers. */
const OramaTiles = (() => {
  const HONOR = 27, DRAGON = 31, RED_DRAGON = 33, SUITS = [0, 9, 18], GATES = [3, 1, 1, 1, 1, 1, 1, 1, 3];
  const end = i => i >= HONOR || i % 9 === 0 || i % 9 === 8;
  const inPart = (kind, n) => kind === "sequence" ? [n, n + 1, n + 2] : Array(kind === "pair" ? 2 : 3).fill(n);
  const sum = numbers => numbers.reduce((a, b) => a + b, 0);

  /* Every way to make this many sets, and a pair if `pair`: [{sets, pair}]. */
  function waysTo(counts, jokers, sets, pair) {
    const first = counts.findIndex(n => n);
    if (first < 0) return sets ? ["triplet", "sequence"].map(kind => ({sets: [{kind, tile: null}], pair: null})) : [{sets: [], pair: null}];
    const options = pair ? [["pair", first]] : [], found = [];
    if (sets) {
      options.push(["triplet", first]);
      if (first < HONOR) for (let start = first - 2; start <= first; start++)
        if (start >= 0 && Math.floor(start / 9) === Math.floor(first / 9) && start % 9 <= 6) options.push(["sequence", start]);
    }
    for (const [kind, tile] of options) {
      const rest = [...counts];
      let missing = 0;
      for (const t of inPart(kind, tile)) if (rest[t]) rest[t]--; else missing++;
      if (missing > jokers) continue;
      const isPair = kind === "pair";
      for (const more of waysTo(rest, jokers - missing, sets - (isPair ? 0 : 1), pair && !isPair))
        found.push(isPair ? {sets: more.sets, pair: tile} : {sets: [{kind, tile}, ...more.sets], pair: more.pair});
    }
    return found;
  }

  function aboutTiles(found, used, runs) {
    const suits = new Set(used.filter(t => t < HONOR).map(t => Math.floor(t / 9))), honors = used.some(t => t >= HONOR);
    if (!suits.size) { if (!runs) found["all-honors"] = 1; return; }
    if (suits.size === 1) found[honors ? "mixed-flush" : "all-flush"] = 1;
    if (!runs && used.every(end)) found[honors ? "mixed-terminals" : "all-terminals"] = 1;
  }

  function gates(sets, pair) {
    const counts = Array(9).fill(0);
    let may = [[]];                                                  // what a pair or set of jokers may stand for
    for (const {kind, tile} of [...sets, {kind: "pair", tile: pair}]) {
      if (tile === null) may = may.flatMap(known => [...Array(kind === "sequence" ? 7 : 9).keys()].map(n => [...known, ...inPart(kind, n)]));
      else for (const t of inPart(kind, tile % 9)) counts[t]++;
    }
    return may.some(more => sum(counts.map((n, i) => Math.max(0, n + more.filter(t => t === i).length - GATES[i]))) === 1);
  }

  function countJokers(found, jokers, pair = false, triplet = false) {
    if (jokers === 4) { found["four-jokers"] = 1; return; }
    if (pair) found["joker-pair"] = 1;
    if (triplet) found["joker-triplet"] = 1;
    const rest = jokers - (pair ? 2 : 0) - (triplet ? 3 : 0);
    if (rest) found.joker = rest;
  }

  function countFlowers(found, flowers, seat) {
    if (flowers.length === 8) { found["eight-flowers"] = 1; return; }
    let ofSeat = 0;
    for (const [color, all] of [["r", "four-red-flowers"], ["b", "four-black-flowers"]]) {
      const those = flowers.filter(f => f[1] === color);
      if (those.length === 4) { found[all] = 1; continue; }
      if (color === "r" && those.length) found["red-flower"] = those.length;
      if (those.includes(`${seat + 1}${color}`)) ofSeat++;
    }
    if (ofSeat) found["seat-flower"] = ofSeat;
  }

  function regular(sets, pair, jokers, seat, table, melds) {
    const found = {}, runs = sets.filter(s => s.kind === "sequence").map(s => s.tile);
    const solid = new Set(sets.filter(s => s.kind !== "sequence" && s.tile !== null).map(s => s.tile));
    const used = [...solid, ...runs.filter(t => t !== null).flatMap(t => [t, t + 1, t + 2]), ...(pair === null ? [] : [pair])];
    aboutTiles(found, used, runs.length > 0);
    if (runs.length === 4 && (pair === null || (pair < DRAGON && pair !== HONOR + seat && pair !== HONOR + table))) found["all-sequences"] = 1;
    if (SUITS.some(suit => [0, 3, 6].every(n => runs.includes(suit + n)))) found["pure-sequence"] = 1;
    if (found["all-flush"] && !melds && gates(sets, pair)) { delete found["all-flush"]; found["nine-gates"] = 1; }

    const dragons = [...solid].filter(t => t >= DRAGON).length, winds = [...solid].filter(t => t >= HONOR && t < DRAGON).length;
    if (dragons === 3) found["big-three-dragons"] = 1;
    else if (dragons === 2 && pair !== null && pair >= DRAGON && !solid.has(pair)) found["small-three-dragons"] = 1;
    if (winds === 4) found["big-four-winds"] = 1;
    else if (winds === 3 && pair !== null && pair >= HONOR && pair < DRAGON && !solid.has(pair)) found["small-four-winds"] = 1;
    const honors = found["all-honors"];
    if (sets.every(s => s.kind === "kong")) found["all-kongs"] = 1;
    else if (!runs.length && !honors && winds < 4) found["all-triplets"] = 1;
    if (!honors && dragons < 3) {
      const red = solid.has(RED_DRAGON) ? 1 : 0;
      if (red) found["red-dragon"] = 1;
      if (dragons - red) found["other-dragon"] = dragons - red;
    }
    if (!honors && winds < 4 && !found["small-four-winds"]) {
      if (solid.has(HONOR + table)) found["table-wind"] = 1;
      if (solid.has(HONOR + seat)) found["seat-wind"] = 1;
    }
    if (pair !== null && pair < HONOR && [1, 7].includes(pair % 9)) found["pair-of-2-or-8"] = 1;
    countJokers(found, jokers, pair === null, sets.some(s => s.kind === "triplet" && s.tile === null));
    return {found, honors: used.some(t => t >= HONOR)};
  }

  /* null if it isn't a winning hand. `seat` and `table`: the winds, from 0 for east. */
  function patterns(rules, tiles, seat, table, selfDraw) {
    const hand = tiles.hand.map(Tiles.number), melds = tiles.melds.map(m => ({kind: m.kind, tile: Tiles.number(m.tile)})), {jokers, flowers} = tiles;
    const counts = Array(34).fill(0);
    for (const i of hand) counts[i]++;
    const honors = [...hand, ...melds.map(m => m.tile)].some(t => t >= HONOR), found = [], seen = new Set();
    for (const {sets, pair} of waysTo(counts, jokers, 4 - melds.length, true)) {
      const key = sets.map(s => s.kind + s.tile).sort().join() + pair;
      if (!seen.has(key)) { seen.add(key); found.push(regular([...sets, ...melds], pair, jokers, seat, table, melds.length > 0)); }
    }
    if (!melds.length) {
      const spare = jokers - counts.filter(n => n % 2).length;
      if (spare >= 0) {
        const pairs = {"seven-pairs": 1};
        aboutTiles(pairs, hand, false);
        countJokers(pairs, jokers, spare === 2);
        found.push({found: pairs, honors});
      }
      if (hand.every(end) && sum(counts.map(n => Math.max(0, n - 1))) <= 1) {
        const orphans = {"thirteen-orphans": 1, "mixed-terminals": 1};
        countJokers(orphans, jokers);
        found.push({found: orphans, honors: true});
      }
    }
    if (jokers === 4 || flowers.length === 8) {
      const asItIs = {};
      countJokers(asItIs, jokers);
      found.push({found: asItIs, honors});
    }
    if (!found.length) return null;

    const always = {[selfDraw ? "all-from-wall" : "closed-hand"]: 1};
    if (tiles.melds.some(m => m.open)) for (const key in always) delete always[key];
    countFlowers(always, flowers, seat);
    let best = null, most = -1, names = "";
    for (const way of found) {
      const all = Orama.complete(rules, {...way.found, ...always, ...(way.honors || flowers.length ? {} : {"no-flowers-or-honors": 1})}, selfDraw);
      const {points} = Orama.value(rules, all, selfDraw), key = Object.keys(all).sort().join();
      if (points > most || (points === most && key > names)) { best = all; most = points; names = key; }
    }
    return Object.fromEntries(Object.keys(rules.patterns).filter(key => best[key]).map(key => [key, best[key]]));
  }

  /* The hand's concealed and open kongs. */
  const kongs = ({melds}) => [false, true].map(open => melds.filter(m => m.kind === "kong" && m.open === open).length);
  /* The patterns for jokers and flowers. `use`: "joker-pair" or "joker-triplet" if the jokers were one by themselves. */
  function bonuses(jokers, use, flowers, seat) {
    const found = {};
    countJokers(found, jokers, use === "joker-pair" && (jokers === 2 || jokers === 3), use === "joker-triplet" && jokers === 3);
    countFlowers(found, flowers, seat);
    return found;
  }
  /* The other way round, for a hand that's corrected. Flowers that count for nothing aren't known any more. */
  function fromBonuses(patterns, seat) {
    const all = ["1r", "2r", "3r", "4r", "1b", "2b", "3b", "4b"], n = key => patterns[key] || 0;
    const keys = ["red-flower", "seat-flower", "four-red-flowers", "four-black-flowers", "eight-flowers"];
    let flowers = [], least = Infinity;
    for (let bits = 0; bits < 256; bits++) {
      const some = all.filter((_, i) => bits >> i & 1), found = {};
      countFlowers(found, some, seat);
      const off = sum(keys.map(key => Math.abs((found[key] || 0) - n(key)))) * 10 + some.length;
      if (off < least) { least = off; flowers = some; }
    }
    return {jokers: n("four-jokers") ? 4 : n("joker-triplet") ? 3 : 2 * n("joker-pair") + n("joker"), flowers,
            use: n("joker-triplet") ? "joker-triplet" : n("joker-pair") ? "joker-pair" : "other"};
  }

  return {patterns, kongs, bonuses, fromBonuses};
})();
if (typeof module !== "undefined") module.exports = OramaTiles;

"use strict";
/* MCR patterns from tiles, on the phone. The same as scoring/mcr_tiles.py, which explains it: tests/test_mcr.py compares them. */
const McrTiles = (() => {
  const HONOR = 27, DRAGON = 31;
  const numbers = names => new Set(names.split(" ").map(Tiles.number));
  const GREEN = numbers("2s 3s 4s 6s 8s 6z"), REVERSIBLE = numbers("1p 2p 3p 4p 5p 8p 9p 2s 4s 5s 6s 8s 9s 5z");
  const KNITTED = [[0, 1, 2], [0, 2, 1], [1, 0, 2], [1, 2, 0], [2, 0, 1], [2, 1, 0]].map(starts => starts.flatMap((start, suit) => [0, 3, 6].map(n => 9 * suit + start + n)));
  const RANGES = {"upper-tiles": [6, 8], "middle-tiles": [3, 5], "lower-tiles": [0, 2], "upper-four": [5, 8], "lower-four": [0, 3]};
  const suitOf = i => Math.floor(i / 9), {end, inSet} = Tiles, up = (a, b) => a - b;
  const choose = (n, k, from = 0) => k ? [...Array(Math.max(0, n - from)).keys()].flatMap(i => choose(n, k - 1, from + i + 1).map(rest => [from + i, ...rest])) : [[]];

  function aboutTiles(counts, kongs) {
    const tiles = [...counts.keys()].filter(i => counts[i]), found = {};
    const suits = new Set(tiles.filter(i => i < HONOR).map(suitOf)), honors = tiles.some(i => i >= HONOR);
    if (tiles.every(i => GREEN.has(i))) found["all-green"] = 1;
    if (tiles.every(i => REVERSIBLE.has(i))) found["reversible-tiles"] = 1;
    if (!suits.size) found["all-honors"] = 1;
    else if (suits.size === 1) found[honors ? "half-flush" : "full-flush"] = 1;
    else if (suits.size === 2) found["one-voided-suit"] = 1;
    if (tiles.every(end)) found[honors ? "all-terminals-and-honors" : "all-terminals"] = 1;
    if (!honors) {
      found["no-honors"] = 1;
      for (const [key, [low, high]] of Object.entries(RANGES)) if (tiles.every(i => i % 9 >= low && i % 9 <= high)) found[key] = 1;
    }
    if (!tiles.some(end)) found["all-simples"] = 1;
    if (suits.size === 3 && tiles.some(i => i >= HONOR && i < DRAGON) && tiles.some(i => i >= DRAGON)) found["all-types"] = 1;
    found["tile-hog"] = tiles.filter(i => i < HONOR && counts[i] === 4 && !kongs.includes(i)).length;
    return found;
  }

  function shifted(tiles, steps) {
    const order = [...tiles].sort(up);
    return suitOf(order[0]) === suitOf(order.at(-1)) && steps.some(step => order.every((n, i) => !i || n - order[i - 1] === step));
  }
  function mixed(tiles, step) {
    const order = tiles.map(i => i % 9).sort(up);
    return new Set(tiles.map(suitOf)).size === 3 && order[1] - order[0] === step && order[2] - order[1] === step;
  }
  const best = (rules, ways) => ways.reduce((a, b) => Tiles.better(worth(rules, b), worth(rules, a)) ? b : a);

  function ofChows(rules, chows, pair) {
    if (chows.length === 4) {
      const suits = chows.map(suitOf), different = new Set(chows).size;
      const ends = chows.map(i => i % 9).sort(up).join("") === "0066" && pair < HONOR && pair % 9 === 4;
      if (different === 1) return {"quadruple-chow": 1};
      if (ends && suits.every(suit => suit === suitOf(pair))) return {"pure-terminal-chows": 1};
      if (shifted(chows, [1, 2])) return {"four-pure-shifted-chows": 1};
      if (ends && different === 4 && new Set([...suits, suitOf(pair)]).size === 3) return {"three-suited-terminal-chows": 1};
    }
    const ways = [pairs(chows, [...chows.keys()])];
    for (const three of choose(chows.length, 3)) {
      const tiles = three.map(i => chows[i]);
      const key = new Set(tiles).size === 1 ? "pure-triple-chow" : shifted(tiles, [3]) ? "pure-straight" : shifted(tiles, [1, 2]) ? "pure-shifted-chows"
        : mixed(tiles, 3) ? "mixed-straight" : mixed(tiles, 0) ? "mixed-triple-chow" : mixed(tiles, 1) ? "mixed-shifted-chows" : "";
      if (key) ways.push({[key]: 1, ...pairs(chows, [...chows.keys()].map(i => three.includes(i) ? three[0] : i))});
    }
    return best(rules, ways);
  }

  function pairs(chows, joined) {
    const found = {};
    for (const [a, b] of choose(chows.length, 2)) {
      const low = Math.min(chows[a], chows[b]), high = Math.max(chows[a], chows[b]), same = suitOf(low) === suitOf(high), apart = high % 9 - low % 9;
      const key = low === high ? "pure-double-chow" : !same && !apart ? "mixed-double-chow" : same && apart === 3 ? "short-straight" : same && apart === 6 ? "two-terminal-chows" : "";
      if (key && joined[a] !== joined[b]) {
        found[key] = (found[key] || 0) + 1;
        const from = joined[b], to = joined[a];
        joined = joined.map(n => n === from ? to : n);
      }
    }
    return found;
  }

  function ofPungs(rules, pungs) {
    if (pungs.length === 4 && shifted(pungs, [1])) return {"four-pure-shifted-pungs": 1};
    const ways = [];
    for (const three of [[], ...choose(pungs.length, 3)]) {
      const tiles = three.map(i => pungs[i]);
      const key = !three.length ? "" : shifted(tiles, [1]) ? "pure-shifted-pungs" : mixed(tiles, 0) ? "triple-pung" : mixed(tiles, 1) ? "mixed-shifted-pungs" : "";
      if (three.length && !key) continue;
      const found = key ? {[key]: 1} : {};
      const double = choose(pungs.length, 2).filter(([a, b]) => pungs[a] % 9 === pungs[b] % 9 && !(three.includes(a) && three.includes(b))).length;
      if (double) found["double-pung"] = double;
      ways.push(found);
    }
    return best(rules, ways);
  }

  function ofSets(rules, sets, pair, wind, prevalent) {
    const solid = sets.filter(s => s.kind !== "sequence"), pungs = solid.map(s => s.tile), chows = sets.filter(s => s.kind === "sequence").map(s => s.tile);
    const found = {...ofChows(rules, chows, pair), ...ofPungs(rules, pungs.filter(i => i < HONOR))}, add = (key, n = 1) => { found[key] = n; };
    const winds = pungs.filter(i => i >= HONOR && i < DRAGON), dragons = pungs.filter(i => i >= DRAGON).length;
    if (winds.length === 4) add("big-four-winds");
    else if (winds.length === 3) add(pair >= HONOR && pair < DRAGON ? "little-four-winds" : "big-three-winds");
    if (dragons === 3) add("big-three-dragons");
    else if (dragons === 2) add(pair >= DRAGON ? "little-three-dragons" : "two-dragon-pungs");
    else if (dragons) add("dragon-pung");
    add("prevalent-wind", winds.includes(prevalent) ? 1 : 0);
    add("seat-wind", winds.includes(wind) ? 1 : 0);
    add("pung-of-terminals", pungs.filter(i => i < HONOR && end(i)).length + (winds.length < 3 ? winds.filter(i => i !== wind && i !== prevalent).length : 0));

    const hidden = solid.filter(s => s.concealed).length, kongs = solid.filter(s => s.kind === "kong"), closed = kongs.filter(s => s.concealed).length;
    if (kongs.length >= 3) add(kongs.length === 4 ? "four-kongs" : "three-kongs");
    else if (kongs.length === 2) add(["two-melded-kongs", "two-mixed-kongs", "two-concealed-kongs"][closed]);
    else if (kongs.length) add(closed ? "concealed-kong" : "melded-kong");
    if (hidden >= 2) add(["two", "three", "four"][hidden - 2] + "-concealed-pungs");

    if (pungs.length === 4) {
      add("all-pungs");
      if ([...pungs, pair].every(i => i < HONOR && i % 9 % 2)) add("all-even-pungs");
    }
    if (!pungs.length && pair < HONOR) add("all-chows");
    if (sets.length === 4) {
      if (end(pair) && sets.every(s => inSet(s).some(end))) add("outside-hand");
      const five = i => i < HONOR && i % 9 === 4;
      if (five(pair) && sets.every(s => inSet(s).some(five))) add("all-fives");
    }
    return found;
  }

  function strip(rules, found) {
    const kept = Object.fromEntries(Object.entries(found).filter(([, n]) => n));
    for (const key in found) if (found[key]) for (const other of rules.patterns[key].implied) delete kept[other];
    return kept;
  }
  function worth(rules, found) {
    const keys = Object.keys(found).filter(key => found[key]).sort();
    return [keys.reduce((sum, key) => sum + rules.patterns[key].points * found[key], 0), keys.join()];
  }

  function* arranged(counts, melds) {
    for (const knitted of [null, ...KNITTED]) {
      if (knitted && (melds.length > 1 || !knitted.every(i => counts[i]))) continue;
      const rest = counts.map((n, i) => n - (knitted?.includes(i) ? 1 : 0));
      for (let pair = 0; pair < 34; pair++) {
        if (rest[pair] < 2) continue;
        rest[pair] -= 2;
        for (const sets of Tiles.sets(rest)) yield {pair, sets, knitted: Boolean(knitted)};
        rest[pair] += 2;
      }
    }
  }
  function special(counts) {
    if (counts.every((n, i) => n || !end(i))) return {"thirteen-orphans": 1};
    const tiles = [...counts.keys()].filter(i => counts[i]);
    if (counts.every(n => n % 2 === 0)) return {[tiles.length === 7 && tiles[6] < HONOR && shifted(tiles, [1]) ? "seven-shifted-pairs" : "seven-pairs"]: 1};
    const knitted = tiles.length === 14 && KNITTED.find(k => tiles.every(i => i >= HONOR || k.includes(i)));
    if (!knitted) return null;
    const honors = tiles.filter(i => i >= HONOR).length;
    return {[honors === 7 ? "greater-honors-and-knitted" : "lesser-honors-and-knitted"]: 1, "knitted-straight": knitted.every(i => tiles.includes(i)) ? 1 : 0};
  }
  const wins = (counts, melds) => Boolean(!melds.length && special(counts)) || !arranged(counts, melds).next().done;
  function oneWait(rest, melds) {
    let waits = 0;
    for (let i = 0; i < 34; i++) if (rest[i] < 4) {
      rest[i]++;
      if (wins(rest, melds)) waits++;
      rest[i]--;
    }
    return waits === 1;
  }

  /* null if it isn't a winning hand. `flowers`: how many. */
  function patterns(rules, tiles, wind, prevalent, selfDraw, lucky = [], flowers = 0) {
    const hand = tiles.hand.map(Tiles.number), melds = Tiles.readMelds(tiles.melds), win = Tiles.number(tiles.win), counts = Tiles.count(hand);
    if (lucky.includes("replacement-tile") && !melds.some(m => m.kind === "kong") || !lucky.every(key => Tiles.alone(tiles, key))) return null;
    const every = Tiles.count([...hand, ...melds.flatMap(inSet)]), rest = counts.map((n, i) => n - (i === win ? 1 : 0));
    const single = oneWait(rest, melds), general = aboutTiles(every, melds.filter(m => m.kind === "kong").map(m => m.tile));
    for (const key of lucky) general[key] = 1;
    if (melds.every(m => m.concealed)) general[selfDraw ? "fully-concealed" : "concealed-hand"] = 1;
    general["self-drawn"] = selfDraw ? 1 : 0;

    const ways = [], suit = suitOf(win) * 9, gates = !melds.length && win < HONOR && rest.slice(suit, suit + 9).join("") === "311111113";
    const without = melds.length ? null : special(counts);
    if (without) ways.push(without);
    for (const {pair, sets, knitted} of arranged(counts, melds)) {
      const places = pair === win ? [-1] : [];
      sets.forEach((s, n) => { if (inSet(s).includes(win) && !sets.slice(0, n).some(o => o.kind === s.kind && o.tile === s.tile)) places.push(n); });
      for (const place of places.length ? places : [null]) {
        const made = [...sets], set = sets[place];
        let wait = "";
        if (place === -1) wait = "single-wait";
        else if (set?.kind === "sequence") {
          const at = win - set.tile, low = set.tile % 9;
          wait = at === 1 ? "closed-wait" : at === 2 && low === 0 || at === 0 && low === 6 ? "edge-wait" : "";
        } else if (set && !selfDraw) made[place] = {...set, concealed: false};
        const found = ofSets(rules, [...made, ...melds], pair, HONOR + wind, HONOR + prevalent);
        if (knitted) found["knitted-straight"] = 1;
        if (gates) found["nine-gates"] = 1;
        if (wait && single) found[wait] = 1;
        if (melds.length === 4 && !selfDraw && !melds.some(m => m.concealed)) found["melded-hand"] = 1;
        ways.push(found);
      }
    }
    if (!ways.length) return null;
    const most = best(rules, ways.map(found => {
      const all = {...general};
      for (const key in found) all[key] = (all[key] || 0) + found[key];
      return strip(rules, all);
    }));
    if (!Object.keys(most).length) most["chicken-hand"] = 1;
    if (flowers) most.flower = flowers;
    return Object.fromEntries(Object.keys(rules.patterns).filter(key => most[key]).map(key => [key, most[key]]));
  }
  return {patterns};
})();
if (typeof module !== "undefined") module.exports = McrTiles;

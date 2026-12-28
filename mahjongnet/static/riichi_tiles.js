"use strict";
/* Yaku and fu from tiles, on the phone. The same as scoring/riichi_tiles.py, which explains it: tests/test_riichi.py compares them. */
const RiichiTiles = (() => {
  const HONOR = 27, DRAGON = 31, SUITS = [0, 9, 18], {end, inSet} = Tiles;
  const GREEN = new Set("2s 3s 4s 6s 8s 6z".split(" ").map(Tiles.number));

  function aboutTiles(tiles) {
    const suits = new Set(tiles.filter(i => i < HONOR).map(i => Math.floor(i / 9))), honors = tiles.some(i => i >= HONOR), found = {};
    if (tiles.every(i => GREEN.has(i))) found["all-green"] = 1;
    if (!suits.size) found["all-honors"] = 1;
    else if (suits.size === 1) found[honors ? "half-flush" : "full-flush"] = 1;
    if (!tiles.some(end)) found["all-simples"] = 1;
    else if (tiles.every(end) && suits.size) found[honors ? "terminals-and-honors" : "all-terminals"] = 1;
    return found;
  }

  function regular(pair, sets, wind, table) {
    const found = aboutTiles([pair, ...sets.flatMap(inSet)]), add = (key, n = 1) => { found[key] = n; };
    const runs = sets.filter(s => s.kind === "sequence").map(s => s.tile), solid = sets.filter(s => s.kind !== "sequence"), has = i => solid.some(s => s.tile === i);
    const dragons = solid.filter(s => s.tile >= DRAGON).length, winds = solid.filter(s => s.tile >= HONOR && s.tile < DRAGON).length;
    if (dragons === 3) add("big-dragons");
    else if (dragons) {
      add("dragon-triplet", dragons);
      if (dragons === 2 && pair >= DRAGON) add("little-dragons");
    }
    if (winds === 4) add("big-winds");
    else if (winds === 3 && pair >= HONOR && pair < DRAGON) add("little-winds");
    if (has(wind)) add("seat-wind");
    if (has(table)) add("round-wind");
    if (!runs.length) add("all-triplets");
    const quads = solid.filter(s => s.kind === "kong").length, hidden = solid.filter(s => s.concealed).length;
    if (quads >= 3) add(quads === 4 ? "four-quads" : "three-quads");
    if (hidden >= 3) add(hidden === 4 ? "four-concealed" : "three-concealed");
    for (let n = 0; n < 9; n++) {
      if (n < 7 && SUITS.every(suit => runs.includes(suit + n))) add("triple-sequence");
      if (SUITS.every(suit => has(suit + n))) add("triple-triplet");
    }
    if (SUITS.some(suit => [0, 3, 6].every(n => runs.includes(suit + n)))) add("straight");
    if (runs.length && end(pair) && sets.every(s => inSet(s).some(end))) add(pair >= HONOR || solid.some(s => s.tile >= HONOR) ? "half-outside" : "full-outside");
    return found;
  }

  function fuOf(pair, sets, wind, table, narrow, closed, selfDraw) {
    let fu = 20 + (selfDraw ? 2 : closed ? 10 : 0) + (narrow ? 2 : 0) + (pair >= DRAGON || pair === wind || pair === table ? 2 : 0);
    for (const s of sets) if (s.kind !== "sequence") fu += (s.kind === "triplet" ? 2 : 8) * (end(s.tile) ? 2 : 1) * (s.concealed ? 2 : 1);
    return Math.max(30, Math.ceil(fu / 10) * 10);
  }

  function settled(rules, found, fu) {
    const kept = Object.fromEntries(Object.keys(rules.patterns).filter(key => found[key]).map(key => [key, found[key]]));
    const yakuman = rules.yakuman.find(key => kept[key]), {alone} = rules;
    if (yakuman) return {patterns: {[yakuman]: 1, ...(kept["open-hand"] && {"open-hand": 1})}, fu};
    if (!kept[alone]) return {patterns: kept, fu};
    const {[alone]: _, ...others} = kept, worth = all => Riichi.base(Riichi.hanOf(rules, all), fu);
    return {patterns: Riichi.wins(others) && worth(others) > worth({[alone]: 1}) ? others : {[alone]: 1}, fu};
  }
  function worth(rules, {patterns, fu}) {
    const han = Riichi.hanOf(rules, patterns);
    return [Riichi.base(han, fu), han, fu, Object.keys(patterns).sort().join()];
  }

  /* How many red fives there can be: one for each suit with a 5. */
  const fives = tiles => new Set([...tiles.hand.map(Tiles.number), ...Tiles.readMelds(tiles.melds).flatMap(inSet)].filter(i => i < HONOR && i % 9 === 4)).size;

  /* {patterns, fu}, or null if it isn't a winning hand, or if something about it can't be. There may be no yaku in it.
     `lucky`: what tiles don't show, with one "dora" or "red-five" for each. */
  function patterns(rules, tiles, wind, table, selfDraw, declared, lucky = []) {
    const hand = tiles.hand.map(Tiles.number), melds = Tiles.readMelds(tiles.melds), win = Tiles.number(tiles.win), counts = Tiles.count(hand), ways = [];
    const closed = melds.every(m => m.concealed);
    wind += HONOR; table += HONOR;
    if (declared && !closed || !declared && (lucky.includes("double-riichi") || lucky.includes("ippatsu"))) return null;
    if (lucky.includes("after-a-quad") && !melds.some(m => m.kind === "kong") || !lucky.every(key => Tiles.alone(tiles, key))) return null;
    if (lucky.filter(key => key === "red-five").length > fives(tiles)) return null;
    for (const key of lucky) {
      const {win: needs, opened} = rules.patterns[key];
      if (needs && (needs === "self-draw") !== selfDraw || !opened && !closed || key.startsWith("blessing") && (melds.length || declared)) return null;
    }
    const always = {};
    for (const key of lucky) always[key] = Math.min((always[key] || 0) + 1, rules.patterns[key].most);
    if (declared && !lucky.includes("double-riichi")) always.riichi = 1;
    if (closed && selfDraw) always["fully-concealed"] = 1;
    if (!closed) always["open-hand"] = 1;

    if (!melds.length && counts.every((n, i) => n || !end(i))) ways.push([{"thirteen-orphans": 1}, 30]);
    if (!melds.length && counts.every(n => n === 0 || n === 2)) ways.push([{"seven-pairs": 1, ...aboutTiles(hand)}, 25]);
    const suit = Math.floor(win / 9) * 9, ofSuit = counts.slice(suit, suit + 9);
    const gates = !melds.length && win < HONOR && ofSuit.every((n, i) => n >= (i % 8 ? 1 : 3)) && ofSuit.reduce((a, b) => a + b, 0) === 14;
    counts.forEach((n, pair) => {
      if (n < 2) return;
      const rest = [...counts];
      rest[pair] -= 2;
      for (const sets of Tiles.sets(rest)) {
        const places = pair === win ? [-1] : [];
        sets.forEach((s, i) => { if (inSet(s).includes(win) && !sets.slice(0, i).some(o => o.kind === s.kind && o.tile === s.tile)) places.push(i); });
        for (const place of places) {
          const made = [...sets, ...melds], set = sets[place];
          let narrow = place === -1, wide = false;
          if (set?.kind === "sequence") {
            const at = win - set.tile, low = set.tile % 9;
            narrow = at === 1 || at === 2 && low === 0 || at === 0 && low === 6;
            wide = !narrow;
          } else if (set && !selfDraw) made[place] = {...set, concealed: false};
          const found = regular(pair, made, wind, table);
          let fu = fuOf(pair, made, wind, table, narrow, closed, selfDraw);
          if (gates) found["nine-gates"] = 1;
          if (closed) {
            const runs = Tiles.count(made.filter(s => s.kind === "sequence").map(s => s.tile)), doubles = runs.reduce((sum, m) => sum + Math.floor(m / 2), 0);
            if (doubles) found[doubles === 2 ? "twice-double-sequence" : "double-sequence"] = 1;
            if (wide && runs.reduce((sum, m) => sum + m, 0) === 4 && pair < DRAGON && pair !== wind && pair !== table) {
              found.pinfu = 1;
              fu = selfDraw ? 20 : 30;
            }
          }
          ways.push([found, fu]);
        }
      }
    });
    if (!ways.length) return null;
    return ways.map(([found, fu]) => settled(rules, {...found, ...always}, fu)).reduce((a, b) => Tiles.better(worth(rules, b), worth(rules, a)) ? b : a);
  }
  return {patterns, fives};
})();
if (typeof module !== "undefined") module.exports = RiichiTiles;

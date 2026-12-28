"use strict";
/* Patterns from tiles, on the phone. The same as scoring/tiles.py, which explains it: tests/test_tiles.py compares them. */
const Tiles = (() => {
  const all = [..."mps"].flatMap(suit => [1, 2, 3, 4, 5, 6, 7, 8, 9].map(n => n + suit)).concat([1, 2, 3, 4, 5, 6, 7].map(n => n + "z"));
  const HONOR = 27, DRAGON = 31, SUITS = [0, 9, 18];
  const number = tile => all.indexOf(tile);
  const end = i => i >= HONOR || i % 9 === 0 || i % 9 === 8;
  const canStart = i => i < HONOR && i % 9 <= 6;                     // a sequence
  const inSet = s => s.kind === "sequence" ? [s.tile, s.tile + 1, s.tile + 2] : Array(s.kind === "kong" ? 4 : 3).fill(s.tile);
  const count = tiles => { const counts = Array(34).fill(0); for (const i of tiles) counts[i]++; return counts; };
  const readMelds = melds => melds.map(m => ({kind: m.kind, tile: number(m.tile), concealed: !m.open}));

  function sets(counts) {
    const first = counts.findIndex(n => n);
    if (first < 0) return [[]];
    const ways = counts[first] >= 3 ? [{kind: "triplet", tile: first, concealed: true}] : [], found = [];
    if (canStart(first) && counts[first + 1] && counts[first + 2]) ways.push({kind: "sequence", tile: first, concealed: true});
    for (const way of ways) {
      const rest = [...counts];
      for (const i of inSet(way)) rest[i]--;
      for (const more of sets(rest)) found.push([way, ...more]);
    }
    return found;
  }

  function aboutTiles(tiles) {
    const suits = new Set(tiles.filter(i => i < HONOR).map(i => Math.floor(i / 9))), honors = tiles.some(i => i >= HONOR), found = {};
    if (!suits.size) found["all-honors"] = 1;
    else if (suits.size === 1) found[honors ? "mixed-one-suit" : "pure-one-suit"] = 1;
    if (!tiles.some(end)) found["no-terminals"] = 1;
    else if (suits.size && tiles.every(end)) found[honors ? "mixed-greater-terminals" : "pure-greater-terminals"] = 1;
    return found;
  }

  function regular(pair, four, wind) {
    const found = aboutTiles([pair, ...four.flatMap(inSet)]), add = key => { found[key] = 1; };
    const runs = count(four.filter(s => s.kind === "sequence").map(s => s.tile));
    const solid = four.filter(s => s.kind !== "sequence"), has = i => solid.some(s => s.tile === i);
    const hidden = solid.filter(s => s.concealed).length, kongs = solid.filter(s => s.kind === "kong").length;
    if (!solid.length) add("all-sequences");
    if (solid.length === 4) add("all-triplets");
    if (hidden >= 2) add(["two", "three", "four"][hidden - 2] + "-concealed-triplets");
    if (kongs) add(["one", "two", "three", "four"][kongs - 1] + "-kong");

    const values = solid.filter(s => s.tile >= DRAGON || s.tile === wind).length;
    if (values) found["value-honor"] = values;
    const dragons = solid.filter(s => s.tile >= DRAGON).length, winds = solid.filter(s => s.tile >= HONOR && s.tile < DRAGON).length;
    if (dragons === 3) add("big-three-dragons");
    else if (dragons === 2 && pair >= DRAGON) add("small-three-dragons");
    if (winds === 4) add("big-four-winds");
    else if (winds >= 2 && pair >= HONOR && pair < DRAGON) add(winds === 3 ? "small-four-winds" : "small-three-winds");
    else if (winds === 3) add("big-three-winds");

    const most = Math.max(...runs), twice = runs.filter(n => n === 2).length;
    if (most === 4) add("four-identical-sequences");
    else if (most === 3) add("three-identical-sequences");
    else if (most === 2) add(twice === 2 ? "two-identical-sequences-twice" : "two-identical-sequences");
    for (let n = 0; n < 9; n++) {
      if (SUITS.every(suit => runs[suit + n])) add("three-similar-sequences");
      const without = SUITS.filter(suit => !has(suit + n));
      if (!without.length) add("three-similar-triplets");
      else if (without.length === 1 && pair === without[0] + n) add("small-three-similar-triplets");
    }
    if (SUITS.some(suit => runs[suit] && runs[suit + 3] && runs[suit + 6])) add("nine-tile-straight");
    let longest = 0;
    for (const {tile} of solid) {
      let n = 1;
      while (tile < HONOR && (tile + n) % 9 && has(tile + n)) n++;
      longest = Math.max(longest, n);
    }
    if (longest >= 3) add(longest === 4 ? "four-consecutive-triplets" : "three-consecutive-triplets");
    if (!Object.keys(found).some(key => key.includes("greater") || key === "all-honors") && end(pair) && four.every(s => inSet(s).some(end)))
      add(pair >= HONOR || four.some(s => s.tile >= HONOR) ? "mixed-lesser-terminals" : "pure-lesser-terminals");
    return found;
  }

  function worth(rules, found) {
    const points = Object.keys(found).map(key => rules.patterns[key].points), highest = Math.max(0, ...points);
    const total = Object.entries(found).reduce((sum, [key, n]) => sum + rules.patterns[key].points * n, 0);
    return [highest >= rules.limit ? highest : Math.min(total, rules.limit), total, Object.keys(found).sort().join()];
  }
  function better(a, b) {
    for (let i = 0; i < a.length; i++) if (a[i] !== b[i]) return a[i] > b[i];
    return false;
  }

  /* How many tiles are missing. Kongs count as three. */
  const left = ({hand, melds, jokers = 0}) => 14 - 3 * melds.length - hand.length - jokers;
  /* How many of a tile are used. */
  function used({hand, melds}) { return count([...hand.map(number), ...readMelds(melds).flatMap(inSet)]); }

  /* null if it isn't a winning hand. */
  /* A robbed tile, or the last of its kind, is the only one that the winner has. `key`: the pattern that says so. */
  const alone = (tiles, key) => !/^robbing|^last-tile$/.test(key)
    || tiles.hand.filter(t => t === tiles.win).length < 2 && (key === "last-tile" || !readMelds(tiles.melds).some(m => inSet(m).includes(number(tiles.win))));

  function patterns(rules, tiles, wind, selfDraw, lucky = []) {
    const hand = tiles.hand.map(number), melds = readMelds(tiles.melds), win = number(tiles.win), counts = count(hand), ways = [];
    if (!melds.length) {
      if (counts.every((n, i) => n || !end(i))) ways.push({"thirteen-terminals": 1});
      if (counts.every(n => n % 2 === 0)) ways.push({"seven-pairs": 1, ...aboutTiles(hand)});
    }
    const before = [...counts];
    before[win]--;
    const suit = Math.floor(win / 9) * 9, gates = before.slice(suit, suit + 9).join("") === "311111113";
    counts.forEach((n, pair) => {
      if (n < 2) return;
      const rest = [...counts];
      rest[pair] -= 2;
      for (let four of sets(rest)) {
        if (!selfDraw && win !== pair && !four.some(s => s.kind === "sequence" && inSet(s).includes(win)))
          four = four.map(s => ({...s, concealed: s.tile !== win}));
        const found = regular(pair, [...four, ...melds], HONOR + wind);
        if (melds.every(m => m.concealed)) found["concealed-hand"] = 1;
        if (!melds.length && found["pure-one-suit"] && gates) found["nine-gates"] = 1;
        ways.push(found);
      }
    });
    if (!ways.length || lucky.includes("win-on-kong") && !melds.some(m => m.kind === "kong") || !lucky.every(key => alone(tiles, key))) return null;
    const best = ways.reduce((a, b) => better(worth(rules, b), worth(rules, a)) ? b : a);
    for (const key of lucky) best[key] = 1;
    return Object.fromEntries(Object.keys(rules.patterns).filter(key => best[key]).map(key => [key, best[key]]));
  }
  return {all, number, canStart, left, used, patterns, alone, end, inSet, count, readMelds, sets, better};           // the last ones are for the other rulesets
})();
if (typeof module !== "undefined") module.exports = Tiles;

"use strict";
/* Which patterns can be in one hand: goes through every way to make a hand, for each ruleset. See impossible.js, which uses it.

   A hand is given by its patterns and by facts that start with @: @self or @discard, @east (the winner is East), @declared (riichi),
   and @same or @apart (whether the winner's wind is the table's). What can count several times has a name for each: "tile-hog*2". */
const HONOR = 27, DRAGON = 31, END = i => i >= HONOR || i % 9 === 0 || i % 9 === 8;
const SETS = [];
for (let i = 0; i < 34; i++) SETS.push({run: false, tile: i, tiles: [i, i, i]});
for (let i = 0; i < HONOR; i++) if (i % 9 <= 6) SETS.push({run: true, tile: i, tiles: [i, i + 1, i + 2]});
const GREEN = new Set([19, 20, 21, 23, 25, 32]), REVERSIBLE = new Set([9, 10, 11, 12, 13, 16, 17, 19, 21, 22, 23, 25, 26, 31]);
const EDGE = 0, CLOSED = 1, WIDE = 2;

/* Names of patterns as bits. */
class Names {
  constructor() { this.at = new Map(); this.list = []; }
  bit(name) {
    if (!this.at.has(name)) { this.at.set(name, BigInt(this.list.length)); this.list.push(name); }
    return 1n << this.at.get(name);
  }
  mask(names) { return names.reduce((sum, name) => sum | this.bit(name), 0n); }
  of(mask) { return this.list.filter((_, i) => mask >> BigInt(i) & 1n); }
}
/* Only those that aren't part of another one. */
function maximal(masks) {
  const count = m => { let n = 0; for (; m; m &= m - 1n) n++; return n; };
  const sorted = [...new Set(masks)].map(m => [count(m), m]).sort((a, b) => b[0] - a[0]), kept = [];
  for (const [, m] of sorted) if (!kept.some(k => (k & m) === m)) kept.push(m);
  return kept;
}
const times = (name, n) => Array.from({length: n}, (_, i) => i ? `${name}*${i + 1}` : name);

/* Calls `found(sets, pair, counts)` for every hand of four sets and a pair. `spare`: how many tiles beyond four of a kind may be jokers. */
function everyHand(found, spare = 0) {
  const counts = new Int8Array(34), chosen = [];
  const over = () => { let n = 0; for (let i = 0; i < 34; i++) if (counts[i] > 4) n += counts[i] - 4; return n; };
  (function next(from) {
    if (chosen.length === 4) {
      for (let pair = 0; pair < 34; pair++) {
        counts[pair] += 2;
        if (counts[pair] <= 4 && !spare || spare && over() <= spare) found(chosen, pair, counts);
        counts[pair] -= 2;
      }
      return;
    }
    for (let n = from; n < SETS.length; n++) {
      const set = SETS[n];
      for (const i of set.tiles) counts[i]++;
      if (over() <= spare) { chosen.push(set); next(n); chosen.pop(); }
      for (const i of set.tiles) counts[i]--;
    }
  })(0);
}

/* What the tiles of a hand are like, as in the *_tiles.py files. */
function look(sets, pair, counts) {
  const it = {runs: [], solid: [], suits: 0, honors: false, ends: true, noEnds: true, outside: END(pair)};
  for (const s of sets) {
    (s.run ? it.runs : it.solid).push(s.tile);
    if (!(s.run ? s.tile % 9 === 0 || s.tile % 9 === 6 : END(s.tile))) it.outside = false;
  }
  for (let i = 0; i < 34; i++) {
    if (!counts[i]) continue;
    if (i >= HONOR) it.honors = true; else it.suits |= 1 << (i / 9 | 0);
    if (END(i)) it.noEnds = false; else it.ends = false;
  }
  it.many = [0, 1, 1, 2, 1, 2, 2, 3][it.suits];
  it.dragons = it.solid.filter(i => i >= DRAGON).length;
  it.winds = it.solid.filter(i => i >= HONOR && i < DRAGON).length;
  it.kongs = it.solid.filter(i => counts[i] === 3).length;           // how many of the triplets could be kongs
  return it;
}
/* How the last tile can complete a sequence, as bits: 3 for each kind of wait. Bit 0: no other such tile is in the hand, so it can be
   robbed from a kong. Bit 1: the others are only in other sequences. Bit 2: they're in a triplet. If they are in the pair, none. */
function lastTile(sets, pair, counts) {
  let bits = 0;
  for (const s of sets) {
    if (!s.run) continue;
    for (let at = 0; at < 3; at++) {
      const tile = s.tile + at, wait = at === 1 ? CLOSED : at === 2 && s.tile % 9 === 0 || at === 0 && s.tile % 9 === 6 ? EDGE : WIDE;
      if (tile === pair) continue;
      bits |= 1 << (3 * wait + (counts[tile] === 1 ? 0 : sets.some(o => !o.run && o.tile === tile) ? 2 : 1));
    }
  }
  return bits;
}

/* The same hands from the point of view of what else matters: each different one is only looked at once. */
class Kinds {
  constructor() { this.known = new Map(); }
  add(patterns, facts) {
    const key = patterns.join() + "|" + facts.join();
    if (!this.known.has(key)) this.known.set(key, [patterns, facts]);
  }
  values() { return this.known.values(); }
}

const nineGates = (counts, suit) => {
  let more = 0;
  for (let n = 0; n < 9; n++) { const left = counts[9 * suit + n] - (n % 8 ? 1 : 3); if (left < 0) return false; more += left; }
  return more === 1;
};
const suitOf = it => [0, 0, 1, 0, 2][it.suits];
const straight = runs => [0, 9, 18].some(s => [0, 3, 6].every(n => runs.includes(s + n)));
const similar = tiles => { for (let n = 0; n < 9; n++) if ([0, 9, 18].every(s => tiles.includes(n + s))) return true; return false; };

// ---- Zung Jung

function zungJung() {
  const kinds = new Kinds(), names = new Names(), all = new Set();
  const about = it => [
    ...(!it.many ? ["all-honors"] : it.many === 1 ? [it.honors ? "mixed-one-suit" : "pure-one-suit"] : []),
    ...(it.noEnds ? ["no-terminals"] : it.ends && it.many ? [it.honors ? "mixed-greater-terminals" : "pure-greater-terminals"] : [])];
  everyHand((sets, pair, counts) => {
    const it = look(sets, pair, counts), p = about(it), {runs, solid, dragons, winds} = it;
    if (!solid.length) p.push("all-sequences");
    if (!runs.length) p.push("all-triplets");
    p.push(...times("value-honor", dragons + (solid.includes(HONOR) ? 1 : 0)));                          // the winner's wind: here always east
    const windPair = pair >= HONOR && pair < DRAGON;
    if (dragons === 3) p.push("big-three-dragons"); else if (dragons === 2 && pair >= DRAGON) p.push("small-three-dragons");
    if (winds === 4) p.push("big-four-winds");
    else if (winds >= 2 && windPair) p.push(winds === 3 ? "small-four-winds" : "small-three-winds");
    else if (winds === 3) p.push("big-three-winds");
    const each = {};
    for (const i of runs) each[i] = (each[i] || 0) + 1;
    const same = Math.max(0, ...Object.values(each)), twice = Object.values(each).filter(n => n === 2).length;
    if (same === 4) p.push("four-identical-sequences"); else if (same === 3) p.push("three-identical-sequences");
    else if (same === 2) p.push(twice === 2 ? "two-identical-sequences-twice" : "two-identical-sequences");
    if (similar(runs)) p.push("three-similar-sequences");
    if (similar(solid)) p.push("three-similar-triplets");
    else if (pair < HONOR && [0, 9, 18].every(s => pair % 9 + s === pair || solid.includes(pair % 9 + s))) p.push("small-three-similar-triplets");
    if (straight(runs)) p.push("nine-tile-straight");
    let longest = 0;
    for (const i of solid) if (i < HONOR) { let n = 1; while (i % 9 + n < 9 && solid.includes(i + n)) n++; longest = Math.max(longest, n); }
    if (longest >= 3) p.push(longest === 4 ? "four-consecutive-triplets" : "three-consecutive-triplets");
    if (it.outside && runs.length) p.push(it.honors ? "mixed-lesser-terminals" : "pure-lesser-terminals");
    kinds.add(p, [solid.length, it.kongs, lastTile(sets, pair, counts) & 0b001001001 ? 1 : 0, it.many === 1 && !it.honors && nineGates(counts, suitOf(it)) ? 1 : 0]);
  });
  const emit = p => all.add(names.mask(p));
  const lucky = (p, {kong = false, rob = false, closed = false}) => {
    for (const east of [["@east"], []]) {
      emit([...p, "@self", "final-draw", ...(kong ? ["win-on-kong"] : []), ...east]);
      emit([...p, "@discard", "final-discard", ...east]);
      if (rob) emit([...p, "@discard", "robbing-a-kong", ...east]);
    }
    if (closed) { emit([...p, "@self", "@east", "blessing-of-heaven"]); emit([...p, "@discard", "blessing-of-earth"]); }
  };
  for (const [p, [triplets, most, rob, gates]] of kinds.values())
    for (let kongs = 0; kongs <= most; kongs++)
      for (let hidden = 0; hidden <= triplets; hidden++)
        for (const closed of [false, true]) {
          if (closed && hidden < triplets - 1) continue;
          const q = [...p, ...(kongs ? [["one", "two", "three", "four"][kongs - 1] + "-kong"] : []),
            ...(hidden > 1 ? [["two", "three", "four"][hidden - 2] + "-concealed-triplets"] : []), ...(closed ? ["concealed-hand"] : [])];
          if (closed && hidden < triplets) {                         // a discard completed a triplet, which isn't a kong
            if (kongs < triplets) { emit([...q, "@discard", "final-discard", "@east"]); if (!kongs) emit([...q, "@discard", "blessing-of-earth"]); }
            continue;
          }
          if (!closed && hidden === triplets && triplets === 4) continue;                               // four concealed sets are a concealed hand
          lucky(q, {kong: kongs > 0, rob, closed: closed && !kongs});
          if (gates && closed && !kongs) lucky([...q, "nine-gates"], {rob, closed: true});
        }
  lucky(["thirteen-terminals"], {rob: true, closed: true});
  for (const p of pairs(4)) lucky(["seven-pairs", ...about(p)], {closed: true});
  return {names, sets: maximal([...all])};
}
/* What seven pairs can be like. `most`: 2 if four of a kind aren't two pairs. */
function pairs(most, spare = 0) {
  const found = new Map();                                           // tiles are only told apart by suit, and ends from others
  const kinds = [];
  for (let s = 0; s < 3; s++) kinds.push({suit: s, end: true, room: 2}, {suit: s, end: false, room: 7});
  kinds.push({suit: 3, end: true, room: 7});
  for (let mask = 1; mask < 1 << kinds.length; mask++) {
    const those = kinds.filter((_, i) => mask >> i & 1), room = those.reduce((sum, k) => sum + k.room, 0) * most / 2;
    if (those.length > 7 || room < 7 - spare) continue;
    const suits = those.reduce((sum, k) => k.suit < 3 ? sum | 1 << k.suit : sum, 0);
    const it = {suits, many: [0, 1, 1, 2, 1, 2, 2, 3][suits], honors: those.some(k => k.suit === 3), ends: those.every(k => k.end), noEnds: those.every(k => !k.end),
      fives: those.filter(k => k.suit < 3 && !k.end).length};
    found.set(JSON.stringify(it), it);
  }
  return [...found.values()];
}

// ---- Riichi

function riichi() {
  const kinds = new Kinds(), names = new Names(), all = new Set();
  const about = it => [
    ...(!it.many ? ["all-honors"] : it.many === 1 ? [it.honors ? "half-flush" : "full-flush"] : []),
    ...(it.noEnds ? ["all-simples"] : it.ends && it.many ? [it.honors ? "terminals-and-honors" : "all-terminals"] : [])];
  everyHand((sets, pair, counts) => {
    const it = look(sets, pair, counts), {runs, solid, dragons, winds} = it, base = about(it);
    let green = true;
    for (let i = 0; i < 34; i++) if (counts[i] && !GREEN.has(i)) { green = false; break; }
    if (green) base.push("all-green");
    base.push(...times("red-five", [4, 13, 22].filter(i => counts[i]).length));
    if (dragons === 3) base.push("big-dragons");
    else { base.push(...times("dragon-triplet", dragons)); if (dragons === 2 && pair >= DRAGON) base.push("little-dragons"); }
    if (winds === 4) base.push("big-winds"); else if (winds === 3 && pair >= HONOR && pair < DRAGON) base.push("little-winds");
    if (!runs.length) base.push("all-triplets");
    if (similar(runs)) base.push("triple-sequence");
    if (similar(solid)) base.push("triple-triplet");
    if (straight(runs)) base.push("straight");
    if (it.outside && runs.length) base.push(it.honors ? "half-outside" : "full-outside");
    const each = {};
    for (const i of runs) each[i] = (each[i] || 0) + 1;
    const doubles = Object.values(each).reduce((sum, n) => sum + (n >> 1), 0), last = lastTile(sets, pair, counts);
    const rob = last & 0b001001001 ? 1 : 0, robWide = last >> 6 & 1;
    const wide = runs.length === 4 && pair < DRAGON;                  // every sequence can be completed from one side at least
    const gates = it.many === 1 && !it.honors && nineGates(counts, suitOf(it)) ? 1 : 0;
    // East is the winner's wind. The table's is the same, or south.
    for (const [round, how] of [[HONOR, "@same"], [HONOR + 1, "@apart"]]) {
      const p = [...base, how, ...(solid.includes(HONOR) ? ["seat-wind"] : []), ...(solid.includes(round) ? ["round-wind"] : [])];
      kinds.add(p, [solid.length, it.kongs, rob, robWide, wide && pair !== HONOR && pair !== round ? 1 : 0, gates, doubles]);
    }
  });
  const emit = p => all.add(names.mask(p));
  const lucky = (p, {closed, kongs = 0, rob = false, pinfu = false, robPinfu = false, isPairs = false}) => {
    const wide = pinfu ? ["pinfu"] : [];
    if (!closed) p = [...p, "open-hand"];
    for (const east of [["@east"], []]) {
      for (const bets of closed ? [["riichi", "@declared"], ["riichi", "@declared", "ippatsu"], ["double-riichi", "@declared"], ["double-riichi", "@declared", "ippatsu"], []] : [[]]) {
        const quick = bets.includes("double-riichi") && bets.includes("ippatsu"), now = bets.includes("ippatsu");
        if (quick && kongs) continue;                                // a kong before or after declaring ends one of them
        const end = name => quick ? [] : [name], menzen = closed ? ["fully-concealed"] : [];
        emit([...p, ...east, ...bets, ...wide, "@self", ...menzen, ...end("under-the-sea")]);
        if (kongs && !now) emit([...p, ...east, ...bets, "@self", ...menzen, "after-a-quad"]);
        emit([...p, ...east, ...bets, ...wide, "@discard", ...end("under-the-river")]);
        if (rob) emit([...p, ...east, ...bets, ...(robPinfu ? wide : []), "@discard", "robbing-a-quad"]);
      }
    }
    if (closed && !kongs) {
      emit([...p, ...wide, "@self", "fully-concealed", "@east", "blessing-of-heaven"]);
      emit([...p, ...wide, "@self", "fully-concealed", "blessing-of-earth"]);
      emit([...p, ...wide, "@discard", "blessing-of-man"]);
    }
  };
  for (const [p, [triplets, most, rob, robWide, pinfu, gates, doubles]] of kinds.values())
    for (let kongs = 0; kongs <= most; kongs++)
      for (let hidden = 0; hidden <= triplets; hidden++)
        for (const closed of [false, true]) {
          if (closed && hidden < triplets - 1 || !closed && hidden === 4) continue;
          const q = [...p, ...(kongs > 2 ? [kongs === 4 ? "four-quads" : "three-quads"] : []), ...(hidden > 2 ? [hidden === 4 ? "four-concealed" : "three-concealed"] : []),
            ...(closed && doubles ? [doubles === 2 ? "twice-double-sequence" : "double-sequence"] : [])];
          if (closed && hidden < triplets) {                         // a discard completed a triplet
            if (kongs < triplets) for (const bets of [["riichi", "ippatsu"], ["double-riichi"], ...(kongs ? [] : [["double-riichi", "ippatsu"]])])
              for (const east of [["@east"], []]) emit([...q, ...east, "@discard", "@declared", ...bets, ...(bets.length > 1 && bets[0][0] === "d" ? [] : ["under-the-river"])]);
            if (!kongs) emit([...q, "@discard", "blessing-of-man"]);
            continue;
          }
          lucky(q, {closed, kongs, rob, pinfu: closed && pinfu, robPinfu: robWide});
          if (gates && closed && !kongs) lucky([...q, "nine-gates"], {closed, rob});
        }
  for (const how of ["@same", "@apart"]) {
    lucky(["thirteen-orphans", how], {closed: true, rob: true});
    for (const it of pairs(2)) lucky(["seven-pairs", how, ...times("red-five", it.fives), ...about(it)], {closed: true});
  }
  return {names, sets: maximal([...all])};
}

// ---- ORAMA 108

function orama() {
  const kinds = new Kinds(), names = new Names(), all = new Set();
  /* A set or pair of nothing but jokers goes with everything. The rules don't say whether it can also be one of a certain tile, so both can be. */
  everyHand((sets, pair, counts) => {
    let extra = 0;
    for (let i = 0; i < 34; i++) if (counts[i] > 4) extra += counts[i] - 4;
    for (const [blank, any] of [[-1], ...[0, 1, 2, 3, 4].flatMap(n => [[n, true], [n, false]])]) {              // which of them is only jokers: none, a set, or the pair
      if (extra && blank >= 0) continue;
      const real = sets.filter((_, n) => n !== blank || !any), used = new Int8Array(34);
      for (const s of real) for (const i of s.tiles) used[i]++;
      if (blank !== 4 || !any) used[pair] += 2;
      const runs = sets.filter(s => s.run).length;                   // three jokers can be either
      const solid = real.filter(s => !s.run).map(s => s.tile), its = blank === 4 && any ? null : pair;
      if (blank >= 0 && blank < 4 && sets.findIndex(s => s === sets[blank]) !== blank) continue;
      const it = look(real, its ?? pair, used), base = [];
      if (!it.many) { if (!runs) base.push("all-honors"); } else {
        if (it.many === 1) base.push(it.honors ? "mixed-flush" : "all-flush");
        if (!runs && it.ends) base.push(it.honors ? "mixed-terminals" : "all-terminals");
      }
      const run = real.filter(s => s.run).map(s => s.tile);
      if (straight(run)) base.push("pure-sequence");
      if (!runs) base.push("all-triplets");
      const dragonPair = its !== null && its >= DRAGON, windPair = its !== null && its >= HONOR && its < DRAGON;
      if (it.dragons === 3) base.push("big-three-dragons"); else if (it.dragons === 2 && dragonPair) base.push("small-three-dragons");
      if (it.winds === 4) base.push("big-four-winds"); else if (it.winds === 3 && windPair) base.push("small-four-winds");
      for (const [i, name] of [[33, "red-dragon"], [31, "white-dragon"], [32, "green-dragon"]]) if (solid.includes(i)) base.push(name);
      base.push(...times("other-dragon", solid.filter(i => i === 31 || i === 32).length));
      if (its !== null && its < HONOR && (its % 9 === 1 || its % 9 === 7)) base.push("pair-of-2-or-8");
      if (!it.honors) base.push("@plain");
      const gates = it.many === 1 && !it.honors && nineGates(counts, suitOf(it)) ? 1 : 0;                  // also with a pair or set of jokers
      for (const [table, how] of [[HONOR, "@same"], [HONOR + 1, "@apart"]]) {
        const p = [...base, how, ...(solid.includes(HONOR) ? ["seat-wind"] : []), ...(solid.includes(table) ? ["table-wind"] : [])];
        if (runs === 4 && (its === null || its < DRAGON && its !== HONOR && its !== table)) p.push("all-sequences");
        kinds.add(p, [4 - runs, extra, blank === 4 ? "pair" : blank < 0 ? "" : "set", gates]);
      }
    }
  }, 3);
  const FLOWERS = [["eight-flowers"], ["four-red-flowers", "four-black-flowers"], ["four-red-flowers", "seat-flower"], ["four-black-flowers", ...times("red-flower", 3), "seat-flower"],
    [...times("red-flower", 3), ...times("seat-flower", 2)], ["no-flowers-or-honors"]];
  const JOKERS = {"": [["no-joker"], times("joker", 3), ["four-jokers"]], pair: [["joker-pair", "joker"], ["four-jokers"]], set: [["joker-triplet"], ["four-jokers"]]};
  const emit = (p, how, extra) => {
    const plain = p.includes("@plain"), q = p.filter(name => name !== "@plain");
    for (const joker of JOKERS[how]) {
      if (extra && joker[0] === "no-joker") continue;
      for (const flowers of FLOWERS) {
        if (flowers[0] === "no-flowers-or-honors" && !plain) continue;
        const r = [...q, ...joker, ...flowers];
        all.add(names.mask([...r, "@self", "all-from-wall", "self-drawn"]));
        all.add(names.mask([...r, "@discard", "closed-hand"]));
      }
    }
  };
  for (const [p, [triplets, extra, blank, gates]] of kinds.values()) {
    emit(p, blank, extra);
    if (triplets === 4) emit([...p, "all-kongs"], blank === "set" ? "" : blank, extra);
    if (gates) emit([...p, "nine-gates"], blank, extra);
  }
  for (const how of ["@same", "@apart"]) {
    const orphans = ["thirteen-orphans", "mixed-terminals", how];
    for (const blank of ["", "pair"]) emit(orphans, blank, 0);
    for (const it of pairs(4, 2)) {
      const p = ["seven-pairs", how, ...(!it.many ? ["all-honors"] : [...(it.many === 1 ? [it.honors ? "mixed-flush" : "all-flush"] : []),
        ...(it.ends ? [it.honors ? "mixed-terminals" : "all-terminals"] : [])]), ...(it.honors ? [] : ["@plain"])];
      for (const blank of ["", "pair"]) emit(p, blank, 0);
    }
  }
  return {names, sets: maximal([...all])};
}

// ---- MCR

const COMBINED = ["pure-double-chow", "mixed-double-chow", "short-straight", "two-terminal-chows"];
function chowPair(a, b) {
  if (a > b) [a, b] = [b, a];
  const same = (a / 9 | 0) === (b / 9 | 0), apart = b % 9 - a % 9;
  return a === b ? 0 : !same && !apart ? 1 : same && apart === 3 ? 2 : same && apart === 6 ? 3 : -1;
}
const shifted = (tiles, step) => { const o = [...tiles].sort((a, b) => a - b); return (o[0] / 9 | 0) === (o[o.length - 1] / 9 | 0) && o.every((t, i) => !i || t - o[i - 1] === step); };
const mixed = (tiles, step) => { const o = tiles.map(t => t % 9).sort((a, b) => a - b); return new Set(tiles.map(t => t / 9 | 0)).size === 3 && o[1] - o[0] === step && o[2] - o[1] === step; };
/* The ways to combine sequences: each can be joined to others once, so pairs never make a circle. */
const chowWays = (() => {
  const known = new Map();
  return runs => {
    const key = runs.join();
    if (known.has(key)) return known.get(key);
    const ways = [];
    const grow = (joined, have, from) => {
      ways.push(have);
      const all = [];
      for (let a = 0; a < runs.length; a++) for (let b = a + 1; b < runs.length; b++) all.push([a, b]);
      for (let n = from; n < all.length; n++) {
        const [a, b] = all[n], kind = chowPair(runs[a], runs[b]);
        if (kind < 0 || joined[a] === joined[b]) continue;
        const name = COMBINED[kind], had = have.filter(h => h === name || h.startsWith(name + "*")).length;
        grow(joined.map(j => j === joined[b] ? joined[a] : j), [...have, had ? `${name}*${had + 1}` : name], n + 1);
      }
    };
    grow(runs.map((_, i) => i), [], 0);
    for (let a = 0; a < runs.length; a++) for (let b = a + 1; b < runs.length; b++) for (let c = b + 1; c < runs.length; c++) {
      const three = [runs[a], runs[b], runs[c]];
      const name = shifted(three, 0) ? "pure-triple-chow" : shifted(three, 3) ? "pure-straight" : shifted(three, 1) || shifted(three, 2) ? "pure-shifted-chows"
        : mixed(three, 3) ? "mixed-straight" : mixed(three, 0) ? "mixed-triple-chow" : mixed(three, 1) ? "mixed-shifted-chows" : "";
      if (name) grow(runs.map((_, i) => i === b || i === c ? a : i), [name], 0);
    }
    if (runs.length === 4) {
      if (shifted(runs, 0)) ways.push(["quadruple-chow"]);
      if (shifted(runs, 1) || shifted(runs, 2)) ways.push(["four-pure-shifted-chows"]);
    }
    const best = ways.filter((w, i) => !ways.some((o, j) => j !== i && w.every(k => o.includes(k)) && (o.length > w.length || j < i)));
    known.set(key, best);
    return best;
  };
})();
function pungWays(pungs) {
  const ways = [], doubles = without => { let n = 0; for (let a = 0; a < pungs.length; a++) for (let b = a + 1; b < pungs.length; b++) if (pungs[a] % 9 === pungs[b] % 9 && !(without.includes(a) && without.includes(b))) n++; return times("double-pung", Math.min(2, n)); };
  ways.push(doubles([]));
  for (let a = 0; a < pungs.length; a++) for (let b = a + 1; b < pungs.length; b++) for (let c = b + 1; c < pungs.length; c++) {
    const three = [pungs[a], pungs[b], pungs[c]];
    const name = shifted(three, 1) ? "pure-shifted-pungs" : mixed(three, 0) ? "triple-pung" : mixed(three, 1) ? "mixed-shifted-pungs" : "";
    if (name) ways.push([name, ...doubles([a, b, c])]);
  }
  if (pungs.length === 4 && shifted(pungs, 1)) ways.push(["four-pure-shifted-pungs"]);
  return ways;
}
const RANGES = {"upper-tiles": [6, 8], "middle-tiles": [3, 5], "lower-tiles": [0, 2], "upper-four": [5, 8], "lower-four": [0, 3]};
function mcrTiles(it, counts, hogs) {
  const p = [];
  let green = true, reversible = true, low = 9, high = -1, wind = false, dragon = false, hog = 0;
  for (let i = 0; i < 34; i++) {
    if (!counts[i]) continue;
    if (!GREEN.has(i)) green = false;
    if (!REVERSIBLE.has(i)) reversible = false;
    if (i >= DRAGON) dragon = true; else if (i >= HONOR) wind = true; else { low = Math.min(low, i % 9); high = Math.max(high, i % 9); if (counts[i] === 4) hog++; }
  }
  if (green) p.push("all-green");
  if (reversible) p.push("reversible-tiles");
  p.push(...!it.many ? ["all-honors"] : it.many === 1 ? [it.honors ? "half-flush" : "full-flush"] : it.many === 2 ? ["one-voided-suit"] : []);
  if (it.ends) p.push(...it.honors ? ["all-terminals-and-honors"] : ["all-terminals"]);
  if (!it.honors) { p.push("no-honors"); for (const [name, [from, to]] of Object.entries(RANGES)) if (low >= from && high <= to) p.push(name); }
  if (it.noEnds) p.push("all-simples");
  if (it.many === 3 && wind && dragon) p.push("all-types");
  if (hogs) p.push(...times("tile-hog", hog));
  return p;
}
/* Whether exactly one tile completes 13 tiles, given by their number. */
const waits = (() => {
  const known = new Map();
  const makes = (c, sets, pair) => {
    let i = 0;
    while (i < 34 && !c[i]) i++;
    if (i === 34) return sets === 0 && !pair;
    if (pair && c[i] >= 2) { c[i] -= 2; const ok = makes(c, sets, false); c[i] += 2; if (ok) return true; }
    if (sets && c[i] >= 3) { c[i] -= 3; const ok = makes(c, sets - 1, pair); c[i] += 3; if (ok) return true; }
    if (sets && i < HONOR && i % 9 < 7 && c[i + 1] && c[i + 2]) { c[i]--; c[i + 1]--; c[i + 2]--; const ok = makes(c, sets - 1, pair); c[i]++; c[i + 1]++; c[i + 2]++; if (ok) return true; }
    return false;
  };
  return rest => {
    const key = rest.join("");
    if (known.has(key)) return known.get(key);
    const c = [...rest];
    let n = 0;
    for (let i = 0; i < 34 && n < 2; i++) if (c[i] < 4) {
      c[i]++;
      if (makes(c, 4, true) || c.every(k => k % 2 === 0)) n++;
      c[i]--;
    }
    if (known.size > 2e6) known.clear();
    known.set(key, n === 1);
    return n === 1;
  };
})();
const KNITTED = [[0, 1, 2], [0, 2, 1], [1, 0, 2], [1, 2, 0], [2, 0, 1], [2, 1, 0]].map(starts => starts.flatMap((s, suit) => [0, 3, 6].map(n => 9 * suit + s + n)));

function mcr() {
  const kinds = new Kinds(), names = new Names(), all = new Set(), closedWaits = new Map();
  const ofPungs = (p, pungs, pair, round) => {
    const winds = pungs.filter(i => i >= HONOR && i < DRAGON), dragons = pungs.filter(i => i >= DRAGON).length;
    if (winds.length === 4) p.push("big-four-winds"); else if (winds.length === 3) p.push(pair >= HONOR && pair < DRAGON ? "little-four-winds" : "big-three-winds");
    if (dragons === 3) p.push("big-three-dragons"); else if (dragons === 2) p.push(pair >= DRAGON ? "little-three-dragons" : "two-dragon-pungs"); else if (dragons) p.push("dragon-pung");
    if (winds.includes(HONOR)) p.push("seat-wind");
    if (winds.includes(round)) p.push("prevalent-wind");
    p.push(...times("pung-of-terminals", pungs.filter(i => END(i) && i < HONOR).length + (winds.length < 3 ? winds.filter(i => i !== HONOR && i !== round).length : 0)));
  };
  everyHand((sets, pair, counts) => {
    const it = look(sets, pair, counts), {runs, solid} = it, suited = solid.filter(i => i < HONOR), last = lastTile(sets, pair, counts);
    const base = mcrTiles(it, counts, true);
    if (!runs.length) { base.push("all-pungs"); if ([...solid, pair].every(i => i < HONOR && i % 9 % 2 === 1)) base.push("all-even-pungs"); }
    if (!solid.length && pair < HONOR) base.push("all-chows");
    if (it.outside) base.push("outside-hand");
    if (pair < HONOR && pair % 9 === 4 && sets.every(s => s.run ? s.tile % 9 >= 2 && s.tile % 9 <= 4 : s.tile < HONOR && s.tile % 9 === 4)) base.push("all-fives");
    if (runs.length === 4 && pair < HONOR && pair % 9 === 4 && runs.map(i => i % 9).sort().join() === "0,0,6,6") {
      const suits = runs.map(i => i / 9 | 0), own = pair / 9 | 0;
      if (suits.every(s => s === own)) base.push("pure-terminal-chows");
      else if (new Set(runs).size === 4 && !suits.includes(own)) base.push("three-suited-terminal-chows");
    }
    const gates = it.many === 1 && !it.honors && nineGates(counts, suitOf(it)) ? 1 : 0;
    const chows = chowWays(runs), pungs = pungWays(suited);
    for (const [round, how] of [[HONOR, "@same"], [HONOR + 1, "@apart"]]) {
      const its = [...base, how];
      ofPungs(its, solid, pair, round);
      for (const c of chows) for (const g of pungs) {
        const p = [...its, ...c, ...g], key = p.join();
        // Which waits can be the only one in a closed hand: bits 0 and 1 for an edge or closed wait on a tile that isn't elsewhere, 2 and 3 for any, 4 for the pair.
        let one = closedWaits.get(key) || 0;
        if (one !== 31) {
          const rest = Array.from(counts);
          if (!(one & 16)) { rest[pair]--; if (waits(rest)) one |= 16; rest[pair]++; }
          for (const s of sets) if (s.run) for (const at of [0, 1, 2]) {
            const kind = at === 1 ? 1 : at === 2 && s.tile % 9 === 0 || at === 0 && s.tile % 9 === 6 ? 0 : -1, tile = s.tile + at;
            if (kind < 0) continue;
            const bits = (counts[tile] === 1 ? 1 << kind : 0) | 4 << kind;
            if ((one & bits) === bits) continue;
            rest[tile]--; if (waits(rest)) one |= bits; rest[tile]++;
          }
          closedWaits.set(key, one);
        }
        kinds.add(p, [solid.length, it.kongs, last, gates]);
      }
    }
  });
  const emit = p => all.add(names.mask(p));
  /* `waits`: which ones it can have with each way to win. */
  const lucky = (p, {closed, kongs, seq, unique, elsewhere, tanki = [], any = []}) => {
    const self = closed ? ["fully-concealed", "self-drawn"] : ["self-drawn"], other = closed ? ["concealed-hand"] : [];
    for (const wait of any) {
      emit([...p, "@self", ...self, ...wait, "last-tile-draw"]);
      if (kongs) emit([...p, "@self", ...self, ...wait, "replacement-tile"]);
      emit([...p, "@discard", ...other, ...wait, "last-tile-claim"]);
    }
    for (const wait of elsewhere) {                                  // the other three can lie on the table
      emit([...p, "@self", ...self, ...wait, "last-tile", "last-tile-draw"]);
      if (kongs) emit([...p, "@self", ...self, ...wait, "last-tile", "replacement-tile"]);
      emit([...p, "@discard", ...other, ...wait, "last-tile", "last-tile-claim"]);
    }
    for (const wait of unique) emit([...p, "@discard", ...other, ...wait, "last-tile", "robbing-the-kong"]);
  };
  const W = [["edge-wait"], ["closed-wait"], []], CONCEALED = ["two", "three", "four"];
  for (const [p, [triplets, most, last, gates]] of kinds.values()) {
    const one = closedWaits.get(p.join());
    for (let a = 0; a <= most; a++) for (let b = 0; a + b <= most; b++)
      for (let hidden = a; hidden <= triplets - b; hidden++)
        for (const closed of [false, true]) {
          if (closed && (b || hidden < triplets - 1) || !closed && !b && hidden === 4) continue;
          const n = a + b, q = [...p,
            ...(n === 4 ? ["four-kongs"] : n === 3 ? ["three-kongs"] : n === 2 ? [a === 2 ? "two-concealed-kongs" : a ? "two-mixed-kongs" : "two-melded-kongs"] : a ? ["concealed-kong"] : b ? ["melded-kong"] : []),
            ...(hidden > 1 ? [`${CONCEALED[hidden - 2]}-concealed-pungs`] : [])];
          if (closed && hidden < triplets) {                         // a discard completed a triplet, so the wait was on it
            if (a < triplets) emit([...q, "@discard", "concealed-hand", "last-tile-claim"]);
            continue;
          }
          if (closed) {
            const easy = n > 0;                                      // a kong isn't among the 13 tiles, so other waits are gone: taken as possible
            const any = [[], ...(one & 4 || easy && last & 7 ? [["edge-wait"]] : []), ...(one & 8 || easy && last & 56 ? [["closed-wait"]] : []), ...(one & 16 || easy ? [["single-wait"]] : [])];
            const unique = [...(last & 0b001001001 ? [[]] : []), ...(one & 1 || easy && last & 1 ? [["edge-wait"]] : []), ...(one & 2 || easy && last & 8 ? [["closed-wait"]] : [])];
            lucky(q, {closed, kongs: n, any, unique, elsewhere: unique});
            if (gates && !n) lucky([...q, "nine-gates"], {closed, kongs: 0, any: [[]], unique: last & 0b001001001 ? [[]] : [], elsewhere: last & 0b001001001 ? [[]] : []});
            continue;
          }
          const has = bits => [...((last & bits) ? [[]] : []), ...(last & bits & 7 ? [["edge-wait"]] : []), ...(last & bits & 56 ? [["closed-wait"]] : [])];
          lucky(q, {closed, kongs: n, any: [["single-wait"], [], ...["edge-wait", "closed-wait"].filter((_, i) => last >> 3 * i & 7).map(w => [w])],
            unique: has(0b001001001), elsewhere: has(hidden < triplets ? 0b111111111 : 0b011011011)});
          if (!hidden) emit([...q, "@discard", "melded-hand", "last-tile-claim"]);
        }
  }
  // Knitted sequences, a set and a pair.
  for (const knitted of KNITTED) for (const s of SETS) for (let pair = 0; pair < 34; pair++) {
    const counts = new Int8Array(34);
    for (const i of [...knitted, ...s.tiles, pair, pair]) counts[i]++;
    if (counts.some(n => n > 4)) continue;
    const it = {suits: 7, many: 3, honors: pair >= HONOR || s.tile >= HONOR, ends: false, noEnds: false};
    for (const [round, how] of [[HONOR, "@same"], [HONOR + 1, "@apart"]]) {
      const p = [...mcrTiles(it, counts, true), "knitted-straight", how];
      ofPungs(p, s.run ? [] : [s.tile], pair, round);
      if (s.run && pair < HONOR) p.push("all-chows");
      const kong = !s.run && counts[s.tile] === 3, unique = knitted.some(i => counts[i] === 1) ? [[]] : [];
      const own = s.run ? [2, 1, 0].flatMap(at => { const w = at === 1 ? "closed-wait" : at === 2 && s.tile % 9 === 0 || at === 0 && s.tile % 9 === 6 ? "edge-wait" : ""; return w ? [[w, counts[s.tile + at] === 1]] : []; }) : [];
      for (const [closed, extra] of [[true, []], [false, []], ...(kong ? [[true, ["concealed-kong"]], [false, ["melded-kong"]]] : [])])
        lucky([...p, ...extra], {closed, kongs: extra.length, any: [[], ["single-wait"], ...own.map(([w]) => [w])],
          unique: [...unique, ...own.filter(([, u]) => u).map(([w]) => [w])], elsewhere: [...unique, ...own.filter(([, u]) => u).map(([w]) => [w])]});
    }
  }
  // Hands without sets.
  for (const how of ["@same", "@apart"]) {
    const odd = p => lucky([...p, how], {closed: true, kongs: 0, any: [[]], unique: [[]], elsewhere: [[]]});
    odd(["thirteen-orphans", "all-types", "all-terminals-and-honors"]);
    odd(["greater-honors-and-knitted", "lesser-honors-and-knitted", "all-types"]);
    odd(["lesser-honors-and-knitted", "all-types", "knitted-straight"]);
    const paired = p => lucky([...p, how, "single-wait"], {closed: true, kongs: 0, any: [[]], unique: [], elsewhere: []});
    for (let s = 0; s < 3; s++) for (let from = 0; from < 3; from++) {
      const counts = new Int8Array(34);
      for (let n = 0; n < 7; n++) counts[9 * s + from + n] = 2;
      paired([...mcrTiles({many: 1, honors: false, ends: false, noEnds: from === 1}, counts, false), "seven-shifted-pairs", "seven-pairs"]);
    }
    // Every choice of tiles for the pairs, as a set of numbers in each suit. What matters is which kinds there are.
    const seen = new Set(), counts = new Int8Array(34);
    (function choose(from, left) {
      if (!left) {
        const it = look([], [...counts].findIndex(n => n), counts), p = [...mcrTiles(it, counts, true), "seven-pairs"], key = p.join();
        if (!seen.has(key)) { seen.add(key); paired(p); }
        return;
      }
      for (let i = from; i < 34; i++) { if (counts[i] < 4) { counts[i] += 2; choose(i, left - 1); counts[i] -= 2; } }
    })(0, 7);
  }
  return {names, sets: maximal([...all])};
}

module.exports = {"zung-jung": zungJung, riichi, "orama-108": orama, mcr};

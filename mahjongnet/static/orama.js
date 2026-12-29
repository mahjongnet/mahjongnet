"use strict";
/* What an ORAMA 108 hand is worth and what everyone gets for it, worked out on the phone. It has the functions that
   zung_jung.js has. `rules` is from orama.for_page, and tests/test_orama.py checks that this and the server agree. */
const Orama = {
  /* `chosen`: {pattern: times} */
  fits(rules, chosen) {
    if (Object.keys(chosen).some(key => Object.entries(rules.patterns[key].beside).some(([other, n]) => chosen[other] && chosen[key] > n))) return false;
    const most = what => Math.max(0, ...Object.keys(chosen).map(key => rules.patterns[key][what]));
    const dragons = rules.triplets.reduce((sum, key) => sum + (chosen[key] || 0), 0);
    if (dragons > 2 && chosen["small-three-dragons"]) return false;   // the third is the pair
    return most("sequences") + Math.max(most("dragons"), dragons) + most("winds") <= 4;
  },
  allowed(rules, chosen, key, times = 1) {
    return !Object.keys(chosen).some(other => rules.patterns[key].clashes.includes(other)) && this.fits(rules, {...chosen, [key]: times})
      && !Impossible.find(rules, {...chosen, [key]: times}, key);
  },
  /* How often a pattern can count beside the others. */
  most(rules, chosen, key) {
    const {[key]: _, ...others} = chosen;
    let n = rules.patterns[key].most;
    while (n && !this.allowed(rules, others, key, n)) n--;
    return n;
  },
  add(rules, chosen, key) { return {...chosen, [key]: 1}; },
  /* With the patterns that are added without asking. */
  complete(rules, chosen, selfDraw) {
    const all = {...chosen};
    if (selfDraw && !all["all-from-wall"]) all["self-drawn"] = 1;
    if (!all["seven-pairs"] && !rules.jokers.some(key => all[key])) all["no-joker"] = 1;
    return all;
  },
  /* What each pattern of a complete hand counts for. */
  pointsOf(rules, all) {
    const points = rules.jokers.some(key => all[key]) ? "points" : "clean";
    return Object.fromEntries(Object.entries(all).map(([key, n]) => [key, rules.patterns[key][points] * n]));
  },
  value(rules, chosen, selfDraw) {
    const each = this.pointsOf(rules, this.complete(rules, chosen, selfDraw));
    return {points: Object.values(each).reduce((sum, n) => sum + n, 0), limit: false};
  },
  possible(rules, points) { return Number.isInteger(points) && points >= 1 && points <= rules.most; },
  /* The form's pages, in order. `use`: whether there are enough jokers to be a pair or a triplet, `sets`: whether a special set can still be in the hand. */
  pages({winner, mode, use, sets}) {                                // the tile picker has the flowers too
    if (winner === undefined) return ["winner"];
    if (winner === "none") return ["winner", "check"];
    if (mode === "points") return ["winner", "how", "hand", "check"];
    return ["winner", "how", "jokers", ...(mode === "patterns" && use ? ["use"] : []), ...(mode === "tiles" ? [] : ["flowers"]), "hand", ...(mode === "patterns" && sets ? ["sets"] : []), "check"];
  },
  settle(rules, {winner, discarder, kongs, fouls}, points) {
    const [selfDraw, discard, others] = rules.times, [closed, open, foul] = rules.extra;
    return [0, 1, 2, 3].map(seat => {
      let n = 0;
      if (winner === seat) n = points * (discarder === null ? selfDraw : discard);
      else if (winner !== null && discarder !== null && seat !== discarder) n = points * others;
      if (kongs) n += closed * kongs[seat][0] + open * kongs[seat][1];
      if (fouls) n += foul * fouls.reduce((sum, m, other) => sum + (other === seat ? 0 : m), 0);
      return n;
    });
  },
};
if (typeof module !== "undefined") {
  module.exports = Orama;
  globalThis.IMPOSSIBLE = require("./impossible_orama_108.js");
  globalThis.Impossible = require("./impossible.js");
}

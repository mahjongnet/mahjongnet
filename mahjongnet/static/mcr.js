"use strict";
/* What an MCR hand is worth and what everyone gets for it, worked out on the phone. It has the functions that zung_jung.js has.
   `rules` is from mcr.for_page, and tests/test_mcr.py checks that this and the server agree. */
const Mcr = {
  /* `chosen`: {pattern: times} */
  fits(rules, chosen) {
    const keys = Object.keys(chosen), n = key => chosen[key] || 0, has = key => n(key) ? 1 : 0;
    const most = (what, of = keys) => Math.max(0, ...of.map(key => rules.patterns[key][what]));
    const longest = most("sequences", keys.filter(key => key !== "all-chows"));
    if (rules.pairs.reduce((sum, key) => sum + n(key), 0) > (longest === 4 ? 0 : longest === 3 ? 1 : 3)) return false;
    const ends = n("pung-of-terminals") + (has("prevalent-wind") || has("seat-wind")) + has("dragon-pung") + 2 * has("two-dragon-pungs");
    return most("sequences") + Math.max(most("triplets"), ends) <= 4;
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
  complete(rules, chosen, selfDraw) {
    const {"self-drawn": _, ...all} = chosen;
    if (selfDraw && !Object.keys(all).some(key => rules.patterns[key].implied.includes("self-drawn"))) all["self-drawn"] = 1;
    return all;
  },
  /* `counted`: without the flowers, which don't help to reach the minimum. */
  value(rules, chosen, selfDraw) {
    const all = this.complete(rules, chosen, selfDraw);
    const points = Object.entries(all).reduce((sum, [key, n]) => sum + rules.patterns[key].points * n, 0);
    return {points, counted: points - (all.flower || 0), limit: false};
  },
  possible(rules, points) { return Number.isInteger(points) && points >= 1 && points <= rules.most; },
  settle(rules, {winner, discarder, fouls}, points) {
    const {base, foul} = rules, self = discarder === null;
    return [0, 1, 2, 3].map(seat => {
      let n = 0;
      if (winner === seat) n = self ? 3 * (base + points) : 3 * base + points;
      else if (winner !== null) n = -base - (self || seat === discarder ? points : 0);
      if (fouls) n += foul * fouls.reduce((sum, m, other) => sum + (other === seat ? -3 * m : m), 0);
      return n;
    });
  },
};
if (typeof module !== "undefined") {
  module.exports = Mcr;
  globalThis.IMPOSSIBLE = require("./impossible_mcr.js");
  globalThis.Impossible = require("./impossible.js");
}

"use strict";
/* What a hand is worth and who pays, worked out on the phone, so that it's shown at once and without a connection. The
   server works it out again. `rules` is from zung_jung.for_page, and tests/test_script.py checks that both agree. */
const ZungJung = {
  /* `chosen`: {pattern: times} */
  allowed(rules, chosen, key) {
    return !Object.keys(chosen).some(other => rules.patterns[key].clashes.includes(other) && other !== "value-honor")
      && (chosen["value-honor"] || 0) <= rules.patterns[key].honors && !Impossible.find(rules, {...chosen, [key]: 1}, key);
  },
  mostHonors(rules, chosen) {
    let n = Math.min(4, ...Object.keys(chosen).filter(key => key !== "value-honor").map(key => rules.patterns[key].honors));
    while (n && Impossible.find(rules, {...chosen, "value-honor": n}, "value-honor")) n--;
    return n;
  },
  most(rules, chosen, key) { return this.mostHonors(rules, chosen); },
  /* Adds a pattern, and those that such a hand always has. */
  add(rules, chosen, key) {
    const next = {...chosen, [key]: 1}, p = rules.patterns[key];
    for (const other of p.always)
      if (!next[other] && this.allowed(rules, next, other)) next[other] = 1;
    if (p.alwaysHonors > (next["value-honor"] || 0)) next["value-honor"] = p.alwaysHonors;
    return next;
  },
  value(rules, chosen) {
    let total = 0, highest = 0;
    for (const [key, times] of Object.entries(chosen)) {
      total += rules.patterns[key].points * times;
      highest = Math.max(highest, rules.patterns[key].points);
    }
    if (highest >= rules.limit) return {points: rules.full ? highest : rules.limit, limit: true};
    if (total >= rules.limit) return {points: rules.limit, limit: true};
    return {points: total || 1, limit: false};
  },
  possible(rules, points) {
    return rules.listed.includes(points) || points === 1 || (points >= 5 && points <= rules.limit && points % 5 === 0);
  },
  /* The form's pages, in order. `sets`: whether one of dragons or of the winner's wind can still be in the hand. */
  pages({winner, mode, sets}) {
    if (winner === undefined) return ["winner"];
    if (winner === "none") return ["winner", "check"];
    return ["winner", "how", "hand", ...(mode === "patterns" && sets ? ["sets"] : []), "check"];
  },
  settle(rules, {winner, discarder, responsible}, points) {
    const payer = responsible === "discarder" ? discarder : responsible;
    return [0, 1, 2, 3].map(seat => {
      if (seat === winner) return 3 * points;
      if (typeof payer !== "number" || points <= rules.shared) return -points;
      return seat === payer ? 2 * rules.shared - 3 * points : -rules.shared;
    });
  },
};
if (typeof module !== "undefined") {
  module.exports = ZungJung;
  globalThis.IMPOSSIBLE = require("./impossible_zung_jung.js");
  globalThis.Impossible = require("./impossible.js");
}

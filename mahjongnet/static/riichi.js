"use strict";
/* What a Riichi hand is worth, what everyone gets for it, and what the next hand starts with, worked out on the phone. It has the
   functions that zung_jung.js has. `rules` is from riichi.for_page, and tests/test_riichi.py checks that this and the server agree.
   A hand's yaku are {pattern: times}. */
const Riichi = {
  allowed(rules, chosen, key, times = 1) {
    return !Object.keys(chosen).some(other => rules.patterns[key].clashes.includes(other)) && !Impossible.find(rules, {...chosen, [key]: times}, key);
  },
  most(rules, chosen, key) {
    const {[key]: _, ...others} = chosen;
    let n = rules.patterns[key].most;
    while (n && !this.allowed(rules, others, key, n)) n--;
    return n;
  },
  add(rules, chosen, key) { return {...chosen, [key]: 1}; },
  complete(rules, chosen, selfDraw, declared) {
    const {riichi: _, ...all} = chosen, yakuman = rules.yakuman.find(key => all[key]);
    if (yakuman) return all["open-hand"] ? {[yakuman]: 1, "open-hand": 1} : {[yakuman]: 1};
    if (declared && !all["double-riichi"] && !all[rules.alone]) all.riichi = 1;
    if (all["little-dragons"]) all["dragon-triplet"] = 2;
    if (all["terminals-and-honors"] && !all["seven-pairs"]) all["all-triplets"] = 1;
    if (selfDraw && !all["open-hand"] && Object.keys(all).some(key => !rules.patterns[key].opened)) all["fully-concealed"] = 1;
    return all;
  },
  pointsOf(rules, all) {
    const what = all["open-hand"] ? "opened" : "points";
    return Object.fromEntries(Object.entries(all).map(([key, n]) => [key, rules.patterns[key][what] * n]));
  },
  /* The form's pages, in order. `reds`: whether it has red fives. `fu`: the pages about fu, if they matter. The later ones follow from what's entered on the earlier ones. */
  pages({winner, same, mode, yakuman, reds, fu}) {
    if (winner === undefined) return ["winner"];
    if (winner === "chombo") return ["winner", "chombo", "check"];
    if (winner === "none") return ["winner", "riichi", "tenpai", "check"];
    return ["winner", ...(same ? [] : ["how", "riichi"]), "hand", ...(mode === "points" || yakuman ? [] : ["dora", ...(reds ? ["reds"] : [])]), ...fu, "check"];
  },
  /* Whether there's a yaku in it. */
  wins(all) { return Object.keys(all).some(key => !["dora", "red-five", "open-hand"].includes(key)); },
  hanOf(rules, all) {
    if (rules.yakuman.some(key => all[key])) return rules.mostHan;
    return Math.min(11, Object.values(this.pointsOf(rules, all)).reduce((sum, n) => sum + n, 0));
  },
  /* The fu that a guide's answers come to, with what each gives: [["base", 20], ...]. `sets`: triplets and kongs as {end, kong, concealed}.
     Only a pinfu has 20 and only seven pairs have 25, and those aren't counted. */
  countFu({closed, selfDraw, wait, pair, sets}) {
    const parts = [["base", 20]];
    if (selfDraw) parts.push(["drawn", 2]);
    else if (closed) parts.push(["concealed", 10]);
    if (["middle", "edge", "pair"].includes(wait)) parts.push(["wait", 2]);
    if (pair === "honor") parts.push(["pair", 2]);
    for (const {end, kong, concealed} of sets) parts.push(["set", (kong ? 8 : 2) * (end ? 2 : 1) * (concealed ? 2 : 1)]);
    const sum = this.sum(parts.map(([, n]) => n));
    return {parts, sum, fu: Math.min(140, Math.max(30, Math.ceil(sum / 10) * 10))};
  },
  /* Which of the guide's answers don't go with the yaku, as {question: [values]}. `count` and `wait`: what was answered, if it was.
     `typed`: only the han are known. */
  fuNever(all, {typed, same, count, wait}) {
    const has = (...keys) => keys.some(key => all[key]), fromTo = (a, b) => [0, 1, 2, 3, 4].filter(n => n < a || n > b).map(String);
    const winds = has("seat-wind", "round-wind") ? (has("seat-wind") && has("round-wind") && !same ? 2 : 1) : 0;
    const least = Math.max((all["dragon-triplet"] || 0) + winds, has("three-concealed", "three-quads", "triple-triplet") ? 3 : 0, has("after-a-quad") || wait === "triplet" ? 1 : 0);
    const most = has("twice-double-sequence") ? 0 : has("straight", "triple-sequence") ? 1 : has("double-sequence") ? 2 : typed && !["sides", "middle", "edge"].includes(wait) ? 4 : 3;
    const run = has("all-triplets") || count === "4" || least > 3, solid = has("robbing-a-quad");
    return {
      count: fromTo(least, most),                                    // four would be a Toitoi
      wait: [...(run ? ["sides", "middle", "edge"] : has("all-simples") ? ["edge"] : []), ...(solid ? ["pair", "triplet"] : most === 0 || count === "0" ? ["triplet"] : [])],
      pair: has("all-simples", "full-outside", "full-flush") ? ["honor"] : has("little-dragons") ? ["other"] : [],
      tiles: has("all-simples") ? ["end"] : has("half-outside", "full-outside", "terminals-and-honors") ? ["middle"] : [],
      held: has("three-concealed") && count === "3" ? ["open"] : [],
    };
  },
  fuOf(all, selfDraw, fu) { return all["seven-pairs"] ? 25 : all.pinfu ? (selfDraw ? 20 : 30) : fu; },
  possible(han, fu, selfDraw) {
    return han >= 5 || !(fu === 20 && (!selfDraw || han < 2) || fu === 25 && han < (selfDraw ? 3 : 2));
  },
  base(han, fu) {
    const [, value] = [[13, 8000], [11, 6000], [8, 4000], [6, 3000], [5, 2000]].find(([least]) => han >= least) || [0, fu * 2 ** (han + 2)];
    return value > 1900 && han < 5 ? 2000 : value;
  },
  payments(value, winner, discarder, east) {
    const up = n => Math.ceil(n / 100) * 100;
    return [0, 1, 2, 3].map(seat => discarder !== null ? (seat === discarder ? up(value * (winner === east ? 6 : 4)) : 0)
      : seat === winner ? 0 : up(value * (winner === east || seat === east ? 2 : 1)));
  },
  sum: numbers => numbers.reduce((a, b) => a + b, 0),
  /* What everyone gains or loses. `result` has han and fu if somebody won. */
  settle(rules, result, state) {
    const {winner, discarder, chombo, tenpai, riichi, liable, han, fu} = result, east = state.deals % 4, seats = [0, 1, 2, 3];
    if (winner === null) {
      if (chombo !== undefined) {
        if (rules.chombo !== "mangan") return [0, 0, 0, 0];
        const gets = seats.map(seat => seat === chombo ? 0 : east === chombo || east === seat ? 4000 : 2000);
        return gets.map((n, seat) => seat === chombo ? -this.sum(gets) : n);
      }
      const n = tenpai.length;
      return seats.map(seat => (n && n < 4 ? (tenpai.includes(seat) ? 3000 / n : -3000 / (4 - n)) : 0) - (riichi.includes(seat) ? 1000 : 0));
    }
    const {same} = state, self = discarder === null, declared = same ? same.riichi : riichi, counters = 100 * state.counters;
    let paid = this.payments(this.base(han, fu), winner, discarder, east);
    const value = this.sum(paid), owes = liable ?? null;
    if (owes !== null) paid = seats.map(seat => self ? (seat === owes ? value : 0) : seat === owes || seat === discarder ? value / 2 : 0);
    const changes = seats.map(seat => seat === winner ? value + 3 * counters
      : 0 - paid[seat] - (self && owes === null ? counters : seat === (self ? owes : discarder) ? 3 * counters : 0));
    if (same) {
      if (declared.includes(winner)) { changes[winner] += 1000; changes[same.winners[0]] -= 1000; }
    } else {
      for (const seat of declared) changes[seat] -= 1000;
      changes[winner] += 1000 * (state.bets + declared.length);
    }
    return changes;
  },
  /* What the next hand starts with. */
  after(state, result) {
    const east = state.deals % 4, {same} = state;
    if (result.winner === null) {
      if (result.chombo !== undefined) return state;
      const tenpai = new Set([...result.tenpai, ...result.riichi]);
      return {deals: state.deals + (tenpai.has(east) ? 0 : 1), counters: state.counters + 1, bets: state.bets + result.riichi.length, same: null};
    }
    const winners = [...(same ? same.winners : []), result.winner];
    if (result.more) return {deals: state.deals, counters: state.counters, bets: 0, same: {discarder: result.discarder, winners, riichi: same ? same.riichi : result.riichi}};
    const stays = winners.includes(east);
    return {deals: state.deals + (stays ? 0 : 1), counters: stays ? state.counters + 1 : 0, bets: 0, same: null};
  },
};
if (typeof module !== "undefined") {
  module.exports = Riichi;
  globalThis.IMPOSSIBLE = require("./impossible_riichi.js");
  globalThis.Impossible = require("./impossible.js");
}

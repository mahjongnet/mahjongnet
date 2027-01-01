"use strict";
/* What a hand is worth in Hong Kong, Sichuan, Taiwan, Filipino and American mahjong, worked out on the phone. It has the functions that
   zung_jung.js has. `rules` is from scoring/variants.py, and tests/test_variants.py checks that this and the server agree. */
const Variants = {
  /* `chosen`: {pattern: times} */
  allowed(rules, chosen, key, times = 1) {
    const all = {...chosen, [key]: times}, {clashes} = rules.patterns[key];
    return !Object.keys(chosen).some(other => other !== key && clashes.includes(other)) && rules.sums.every(([some, most]) => some.reduce((sum, name) => sum + (all[name] || 0), 0) <= most);
  },
  most(rules, chosen, key) {
    let n = rules.patterns[key].most;
    while (n && !this.allowed(rules, chosen, key, n)) n--;
    return n;
  },
  add(rules, chosen, key) { return this.complete(rules, {...chosen, [key]: 1}, false); },
  complete(rules, chosen, selfDraw) {
    const {zimo: _, ...all} = chosen, {patterns} = rules;
    const add = key => { if (key in patterns && !(key in all) && !Object.keys(all).some(other => patterns[key].clashes.includes(other))) all[key] = 1; };
    for (const key of Object.keys(all)) patterns[key].adds.forEach(add);
    if (selfDraw && all.closed && patterns["closed-zimo"]) { delete all.closed; all["closed-zimo"] = 1; }
    if (selfDraw) add("zimo");
    add("win");
    return Object.fromEntries(Object.keys(patterns).filter(key => key in all).map(key => [key, all[key]]));
  },
  /* What a number of fan, tai or points is worth in points, or null if a hand can't have so many. */
  worth(rules, count) {
    const {key, unit, least, most, values, base} = rules;
    if (!Number.isInteger(count) || count < least || unit !== "fan" && count > most) return null;
    return key === "hong-kong" ? values[Math.min(count, most)] : key === "sichuan" ? 2 ** Math.min(count, most) : key === "taiwan" ? base + count : count;
  },
  /* `points` is null if the hand can't win with them. `count`: in the units of the game. */
  value(rules, chosen, selfDraw) {
    const all = this.complete(rules, chosen, selfDraw), {"no-joker": double, ...others} = all;
    const sum = Object.entries(others).reduce((sum, [key, n]) => sum + rules.patterns[key].points * n, 0) * (double ? 2 : 1), count = rules.unit === "fan" ? Math.min(sum, rules.most) : sum;
    return {count, points: this.worth(rules, count)};
  },
  /* What was paid for the kongs of a result, as [seat, changes]. */
  paidKongs(rules, {paid_kongs: kongs = []}, {out = []}) {
    return kongs.map(({seat, kind, from}) => {
      const changes = [0, 0, 0, 0], n = rules.kongs[kind];
      for (const other of [0, 1, 2, 3]) if (other !== seat && !out.includes(other) && (from ?? other) === other) { changes[other] -= n; changes[seat] += n; }
      return [seat, changes];
    });
  },
  settle(rules, result, points, state) {
    const {winner, discarder, liable, at_once: bonus = []} = result, {key, pig, base} = rules, {out = [], repeats = 0} = state, seats = [0, 1, 2, 3], changes = [0, 0, 0, 0];
    const east = state.deals % 4, self = discarder === null, kongs = this.paidKongs(rules, result, state);
    const pay = (payer, to, n) => { changes[payer] -= n; changes[to] += n; };
    bonus.forEach((n, seat) => { for (const other of seats) if (other !== seat) pay(other, seat, n); });
    for (const [, each] of kongs) each.forEach((n, seat) => { changes[seat] += n; });
    if (winner !== null) {
      for (const seat of seats) {
        if (seat === winner || out.includes(seat)) continue;
        const pays = self || seat === discarder;
        if (key === "hong-kong") { if (pays) pay(liable ?? seat, winner, self ? points / 2 : points); }
        else if (key === "taiwan") { if (pays) pay(seat, winner, points + (seat === east || winner === east ? 1 + 2 * repeats : 0)); }
        else if (key === "sichuan") { if (pays) pay(seat, winner, points + (self ? 1 : 0)); }
        else pay(seat, winner, points * (pays ? 2 : 1));
      }
    } else if (key === "sichuan") {
      const {ready = [0, 0, 0, 0], pigs = []} = result, all = [...(state.kongs || []), ...kongs];
      for (const seat of seats) {
        if (out.includes(seat) || ready[seat] && !pigs.includes(seat)) continue;
        for (const other of seats) if (other !== seat) pay(seat, other, pigs.includes(seat) ? pig : ready[other]);
        for (const [whose, each] of all) if (whose === seat) each.forEach((n, other) => { changes[other] -= n; });
      }
    }
    return changes;
  },
  after(rules, state, result) {
    const {winner} = result, east = state.deals % 4;
    if (rules.stays === "first") {
      const out = [...state.out, ...(winner === null ? [] : [winner])], kongs = [...state.kongs, ...this.paidKongs(rules, result, state)];
      const heir = result.same_tile && out.length === 2 ? result.discarder : state.heir ?? winner;
      if (winner === null || out.length > 2) return {...rules.start, deals: heir ?? east};
      return {deals: state.deals, out, kongs, heir, discarder: result.discarder};
    }
    if (rules.stays && (winner === east || winner === null && rules.stays === "draw")) return {deals: state.deals, repeats: state.repeats + 1};
    return {...rules.start, deals: state.deals + 1};
  },
};
if (typeof module !== "undefined") module.exports = Variants;

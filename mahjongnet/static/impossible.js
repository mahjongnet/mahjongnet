"use strict";
/* Combinations of patterns that no hand can have, as in scoring/impossible.py. IMPOSSIBLE is from the ruleset's own file. `rules.facts`
   is what's known besides the patterns, such as "@self" for a self-drawn win. */
const Impossible = {
  /* The combinations that each pattern is in, as [[pattern, times], ...]. */
  read() {
    const names = IMPOSSIBLE.names.map(name => [name.split("*")[0], Number(name.split("*")[1] || 1)]);
    this.all = IMPOSSIBLE.sets ? IMPOSSIBLE.sets.split(",").map(one => one.split(" ").map(n => names[n])) : [];
    this.by = {};
    for (const one of this.all) for (const [name] of one) (this.by[name] ||= []).push(one);
  },
  /* One that's in the hand, as a list of names, or null. `key`: only those with this pattern. */
  find(rules, chosen, key) {
    if (!this.all) this.read();
    const facts = rules.facts || [], one = (key ? this.by[key] || [] : this.all).find(one => one.every(([name, n]) => name[0] === "@" ? facts.includes(name) : chosen[name] >= n));
    return one ? one.map(([name]) => name) : null;
  },
};
if (typeof module !== "undefined") module.exports = Impossible;

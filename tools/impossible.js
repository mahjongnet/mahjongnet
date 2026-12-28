"use strict";
/* Finds the combinations of patterns that the rules for pairs allow, but that no hand can have, and writes them to
   mahjongnet/static/impossible_*.js, which the server and the phone read. Run it after changing a ruleset's patterns (it takes some
   ten minutes and a few GB of memory, mostly for MCR), from the project's folder:

     python -m tools.rules | node --max-old-space-size=14000 tools/impossible.js [ruleset…]

   Only the smallest ones are kept: if a and b exclude each other, a, b and c aren't listed. */
const fs = require("fs"), path = require("path"), possible = require("./possible.js");
const STATIC = path.join(__dirname, "..", "mahjongnet", "static"), DEEPEST = {"mcr": 5}, FITS = {"mcr": "mcr.js", "orama-108": "orama.js"};
const base = name => name.split("*")[0], times = name => Number(name.split("*")[1] || 1);
const WON = {"@self": "self-draw", "@discard": "discard"};

function search(ruleset, rules, deepest) {
  const {names, sets} = possible[ruleset](), list = names.list, words = Math.ceil(sets.length / 32), P = rules.patterns;
  /* For each name, the hands that have it, as bits. */
  const hands = list.map((_, i) => {
    const bits = new Uint32Array(words);
    sets.forEach((mask, n) => { if (mask >> BigInt(i) & 1n) bits[n >> 5] |= 1 << (n & 31); });
    return bits;
  });
  const both = (a, b) => a.map((n, i) => n & b[i]);
  /* Whether two can't be asked for together: the same pattern twice, or what's refused already. */
  const refused = (a, b) => {
    if (base(a) === base(b) || a in WON && b in WON || a[0] === "@" && b[0] === "@" && [a, b].every(name => ["@same", "@apart"].includes(name))) return true;
    for (const [x, y] of [[a, b], [b, a]]) if (x in WON && P[base(y)]?.win && P[base(y)].win !== WON[x]) return true;
    return a[0] !== "@" && b[0] !== "@" && P[base(a)].clashes.includes(base(b));
  };
  const script = FITS[ruleset] && require(path.join(STATIC, FITS[ruleset]));
  const fits = c => !script || script.fits(rules, Object.fromEntries(c.map(i => list[i]).filter(name => name[0] !== "@").map(name => [base(name), times(name)])));
  const use = list.map((_, i) => i).filter(i => list[i][0] === "@" || !P[base(list[i])].auto && base(list[i]) !== "other-dragon");
  const clash = use.map(a => new Set(use.filter(b => refused(list[a], list[b])))), at = new Map(use.map((i, n) => [i, n]));

  let level = use.map(i => [i]), known = new Set(level.map(String));
  const found = [];
  for (let size = 2; size <= deepest && level.length; size++) {
    const next = [], seen = new Set(), bad = [], stack = [];
    for (const c of level) {
      let depth = 0;
      while (depth < stack.length && stack[depth][0] === c[depth]) depth++;
      for (stack.length = depth; depth < c.length; depth++) stack.push([c[depth], depth ? both(stack[depth - 1][1], hands[c[depth]]) : hands[c[depth]]]);
      const have = stack[c.length - 1][1];
      for (const y of use) {
        if (y <= c[c.length - 1] || c.some(i => clash[at.get(i)].has(y))) continue;
        const more = [...c, y];
        if (size > 2 && c.some((_, n) => !known.has(String(more.filter((_, m) => m !== n)))) || !fits(more)) continue;
        if (!have.some((bits, i) => bits & hands[y][i])) { bad.push(more.map(i => list[i])); continue; }
        seen.add(String(more));
        if (size < deepest) next.push(more);
      }
    }
    const keys = new Set(bad.map(c => [...c].sort().join()));            // three times is impossible anyway if twice is
    const fewer = name => times(name) > 2 ? `${base(name)}*${times(name) - 1}` : base(name);
    found.push(...bad.filter(c => !c.some((name, n) => times(name) > 1 && keys.has(c.map((other, m) => m === n ? fewer(other) : other).sort().join()))));
    [level, known] = [next, seen];
  }
  return found;
}

const all = JSON.parse(fs.readFileSync(0, "utf8")), wanted = process.argv.slice(2);
for (const ruleset of wanted.length ? wanted : Object.keys(all)) {
  const found = search(ruleset, all[ruleset], DEEPEST[ruleset] || 7), names = [...new Set(found.flat())].sort(), number = new Map(names.map((name, i) => [name, i]));
  const sets = found.map(c => c.map(name => number.get(name)).join(" ")).join(",");
  fs.writeFileSync(path.join(STATIC, `impossible_${ruleset.replace("-", "_")}.js`),
    `/* Combinations of patterns that no hand has, made by tools/impossible.js. Read by impossible.js and scoring/impossible.py. */\nconst IMPOSSIBLE = ${JSON.stringify({names, sets})};\nif (typeof module !== "undefined") module.exports = IMPOSSIBLE;\n`);
  console.log(ruleset, found.length);
}

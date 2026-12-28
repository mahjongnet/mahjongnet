"""The phone works out hands by itself. It has to agree with the server."""

import json
import random
import shutil
import subprocess
from pathlib import Path

import pytest

import mahjongnet
from mahjongnet.errors import ScoreError
from mahjongnet.scoring import zung_jung as zj

SCRIPT = Path(mahjongnet.__file__).parent / "static" / "zung_jung.js"
RUN = """
const Z = require(process.argv[1]);
const {rules, hands, wins, points} = JSON.parse(require("fs").readFileSync(0));
const fits = hand => Object.keys(hand).every(key => {
  const rest = {...hand}; delete rest[key];
  return key === "value-honor" ? hand[key] <= Z.mostHonors(rules, rest) : Z.allowed(rules, rest, key);
});
const added = Object.keys(rules.patterns).filter(key => key !== "value-honor").map(key => Z.add(rules, {}, key));
console.log(JSON.stringify({hands: hands.map(h => fits(h) ? Z.value(rules, h).points : null), wins: wins.map(w => Z.settle(rules, w, w.points)),
  possible: points.map(p => Z.possible(rules, p)), added}));
"""


@pytest.mark.skipif(not shutil.which("node"), reason="needs Node.js")
@pytest.mark.parametrize("limit", ["full", "capped"])
def test_phone_and_server_agree(limit):
    options, rng = zj.Options(listed_limit=limit), random.Random(8)
    keys = list(zj.PATTERNS)
    hands = [{key: 1} for key in keys] + [{a: 1, b: 1} for a in keys for b in keys if a < b]
    hands += [{key: 1, "value-honor": n} for key in keys if key != "value-honor" for n in range(1, 5)]
    hands += [{key: 1 for key in rng.sample(keys, rng.randint(3, 6))} for _ in range(20_000)]
    wins = [{"winner": w, "discarder": d, "responsible": r, "points": p} for w in range(4) for d in (None, 0, 1, 2, 3) if d != w
            for r in ("discarder", "nobody", 0, 1, 2, 3) if r != w and not (d is None and r != "discarder") for p in (1, 25, 30, 320, 480)
            if p != 480 or limit == "full"]
    points = list(range(-5, 500))
    given = json.dumps({"rules": zj.for_page(options), "hands": hands, "wins": wins, "points": points})
    run = subprocess.run([shutil.which("node"), "-e", RUN, str(SCRIPT)], input=given, capture_output=True, text=True, encoding="utf-8")
    assert run.returncode == 0, run.stderr
    phone = json.loads(run.stdout)

    def server(work):
        try:
            return work()
        except ScoreError:
            return None
    expected = [server(lambda: zj.evaluate(hand, options).points) for hand in hands]
    assert [h for h, a, b in zip(hands, phone["hands"], expected) if a != b] == []
    assert sum(p is not None for p in expected[-20_000:]) > 100
    assert phone["wins"] == [list(zj.settle(zj.Win(w["winner"], w["points"], w["discarder"], w["responsible"]), options)) for w in wins]
    assert phone["possible"] == [server(lambda: zj.check_value(p, options)) is not None for p in points]
    for hand in phone["added"]:                                      # what the phone adds by itself is right, and leaves nothing out
        assert zj.evaluate(hand, options).missing == ()

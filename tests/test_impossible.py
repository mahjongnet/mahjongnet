"""Combinations of patterns that no hand can have, on the server and on the phone."""
import json
import random
import shutil
import subprocess
from pathlib import Path

import pytest

import mahjongnet
import test_mcr
import test_orama_tiles
import test_riichi
import test_tiles
from mahjongnet.errors import ScoreError
from mahjongnet.scoring import impossible, mcr, mcr_tiles, orama, orama_tiles, riichi, riichi_tiles, tiles, zung_jung
from mahjongnet.tournaments import RULES


@pytest.mark.parametrize("ruleset, patterns, facts", [
    ("zung-jung", "all-triplets robbing-a-kong", ""), ("zung-jung", "mixed-one-suit all-honors", ""), ("zung-jung", "blessing-of-earth", "@east"),
    ("zung-jung", "all-triplets two-concealed-triplets concealed-hand", "@self"), ("zung-jung", "pure-one-suit one-kong nine-tile-straight", ""),
    ("riichi", "all-triplets robbing-a-quad", ""), ("riichi", "open-hand all-simples", "@declared"), ("riichi", "blessing-of-man", "@declared"),
    ("riichi", "seat-wind round-wind straight", "@apart"), ("riichi", "all-triplets three-concealed fully-concealed", "@self"),
    ("orama-108", "all-flush all-terminals", ""), ("orama-108", "mixed-flush all-honors", ""), ("orama-108", "seat-wind table-wind pure-sequence", "@apart"),
    ("mcr", "all-pungs robbing-the-kong", ""), ("mcr", "full-flush double-pung", ""), ("mcr", "melded-hand closed-wait", ""), ("mcr", "all-types pure-straight", ""),
])
def test_refused(ruleset, patterns, facts):
    rules = RULES[ruleset]
    with pytest.raises(ScoreError):
        self_draw = "@self" in facts
        if ruleset == "riichi":
            riichi.evaluate(dict.fromkeys(patterns.split(), 1), self_draw, "@declared" in facts, facts.split())
        elif ruleset == "zung-jung":
            zung_jung.evaluate(patterns.split(), facts=facts.split())
        else:
            rules.evaluate(dict.fromkeys(patterns.split(), 1), self_draw, facts=facts.split())


@pytest.mark.parametrize("ruleset, patterns, facts", [
    ("zung-jung", "all-triplets two-concealed-triplets", "@self"), ("zung-jung", "blessing-of-earth", ""), ("riichi", "seat-wind round-wind straight", "@same"),
    ("riichi", "all-triplets three-concealed open-hand", "@self"), ("riichi", "blessing-of-heaven", "@self @east"), ("orama-108", "seat-wind table-wind pure-sequence", "@same"),
    ("mcr", "all-pungs three-concealed-pungs", "@discard"), ("mcr", "full-flush tile-hog pure-straight", ""),
])
def test_allowed(ruleset, patterns, facts):
    assert impossible.find(ruleset, dict.fromkeys(patterns.split(), 1), facts.split()) == ()


def real_hands():
    """Patterns of random hands as (ruleset, patterns, facts), as far as they win."""
    rng = random.Random(1234)
    for _ in range(8_000):
        drawn, wind, table, declared = rng.random() < .4, rng.randrange(4), rng.randrange(4), rng.random() < .3
        plain = test_tiles.deal(rng)
        lucky = rng.choice([[], ["final-draw" if drawn else "robbing-a-kong"]])
        luck = [key for key in rng.sample(test_riichi.LUCK[drawn], rng.choice([0, 0, 1])) if not key.startswith("blessing")]
        for ruleset, find in {
            "zung-jung": lambda: tiles.patterns(plain, wind, drawn, lucky),
            "riichi": lambda: riichi_tiles.patterns(plain, wind, table, drawn, declared, luck)[0],
            "orama-108": lambda: orama_tiles.patterns(test_orama_tiles.deal(rng), wind, table, drawn),
            "mcr": lambda: mcr_tiles.patterns(test_mcr.deal(rng), wind, table, drawn, test_mcr.lucky(rng, drawn)),
        }.items():
            try:
                yield ruleset, find(), impossible.facts(drawn, wind, table, declared and ruleset == "riichi")
            except ScoreError:
                pass


def test_real_hands_are_never_refused():
    seen = dict.fromkeys(("zung-jung", "riichi", "orama-108", "mcr"), 0)
    for ruleset, patterns, facts in real_hands():
        assert impossible.find(ruleset, patterns, facts) == (), (ruleset, patterns, facts)
        seen[ruleset] += 1
    assert min(seen.values()) > 3_000, seen


@pytest.mark.skipif(not shutil.which("node"), reason="needs Node.js")
@pytest.mark.parametrize("ruleset, script", {"zung-jung": "zung_jung.js", "riichi": "riichi.js", "orama-108": "orama.js", "mcr": "mcr.js"}.items())
def test_phone_and_server_agree(ruleset, script):
    rng, rules = random.Random(3), RULES[ruleset]
    given = [[{key: rng.randint(1, 3) for key in rng.sample(list(rules.PATTERNS), rng.randint(2, 6))},
              sorted(impossible.facts(rng.random() < .5, rng.randrange(4), rng.randrange(4), ruleset == "riichi" and rng.random() < .5))] for _ in range(3_000)]
    run = """const R = require(process.argv[1]), {rules, hands} = JSON.parse(require("fs").readFileSync(0));
             console.log(JSON.stringify(hands.map(([hand, facts]) => { rules.facts = facts; return Impossible.find(rules, hand) || []; })));"""
    done = subprocess.run([shutil.which("node"), "-e", run, str(Path(mahjongnet.__file__).parent / "static" / script)], capture_output=True, text=True, encoding="utf-8",
                          input=json.dumps({"rules": rules.for_page(rules.Options()), "hands": given}))
    assert done.returncode == 0, done.stderr
    found = json.loads(done.stdout)
    assert found == [list(impossible.find(ruleset, *hand)) for hand in given]
    assert 50 < sum(map(bool, found)) < 2_990


def test_robbed_tiles():
    """A robbed tile is the only one of its kind that the winner has, as the others were in the kong."""
    hand = {"hand": "2m 3m 4m 5m 6m 7m 2p 3p 4p 6p 6p 8s 8s 8s".split(), "melds": [], "win": "4m"}
    assert "robbing-a-kong" in tiles.patterns(hand, 1, False, ["robbing-a-kong"])
    for win in ("6p", "8s"):
        with pytest.raises(ScoreError):
            tiles.patterns(hand | {"win": win}, 1, False, ["robbing-a-kong"])


@pytest.mark.skipif(not shutil.which("node"), reason="needs Node.js")
def test_the_fu_guide_fits_the_yaku():
    asked = [[{"straight": 1}, {}], [{"all-simples": 1}, {}], [{"all-triplets": 1}, {}], [{"dragon-triplet": 1, "seat-wind": 1}, {"wait": "sides"}], [{}, {"typed": True}]]
    never = test_riichi.node("console.log(JSON.stringify(given.asked.map(([all, now]) => Riichi.fuNever(all, now))));", {"rules": {}, "asked": asked})
    assert never[0]["count"] == ["2", "3", "4"]
    assert never[1]["tiles"] == ["end"] and never[1]["pair"] == ["honor"] and never[1]["wait"] == ["edge"]
    assert never[2]["wait"] == ["sides", "middle", "edge"]
    assert never[3]["count"] == ["0", "1", "4"]
    assert not any(never[4].values())

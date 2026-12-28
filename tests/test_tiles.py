import json
import random
import shutil
import subprocess
from pathlib import Path

import pytest

import mahjongnet
from mahjongnet.errors import ScoreError
from mahjongnet.scoring import examples, tiles, zung_jung as zj

SCRIPT = Path(mahjongnet.__file__).parent / "static" / "tiles.js"


def hand(text, win=None, melds=()):
    """"123m 55z" and so on. Melds: "123m", "555z", "5555z", or "-5555z" for a concealed kong. The last tile wins, unless told."""
    found = [n + part[-1] for part in text.split() for n in part[:-1]]
    made = []
    for m in melds:
        body = m.lstrip("-")
        kind = "kong" if len(body) == 5 else "triplet" if body[0] == body[1] else "sequence"
        made.append({"kind": kind, "tile": body[0] + body[-1], "open": m[0] != "-"})
    return tiles.read({"hand": found, "melds": made, "win": win or found[-1]})


@pytest.mark.parametrize("text, win, melds, wind, drawn, expected", [
    ("123m 456p 789s 234s 55p", "1m", [], 0, 0, "all-sequences concealed-hand"),
    ("234m 567p 678s 55p", "2m", ["345s"], 0, 0, "all-sequences no-terminals"),
    ("234m 567p 11z 789s", None, ["222z"], 0, 0, ""),                                                    # a chicken hand
    ("234m 567p 11z 789s", None, ["222z"], 1, 0, "value-honor"),
    ("11122233344455m", "5m", [], 0, 1, "concealed-hand pure-one-suit all-triplets four-concealed-triplets four-consecutive-triplets"),
    ("111222333m 99p", "9p", ["444m"], 0, 0, "all-triplets three-concealed-triplets four-consecutive-triplets"),
    ("111222333m 99p", "3m", ["777s"], 0, 0, "all-triplets two-concealed-triplets three-consecutive-triplets"),   # not the third
    ("111222333m 99p", "3m", ["777s"], 0, 1, "all-triplets three-concealed-triplets three-consecutive-triplets"),
    ("1112345678999m", None, [], 0, 0, None),                                                            # 13 tiles
    ("11123456789995m", "5m", [], 0, 0, "concealed-hand pure-one-suit nine-gates two-concealed-triplets"),
    ("11123455678999m", "1m", [], 0, 0, "concealed-hand pure-one-suit"),                                 # it waited for less
    ("555z 666z 77z 234m", "4m", ["111m"], 0, 0, "mixed-one-suit value-honor:2 small-three-dragons two-concealed-triplets"),
    ("555z 666z 777z 23m 99s", "3m", [], 0, 0, None),
    ("555z 666z 777z 234m 99s", "4m", [], 0, 0, "concealed-hand value-honor:3 big-three-dragons three-concealed-triplets"),
    ("111z 222z 33z 234m 567m", "7m", [], 3, 0, "concealed-hand mixed-one-suit small-three-winds two-concealed-triplets"),
    ("111z 222z 333z 44z 234m", "4m", [], 0, 0,
     "concealed-hand mixed-one-suit value-honor small-four-winds three-concealed-triplets"),
    ("11z 22z 33z 44z 55z 66z 77z", None, [], 0, 0, "all-honors mixed-greater-terminals seven-pairs"),
    ("1111m 99m 11p 99p 11s 99s", None, [], 0, 0, "pure-greater-terminals seven-pairs"),
    ("22m 44m 66p 88p 33s 55s 77s", None, [], 0, 0, "no-terminals seven-pairs"),
    ("223344m 556677p 88s", None, [], 0, 0, "all-sequences concealed-hand no-terminals two-identical-sequences-twice"),   # rather than pairs
    ("19m 19p 19s 1234567z 1m", None, [], 0, 0, "thirteen-terminals"),
    ("222333444m 567p 88s", "7p", [], 0, 0, "concealed-hand no-terminals three-concealed-triplets three-consecutive-triplets"),   # rather than sequences
    ("345m 345p 345s 11z", "3m", ["999p"], 0, 0, "three-similar-sequences"),
    ("333m 333p 33s 123p", "1p", ["888s"], 0, 0, "small-three-similar-triplets two-concealed-triplets"),
    ("123m 789m 123p 99s", "1m", ["111z"], 1, 0, "mixed-lesser-terminals"),
    ("123m 789m 123p 99s", "1m", ["111s"], 1, 0, "pure-lesser-terminals"),
    ("11m", None, ["1111p", "-9999s", "-1111z", "222z"], 1, 0,
     "value-honor all-triplets two-concealed-triplets three-kong mixed-greater-terminals"),
    ("234m 567p 789s 11z", None, ["-9999p"], 1, 0, "concealed-hand one-kong"),
    ("234m 567p 11z", None, ["-8888s", "999p"], 1, 0, "one-kong"),
    ("234m 567p 11z", None, ["-8888s", "-9999p"], 1, 0, "concealed-hand two-concealed-triplets two-kong"),
])
def test_patterns(text, win, melds, wind, drawn, expected):
    if expected is None:
        with pytest.raises(ScoreError):
            tiles.patterns(hand(text, win, melds), wind, bool(drawn))
        return
    want = {key: int(n or 1) for key, _, n in (word.partition(":") for word in expected.split())}
    assert tiles.patterns(hand(text, win, melds), wind, bool(drawn)) == want


def test_lucky():
    kong = hand("234m 567p 11z", None, ["-8888s", "999p"])
    assert "win-on-kong" in tiles.patterns(kong, 0, True, ["win-on-kong"])
    with pytest.raises(ScoreError):
        tiles.patterns(hand("234m 567p 11z 789s 222m"), 0, True, ["win-on-kong"])


GOOD = {"hand": ["1m", "1m"], "melds": [{"kind": "triplet", "tile": f"{n}p", "open": True} for n in range(1, 5)], "win": "1m"}


@pytest.mark.parametrize("change", [
    {"hand": "1m1m"}, {"hand": ["1m"]}, {"hand": ["1m", "0m"]}, {"hand": ["1m", 5]}, {"hand": ["1m", ["1m"]]}, {"win": "2m"}, {"win": None}, {"melds": None},
    {"melds": [1, 2, 3, 4]}, {"melds": GOOD["melds"][:3] + [{"kind": "sequence", "tile": "8s", "open": True}]},
    {"melds": GOOD["melds"][:3] + [{"kind": "sequence", "tile": "1z", "open": True}]}, {"melds": GOOD["melds"] * 2},
    {"melds": GOOD["melds"][:3] + [{"kind": "triplet", "tile": "1s", "open": False}]},                   # that's in the hand
    {"melds": GOOD["melds"][:3] + [{"kind": "triplet", "tile": "1m", "open": True}]},                    # five of a tile
])
def test_tiles_that_cannot_be(change):
    tiles.read(GOOD)
    with pytest.raises(ScoreError):
        tiles.read(GOOD | change)


def deal(rng):
    """A random hand that usually wins, from few kinds of tiles, so that patterns are common."""
    while True:
        suits = rng.choice([[0], [9], [0, 9, 18], [0, 9, 18], [18, 27], [27], [0, 27]])
        numbers = rng.choice([range(9), range(9), range(4), range(1, 8), [0, 1, 2, 6, 7, 8], [0, 8]])
        allowed = [i for s in suits for i in (range(27, 34) if s == 27 else [s + n for n in numbers])]
        if rng.random() < .15 and len(allowed) >= 7:
            found = {"hand": [tiles.TILES[i] for i in rng.sample(allowed, 7) for _ in range(2)], "melds": []}
        else:
            made, loose = [], [rng.choice(allowed)] * 2
            for _ in range(4):
                i = rng.choice(allowed)
                kind = "sequence" if i < 27 and i % 9 < 7 and rng.random() < .6 else "triplet"
                if kind == "triplet" and rng.random() < .2:
                    made.append({"kind": "kong", "tile": tiles.TILES[i], "open": rng.random() < .5})
                elif rng.random() < .25:
                    made.append({"kind": kind, "tile": tiles.TILES[i], "open": True})
                else:
                    loose += tiles.Set(kind, i).tiles
            if rng.random() < .05:
                loose[0] = rng.choice(allowed)                       # perhaps it doesn't win
            found = {"hand": [tiles.TILES[i] for i in loose], "melds": made}
        try:
            return tiles.read(found | {"win": rng.choice(found["hand"])})
        except ScoreError:
            pass


HANDS = [(deal(rng), rng.randrange(4), rng.random() < .4) for rng in [random.Random(33)] for _ in range(15_000)]


def server(given, wind, drawn):
    try:
        return tiles.patterns(given, wind, drawn)
    except ScoreError:
        return None


def test_every_hand_can_be_scored():
    """What the tiles say never breaks the rules for combining patterns, and nothing is left out."""
    seen = set()
    for given in HANDS:
        if (found := server(*given)) is not None:
            assert zj.evaluate(found).missing == (), (given, found)
            seen |= set(found)
    assert set(zj.PATTERNS) - set(tiles.LUCKY) - seen <= {"nine-gates", "thirteen-terminals"}


@pytest.mark.skipif(not shutil.which("node"), reason="needs Node.js")
def test_phone_and_server_agree():
    run = """const T = require(process.argv[1]), {rules, hands} = JSON.parse(require("fs").readFileSync(0));
             console.log(JSON.stringify(hands.map(([tiles, wind, drawn]) => T.patterns(rules, tiles, wind, drawn))));"""
    given = [*HANDS, (hand("11123456789995m"), 0, False), (hand("19m 19p 19s 1234567z 1m"), 0, True), (hand("11123455678999m", "1m"), 0, False)]
    done = subprocess.run([shutil.which("node"), "-e", run, str(SCRIPT)], input=json.dumps({"rules": zj.for_page(zj.Options()), "hands": given}),
                          capture_output=True, text=True, encoding="utf-8")
    assert done.returncode == 0, done.stderr
    assert [(g, a, b) for g, a in zip(given, json.loads(done.stdout)) if a != (b := server(*g))] == []


def test_every_pattern_is_shown():
    lucky = {key for key, p in zj.PATTERNS.items() if p.number.startswith("9.")}
    assert set(examples.EXAMPLES) == set(zj.PATTERNS) - lucky - {"value-honor"} and lucky <= set(examples.NOTES) <= set(zj.PATTERNS)
    assert set(examples.COMMON) <= set(examples.EXAMPLES)


@pytest.mark.parametrize("key", examples.EXAMPLES)
def test_examples_have_their_pattern(key):
    """With closed sets or with open ones: the same tiles can be arranged in more than one way."""
    groups = examples.EXAMPLES[key].replace("|", " ").split()
    kongs = [g for g in groups if len(g) == 5 and len(set(g[:-1])) == 1]
    sets = [g for g in groups if len(g) == 4 and key not in ("nine-gates", "thirteen-terminals")]
    closed = hand(" ".join(g for g in groups if g not in kongs), "5s" if key == "nine-gates" else None, [f"-{g}" for g in kongs])
    opened = hand(" ".join(g for g in groups if g not in kongs + sets), None, sets + kongs) if sets else closed
    assert any(key in tiles.patterns(one, 0, True) for one in (closed, opened))

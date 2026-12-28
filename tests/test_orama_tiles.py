"""ORAMA 108 patterns from tiles, with jokers."""

import json
import random
import shutil
import subprocess
import time
from pathlib import Path

import pytest

import mahjongnet
from mahjongnet.errors import ScoreError
from mahjongnet.scoring import examples, orama, orama_examples, orama_tiles, tiles
from test_orama import ORAMA
from test_play import Event, points, send

STATIC = Path(mahjongnet.__file__).parent / "static"


def hand(text, melds=(), flowers=""):
    """"123m 55z JJ" and so on. Melds as in test_tiles.py."""
    found = [n + part[-1] for part in text.split() if part[0] != "J" for n in part[:-1]]
    made = []
    for m in melds:
        body = m.lstrip("-")
        kind = "kong" if len(body) == 5 else "triplet" if body[0] == body[1] else "sequence"
        made.append({"kind": kind, "tile": body[0] + body[-1], "open": m[0] != "-"})
    return orama_tiles.read({"hand": found, "melds": made, "jokers": text.count("J"), "flowers": flowers.split()})


# "closed": closed-hand. The last number is what they come to. East wins on a discard, in an east round.
@pytest.mark.parametrize("text, melds, flowers, expected, points", [
    ("234m 234m 567p 678s 33z", [], "", "all-sequences closed-hand no-joker", 5),
    ("234m 234m 567p 678s 11z", [], "", "closed-hand no-joker", 3),                                      # east is the table's wind
    ("123m 456m 789m 11p", ["234s"], "", "all-sequences pure-sequence no-joker no-flowers-or-honors", 9),
    ("555z 666z 77z 234m 99m", [], "", None, 0),
    ("555z 666z 77z J 234m 99m", [], "", "mixed-flush big-three-dragons closed-hand joker", 25),
    ("555z 666z 234m 99m JJJ", [], "", "mixed-flush white-dragon green-dragon joker-triplet closed-hand", 26),      # not three sets of dragons
    ("555z 666z 234m 789m JJ", [], "", "mixed-flush white-dragon green-dragon joker-pair closed-hand", 16),
    ("555z 777z 6z J 234m 789m", [], "", "mixed-flush small-three-dragons red-dragon white-dragon joker closed-hand", 11),
    ("11m 222m 333m 444m JJJ", [], "", "all-triplets all-flush joker-triplet closed-hand no-flowers-or-honors", 41),
    ("111z 222z 333z 55z JJJ", [], "", "all-honors joker-triplet closed-hand", 41),
    ("111z 222z 333z 44z 234m", [], "", "mixed-flush small-four-winds no-joker closed-hand", 41),
    ("111z 222z 333z 444z 5z J", [], "", "all-honors big-four-winds joker closed-hand", 52),
    ("555z 66z 666z J 234m 99m J", [], "", None, 0),                                                    # five of a tile
    ("555z 666z 6z 234m 678m J", [], "", "mixed-flush white-dragon green-dragon joker closed-hand", 7),             # the pair isn't the third dragon
    ("111m 999m 111p 99p JJJ", [], "", "all-triplets all-terminals joker-triplet closed-hand no-flowers-or-honors", 46),
    ("111z 111m", ["999p", "999s"], "", None, 0),
    ("111z 99m", ["999p", "999s", "111m"], "", "all-triplets mixed-terminals table-wind seat-wind no-joker", 10),
    ("55p", ["1111m", "-2222s", "3333p", "-4444z"], "", "all-kongs no-joker", 52),
    ("11122345678999m", [], "", "nine-gates pair-of-2-or-8 closed-hand no-joker no-flowers-or-honors", 46),
    ("111m 23m J 456m 789m 99m", [], "", "nine-gates pure-sequence joker closed-hand no-flowers-or-honors", 37),
    ("123m 456m 789m 99m", ["111m"], "", "all-flush pure-sequence no-joker no-flowers-or-honors", 32),   # nine gates have to be closed
    ("19m 19p 19s 1234567z 1m", [], "", "thirteen-orphans mixed-terminals no-joker closed-hand", 46),
    ("19m 19p 19s 12345z JJJ", [], "", "thirteen-orphans mixed-terminals joker:3 closed-hand", 37),
    ("11m 99m 11p 99p 11s 99s 11z", [], "", "seven-pairs mixed-terminals closed-hand", 24),
    ("5555m 22p 33p 44p 66p 77s", [], "", "seven-pairs closed-hand no-flowers-or-honors", 23),
    ("11z 22z 33z 44z 55z 6z J 77z", [], "", "seven-pairs all-honors joker closed-hand", 32),
    ("22m 33m 44p 55p 66s 77s JJ", [], "", "seven-pairs joker-pair closed-hand no-flowers-or-honors", 23),
    ("22m 33m 44p 55p 66s 7s JJJ", [], "", "seven-pairs joker-pair joker closed-hand no-flowers-or-honors", 24),
    ("123m 456p 789s 111m JJ", [], "1b 2b 3b 4b 1r", "joker-pair four-black-flowers red-flower seat-flower closed-hand", 16),
    ("123m 456p 789s 111m JJ", [], "1b 2b 3b 2r", "joker-pair red-flower seat-flower closed-hand", 13),
    ("123m 456p 789s 222m 11p", [], "1b 1r 2r 3r 4r", "four-red-flowers seat-flower closed-hand no-joker", 11),
    ("123m 456p 789s 11m JJJ", [], "", "joker-triplet closed-hand no-flowers-or-honors", 23),            # a triplet, so no four sequences
    ("123m 456m 78m JJJJ 55p", [], "", "all-sequences pure-sequence four-jokers closed-hand no-flowers-or-honors", 18),
    ("1358m 246p 157s JJJJ", [], "", "four-jokers closed-hand no-flowers-or-honors", 13),                # they win as they are
    ("1358m 246p 157s 1235z", [], "1r 2r 3r 4r 1b 2b 3b 4b", "eight-flowers no-joker closed-hand", 13),
    ("1358m 246p 157s 123z J", [], "1r 2r 3r 4r 1b 2b 3b 4b", "eight-flowers joker closed-hand", 12),
    ("1358m 246p 157s 1235z", [], "", None, 0),
])
def test_patterns(text, melds, flowers, expected, points):
    if expected is None:
        with pytest.raises(ScoreError):
            orama_tiles.patterns(hand(text, melds, flowers), 0, 0, False)
        return
    found = orama_tiles.patterns(hand(text, melds, flowers), 0, 0, False)
    want = {key: int(n or 1) for key, _, n in (word.partition(":") for word in expected.split())}
    assert (found, sum(orama.points_of(found).values())) == (want, points)


def test_winds_and_drawing():
    given = hand("111z 333z 234m 567m 99p")
    assert {"table-wind", "seat-wind"} <= set(orama_tiles.patterns(given, 2, 0, False))
    assert not {"table-wind", "seat-wind"} & set(orama_tiles.patterns(given, 1, 1, False))
    found = orama_tiles.patterns(given, 1, 1, True)
    assert "all-from-wall" in found and "self-drawn" not in found
    assert "self-drawn" in orama_tiles.patterns(hand("111z 234m 567m 99p", ["333z"]), 1, 1, True)
    assert "seat-flower" in orama_tiles.patterns(hand("111z 234m 567m 99p", ["333z"], "3b"), 2, 0, True)


GOOD = {"hand": ["1m", "1m"], "melds": [{"kind": "triplet", "tile": f"{n}p", "open": True} for n in range(1, 5)], "jokers": 0, "flowers": ["1r"]}


@pytest.mark.parametrize("change", [
    {"jokers": 1}, {"jokers": 5}, {"jokers": -1}, {"jokers": True}, {"jokers": "1"}, {"flowers": ["1r", "1r"]}, {"flowers": ["5r"]}, {"flowers": [1]},
    {"flowers": "1r"}, {"flowers": [["1r"]]}, {"hand": ["1m"]}, {"hand": ["1m", "0j"]}, {"melds": None}])
def test_tiles_that_cannot_be(change):
    assert orama_tiles.read(GOOD) == GOOD and orama_tiles.read(GOOD | {"hand": ["1m"], "jokers": 1})["jokers"] == 1
    with pytest.raises(ScoreError):
        orama_tiles.read(GOOD | change)


def deal(rng):
    """A random hand that usually wins, some of whose tiles are jokers."""
    from test_tiles import deal as plain
    while True:
        given = plain(rng)
        loose = given["hand"]
        jokers = min(rng.choice([0, 0, 1, 1, 2, 2, 3, 3, 4]), len(loose))
        start = rng.randrange(len(loose) - jokers + 1)               # often a whole set or pair
        loose = loose[:start] + loose[start + jokers:] if rng.random() < .5 else rng.sample(loose, len(loose) - jokers)
        flowers = rng.choice([[], [], rng.sample(orama_tiles.FLOWERS, rng.randint(1, 4)), orama_tiles.FLOWERS[:rng.randint(4, 8)], orama_tiles.FLOWERS[3:]])
        try:
            return orama_tiles.read({"hand": loose, "melds": given["melds"], "jokers": jokers, "flowers": flowers})
        except ScoreError:
            pass


HANDS = [(deal(rng), rng.randrange(4), rng.randrange(2), rng.random() < .4) for rng in [random.Random(108)] for _ in range(6_000)]


def server(*given):
    try:
        return orama_tiles.patterns(*given)
    except ScoreError:
        return None


def test_every_hand_can_be_scored():
    """What the tiles say never breaks the rules for combining patterns."""
    seen, slowest = set(), 0
    for given in HANDS:
        start = time.perf_counter()
        found = server(*given)
        slowest = max(slowest, time.perf_counter() - start)
        if found is not None:
            assert orama.evaluate(found, given[3]) == found, given
            seen |= set(found)
    assert set(orama.PATTERNS) - seen <= {"nine-gates", "thirteen-orphans", "all-kongs", "other-dragon"}
    assert slowest < 1


def by_trying(given, seat, table, drawn):
    """The most points, by putting every tile in place of each joker that isn't in a pair or set of only jokers."""
    from itertools import combinations_with_replacement
    best = None
    names = list(tiles.TILES)
    n = given["jokers"]
    for stand in combinations_with_replacement(names, n):
        full = {"hand": given["hand"] + list(stand), "melds": given["melds"], "jokers": 0, "flowers": given["flowers"]}
        if (found := server(full, seat, table, drawn)) is None:
            continue
        found = {k: v for k, v in found.items() if k != "no-joker"} | {"joker": n}
        worth = sum(orama.points_of(found).values())
        best = worth if best is None else max(best, worth)
    return best


def test_against_trying_everything():
    """With one or two jokers. The search may only do better thanks to a pair of jokers."""
    some = [given for given in HANDS if given[0]["jokers"] in (1, 2) and len(given[0]["flowers"]) < 8]
    for given in [g for g in some if g[0]["jokers"] == 1][:300] + [g for g in some if g[0]["jokers"] == 2][:12]:
        found, tried = server(*given), by_trying(*given)
        worth = found and sum(orama.points_of(found).values())
        assert worth == tried or found and "joker-pair" in found and worth > (tried or 0), (given, found, tried)


@pytest.mark.skipif(not shutil.which("node"), reason="needs Node.js")
def test_phone_and_server_agree():
    run = """const [, ...files] = process.argv; global.Orama = require(files[0]); global.Tiles = require(files[1]); const O = require(files[2]);
             const {rules, hands} = JSON.parse(require("fs").readFileSync(0)); const slow = [];
             const found = hands.map(([tiles, ...rest]) => { const t = performance.now(), f = O.patterns(rules, tiles, ...rest); slow.push(performance.now() - t); return f; });
             if (hands.some(([tiles]) => Tiles.left(tiles))) throw new Error("a full hand has room left");
             console.log(JSON.stringify({found, slowest: Math.max(...slow)}));"""
    given = [*HANDS, *((hand(text), 0, 0, False) for text in ("11122345678999m", "111m 23m J 456m 789m 99m", "22m 345m 678m 999m JJJ", "19m 19p 19s 12345z JJJ"))]
    done = subprocess.run([shutil.which("node"), "-e", run, *(str(STATIC / name) for name in ("orama.js", "tiles.js", "orama_tiles.js"))],
                          input=json.dumps({"rules": orama.for_page(orama.Options()), "hands": given}), capture_output=True, text=True, encoding="utf-8")
    assert done.returncode == 0, done.stderr
    phone = json.loads(done.stdout)
    assert [(g, a, b) for g, a in zip(given, phone["found"]) if a != (b := server(*g))][:3] == []
    assert phone["slowest"] < 500


def test_what_a_joker_still_is():
    """Whatever it's used as, it's a joker. If it's a flower, it isn't one of the hand's flowers."""
    whole = ["1m", "2m", "3m", "4m", "5m", "6m", "7m", "8m", "9m", "1p", "2p", "5s", "5s"]
    for joker in ("3p", "b"):                                        # as the 3 of dots that it is, or in its place
        given = orama_tiles.read({"hand": whole, "melds": [], "jokers": 1, "flowers": [], "joker": joker})
        found = orama_tiles.patterns(given, 0, 0, True)
        assert found["joker"] == 1 and "no-joker" not in found and found["no-flowers-or-honors"] == 1
    for others in ({"flowers": ["1r"]}, {"hand": [*whole[:-2], "1z", "1z"]}):
        given = orama_tiles.read({"hand": whole, "melds": [], "jokers": 1, "flowers": [], "joker": "b"} | others)
        assert "no-flowers-or-honors" not in orama_tiles.patterns(given, 0, 0, True)


def test_at_a_table(browser):
    event = Event(browser, **ORAMA)
    b, table = event.scorer(), event.table()
    sent = {"hand": ["5z", "5z", "2m", "3m", "4m", "9m", "9m"], "melds": [{"kind": "kong", "tile": "7z", "open": False}, {"kind": "triplet", "tile": "1m", "open": True}],
            "jokers": 1, "flowers": ["1r", "2b"]}
    # Mixed flush 3, red dragon 2, white dragon 1, joker 1, red flower 1, seat flower 1: 9, times 6. And 6 for the kong.
    answer = send(b, table, winner=0, discarder=1, tiles=sent, kongs=[[0, 3], [0, 1], [0, 0], [0, 0]])
    assert answer.json() == {"value": 9, "changes": [60, 3, 9, 9]}
    page = b.get(table).text
    assert "#t0j" in page and "#t1r" in page and "Triplet of red dragons · 2" in page
    assert send(b, table, 2, winner=0, discarder=1, tiles=sent | {"jokers": 0}).status_code == 400
    assert points() == [60, 3, 9, 9]
    known = sent | {"joker": "6p"}                                   # with the tile that was the joker, it's shown as that
    assert send(b, table, 2, winner=0, discarder=1, tiles=known, kongs=[[0, 3], [0, 1], [0, 0], [0, 0]]).status_code == 200
    assert '#t6p' in b.get(table).text.split("<h2>Hands</h2>")[1]
    for wrong in ("9m", "1m", "7z", "r", "0j", 5):                   # in the hand, in a set, in the kong, a flower that's there, and no tile
        assert send(b, table, 3, winner=0, discarder=1, tiles=sent | {"joker": wrong}).status_code == 400, wrong


@pytest.mark.skipif(not shutil.which("node"), reason="needs Node.js")
def test_jokers_and_flowers_by_themselves():
    """The form asks for these, whichever way the rest of a hand is entered, and finds them again when a hand is corrected."""
    asked = [(jokers, use, [f for i, f in enumerate(orama_tiles.FLOWERS) if bits >> i & 1], seat)
             for jokers, use in ((0, "other"), (1, "other"), (2, "joker-pair"), (3, "joker-pair"), (3, "joker-triplet"), (4, "other"))
             for bits in range(256) for seat in range(4)]
    run = """const [, ...files] = process.argv; global.Orama = require(files[0]); global.Tiles = require(files[1]); const O = require(files[2]);
             console.log(JSON.stringify(JSON.parse(require("fs").readFileSync(0)).map(([jokers, use, flowers, seat]) => {
               const found = O.bonuses(jokers, use, flowers, seat), back = O.fromBonuses(found, seat);
               return [found, back.jokers, back.use, O.bonuses(back.jokers, back.use, back.flowers, seat)]; })));"""
    done = subprocess.run([shutil.which("node"), "-e", run, *(str(STATIC / name) for name in ("orama.js", "tiles.js", "orama_tiles.js"))],
                          input=json.dumps(asked), capture_output=True, text=True, encoding="utf-8")
    assert done.returncode == 0, done.stderr
    for (jokers, use, flowers, seat), (found, *back) in zip(asked, json.loads(done.stdout), strict=True):
        expected = {}
        orama_tiles._count_jokers(expected, jokers, use == "joker-pair", use == "joker-triplet")
        orama_tiles._count_flowers(expected, flowers, seat)
        assert found == expected and back == [jokers, use, expected], (jokers, use, flowers, seat)


# ---- what the form shows

def test_every_pattern_is_explained():
    shown = {p.key for numbers in orama.GROUPS.values() for p in orama.PATTERNS.values() if p.number in numbers and not p.auto and not p.old}
    assert set(orama_examples.EXAMPLES) == shown - {"closed-hand", "all-from-wall"} and set(orama_examples.NOTES) <= shown
    assert shown == set(orama_examples.EXAMPLES) | set(orama_examples.NOTES) and set(orama_examples.COMMON) <= shown


@pytest.mark.parametrize("key", orama_examples.EXAMPLES)
def test_examples_have_their_pattern(key):
    """South wins in the first four hands."""
    groups = [group for group, _ in examples.example(key, orama_examples.EXAMPLES)]
    melds = [{"kind": "kong", "tile": g[0], "open": False} for g in groups if len(g) == 4 and len(set(g)) == 1]
    given = orama_tiles.read({"hand": [t for g in groups if len(g) != 4 or len(set(g)) > 1 for t in g], "melds": melds, "jokers": 0, "flowers": []})
    assert key in orama_tiles.patterns(given, 1, 0, True)

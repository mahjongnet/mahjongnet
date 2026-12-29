"""Mahjong Competition Rules. The hands with tiles are worked out by hand from the rulebook's principles."""

import json
import random
import shutil
import subprocess
from pathlib import Path

import pytest

import mahjongnet
from mahjongnet.errors import ScoreError
from mahjongnet.scoring import mcr, mcr_examples, mcr_tiles
from test_play import Event, send


def tiles(text, melds=()):
    """"123m 55z 4s", with the winning tile last. Melds: "-" before a concealed kong."""
    hand = [n + part[-1] for part in text.split() for n in part[:-1]]
    made = []
    for m in melds:
        body = m.lstrip("-")
        kind = "kong" if len(body) == 5 else "triplet" if body[0] == body[1] else "sequence"
        made.append({"kind": kind, "tile": body[0] + body[-1], "open": m[0] != "-"})
    return mcr_tiles.read({"hand": hand, "melds": made, "win": hand[-1]})


def found(text, melds=(), self_draw=False, lucky=(), wind=0, prevalent=0):
    return mcr_tiles.patterns(tiles(text, melds), wind, prevalent, self_draw, lucky)


def expected(text):
    return {key: int(n or 1) for key, _, n in (part.partition(":") for part in text.split())}


def test_the_table():
    assert len(mcr.PATTERNS) == 82                                   # the 81, and a melded kong with a concealed one
    count = {p: sum(x.points == p for x in mcr.PATTERNS.values()) for p in (88, 64, 48, 32, 24, 16, 12, 8, 6, 4, 2, 1)}
    assert count == {88: 7, 64: 6, 48: 2, 32: 3, 24: 9, 16: 6, 12: 5, 8: 10, 6: 7, 4: 4, 2: 10, 1: 13}
    assert all(other in mcr.PATTERNS for keys in mcr.IMPLIED.values() for other in keys)


@pytest.mark.parametrize("text, melds, more, patterns", [
    ("5z 5z", ["222z", "333z", "444z", "111z"], {}, "big-four-winds all-honors melded-hand"),
    ("55z 11m 5z", ["666z", "777z", "234p"], {}, "big-three-dragons one-voided-suit"),
    ("1112345678999m 5m", [], {"self_draw": True}, "nine-gates fully-concealed two-concealed-pungs"),
    ("5p 5p", ["-1111m", "2222m", "3333s", "-9999p"], {}, "four-kongs two-concealed-pungs pung-of-terminals:2 no-honors"),
    ("112233445566p 7p 7p", [], {}, "seven-shifted-pairs"),
    ("19m 19p 19s 1234567z 1m", [], {"self_draw": True}, "thirteen-orphans fully-concealed"),
    ("11m 99s 1m", ["999p", "111p", "999m"], {}, "all-terminals double-pung:2"),
    ("111222333z 44z 23m 1m", [], {}, "little-four-winds three-concealed-pungs half-flush outside-hand prevalent-wind seat-wind concealed-hand"),
    ("555666z 77z 123m 12p 3p", [], {}, "little-three-dragons two-concealed-pungs concealed-hand outside-hand edge-wait mixed-double-chow one-voided-suit"),
    ("112233m 55m 77889m 9m", [], {}, "pure-terminal-chows concealed-hand"),
    ("123m 123m 123m 12m 55p 3m", [], {}, "quadruple-chow all-chows concealed-hand one-voided-suit"),
    ("123s 234s 345s 45s 99p 6s", [], {}, "four-pure-shifted-chows all-chows concealed-hand one-voided-suit"),
    # Special hands
    ("1133m 55p 77s 1155z 7z 7z", [], {}, "seven-pairs all-types"),
    ("147m 258p 36s 12345z 9s", [], {}, "lesser-honors-and-knitted knitted-straight"),
    ("147m 258p 3s 123456z 7z", [], {"self_draw": True}, "greater-honors-and-knitted fully-concealed"),
    ("147m 258p 369s 123m 5p 5p", [], {}, "knitted-straight all-chows concealed-hand single-wait"),
    ("147m 258p 369s 55z 11z 1z", [], {"wind": 1, "prevalent": 1}, "knitted-straight all-types concealed-hand pung-of-terminals"),
    # Three sets, and the fourth once
    ("123m 456m 789m 45m 11p 6m", [], {}, "pure-straight all-chows concealed-hand one-voided-suit short-straight"),
    ("123m 123p 123s 45s 99m 6s", [], {}, "mixed-triple-chow all-chows concealed-hand short-straight"),
    ("234m 345p 456s 67s 22z 8s", [], {}, "mixed-shifted-chows concealed-hand"),
    ("123m 456p 789s 23s 55m 1s", [], {}, "mixed-straight all-chows concealed-hand mixed-double-chow"),
    ("222m 333m 444m 222p 5s 5s", [], {"self_draw": True}, "four-concealed-pungs pure-shifted-pungs fully-concealed double-pung all-simples single-wait"),
    ("5s 5s", ["222m", "333p", "444s", "222p"], {}, "mixed-shifted-pungs all-pungs melded-hand double-pung all-simples"),
    ("22p 5s 5s 2p", ["222m", "222s", "777m"], {}, "triple-pung all-pungs all-simples"),
    # Pairs of sequences: four can make three
    ("234m 234p 567m 67p 99s 5p", [], {}, "all-chows concealed-hand mixed-double-chow:2 short-straight"),
    # Winds, terminals and kongs
    ("234m 66p 99s 9s", ["111z", "-9999m"], {"wind": 0, "prevalent": 0}, "prevalent-wind seat-wind concealed-kong double-pung pung-of-terminals:2"),
    ("234m 66p 99s 9s", ["111z", "-9999m"], {"wind": 1, "prevalent": 2}, "concealed-kong double-pung pung-of-terminals:3"),
    ("234m 6p 6p", ["-1111z", "9999m", "567s"], {"wind": 1, "prevalent": 2}, "two-mixed-kongs pung-of-terminals:2 single-wait"),
    ("89p 66p 7p", ["-1111z", "-9999m", "567s"], {"wind": 1, "prevalent": 2, "self_draw": True}, "two-concealed-kongs pung-of-terminals:2 edge-wait self-drawn"),
    # What isn't in the tiles
    ("234m 678p 34s 55z 5s", ["456m"], {}, "chicken-hand"),
    ("234m 789p 33z 34s 5s", ["567m"], {}, "short-straight"),
    ("234m 789p 33z 34s 5s", ["678m"], {}, "chicken-hand"),
    ("234m 789p 33z 34s 5s", ["678m"], {"lucky": ["flower", "flower"]}, "chicken-hand flower:2"),
    ("234m 789p 33z 34s 5s", ["678m"], {"self_draw": True, "lucky": ["last-tile-draw"]}, "last-tile-draw"),
    ("234m 789p 33z 34s 5s", ["678m"], {"lucky": ["robbing-the-kong", "last-tile"]}, "robbing-the-kong"),
])
def test_hands(text, melds, more, patterns):
    got = found(text, melds, **more)
    assert got == {k: n for k, n in expected(patterns).items() if n}, got


@pytest.mark.parametrize("key", mcr_examples.EXAMPLES)
def test_examples_have_their_pattern(key):
    """With closed sets or with open ones, drawn or not."""
    groups = mcr_examples.EXAMPLES[key].replace("|", " ").split()
    if key.endswith("-wait"):
        groups = [*groups[2:], *groups[:2]]                          # the winning tile is the second group there
    if key == "nine-gates":
        groups = ["1112345678999s", "5s"]
    kongs = [g for g in groups if len(g) == 5 and len(set(g[:-1])) == 1]
    sets = [g for g in groups if len(g) == 4 and "147" not in g and (len(set(g[:-1])) == 1 or int(g[2]) == int(g[0]) + 2)]
    lucky, seen = [key] if key in ("replacement-tile", "robbing-the-kong") else [], []
    if key == "robbing-the-kong":
        groups = [*groups[1:], "46p", "5p"]                          # the middle one was robbed
        sets = []
    for hidden, open_ in ((groups, []), ([g for g in groups if g not in kongs], [f"-{g}" for g in kongs]), ([g for g in groups if g not in kongs], kongs),
                          ([g for g in groups if g not in kongs + sets], sets + kongs), ([g for g in groups if g not in kongs + sets], sets + kongs[:1] + [f"-{g}" for g in kongs[1:]])):
        for drawn in (True, False):
            try:
                seen += found(" ".join(hidden), open_, drawn, lucky, wind=1 if key == "seat-wind" else 0)
            except (ScoreError, IndexError):
                pass                                                 # such as five tiles for a kong in the hand
    assert key in seen


def test_every_pattern_is_explained():
    assert set(mcr_examples.NOTES) == set(mcr.PATTERNS)


def test_picked_flowers():
    """They count without being told how many there are. The colors only matter in ORAMA."""
    def read(flowers, lucky=()):
        return mcr.read({"winner": 0, "discarder": 1, "tiles": tiles("234m 789p 33z 34s 5s", ["678m"]) | {"flowers": flowers}, "lucky": list(lucky)})
    given = read(["2b", "4r", "1r"], ["flower"])
    assert given["tiles"]["flowers"] == ["1r", "4r", "2b"] and given["lucky"] == ["flower"] * 3
    assert "flowers" not in read([])["tiles"] and read([], ["flower"])["lucky"] == ["flower"]
    for wrong in (["1r", "1r"], ["5r"], ["1m"], "1r", [1], None):
        with pytest.raises(ScoreError):
            read(wrong)


def score(winner, discarder=None, number=0, **data):
    return mcr.score(mcr.read({"winner": winner, "discarder": discarder, **data}), number=number)


def test_paying():
    assert score(0, 1, points=10) == (10, [34, -18, -8, -8])
    assert score(0, None, points=10) == (10, [54, -18, -18, -18])
    assert score(None, fouls=[1, 0, 0, 0]) == (0, [-30, 10, 10, 10])
    assert score(2, 1, points=8, fouls=[0, 2, 0, 0]) == (8, [-8 + 20, -16 - 60, 32 + 20, -8 + 20])


@pytest.mark.parametrize("data", [
    {"points": 7}, {"points": 501}, {"points": True}, {}, {"patterns": {"all-chows": 1}}, {"patterns": {"full-flush": 2}}, {"patterns": {"nothing": 1}},
    {"patterns": {"all-pungs": 1, "dragon-pung": 1, "flower": 1}, "points": 9},
    {"patterns": {"all-pungs": 1, "pung-of-terminals": 1, "flower": 8}},                              # seven, without the flowers
    {"points": 9, "fouls": [1, 0, 0, 0]}, {"points": 9, "fouls": [0, 5, 0, 0]}, {"points": 9, "fouls": [1]}, {"discarder": 0, "points": 9}])
def test_what_cannot_be(data):
    with pytest.raises(ScoreError):
        score(0, **{"discarder": 1, **data})


def test_flowers_only_count_for_a_hand_that_wins():
    assert score(0, 1, patterns={"half-flush": 1, "dragon-pung": 1, "flower": 3})[0] == 11
    assert mcr.points_of(mcr.evaluate({"all-pungs": 1, "last-tile-draw": 1}, True)) == {"last-tile-draw": 8, "all-pungs": 6}
    assert "self-drawn" in mcr.evaluate({"half-flush": 1}, True)


def test_winds_change_with_the_hands():
    """In the sixth hand it's a south round, and the second seat is East."""
    given = {"hand": ["2z", "2z", "2z", "2m", "3m", "4m", "5m", "6m", "7m", "9m", "9m"], "melds": [{"kind": "triplet", "tile": "3z", "open": True}], "win": "9m"}
    result = mcr.read({"winner": 2, "discarder": 1, "tiles": given, "lucky": ["flower"]})
    assert mcr.score(result, number=5)[0] == 6 + 2 + 2 + 1 + 1 + 1 + 1   # half flush, both winds, west, short straight, single wait, a flower
    assert {"prevalent-wind", "seat-wind", "pung-of-terminals"} < set(result["patterns"])


# ---- every kind of hand, on the server and the phone

LUCK = {True: ["last-tile-draw", "replacement-tile", "last-tile"], False: ["last-tile-claim", "robbing-the-kong", "last-tile"]}


def deal(rng):
    """A random hand that usually wins, also a knitted one."""
    from test_tiles import deal as plain
    if rng.random() < .85:
        return plain(rng)
    knitted = [mcr_tiles.TILES[i] for i in rng.choice(mcr_tiles.KNITTED)]
    honors = [f"{n}z" for n in range(1, 8)]
    if rng.random() < .5:
        loose, melds = rng.sample(knitted + honors, 14), []
    else:
        start, pair, melds = rng.randrange(0, 9, 1), rng.choice(mcr_tiles.TILES), []
        suit, n = rng.choice("mps"), start % 7 + 1
        loose = knitted + [f"{n + i}{suit}" for i in range(3)] + [pair] * 2
    try:
        return mcr_tiles.read({"hand": loose, "melds": melds, "win": rng.choice(loose)})
    except ScoreError:
        return deal(rng)


def lucky(rng, self_draw):
    return rng.sample(LUCK[self_draw], rng.choice([0, 0, 0, 1, 1])) + ["flower"] * rng.choice([0, 0, 1, 3])


HANDS = [(deal(rng), rng.randrange(4), rng.randrange(4), drawn, lucky(rng, drawn)) for rng in [random.Random(81)] for _ in range(6_000) for drawn in [rng.random() < .4]]


def server(*given):
    try:
        return mcr_tiles.patterns(*given)
    except ScoreError:
        return None


def test_every_hand_can_be_scored():
    """What the tiles say never breaks the rules for combining patterns."""
    seen = set()
    for given in HANDS:
        if (got := server(*given)) is not None:
            assert mcr.evaluate(got, given[3]) == got, given
            seen |= set(got)
    print(set(mcr.PATTERNS) - seen)
    assert len(seen) > 60


def node(script, data):
    static = Path(mahjongnet.__file__).parent / "static"
    done = subprocess.run([shutil.which("node"), "-e", script, *(str(static / name) for name in ("mcr.js", "tiles.js", "mcr_tiles.js"))],
                          input=json.dumps({"rules": mcr.for_page(mcr.Options()), **data}), capture_output=True, text=True, encoding="utf-8")
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


START = """const [, ...files] = process.argv; const M = require(files[0]); global.Tiles = require(files[1]); const T = require(files[2]);
           const given = JSON.parse(require("fs").readFileSync(0)), {rules} = given;"""


@pytest.mark.skipif(not shutil.which("node"), reason="needs Node.js")
def test_phone_finds_the_same_patterns():
    phone = node(START + """console.log(JSON.stringify(given.hands.map(([tiles, wind, prevalent, self, lucky]) => {
        const luck = lucky.filter(key => key !== "flower");
        return T.patterns(rules, tiles, wind, prevalent, self, luck, lucky.length - luck.length); })));""", {"hands": HANDS})
    assert [(g, a, b) for g, a in zip(HANDS, phone) if a != (b := server(*g))][:3] == []


@pytest.mark.skipif(not shutil.which("node"), reason="needs Node.js")
def test_phone_and_server_agree():
    rng, drawn = random.Random(9), []
    for size, times in ((1, 300), (2, 6000), (3, 10000), (4, 10000)):
        for _ in range(times):
            self_draw = rng.random() < .5
            some = [p for p in mcr.PATTERNS.values() if not p.auto and (not p.win or (p.win == "self-draw") == self_draw)]
            drawn.append(({p.key: rng.randint(1, p.most) for p in rng.sample(some, size)}, self_draw))
    wins = [{"winner": w, "discarder": d, "points": rng.randint(8, 90), "fouls": [0 if s == w else rng.randint(0, 2) for s in range(4)]}
            for w in range(4) for d in (None, 0, 1, 2, 3) if d != w for _ in range(5)] + [{"winner": None, "discarder": None, "fouls": [0, 1, 0, 2]}]
    phone = node(START + """
        const fits = hand => Object.keys(hand).every(key => { const {[key]: n, ...rest} = hand;
          return rules.patterns[key].most > 1 ? n <= M.most(rules, rest, key) : M.allowed(rules, rest, key); });
        console.log(JSON.stringify({hands: given.hands.map(([h, self]) => fits(h) ? M.value(rules, h, self).points : null),
                                    wins: given.wins.map(w => M.settle(rules, w, w.points || 0))}));""", {"hands": drawn, "wins": wins})

    def worth(hand, self_draw):
        try:
            return sum(mcr.points_of(mcr.evaluate(hand, self_draw)).values())
        except ScoreError:
            return None
    expected = [worth(*hand) for hand in drawn]
    assert [(hand, a, b) for hand, a, b in zip(drawn, phone["hands"], expected) if a != b][:5] == []
    assert sum(p is not None for p in expected) > 1000
    assert phone["wins"] == [mcr.score(mcr.read(w))[1] for w in wins]


# ---- on the site

def test_a_tournament(browser):
    event = Event(browser, ruleset="mcr", ranking="table-points", hands="2")
    b, table = event.scorer(), event.table()
    assert send(b, table, 1, winner=0, discarder=1, points=10).json() == {"value": 10, "changes": [34, -18, -8, -8]}
    page = event.browser().get(event.path).text
    assert "Match points" in page and "<strong>4</strong>" in page and "<strong>1.50</strong>" in page               # two are second
    kong = {"hand": [*"234567m", "9m", "9m"], "melds": [], "win": "9m"}
    assert send(b, table, 2, winner=0, discarder=1, tiles=kong).status_code == 400
    given = {"hand": [f"{n}m" for n in (2, 3, 4, 5, 6, 7, 9, 9)], "melds": [{"kind": "triplet", "tile": f"{n}z", "open": True} for n in (5, 6)], "win": "9m"}
    assert send(b, table, 2, winner=1, discarder=0, tiles=given, lucky=["flower"]).json()["value"] == 6 + 6 + 1 + 1 + 1
    page = b.get(table).text
    assert "Two Dragon Pungs · 6" in page and "Flower Tiles · 1" in page and "Finished" in page
    assert send(b, table, 3, winner=0, discarder=1, points=10).status_code == 400
    event.boss.submit(f"{event.path}/penalties", round=1, entry=event.entries()[0], points=1, off="match", reason="Late")
    assert "Late" in event.boss.get(f"{event.path}/penalties").text

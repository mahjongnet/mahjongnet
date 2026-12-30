"""Riichi. The first examples are those of EMA's rulebook, and the others are worked out from its rules."""

import json
import random
import shutil
import subprocess
from pathlib import Path

import pytest

import mahjongnet
from mahjongnet.errors import ScoreError
from mahjongnet.scoring import deals, riichi, riichi_examples, riichi_tiles
from mahjongnet.scoring.standings import places
from test_mcr import tiles
from test_play import Event, points, send

EAST = {"deals": 0, "counters": 0, "bets": 0, "same": None}


def found(text, melds=(), self_draw=False, declared=False, lucky=(), wind=1, table=0):
    return riichi_tiles.patterns(tiles(text, melds), wind, table, self_draw, declared, lucky)


@pytest.mark.parametrize("text, melds, more, expected, han, fu", [
    # From the rulebook: riichi with a straight, self-drawn and not
    ("55m 123p 123s 456s 78s 9s", [], {"self_draw": True, "declared": True}, "riichi fully-concealed pinfu straight", 5, 20),
    ("55m 123p 123s 456s 78s 9s", [], {"declared": True}, "riichi pinfu straight", 4, 30),
    # Fu
    ("234m 567m 345p 67s 22p 8s", [], {}, "pinfu all-simples", 2, 30),
    ("234m 567m 345p 68s 22p 7s", [], {}, "all-simples", 1, 40),
    ("567m 345p 67s 22p 8s", ["234m"], {}, "all-simples open-hand", 1, 30),                               # an open one with 20
    ("345p 678s 2p 2p", ["-1111z", "-9999m"], {"wind": 0}, "seat-wind round-wind", 2, 100),
    ("345p 678s 99p 11s 1s", ["555z"], {}, "dragon-triplet open-hand", 1, 30),
    ("345p 678s 99p 11s 1s", ["555z"], {"self_draw": True}, "dragon-triplet open-hand", 1, 40),
    ("1122m 3344p 5566s 7z 7z", [], {}, "seven-pairs", 2, 25),
    ("1122m 3344p 5566s 7z 7z", [], {"self_draw": True, "lucky": ["dora", "dora"]}, "seven-pairs fully-concealed dora:2", 5, 25),
    # The winning tile finishes what's worth the most
    ("22m 234p 345s 456s 78p 6p", [], {}, "pinfu all-simples", 2, 30),
    ("99p 123m 789m 55667s 7s", [], {}, "pinfu double-sequence", 2, 30),
    ("223344m 556677p 8s 8s", [], {}, "twice-double-sequence all-simples", 4, 40),                       # not seven pairs
    ("22m 334455p 66778s 8s", [], {"wind": 1}, "twice-double-sequence pinfu all-simples", 5, 30),
    # Winds, dragons and triplets
    ("123m 345p 678s 99p 11z 1z", [], {"wind": 0}, "seat-wind round-wind", 2, 40),
    ("345p 678s 11z 99p 9p", ["777z"], {"wind": 0}, "dragon-triplet open-hand", 1, 30),
    ("55z 77z 234m 666z 5z", ["888m"], {}, "little-dragons dragon-triplet:2 half-flush open-hand", 6, 40),
    ("222m 444p 666s 88s 33p 3p", [], {}, "all-triplets three-concealed all-simples", 5, 50),
    ("222m 444p 666s 88s 33p 3p", [], {"self_draw": True}, "four-concealed", 13, 40),
    ("222m 444p 666s 333p 8s 8s", [], {}, "four-concealed", 13, 50),
    ("222m 222p 45s 99m 6s", ["222s"], {}, "triple-triplet open-hand", 2, 30),
    ("11m 99m 11p 99s 11z 55z 7z 7z", [], {}, "terminals-and-honors seven-pairs", 4, 25),
    ("111m 99m 11p 1p", ["999s", "555z"], {}, "terminals-and-honors all-triplets dragon-triplet open-hand", 5, 40),
    # Outside hands and flushes
    ("123m 789m 123p 99s 78p 9p", [], {}, "full-outside pinfu", 4, 30),
    ("123m 789m 123p 44z 78p 9p", [], {}, "half-outside pinfu", 3, 30),
    ("123m 789m 23p 11z 1p", ["789p"], {}, "half-outside open-hand", 1, 30),
    ("123m 123p 23s 44m 1s", ["567m"], {}, "triple-sequence open-hand", 1, 30),
    ("123456789m 45m 44m 6m", [], {}, "pinfu double-sequence straight full-flush", 10, 30),
    ("234m 567m 22m 78m 9m", ["111m"], {}, "full-flush open-hand", 5, 30),
    # Yakuman, of which one counts
    ("19m 19p 19s 1234567z 1m", [], {"declared": True, "lucky": ["dora"]}, "thirteen-orphans", 13, 30),
    ("11123456678999m 5m", [], {}, None, 0, 0),
    ("1112345678999m 5m", [], {}, "nine-gates", 13, 50),
    ("22334466s 888s 66z 6z", [], {}, "all-green", 13, 40),
    ("111222333z 44z 55z 4z", [], {}, "all-honors", 13, 60),
    ("222333z 44z 55z 4z", ["111z"], {}, "all-honors open-hand", 13, 50),
    ("222z 77m 7m", ["555z", "666z", "777z"], {}, None, 0, 0),
    ("234m 7m 7m", ["555z", "666z", "777z"], {}, "big-dragons open-hand", 13, 40),
    ("5m 5m", ["-1111m", "2222m", "3333s", "-9999p"], {}, "four-quads open-hand", 13, 110),
    ("234m 5m 5m", ["-1111m", "2222p", "3333s"], {}, "three-quads open-hand", 2, 70),
    # What tiles don't show
    ("234m 567m 345p 67s 99p 8s", [], {"declared": True, "lucky": ["ippatsu", "under-the-river", "dora"]}, "riichi ippatsu under-the-river pinfu dora", 5, 30),
    ("234m 567m 345p 67s 99p 8s", [], {"declared": True, "lucky": ["double-riichi"]}, "double-riichi pinfu", 3, 30),
    ("234m 567m 345p 67s 99p 8s", [], {"lucky": ["blessing-of-man", "dora"]}, "blessing-of-man", 5, 30),
    ("234m 567m 345p 67s 99p 8s", [], {"self_draw": True, "lucky": ["blessing-of-earth"]}, "blessing-of-earth", 13, 20),
    ("567m 345p 67s 99p 8s", ["234m"], {"lucky": ["dora"]}, None, 0, 0),                                 # dora aren't a yaku
    ("567m 345p 67s 99p 8s", ["234m"], {"lucky": ["red-five"]}, None, 0, 0),
    ("234m 567m 345p 67s 99p 8s", [], {"declared": True, "lucky": ["red-five", "red-five", "dora"]}, "riichi pinfu dora red-five:2", 5, 30),
    ("234m 567m 345p 67s 99p 8s", [], {"declared": True, "lucky": ["red-five"] * 3}, None, 0, 0),         # there's no 5 of bamboo
    ("567m 567m 555m 67m 99p 8m", [], {"declared": True, "lucky": ["red-five"] * 2}, None, 0, 0),
    ("567m 345p 67s 99p 8s", ["234m"], {"declared": True}, None, 0, 0),
    ("234m 567m 345p 67s 99p 8s", [], {"declared": True, "self_draw": True, "lucky": ["after-a-quad"]}, None, 0, 0),
    ("234m 567m 345p 67s 99p 8s", [], {"lucky": ["ippatsu"]}, None, 0, 0),
])
def test_hands(text, melds, more, expected, han, fu):
    try:
        got, has = found(text, melds, **more)
    except ScoreError as e:
        assert not han, e
        return
    if expected is None:
        assert (riichi.han_of(got), has) == (han, fu), got
        return
    want = {key: int(n or 1) for key, _, n in (part.partition(":") for part in expected.split())}
    assert (got, riichi.han_of(got), has) == (want, han, fu)


@pytest.mark.parametrize("han, fu, east, ron, drawn", [
    (1, 30, 0, 1500, [500, 500, 500]), (1, 30, 1, 1000, [500, 300, 300]), (2, 20, 1, None, [700, 400, 400]), (2, 25, 1, 1600, None), (3, 25, 1, 3200, [1600, 800, 800]),
    (3, 60, 1, 8000, [4000, 2000, 2000]), (3, 50, 1, 6400, [3200, 1600, 1600]), (4, 30, 0, 12000, [4000] * 3), (4, 25, 0, 9600, [3200] * 3), (5, 30, 1, 8000, [4000, 2000, 2000]),
    (6, 30, 1, 12000, [6000, 3000, 3000]), (7, 30, 0, 18000, [6000] * 3), (8, 30, 0, 24000, [8000] * 3), (10, 30, 1, 16000, [8000, 4000, 4000]),
    (11, 30, 1, 24000, [12000, 6000, 6000]), (13, 30, 0, 48000, [16000] * 3), (13, 30, 1, 32000, [16000, 8000, 8000])])
def test_the_tables(han, fu, east, ron, drawn):
    """Seat 0 is the winner. If it isn't East, seat 1 is."""
    value = riichi.base(han, fu)
    if ron:
        assert riichi.payments(value, 0, 2, east) == [0, 0, ron, 0]
    if drawn:
        assert riichi.payments(value, 0, None, east) == [0, *drawn]


def play(*results, options=riichi.Options()):
    """The hands one after another: what each changes, and the state after them."""
    results = [riichi.read(r) for r in results]
    states = deals.states("riichi", results)
    return [riichi.score(r, options, state)[1] for r, state in zip(results, states)], states[-1]


def win(winner, discarder=None, han=1, fu=30, **more):
    return {"winner": winner, "discarder": discarder, "han": han, "fu": fu, **more}


def draw(tenpai=(), declared=()):
    return {"winner": None, "tenpai": list(tenpai), "riichi": list(declared)}


def test_draws_counters_and_bets():
    changes, state = play(draw([0, 1], [1]), draw([2]), win(3, 2, riichi=[0, 3]))
    assert changes[:2] == [[1500, 500, -1500, -1500], [-1000, -1000, 3000, -1000]]
    assert changes[2] == [-1000, 0, -1600, 1000 + 600 + 1000 + 1000]                                 # two counters, a bet from before and one from seat 0
    assert state == EAST | {"deals": 2}
    assert play(draw([], []), draw([0, 1, 2, 3], []))[0] == [[0] * 4, [0] * 4]
    assert play(draw([1, 2, 3]))[0] == [[-3000, 1000, 1000, 1000]]
    assert riichi.read(draw([], [2]))["tenpai"] == [2]


def test_who_deals():
    assert play(win(0, 1))[1] == EAST | {"counters": 1} and play(win(0, 1), win(0, None))[0][1] == [1500 + 300, -600, -600, -600]
    assert play(win(0, 1), win(1, 2))[1] == EAST | {"deals": 1}
    assert play(draw([0]))[1] == EAST | {"counters": 1} and play(draw([1]))[1] == EAST | {"deals": 1, "counters": 1}


def test_several_winners():
    first, second = win(2, 1, more=True, riichi=[0, 2, 3]), win(0, 1)
    changes, state = play(draw([1], [1]), win(2, 1, more=True, riichi=[0, 3]), win(0, 1, 2, 30))
    # Now seat 1 is East. The nearest winner gets the bet from before and that of seat 3. Seat 0 gets their own back.
    assert [sum(n) for n in zip(*changes[1:])] == [2000 + 300, -1000 - 2000 - 600, 1000 + 300 + 2000, -1000]
    assert state == EAST | {"deals": 2}
    assert play(first, second)[1] == EAST | {"counters": 1}                                          # East was one of them
    assert play(win(1, 0, more=True), win(2, 0, more=True), win(3, 0))[1] == EAST | {"deals": 1}
    for wrong in ([first, win(3, 0)], [first, draw()], [first, {"winner": None, "chombo": 0}], [win(0, 1, more=True), win(2, 1)], [first, win(2, 1)],
                  [win(1, 0, more=True), win(2, 0, more=True), win(3, 0, more=True)]):
        with pytest.raises(riichi.OrderError):
            play(*wrong)
    with pytest.raises(ScoreError):
        play(win(0, None, more=True))


def test_liability():
    dragons = {"patterns": {"big-dragons": 1, "open-hand": 1}, "fu": 30}
    given = {"winner": 1, "discarder": None, "liable": 3, **dragons}
    assert play(given)[0] == [[0, 32000, 0, -32000]]
    assert play(draw([0]), given)[0][1] == [0, 32300, 0, -32300]
    assert play(draw([0]), given | {"discarder": 2})[0][1] == [0, 32300, -16300, -16000]
    assert play(given | {"discarder": 3})[0] == [[0, 32000, 0, -32000]]
    for wrong in (win(1, 2, 5, liable=3), {"winner": 1, "discarder": 2, "liable": 3, "patterns": {"all-honors": 1}, "fu": 30}):
        with pytest.raises(ScoreError, match="liable"):
            play(wrong)


def test_chombo():
    given = {"winner": None, "chombo": 0}
    assert play(given) == ([[0] * 4], EAST) and play(draw([0]), given)[1] == EAST | {"counters": 1}
    paying = riichi.Options("mangan")
    assert play(given, options=paying)[0] == [[-12000, 4000, 4000, 4000]] and play(given | {"chombo": 2}, options=paying)[0] == [[4000, 2000, -8000, 2000]]


def worth(self_draw=False, declared=False, state=EAST, fu=30, **patterns):
    result = riichi.read({"winner": 1, "discarder": None if self_draw else 2, "riichi": [1] if declared else [], "patterns": {k.replace("_", "-"): n for k, n in patterns.items()}, "fu": fu})
    riichi.score(result, riichi.Options(), state)
    return result["han"], result["fu"], set(result["patterns"])


def test_patterns_complete_themselves():
    assert worth(True, True, pinfu=1) == (3, 20, {"riichi", "fully-concealed", "pinfu"})
    assert worth(straight=1, open_hand=1) == (1, 30, {"straight", "open-hand"})
    assert worth(little_dragons=1)[0] == 4 and worth(seven_pairs=1, fu=40)[1] == 25
    assert worth(all_terminals=1, open_hand=1)[0] == 13 and worth(full_flush=1, dora=9)[0] == 11


@pytest.mark.parametrize("given", [
    {"dora": 3}, {"open_hand": 1}, {"ippatsu": 1}, {"pinfu": 1, "open_hand": 1}, {"fully_concealed": 1}, {"blessing_of_man": 1, "dora": 1}, {"nothing": 1}, {"dora": 21},
    {"all_simples": 1, "red_five": 4}, {"red_five": 1}, {"full_flush": 1, "red_five": 2}, {"terminals_and_honors": 1, "red_five": 1}, {"all_honors": 1, "red_five": 1},
    {"all_simples": 1, "dragon_triplet": 1}, {"all_honors": 1, "all_terminals": 1}, {"dragon_triplet": 1, "fu": 20}, {"dragon_triplet": 1, "fu": 35}, {"riichi": 1}])
def test_patterns_that_cannot_be(given):
    with pytest.raises(ScoreError):
        worth(**given)


def test_blessings():
    assert worth(True, blessing_of_earth=1)[0] == 13
    with pytest.raises(ScoreError, match="East"):
        worth(True, blessing_of_heaven=1)
    assert worth(True, blessing_of_heaven=1, state=EAST | {"deals": 1})[0] == 13


# ---- what the form says about them

def test_every_yaku_is_explained():
    shown = set(riichi.PATTERNS) - {"riichi"}                         # that's asked by itself
    lucky = {key for key, p in riichi.PATTERNS.items() if p.lucky}
    assert set(riichi_examples.NOTES) == shown and set(riichi_examples.LOCAL) == shown - {"open-hand"}
    assert shown - lucky - {"open-hand", "fully-concealed"} <= set(riichi_examples.EXAMPLES) <= shown
    for groups in riichi.SORTS.values():
        keys = [p.key for patterns in groups.values() for p in patterns]
        assert len(keys) == len(set(keys)) and set(keys) == shown - {"dora", "red-five", "open-hand"}


def test_the_form_puts_each_yaku_in_its_sections(browser):
    import re
    event = Event(browser, **RULES)
    page = event.scorer().get(event.table()).text
    rows = {key: (a, b) for a, b, key in re.findall(r'data-in="(category-\d) (han-\d)".*?(?:value|data-times)="([a-z-]+)"', page, re.S)}
    for n, by in enumerate(("category", "han")):
        for i, patterns in enumerate(riichi.SORTS[by].values()):
            assert {key for key, at in rows.items() if at[n] == f"{by}-{i}"} == {p.key for p in patterns}


@pytest.mark.parametrize("key", [key for key in riichi_examples.EXAMPLES if not riichi.PATTERNS[key].lucky])
def test_examples_have_their_yaku(key):
    """With closed sets or with open ones."""
    groups = riichi_examples.EXAMPLES[key].replace("|", " ").split()
    kongs = [g for g in groups if len(g) == 5 and len(set(g[:-1])) == 1]
    sets = [g for g in groups if len(g) == 4 and len(groups) > 1 and key != "thirteen-orphans"]
    seen = []
    for hand, melds in (([g for g in groups if g not in kongs], [f"-{g}" for g in kongs]), ([g for g in groups if g not in kongs + sets], sets + kongs)):
        try:
            seen += found(" ".join([*hand[:-1], hand[-1][:-2] + hand[-1][-1], hand[-1][-2:]]) if len(hand[-1]) > 2 else " ".join(hand), melds)[0]
        except ScoreError:
            pass                                                     # such as an open hand without a yaku
    assert key in seen


# ---- the phone

def node(script, data):
    static = Path(mahjongnet.__file__).parent / "static"
    done = subprocess.run([shutil.which("node"), "-e", """const [, ...files] = process.argv; global.Riichi = require(files[0]); global.Tiles = require(files[1]); const T = require(files[2]);
           const given = JSON.parse(require("fs").readFileSync(0)), {rules} = given;""" + script, *(str(static / name) for name in ("riichi.js", "tiles.js", "riichi_tiles.js"))],
                          input=json.dumps(data), capture_output=True, text=True, encoding="utf-8")
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def server(*given):
    try:
        return list(riichi_tiles.patterns(*given))
    except ScoreError:
        return None


LUCK = {True: ["under-the-sea", "after-a-quad", "blessing-of-earth", "ippatsu", "double-riichi"], False: ["under-the-river", "robbing-a-quad", "blessing-of-man", "ippatsu", "double-riichi"]}


def hands():
    from test_tiles import deal
    rng = random.Random(1000)
    for _ in range(12_000):
        drawn = rng.random() < .4
        yield (deal(rng), rng.randrange(4), rng.randrange(4), drawn, rng.random() < .3,
               rng.sample(LUCK[drawn], rng.choice([0, 0, 0, 1])) + ["dora"] * rng.choice([0, 0, 1, 4]) + ["red-five"] * rng.choice([0, 0, 1, 2, 3]))


@pytest.mark.skipif(not shutil.which("node"), reason="needs Node.js")
def test_phone_finds_the_same_patterns():
    given = list(hands())
    phone = node("""console.log(JSON.stringify(given.hands.map(([tiles, wind, table, self, declared, lucky]) => {
        const found = T.patterns(rules, tiles, wind, table, self, declared, lucky);
        return found && Riichi.wins(found.patterns) ? [found.patterns, found.fu] : null; })));""", {"rules": riichi.for_page(riichi.Options()), "hands": given})
    expected = [server(*g) for g in given]
    assert [(g, a, b) for g, a, b in zip(given, phone, expected) if a != b][:3] == []
    seen = set()
    for g, got in zip(given, expected):
        if got:
            again = riichi.evaluate({k: n for k, n in got[0].items() if k != "riichi"}, g[3], g[4])
            assert again == got[0], g                                # what the tiles say never breaks the rules for combining patterns
            seen |= set(got[0])
    assert len(seen) > 32, set(riichi.PATTERNS) - seen


@pytest.mark.skipif(not shutil.which("node"), reason="needs Node.js")
def test_only_the_pages_that_a_hand_needs(browser):
    import re
    cases = {
        "winner": {"fu": []}, "winner riichi tenpai check": {"winner": "none", "fu": []}, "winner chombo check": {"winner": "chombo", "fu": []},
        "winner how riichi hand dora check": {"winner": "0", "mode": "patterns", "fu": []},
        "winner how riichi hand dora fu-wait fu-pair check": {"winner": "0", "mode": "patterns", "fu": ["fu-wait", "fu-pair"]},
        "winner how riichi hand dora reds check": {"winner": "0", "mode": "tiles", "reds": True, "fu": []},
        "winner how riichi hand check": {"winner": "0", "mode": "patterns", "yakuman": True, "fu": []},
        "winner how riichi hand fu-known check": {"winner": "0", "mode": "points", "fu": ["fu-known"]},
        "winner hand dora check": {"winner": "0", "mode": "tiles", "same": {}, "fu": []},                # riichi was asked with the first winner
    }
    assert node("console.log(JSON.stringify(given.cases.map(now => Riichi.pages(now).join(' '))));", {"rules": {}, "cases": list(cases.values())}) == list(cases)
    event = Event(browser, **RULES, red_fives="yes")
    shown = set(" ".join(re.findall(r'data-page="([^"]+)"', event.scorer().get(event.table()).text)).split())
    assert set(" ".join(cases).split()) | {f"fu-{name}" for name in ("shape", "closed", "count", "set-0", "set-3")} <= shown


@pytest.mark.skipif(not shutil.which("node"), reason="needs Node.js")
def test_the_fu_guide_counts_like_the_server():
    from mahjongnet.scoring.tiles import DRAGON, HONOR, Set
    rng, given, expected = random.Random(5), [], []
    for _ in range(3000):
        sets, answers = [Set("sequence", 1, True)] * 4, []
        for i in range(rng.randrange(5)):
            end, kong, concealed = (rng.random() < .5 for _ in range(3))
            sets[i] = Set("kong" if kong else "triplet", rng.choice([0, 8, 9, HONOR + 2, DRAGON]) if end else rng.choice([1, 4, 7, 12]), concealed)
            answers.append({"end": end, "kong": kong, "concealed": concealed})
        closed, drawn, wait, pair = rng.random() < .5, rng.random() < .5, rng.choice(["sides", "middle", "edge", "pair", "triplet"]), rng.random() < .5
        fu = riichi_tiles._fu(rng.choice([DRAGON, HONOR, HONOR + 1]) if pair else rng.choice([3, HONOR + 3]), sets, HONOR, HONOR + 1, wait in ("middle", "edge", "pair"), closed, drawn)
        given.append({"closed": closed, "selfDraw": drawn, "wait": wait, "pair": "honor" if pair else "other", "sets": answers})
        expected.append(min(140, fu))                                # more is only possible with four kongs, a yakuman
    assert node("console.log(JSON.stringify(given.hands.map(hand => Riichi.countFu(hand).fu)));", {"rules": {}, "hands": given}) == expected


@pytest.mark.skipif(not shutil.which("node"), reason="needs Node.js")
@pytest.mark.parametrize("chombo", ["score", "mangan"])
def test_phone_and_server_agree(chombo):
    """Whole games of random hands, and random patterns."""
    rng, options, games = random.Random(7), riichi.Options(chombo), []
    for _ in range(300):
        results, states = [], [riichi.START]
        while len(results) < 12:
            declared, kind = rng.sample(range(4), rng.choice([0, 0, 1, 2])), rng.random()
            if kind < .2:
                result = draw(rng.sample(range(4), rng.randint(0, 4)), declared)
            elif kind < .25:
                result = {"winner": None, "chombo": rng.randrange(4)}
            else:
                w = rng.randrange(4)
                result = win(w, rng.choice([None, *(n for n in range(4) if n != w)]), rng.choice([1, 2, 3, 4, 5, 6, 8, 11, 13]), rng.choice([30, 40, 70]), riichi=declared, more=rng.random() < .4)
                if result["han"] == 13 and rng.random() < .5:
                    result["liable"] = rng.choice([n for n in range(4) if n != w])
                if states[-1]["same"]:
                    result["discarder"] = states[-1]["same"]["discarder"]
            try:
                result = riichi.read(result)
                riichi.score(result, options, states[-1])
            except ScoreError:
                continue
            results.append(result)
            states.append(riichi.after(states[-1], result))
        games.append(results)
    patterns = [({p.key: rng.randint(1, min(p.most, 5)) for p in rng.sample([p for p in riichi.PATTERNS.values() if not p.auto and (not p.win or (p.win == "self-draw") == drawn)], size)},
                 drawn, declared) for size in (1, 2, 2, 3, 3, 4) for _ in range(2000) for drawn in [rng.random() < .5] for declared in [rng.random() < .5]]
    phone = node("""console.log(JSON.stringify({games: given.games.map(results => { let state = given.start;
          return results.map(r => { const changes = Riichi.settle(rules, r, state); state = Riichi.after(state, r); return [changes, state]; }); }),
        patterns: given.patterns.map(([chosen, self, declared]) => {
          rules.facts = [self ? "@self" : "@discard", ...(declared ? ["@declared"] : [])];
          const keys = Object.keys(chosen), all = Riichi.complete(rules, chosen, self, declared);
          const fits = keys.every(key => { const {[key]: n, ...rest} = {...chosen, ...all}; return n <= Riichi.most(rules, rest, key); });
          return fits && Riichi.wins(all) && (declared || !chosen.ippatsu && !chosen["double-riichi"]) ? [all, Riichi.hanOf(rules, all)] : null; })}));""",
                 {"rules": riichi.for_page(options), "start": riichi.START, "games": games, "patterns": patterns})
    for results, answers in zip(games, phone["games"]):
        states = deals.states("riichi", results)
        assert answers == [[riichi.score(r, options, a)[1], b] for r, a, b in zip(results, states, states[1:])], results

    def worth(chosen, drawn, declared):
        try:
            all_ = riichi.evaluate(chosen, drawn, declared)
            return [all_, riichi.han_of(all_)]
        except ScoreError:
            return None
    expected = [worth(*p) for p in patterns]
    assert [(p, a, b) for p, a, b in zip(patterns, phone["patterns"], expected) if a != b][:5] == []
    assert sum(e is not None for e in expected) > 2000


# ---- on the site

RULES = {"ruleset": "riichi", "ranking": "uma", "ties": "shared", "penalties": "match"}


def board(t=1):
    from mahjongnet import tournaments
    from mahjongnet.db import SessionLocal
    from mahjongnet.models import Tournament
    with SessionLocal() as db:
        return {s.player.id: s.points for s in tournaments.leaderboard(db.get(Tournament, t))}


def test_uma_and_oka():
    assert riichi.Options().bonus == (15000, 5000, -5000, -15000) and riichi.Options(oka="20").bonus == (30000, 0, -10000, -20000)
    assert all(sum(riichi.Options(uma=uma, oka=oka).bonus) == 0 for uma in riichi.UMA for oka in riichi.OKA)
    assert places({"a": 5, "b": 1, "c": 1, "d": 0}, riichi.Options().bonus) == {"a": 15000, "b": 0, "c": 0, "d": -15000}


@pytest.mark.parametrize("oka, bonus", [("none", [15000, 5000, -5000, -15000]), ("20", [30000, 0, -10000, -20000])])
def test_a_tournament(browser, oka, bonus):
    event = Event(browser, **RULES, hands="1", oka=oka)
    b, table = event.scorer(), event.table()
    seats = event.entries()
    assert send(b, table, 1, **draw([0], [0])).json()["changes"] == [2000, -1000, -1000, -1000]
    assert send(b, table, 2, winner=None, chombo=3).json() == {"value": 0, "changes": [0] * 4}
    page = b.get(table).text
    assert "1 counter" in page and "1 riichi bet on the table" in page and "Chombo by" in page
    assert send(b, table, 3, **draw([1, 2, 3], [1])).json()["changes"] == [-3000, 0, 1000, 1000]
    assert send(b, table, 4, **win(0, 1)).status_code == 400          # East has moved on
    # -1000, -1000, 0 and 0, and two bets for the two who are first. The chombo comes last.
    first, last = (bonus[0] + bonus[1]) / 2 + 1000, (bonus[2] + bonus[3]) / 2 - 1000
    assert [board()[n] for n in seats] == [last, last, first, first - 20000]
    event.boss.submit(f"{event.path}/penalties", round=1, entry=seats[0], points=30000, off="match", reason="Late")
    assert board()[seats[0]] == last - 30000


def test_corrections_reach_later_hands(browser):
    event = Event(browser, **RULES)
    b, table = event.scorer(), event.table()
    send(b, table, 1, **draw([0]))
    send(b, table, 2, **win(0, 1))
    assert points() == [3000 + 1800, -1000 - 1800, -1000, -1000]
    first = 1
    assert b.post(f"{table}/hands/{first}", json={**win(2, 1), "revision": 1}, headers={"x-mahjongnet": "1"}).status_code == 200
    assert points() == [1000, -2000, 1000, 0]                         # no counter, and seat 0 isn't East any more
    assert b.post(f"{table}/hands/{first}", json={**win(2, 1, more=True), "revision": 2}, headers={"x-mahjongnet": "1"}).status_code == 200
    assert b.post(f"{table}/hands/{first}", json={**win(2, 3, more=True), "revision": 3}, headers={"x-mahjongnet": "1"}).status_code == 400
    assert points() == [1500, -1000 - 1500, 1000, 0]                  # two winners, one of whom is East


def test_casual_play(browser):
    """The bonuses come when the game is over."""
    from test_casual import opened, send as enter, totals
    b = browser("budi")
    browser("sari")
    path = opened(b, ruleset="riichi", uma="20-10", oka="none")
    enter(b, path, 1, **win(0, 1, 5))
    enter(b, path, 2, **{"winner": None, "chombo": 2})
    assert [totals()[name][1] for name in ("budi", "sari", "Pak Joko", "Dewi")] == [16000, -10000, -8000, 2000]
    b.submit(f"{path}/end", ended="1")
    assert [totals()[name][1] for name in ("budi", "sari", "Pak Joko", "Dewi")] == [36000, -30000, -18000, 12000]
    page = b.get(path).text
    assert "20,000 and 10,000" in page and "<td>41,000</td><td><strong>+36,000</strong>" in page and "+36,000" in b.get("/log").text


def test_points_start_at_25000(browser):
    from test_casual import opened, send as enter
    b = browser("budi")
    browser("sari")
    path = opened(b, ruleset="riichi", uma="none", oka="none")
    enter(b, path, 1, **win(0, 1, 2, 30))
    page = b.get(path).text
    assert "<strong>27,900</strong>" in page and "<strong>22,100</strong>" in page and "<strong>25,000</strong>" in page and "+2900" in page and "Hand 1 · 2900 points" in page
    assert '<span class="who">budi</span> <b>27,900</b>' in b.get("/").text
    b.submit(f"{path}/end", ended="1")
    assert "<strong>27,900</strong>" in b.get(path).text and "27,900" in b.get("/log").text and "27,900" in b.get("/u/budi").text
    b.submit("/language", code="id", back=path)
    assert "<strong>27.900</strong>" in b.get(path).text


def test_red_fives(browser):
    """Only a game that has chosen them asks for them, or takes them."""
    from test_casual import opened, send as enter
    b = browser("budi")
    browser("sari")
    assert riichi.Options(**{"chombo": "score"}).red_fives == "no"    # games from before there was a choice
    new = b.get("/play/new").text
    assert 'name="red_fives" value="no" checked' in new and 'name="red_fives" value="yes" checked' not in new
    simple, picked = {"all-simples": 1, "red-five": 2}, tiles("234m 567m 345p 67s 88p 8s")
    for chosen, taken in (({}, False), ({"red_fives": "yes"}, True)):
        path = opened(b, ruleset="riichi", uma="none", oka="none", **chosen)
        page = b.get(path).text
        assert ('name="reds"' in page) == taken and ("with red fives" in page) == taken
        for n, more in enumerate(({"patterns": simple, "fu": 30}, {"tiles": picked, "lucky": ["red-five"]}), 1):
            answer = enter(b, path, n, winner=0, discarder=1, riichi=[], **more)
            assert answer.status_code == (200 if taken else 400), answer.text
            assert taken or "without red fives" in answer.text
    assert enter(b, path, 3, winner=0, discarder=1, riichi=[], tiles=picked, lucky=["red-five"] * 3).status_code == 400


def test_nothing_hides_a_page(browser):
    """What's around a part of the form is shown on that part's pages too."""
    from html.parser import HTMLParser
    alone, around, wrong = {"input", "br", "hr", "img", "link", "meta"}, [], []

    class Pages(HTMLParser):
        def handle_starttag(self, tag, attrs):
            if tag not in alone:
                own = set((dict(attrs).get("data-page") or "").split())
                wrong.extend(page for page in own for outer in around if outer and not any(page == name or page.startswith(f"{name}-") for name in outer))
                around.append(own)

        def handle_endtag(self, tag):
            if tag not in alone:
                around.pop()

    event = Event(browser, **RULES, red_fives="yes")
    Pages().feed(event.scorer().get(event.table()).text)
    assert not wrong


def test_what_comes_on_top(browser):
    """The hands of a game say what the winner got from the pot and for counters, and it's what was paid."""
    import re
    from mahjongnet.scoring import deals
    from test_casual import opened, send as enter
    b = browser("budi")
    browser("sari")
    path = opened(b, ruleset="riichi", uma="none", oka="none")
    hands = [{"winner": None, "tenpai": [0, 1], "riichi": [0, 1]}, {"winner": 0, "discarder": 1, "riichi": [0], "patterns": {"pinfu": 1}, "fu": 30},
             {"winner": 2, "discarder": 1, "riichi": [], "patterns": {"all-simples": 1, "open-hand": 1}, "fu": 30, "more": True}, {"winner": 0, "discarder": 1, "riichi": [], "patterns": {"all-simples": 1, "open-hand": 1}, "fu": 30}]
    for n, hand in enumerate(hands, 1):
        assert enter(b, path, n, **hand).status_code == 200, n
    from html import unescape
    listed = [re.sub(r"\s+", " ", re.sub("<[^>]+>", "", item)) for item in re.findall("<li>(.*?)</li>", unescape(b.get(path).text).split('id="hands"')[1], re.S)]
    assert [item for item in listed if "points" in item] == ["Counters (honba) · +600 points (2 counters)", "Counters (honba) · +600 points (2 counters)",
                                                             "Pot · +3000 points (3 riichi bets, with the winner's own)", "Counters (honba) · +300 points (1 counter)"]
    states = deals.states("riichi", [riichi.read(hand) for hand in hands])
    for state, hand in zip(states, hands):
        result = riichi.read(hand)
        value, changes = riichi.score(result, riichi.Options(), state)
        top, declared = riichi.on_top(state, result), (state["same"] or result)["riichi"]
        if result["winner"] is not None:
            assert changes[result["winner"]] == value + top["bets"] + top["counters"] - 1000 * (result["winner"] in declared and not state["same"])
    several = {**riichi.START, "bets": 0, "same": {"discarder": 1, "winners": [2], "riichi": [0, 3]}}
    assert riichi.on_top(several, {"winner": 0}) == {"bets": 1000, "own": True, "counters": 0} and riichi.on_top(several, {"winner": 3, "riichi": []})["bets"] == 1000

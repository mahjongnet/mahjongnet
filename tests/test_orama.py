"""ORAMA 108, checked against the worked examples in its rules, and the phone against the server."""

import json
import random
import re
import shutil
import subprocess
from pathlib import Path

import pytest

import mahjongnet
from mahjongnet.db import SessionLocal
from mahjongnet.errors import ScoreError
from mahjongnet.models import Tournament
from mahjongnet.scoring import orama
from mahjongnet.scoring.orama import Options
from mahjongnet.scoring.standings import Options as Ranking, standings
from test_play import Event, hands, points, send
from test_web import a_club, a_tournament

ORAMA = {"ruleset": "orama-108", "ranking": "raw", "ties": "wins"}


def score(winner, discarder=None, options=Options(), **data):
    return orama.score(orama.read({"winner": winner, "discarder": discarder, **data}), options)


def worth(self_draw=False, **patterns):
    return score(0, None if self_draw else 1, patterns={key.replace("_", "-"): n for key, n in patterns.items()})[0]


# ---- the rules

def test_the_official_examples():
    # A draws the winning tile: 3 + 1 + 2 + 2 + 1 + 1 = 10, times 8.
    result = orama.read({"winner": 0, "discarder": None, "patterns": {"all-triplets": 1, "red-dragon": 1, "red-flower": 1, "seat-flower": 1}})
    assert orama.score(result) == (10, [80, 0, 0, 0])
    assert {"self-drawn", "no-joker"} < set(result["patterns"])
    # B wins on C's tile: 3 + 1 + 1 = 5, times 6. C has a concealed kong.
    green = {"mixed-flush": 1, "green-dragon": 1, "joker": 1}
    assert score(1, 2, patterns=green) == (5, [5, 30, 0, 5])
    assert score(1, 2, patterns=green, kongs=[[0, 0], [0, 0], [1, 0], [0, 0]]) == (5, [5, 30, 6, 5])


def test_jokers_change_what_a_pattern_is_worth():
    assert worth(all_flush=1) == 25 + 2 and worth(all_flush=1, joker=2) == 15 + 2
    assert worth(seven_pairs=1) == 20 and worth(seven_pairs=1, joker=1) == 11       # without jokers there's no extra 2
    assert worth(joker_pair=1) == 10 and worth(four_jokers=1, all_honors=1) == 30


def test_beside_each_other():
    """The jokers of a pair don't count again, but a third one does. The same goes for flowers with the winner's number."""
    assert worth(joker_pair=1, joker=1) == 11
    assert worth(four_black_flowers=1, seat_flower=1, red_flower=1) == 3 + 1 + 1 + 2 and worth(four_red_flowers=1, seat_flower=1) == 7 + 1 + 2
    for wrong in ({"joker_pair": 1, "joker": 2}, {"four_black_flowers": 1, "seat_flower": 2}, {"four_red_flowers": 1, "seat_flower": 2}):
        with pytest.raises(ScoreError, match="2 times"):
            worth(**wrong)


def test_winning_at_once():
    assert worth(self_draw=True, eight_flowers=1) == 10 + 1 + 2      # also without jokers
    assert worth(self_draw=True, four_jokers=1) == 10 + 1


def test_from_the_wall():
    assert worth(self_draw=True) == 1 + 2 and worth(self_draw=True, all_from_wall=1) == 3 + 2
    assert worth(closed_hand=1) == 1 + 2
    for wrong in ({"all_from_wall": 1}, {"self_draw": True, "closed_hand": 1}):
        with pytest.raises(ScoreError):
            worth(**wrong)


@pytest.mark.parametrize("a, b", [
    ("seven-pairs", "pair-of-2-or-8"), ("big-three-dragons", "red-dragon"), ("all-honors", "all-triplets"), ("all-honors", "seat-wind"),
    ("small-four-winds", "table-wind"), ("big-four-winds", "all-triplets"), ("nine-gates", "all-flush"), ("all-kongs", "all-triplets"),
    ("four-jokers", "joker-pair"), ("four-jokers", "joker-triplet"), ("joker-pair", "pair-of-2-or-8"), ("joker-triplet", "joker"), ("four-jokers", "joker"),
    ("four-red-flowers", "red-flower"), ("eight-flowers", "red-flower"),            # the rules say so
    ("all-sequences", "red-dragon"), ("all-sequences", "seat-wind"), ("mixed-flush", "all-flush"), ("pure-sequence", "all-triplets"),
    ("no-flowers-or-honors", "red-flower"), ("no-flowers-or-honors", "mixed-flush"), ("small-three-dragons", "pair-of-2-or-8"),
    ("thirteen-orphans", "all-triplets"), ("small-three-dragons", "small-four-winds")])                                    # impossible
def test_apart(a, b):
    with pytest.raises(ScoreError, match="can't be counted together"):
        orama.evaluate({a: 1, b: 1}, False)


@pytest.mark.parametrize("together", [
    ["table-wind", "seat-wind", "all-triplets", "mixed-flush"], ["all-sequences", "pure-sequence", "all-flush", "no-flowers-or-honors"],
    ["all-honors", "big-four-winds"], ["all-honors", "seven-pairs"], ["small-three-dragons", "red-dragon", "green-dragon", "all-triplets"], ["white-dragon", "green-dragon"],
    ["big-three-dragons", "seat-wind", "all-triplets"], ["joker-pair", "small-three-dragons"], ["four-black-flowers", "red-flower"],
    ["mixed-flush", "all-sequences"]])
def test_together(together):
    orama.evaluate(dict.fromkeys(together, 1), False)


def test_too_many_sets():
    with pytest.raises(ScoreError, match="four sets"):
        orama.evaluate({"pure-sequence": 1, "red-dragon": 1, "seat-wind": 1}, False)
    with pytest.raises(ScoreError, match="four sets"):
        orama.evaluate({"small-four-winds": 1, "red-dragon": 1, "other-dragon": 1}, False)


def test_white_and_green_dragons():
    """Hands from before they were told apart still count, and so do those that phones haven't sent yet."""
    assert score(0, 1, patterns={"other-dragon": 2})[0] == score(0, 1, patterns={"white-dragon": 1, "green-dragon": 1})[0] == 4
    for wrong in ({"other-dragon": 1, "white-dragon": 1}, {"white-dragon": 2}, {"small-three-dragons": 1, "red-dragon": 1, "white-dragon": 1, "green-dragon": 1}):
        with pytest.raises(ScoreError):
            score(0, 1, patterns=wrong)


def test_words(browser):
    """The words of PB ORAMA, and not those of other rules."""
    import re
    event = Event(browser, **ORAMA)
    b, table = event.scorer(), event.table()
    page = b.get(table).text
    form = page[page.index('<form id="score"'):]
    for word in ("ZI-MO", "Or HU", "CHI", "PONG", "KANG", "Triplet of white dragons", "Triplet of green dragons"):
        assert word in form, word
    text = re.sub(r"<[^>]+>|\{.*", " ", form)
    assert not re.search(r"(?i)\b(tsumo|ron|kongs?|white or green dragons <)\b", text) and "data-times" not in form
    send(b, table, winner=1, discarder=None, points=5)
    assert "won with ZI-MO" in b.get(table).text


def test_minimum():
    five = Options(5)
    assert score(0, 1, five, patterns={"mixed-flush": 1})[0] == 5
    for hand in ({"patterns": {"closed-hand": 1}}, {"points": 4}):
        with pytest.raises(ScoreError, match="at least 5"):
            score(0, 1, five, **hand)


def test_kongs_and_fouls():
    kongs = [[1, 0], [0, 2], [0, 0], [0, 0]]
    assert orama.score(orama.read({"winner": None, "kongs": kongs})) == (0, [6, 6, 0, 0])
    assert orama.score(orama.read({"winner": None, "fouls": [1, 0, 0, 0]})) == (0, [0, 5, 5, 5])
    assert score(0, None, points=10, kongs=kongs, fouls=[0, 0, 0, 1]) == (10, [91, 11, 5, 0])
    assert orama.read({"winner": None, "kongs": [[0, 0]] * 4, "fouls": [0] * 4}) == {"winner": None}
    with pytest.raises(ScoreError):                                  # kongs don't help to reach the minimum
        orama.score(orama.read({"winner": 0, "discarder": 1, "points": 4, "kongs": kongs}), orama.Options(minimum=5))
    dead = [False, True, False, False]
    assert orama.read({"winner": None, "dead": dead}) == {"winner": None, "dead": dead} and "dead" not in orama.read({"winner": None, "dead": [False] * 4})
    assert score(0, 2, points=10, dead=dead) == (10, [60, 10, 0, 10])          # they still get what the others do
    for wrong in ({"dead": [True, False, False, False]}, {"dead": [1, 0, 0, 0]}, {"dead": [True]}, {"dead": True}):
        with pytest.raises(ScoreError):
            orama.read({"winner": 0, "discarder": 1, "points": 9, **wrong})
    for wrong in ({"kongs": [[3, 2]] + [[0, 0]] * 3}, {"kongs": [[1, 0]]}, {"fouls": [1, 0, 0, 0]}, {"fouls": [0, 0, 0, "1"]}, {"fouls": [0, 0, 0, -1]},
                  {"points": 0}, {"points": 201}, {"points": True}, {"patterns": {"x": 1}}, {"patterns": {"joker": 4}}, {"patterns": {}, "points": 5}):
        with pytest.raises(ScoreError):
            score(0, 1, **{"points": 10} | wrong if "patterns" not in wrong else wrong)
    with pytest.raises(ScoreError):
        score(0, 0, points=10)


def test_ties():
    scores = [{"a": 30, "b": 30, "c": 30, "d": 30}]
    wins = {"a": (1, 0), "b": (2, 1), "c": (2, 0)}
    found = standings("abcd", scores, options=Ranking("raw", "wins"), wins=wins)
    assert [(s.rank, s.player) for s in found] == [(1, "c"), (2, "b"), (3, "a"), (4, "d")]


# ---- the phone

RUN = """
const O = require(process.argv[1]);
const {rules, hands, wins} = JSON.parse(require("fs").readFileSync(0));
const fits = hand => Object.keys(hand).every(key => {
  const {[key]: n, ...rest} = hand;
  return rules.patterns[key].most > 1 ? n <= O.most(rules, rest, key) : O.allowed(rules, rest, key);
});
console.log(JSON.stringify({hands: hands.map(([h, self]) => fits(h) ? O.value(rules, h, self).points : null), wins: wins.map(w => O.settle(rules, w, w.points || 0))}));
"""


@pytest.mark.skipif(not shutil.which("node"), reason="needs Node.js")
def test_phone_and_server_agree():
    rng, asked = random.Random(8), [p for p in orama.PATTERNS.values() if not p.auto]

    def fits(p, self_draw):
        return not p.win or (p.win == "self-draw") == self_draw
    drawn = []
    for size, times in ((1, 300), (2, 5000), (3, 10000), (4, 10000), (5, 10000)):
        for _ in range(times):
            self_draw = rng.random() < .5
            drawn.append(({p.key: rng.randint(1, p.most) for p in rng.sample([p for p in asked if fits(p, self_draw)], size)}, self_draw))
    wins = [{"winner": w, "discarder": d, "points": rng.randint(1, 90), "kongs": [[rng.randint(0, 2), rng.randint(0, 2)] for _ in range(4)],
             "fouls": [0 if s == w else rng.randint(0, 1) for s in range(4)]} for w in range(4) for d in (None, 0, 1, 2, 3) if d != w for _ in range(5)]
    wins += [{"winner": None, "discarder": None, "kongs": [[1, 0], [0, 1], [0, 0], [2, 2]], "fouls": [0, 1, 0, 2]}]
    script = Path(mahjongnet.__file__).parent / "static" / "orama.js"
    run = subprocess.run([shutil.which("node"), "-e", RUN, str(script)], input=json.dumps({"rules": orama.for_page(Options()), "hands": drawn, "wins": wins}),
                         capture_output=True, text=True, encoding="utf-8")
    assert run.returncode == 0, run.stderr
    phone = json.loads(run.stdout)

    def server(hand, self_draw):
        try:
            return sum(orama.points_of(orama.evaluate(hand, self_draw)).values())
        except ScoreError:
            return None
    expected = [server(*hand) for hand in drawn]
    assert [(hand, a, b) for hand, a, b in zip(drawn, phone["hands"], expected) if a != b][:5] == []
    assert sum(p is not None for p in expected[-10_000:]) > 100
    assert phone["wins"] == [orama.score(orama.read(w))[1] for w in wins]


# ---- on the site

def test_a_tournament(browser):
    event = Event(browser, **ORAMA)
    page = event.boss.get(event.path).text
    assert "ORAMA 108" in page and "Single patterns worth more than 320" not in page
    b, table = event.scorer(), event.table()
    page = b.get(table).text
    assert "orama.js" in page and "zung_jung.js" not in page and "orama_tiles.js" in page and 'data-extra="closed"' in page
    assert '<option value="1">1 (+3)</option>' in page and '<option value="3">3 (+9)</option>' in page   # how many, not the points
    assert send(b, table, winner=1, discarder=2, patterns={"mixed-flush": 1, "green-dragon": 1, "joker": 1}).json() == {"value": 5, "changes": [5, 30, 0, 5]}
    assert send(b, table, 2, winner=None, kongs=[[1, 0], [0, 0], [0, 0], [0, 0]], fouls=[0, 0, 1, 0]).json() == {"value": 0, "changes": [11, 5, 0, 5]}
    assert send(b, table, 3, winner=0, discarder=1, tiles={}).status_code == 400
    assert points() == [16, 35, 0, 10]
    page = b.get(table).text
    assert "Triplet of green dragons · 1" in page and "Concealed KANG · 1 (+6)" in page and "won with HU on a tile from" in page and "Penalties · 1" in page
    hand = hands()[0]
    fixed = b.post(f"{table}/hands/{hand[0]}", json={"revision": hand[1], "winner": 1, "discarder": None, "points": 7}, headers={"x-mahjongnet": "1"})
    assert fixed.json() == {"value": 7, "changes": [0, 56, 0, 0]}
    board = event.boss.get(event.path).text
    assert "Match points" not in board and board.index("+61") < board.index("+11")


def test_counting_wins(browser):
    from mahjongnet import tournaments
    event = Event(browser, players=4, **ORAMA)
    b, table = event.scorer(), event.table()
    send(b, table, 1, winner=0, discarder=None, points=3)            # 24 with one win
    for n in (2, 3):
        send(b, table, n, winner=1, discarder=2, points=2)           # 24 with two
    send(b, table, 4, winner=None, fouls=[1, 1, 1, 1])
    with SessionLocal() as db:
        board = tournaments.leaderboard(db.get(Tournament, 1))
        seats = {s.entry_id: s.seat for s in db.get(Tournament, 1).rounds[0].seats}
        assert [(seats[s.player.id], s.raw) for s in board][0] == (0, 43)
        assert tournaments._wins(db.get(Tournament, 1).started) == {next(e for e, s in seats.items() if s == n): c for n, c in ((0, (1, 0)), (1, (2, 0)), (2, (0, 2)))}


def test_a_penalty_gives_the_others_points(browser):
    from mahjongnet import tournaments
    event = Event(browser, players=5, **ORAMA)
    b, table, form = event.scorer(), event.table(), dict(round=1, points=300, off="raw", reason="Late")
    with SessionLocal() as db:
        seats = [s for s in db.get(Tournament, 1).rounds[0].seats]
        at_table, out = [s.entry_id for s in sorted(seats, key=lambda s: s.seat) if s.table == 1], next(s.entry_id for s in seats if s.table == 0)

    def board():
        with SessionLocal() as db:
            found = {s.player.id: s.raw for s in tournaments.leaderboard(db.get(Tournament, 1))}
            return [found[n] for n in (*at_table, out)]
    assert event.boss.submit(f"{event.path}/penalties", **form, entry=at_table[0]).status_code == 303
    assert board() == [0, 5, 5, 5, 0]                                # also before anybody has won a hand
    send(b, table, winner=0, discarder=1, points=10)
    assert board() == [60, 5, 15, 15, 0]
    event.boss.submit(f"{event.path}/penalties", **form, entry=at_table[1])
    assert board() == [65, 5, 20, 20, 0]
    assert event.boss.submit(f"{event.path}/penalties", **form, entry=out).status_code == 400
    page = event.boss.get(f"{event.path}/penalties").text
    assert "5 points each for" in page and "−" not in page.split("<main")[1].split("</main>")[0]
    event.boss.submit(f"{event.path}/penalties/1/remove")
    assert board() == [65, 0, 15, 15, 0]


def shown(page):
    """The text of a form that its ruleset doesn't hide."""
    page = page.split("<form class=\"card\"")[1].split("</form>")[0]
    for tag in ("fieldset", "label", "span", "p"):
        page = re.sub(rf"<{tag}\b[^>]* hidden>.*?</{tag}>", "", page, flags=re.S)
    return page


def test_settings_that_a_ruleset_has(browser):
    b = browser("budi")
    a_club(b)
    page = shown(b.get("/c/jakarta/new").text)
    assert "Square-root" in page and "worth more than 320" in page and "can't win" in page.replace("&#39;", "'")
    assert "advanced players" not in page and "Hands won" not in page
    path = a_tournament(b, 8, ruleset="orama-108", ranking="square-root", ties="raw-total", penalties="match")
    with SessionLocal() as db:
        assert db.get(Tournament, 1).ranking == {"ranking": "raw", "ties": "wins", "penalties": "raw"}
    page = shown(b.get(f"{path}/settings").text)
    assert "advanced players" in page and "Hands won" in page and 'value="wins" checked' in page
    assert not re.search("(?i)square.root|320|Penalties come off|can.*t win\\.", page)
    assert "Square-root" not in b.get(path).text and "Penalties come off" not in b.get(path).text
    b.submit(f"{path}/round/1/draw", seating="random")
    b.submit(f"{path}/round/1/start")
    page = b.get(f"{path}/penalties").text
    assert 'name="off"' not in page and 'name="points"' not in page and "Nothing is taken off" in page


def test_the_ruleset_is_fixed_once_a_round_starts(browser):
    b = browser("budi")
    a_club(b)
    path = a_tournament(b, 8)
    form = dict(name="Cup", date="2026-12-28", rounds_planned="4", hands="8", minutes="")
    b.submit(f"{path}/settings", **form, **ORAMA, minimum="5", keep="1")
    with SessionLocal() as db:
        t = db.get(Tournament, 1)
        assert (t.ruleset, t.scoring, t.ranking["ties"]) == ("orama-108", {"minimum": 5}, "wins")
    assert re.search(r'name="ruleset" value="orama-108" checked', b.get("/c/jakarta/new").text)         # the club's next one
    assert b.submit(f"{path}/settings", **form, ruleset="bridge").status_code == 400
    b.submit(f"{path}/round/1/draw", seating="random")
    b.submit(f"{path}/round/1/start")
    b.submit(f"{path}/settings", **form, ruleset="zung-jung")
    with SessionLocal() as db:
        assert db.get(Tournament, 1).ruleset == "orama-108"

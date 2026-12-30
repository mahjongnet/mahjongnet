"""The tools: the hand calculator, scoring practice, and which tile to throw."""

import json
import random
import re
from collections import Counter
from functools import lru_cache

import pytest

from mahjongnet import practice, tournaments
from mahjongnet.errors import ScoreError
from mahjongnet.scoring import shape
from mahjongnet.scoring.tiles import NUMBER, TILES


def counts(text):
    """Of tiles written as 123m55z."""
    found = Counter(NUMBER[n + suit] for numbers, suit in re.findall(r"(\d+)([mpsz])", text) for n in numbers)
    return [found[i] for i in range(34)]


def hand(text):
    return [n + suit for numbers, suit in re.findall(r"(\d+)([mpsz])", text) for n in numbers]


# ---- which tile to throw --------------------------------------------------------------------------


@pytest.mark.parametrize("text, away", [("123456789m12355p", -1), ("123456789m1235p", 0), ("1112345678999m", 0), ("147m258p369s1234z", 8), ("1122m3344p5566s7z", 3), ("123m456p789s1155z", 0),
                                        ("123m456p78s11z99m5p", 1), ("111222333444z5z", 0)])
def test_how_far_away(text, away):
    assert shape.away(counts(text)) == away


def test_other_hands():
    assert shape.away_from_others(counts("1122m3344p5566s7z")) == 0 and shape.away_from_others(counts("19m19p19s1234567z")) == 0
    assert shape.away_from_others(counts("1111m2222p3333s7z")) == 6


def test_against_trying_everything():
    """In a small deck of one suit, a hand is as far away as the fewest tiles that have to be exchanged."""
    def wins(c):
        def sets(c):
            i = next((i for i, n in enumerate(c) if n), None)
            if i is None:
                return True
            if c[i] >= 3 and sets((*c[:i], c[i] - 3, *c[i + 1:])):
                return True
            return i < 7 and c[i + 1] and c[i + 2] and sets((*c[:i], c[i] - 1, c[i + 1] - 1, c[i + 2] - 1, *c[i + 3:]))
        return any(n >= 2 and sets((*c[:i], n - 2, *c[i + 1:])) for i, n in enumerate(c))

    @lru_cache(None)
    def fewest(c, depth):
        """How many tiles must be drawn, if it's at most `depth`: each after throwing another."""
        if any(n < 4 and wins((*c[:i], n + 1, *c[i + 1:])) for i, n in enumerate(c)):
            return 0
        if not depth:
            return 9
        after = ((*c[:i], c[i] + 1, *c[i + 1:]) for i in range(9) if c[i] < 4)
        return 1 + min(fewest((*d[:j], d[j] - 1, *d[j + 1:]), depth - 1) for d in after for j in range(9) if d[j])
    rng = random.Random(5)
    for _ in range(60):
        drawn = Counter(rng.sample([i for i in range(9) for _ in range(4)], 13))
        c = tuple(drawn[i] for i in range(9))
        assert shape.away([*c, *[0] * 25]) == fewest(c, 2)


def test_helping_tiles():
    now, helps = shape.helping(counts("123456789m2355p"))
    assert (now, [TILES[i] for i in helps]) == (0, ["1p", "4p"])
    first = shape.throws(counts("123456789m2355p1z"))[0]
    assert (TILES[first.tile], first.away, first.count) == ("1z", 0, 8)


def test_other_hands_help():
    now, helps = shape.helping(counts("1133m5577p2299s6z"))                                   # seven pairs, ready
    assert (now, [TILES[i] for i in helps]) == (0, ["6z"])
    now, helps = shape.helping(counts("19m19p19s1234567z"))
    assert now == 0 and len(helps) == 13
    assert shape.helping(counts("1111m33m5577p229s"))[0] == 2                                  # four of a tile are one pair


def test_thrown_tiles_are_gone():
    hand = counts("123456789m2355p1z")
    assert shape.throws(hand)[0].count == 8 and shape.throws(hand, thrown=(NUMBER["1p"], NUMBER["1p"], NUMBER["9s"]))[0].count == 6


def test_kongs():
    best = shape.throws(counts("1111z234m567p34s99s"))[0]
    assert (TILES[best.tile], best.kong, best.away, [TILES[i] for i in best.helps]) == ("1z", True, 0, ["2s", "5s"])
    split = shape.throws(counts("234444m567p34s99s1z"))                                       # the fourth 4 is in the run
    assert not split[0].kong and TILES[split[0].tile] == "1z" and next(t for t in split if t.kong).away > split[0].away
    # Four laid down count like any other set: like three of an honor that can't help anything else.
    rng = random.Random(8)
    for _ in range(100):
        kong, wall = rng.randrange(27), [i for i in range(27) for _ in range(4)]
        rest = Counter(rng.sample([i for i in wall if i != kong], 10))
        laid, same = [rest[i] for i in range(34)], [rest[i] for i in range(34)]
        same[33] = 3
        now, helps = shape.helping(laid, (kong,))
        # With the triplet, more ways are open (it could be the pair), so it's never further away.
        assert shape.away(same) <= now <= shape.away(same) + 1 and kong not in helps


def best_moves(level, n):
    """Every hand to its end, always with the best throw."""
    moves, game = [], practice.play_out(level, n, [])
    while game.drawn is not None:
        best = practice._throws(tuple(sorted((*game.hand, game.drawn))), game.thrown, game.kongs)[0]
        moves.append((best.tile, best.kong))
        game = practice.play_out(level, n, moves)
    return moves, game


@pytest.mark.parametrize("level", practice.LEVELS)
def test_games(level):
    for n in range(12):
        start = practice.play_out(level, n, [])
        assert len(start.hand) == 13 and start.drawn is not None and not start.ready
        moves, game = best_moves(level, n)
        assert game.ready and game.efficiency == 100 and all(m.good for m in game.moves) and len(game.moves) == len(moves)
        assert len(game.hand) == 13 - 3 * len(game.kongs) and game.moves[-1].throw.count > 0
        wall = practice._dealt(level, n)
        assert sorted((*game.hand, *game.thrown, *[k for k in game.kongs for _ in range(4)])) == sorted(wall[:len(wall) - game.left])
        if level in ("suits", "suit"):
            assert max(wall) < 27 and (level == "suits") == (len(set(wall)) == 27)
    drawn = []                                                       # throwing whatever comes goes on until the wall is empty, or it's ready
    while (game := practice.play_out("normal", 1, drawn)).drawn is not None:
        drawn.append((game.drawn, False))
    assert not game.ready and game.left == 0 and len(drawn) == 136 - 13


def test_moves():
    def throw(away, count, kong=False):
        return shape.Throw(0, away, (), count, kong)
    best = throw(1, 20)
    assert practice.Move(throw(1, 20), best).good                                              # as good as the best
    assert not practice.Move(throw(1, 15), best).good and practice.Move(throw(1, 15), best).score == 15
    assert practice.Move(throw(2, 60), best).score == 0 and not practice.Move(throw(2, 60), best).keeps
    assert practice.Move(throw(1, 15, True), best).good and practice.Move(throw(1, 15, True), best).score == 20
    assert not practice.Move(throw(2, 60, True), best).good


def text(page):
    return " ".join(re.sub(r"<[^>]+>", " ", page.split("<h1")[1].split("<footer")[0]).replace("&#39;", "'").split())


def test_throw_pages(browser):
    b, address = browser(), "/tools/throw?level=short&n=3"
    page = b.get(address).text
    assert page.count('name="a" value="') >= 14 and 'class="drawn"' in page and "What you threw" not in page
    moves, game = best_moves("short", 3)
    names = [("k" if kong else "") + TILES[tile] for tile, kong in moves]
    first = b.get(f"{address}&a={names[0]}")
    assert "That was the best choice." in text(first.text) and f'name="m" value="{names[0]}"' in first.text
    end = b.get(f"{address}&m={''.join(names)}").text
    assert "Your hand is ready!" in text(end) and "100% efficiency" in text(end) and 'class="drawn"' not in end and "Same hand again" in end
    throws = practice._throws(tuple(sorted((*(start := practice.play_out("short", 3, [])).hand, start.drawn))), (), ())
    worst = TILES[throws[-1].tile]
    wrong = text(b.get(f"{address}&a={worst}").text)
    assert "Now you're further away." in wrong and "The best one" in wrong
    for odd in ("&m=zzz", "&a=9z", "&a=<b>", f"&m={names[0]}&a=k1z"):
        assert b.get(address + odd).status_code == 200
    assert b.get("/tools/throw?level=x").status_code == 404 and b.get("/tools/throw?n=-1").status_code >= 400


def test_kong_page(browser):
    n, start = next((n, g) for n in range(3000) for g in [practice.play_out("suit", n, [])] if max(Counter((*g.hand, g.drawn)).values()) == 4)
    tile = TILES[next(t for t, k in Counter((*start.hand, start.drawn)).items() if k == 4)]
    b = browser()
    assert f'value="k{tile}"' in b.get(f"/tools/throw?level=suit&n={n}").text
    page = b.get(f"/tools/throw?level=suit&n={n}&a=k{tile}").text
    assert "the kong" in text(page) and 'class="meld"' in page


# ---- how many points ------------------------------------------------------------------------------


@pytest.mark.parametrize("ruleset", tournaments.RULESETS)
def test_questions(ruleset, browser):
    for n in range(60):
        q = practice.question(ruleset, n)
        assert len(set(q.choices)) == 4 and q.choices == sorted(q.choices) and q.worth.points in q.choices and min(q.choices) > 0
        assert practice.worth(ruleset, q.data).points == q.worth.points and q.worth.changes[q.data["seat"]] > 0
    b = browser()
    page = b.get(f"/tools/practice/{ruleset}?n=3").text
    q = practice.question(ruleset, 3)
    assert page.count('name="a" value="') == 4 and "Next hand" not in page and "Whoever discarded" not in page
    wrong = next(c for c in q.choices if c != q.worth.points)
    assert "right!" in b.get(f"/tools/practice/{ruleset}?n=3&a={q.worth.points}").text
    after = b.get(f"/tools/practice/{ruleset}?n=3&a={wrong}&right=3&of=4").text
    assert "Not quite." in after and "Right so far: 3 of 5" in after and "Next hand" in after and "The winner" in after


# ---- the calculator -------------------------------------------------------------------------------


def test_worth():
    """What the practice counts with. The calculator does it on the phone: see test_script.py and the like."""
    tiles = {"hand": hand("234m345p67855s678s"), "melds": [], "win": "8s"}
    dealer = practice.worth("riichi", {"seat": 0, "tiles": tiles, "declared": True, "lucky": ["dora"]})
    assert dealer.points == 12_000 and dealer.others == [("discarder", -12_000), ("rest", 0)]
    assert [who for who, _ in practice.worth("riichi", {"seat": 1, "self_draw": True, "tiles": tiles}).others] == ["east", "rest"]
    for wrong in ({}, {"tiles": 5}, {"seat": 9}, {"seat": True}, {"seat": "0"}, {"table": -1}, {"tiles": {"hand": ["1m"], "melds": [], "win": "1m"}}, {"lucky": 3, "tiles": {}}):
        for ruleset in tournaments.RULESETS:
            with pytest.raises(ScoreError):
                practice.worth(ruleset, wrong)


def test_pages(browser):
    b = browser("budi")
    assert 'href="/tools"' in b.get("/").text and 'href="/tools"' not in browser().get("/").text
    page = b.get("/tools").text
    assert all(f'href="/tools/{path}"' in page for path in ("calculator", "practice", "throw"))
    assert b.get("/tools/calculator").headers["location"] == "/tools/calculator/zung-jung"
    for ruleset in tournaments.RULESETS:
        page = b.get(f"/tools/calculator/{ruleset}").text
        data = json.loads(re.search(r'id="score-data">(.*?)</script>', page, re.S)[1])
        assert data["trial"] and data["players"] == ["East", "South", "West", "North"] and 'id="photo"' in page and 'value="none"><span>Nobody' not in page
        assert ('name="round"' in page) == (ruleset != "zung-jung") and ("Had the winner declared riichi?" in page) == (ruleset == "riichi") and ('id="notes"' in page) == (ruleset == "orama-108")
    b.get("/tools/calculator/riichi")
    assert b.get("/tools/practice").headers["location"] == "/tools/practice/riichi"                      # the one they had last
    assert b.get("/tools/practice/bridge").status_code == 404

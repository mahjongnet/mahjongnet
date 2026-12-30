"""The tools: the hand calculator, scoring practice, and which tile to throw."""

import random
import re
from collections import Counter
from functools import lru_cache

import pytest

from mahjongnet import practice, tournaments
from mahjongnet.scoring import shape
from mahjongnet.scoring.tiles import NUMBER, TILES

SCRIPT = {"x-mahjongnet": "1"}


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


@pytest.mark.parametrize("level", practice.LEVELS)
def test_puzzles(level):
    target = list(practice.LEVELS).index(level)
    for n in range(40):
        p = practice.puzzle(level, n)
        good = [t for t in p.throws if t.away == target]
        assert len(p.hand) == 14 and max(Counter(p.hand).values()) <= 4 and len(p.throws) == len(set(p.hand))
        assert p.throws[0].away == target and len(good) > 1 and good[0].count >= good[1].count + 2


def test_throw_pages(browser):
    b, p = browser(), practice.puzzle("medium", 7)
    page = b.get("/tools/throw?level=medium&n=7").text
    assert page.count('name="a" value="') == 14 and "The best one" not in page
    best, worst = TILES[p.throws[0].tile], TILES[p.throws[-1].tile]
    right = b.get(f"/tools/throw?level=medium&n=7&a={best}&right=1&of=2").text
    assert "right!" in right and "Right so far: 2 of 3" in right and 'name="right" value="2"' in right and "The best one" in right
    wrong = b.get(f"/tools/throw?level=medium&n=7&a={worst}").text
    assert "Right so far: 0 of 1" in wrong and "Your answer" in wrong and "The best one" in wrong
    assert 'name="a" value="' in b.get("/tools/throw?level=medium&n=7&a=xx").text      # not a tile of this hand
    assert b.get("/tools/throw?level=x").status_code == 404 and b.get("/tools/throw?n=-1").status_code >= 400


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


def worth(b, ruleset, **data):
    answer = b.post(f"/tools/calculator/{ruleset}", json=data, headers=SCRIPT)
    assert answer.status_code == 200
    return " ".join(re.sub(r"<[^>]+>", " ", answer.text).replace("&#39;", "'").split())


def test_calculator(browser):
    b = browser()
    tiles = {"hand": hand("234m345p67855s678s"), "melds": [], "win": "8s"}
    dealer = worth(b, "riichi", seat=0, tiles=tiles, declared=True, lucky=["dora"])
    assert dealer.startswith("12,000 points Mangan") and "Whoever discarded it −12,000" in dealer
    drawn = worth(b, "riichi", seat=1, self_draw=True, tiles=tiles)
    assert "East −" in drawn and "Each of the others −" in drawn
    assert "yaku" in worth(b, "riichi", seat=1, tiles={"hand": hand("234m11p"), "melds": [{"kind": "sequence", "tile": t, "open": True} for t in ("1p", "7s", "4s")], "win": "2m"})
    assert "aren't a winning hand" in worth(b, "zung-jung", tiles={"hand": hand("1379m1379p1379s12z"), "melds": [], "win": "1m"})
    kang = worth(b, "orama-108", tiles={"hand": hand("234m345p67899s"), "melds": [{"kind": "kong", "tile": "7z", "open": False}], "jokers": 0, "flowers": []})
    assert "KANG are in it: 6 points" in kang
    assert "points" in worth(b, "mcr", self_draw=True, tiles={"hand": hand("123456789m99m") + ["1p"] * 3, "melds": [], "win": "9m"})


def test_calculator_refuses(browser):
    b = browser()
    assert b.post("/tools/calculator/riichi", json={}).status_code == 403                                      # from another site
    assert b.post("/tools/calculator/bridge", json={}, headers=SCRIPT).status_code == 404
    for wrong in ({}, {"tiles": 5}, {"seat": 9}, {"seat": True}, {"seat": "0"}, {"table": -1}, {"tiles": {"hand": ["1m"], "melds": [], "win": "1m"}}, {"lucky": 3, "tiles": {}}):
        for ruleset in tournaments.RULESETS:
            assert "worth none" in b.post(f"/tools/calculator/{ruleset}", json=wrong, headers=SCRIPT).text


def test_pages(browser):
    b = browser("budi")
    assert 'href="/tools"' in b.get("/").text and 'href="/tools"' not in browser().get("/").text
    page = b.get("/tools").text
    assert all(f'href="/tools/{path}"' in page for path in ("calculator", "practice", "throw"))
    assert b.get("/tools/calculator").headers["location"] == "/tools/calculator/zung-jung"
    for ruleset in tournaments.RULESETS:
        page = b.get(f"/tools/calculator/{ruleset}").text
        assert ('name="dora"' in page) == (ruleset == "riichi") and ('name="joker"' in page) == (ruleset == "orama-108") and ("data-flower" in page) == (ruleset in ("mcr", "orama-108"))
    b.get("/tools/calculator/riichi")
    assert b.get("/tools/practice").headers["location"] == "/tools/practice/riichi"                      # the one they had last
    assert b.get("/tools/practice/bridge").status_code == 404

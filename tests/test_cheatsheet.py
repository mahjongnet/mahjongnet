"""The lists of patterns at /patterns, and the way to them."""

import re

import pytest

from mahjongnet import tournaments
from mahjongnet.scoring import mcr, orama, riichi, variants, zung_jung
from test_casual import opened

RULES = {"zung-jung": zung_jung, "mcr": mcr, "riichi": riichi, "orama-108": orama} | variants.GAMES


@pytest.mark.parametrize("ruleset", RULES)
@pytest.mark.parametrize("language", ["en", "id"])
def test_every_pattern_is_listed_and_explained(browser, ruleset, language):
    b = browser()
    b.submit("/language", code=language)
    page = b.get(f"/patterns/{ruleset}").text
    listed = re.findall(r'<li id="([^"]+)">', page)
    hidden = {"open-hand"} if ruleset == "riichi" else set()
    wanted = {p.key for p in RULES[ruleset].PATTERNS.values() if not getattr(p, "old", False)} - hidden
    assert len(listed) == len(set(listed)) and set(listed) == wanted
    without = [row for row in re.findall(r'<li id=".*?</li>', page, re.S) if "<p>" not in row]
    assert without == []


def test_the_page_opens_for_anyone(browser):
    b = browser()
    assert set(RULES) == set(tournaments.RULESETS)
    assert b.get("/patterns").status_code == 200 and b.get("/patterns/chess").status_code == 404
    assert 'href="/patterns"' in b.get("/more").text


def test_back_to_the_game(browser):
    browser("sari")
    budi = browser("budi")
    path = opened(budi)
    page = budi.get(path).text
    link = re.search(r'href="(/patterns/[^"]+)"[^>]* data-patterns="Close"', page)[1]
    assert page.index(link) < page.index('id="score"') and page.count("/patterns/") == 1       # it's the ruleset's name at the top
    assert f'href="{path}"' in budi.get(link).text
    for elsewhere in ("//example.com", "https://example.com/", "/play/../settings", "javascript:alert(1)"):
        assert "example.com" not in (page := budi.get("/patterns/mcr", params={"back": elsewhere}).text) and "Back to the game" not in page


def test_flags(browser):
    page = browser().get("/patterns").text
    assert {re.sub(".*#", "", use) for use in re.findall(r'<svg class="flag[^>]*><use href="([^"]+)"', page)} >= set(RULES)


def test_how_to_play_riichi(browser):
    page = browser().get("/patterns/riichi").text
    how, patterns = page.split('id="how"><summary>')[1].split('id="patterns"><summary>')
    for what in ("Riichi", "Dora", "Furiten", "East stays", "The end of the game", "Draws", "Several winners", "Tenbou"):
        assert f"<strong>{what}</strong>" in how, what
    sticks = [(int(points.replace(",", "")), int(chip), int(n)) for points, chip, n in re.findall(r'<tr><th scope="row">([\d,]+)<svg.*?</svg></th><td>(\d+)</td><td>(\d+)×', how, re.S)]
    assert len(sticks) == 4 and sum(points * n for points, _, n in sticks) == riichi.START_POINTS and sum(chip * n for _, chip, n in sticks) == 250
    assert '<li id="riichi">' in patterns and '<li id="' not in how
    assert 'id="how"' not in browser().get("/patterns/mcr").text


def test_what_it_says_is_what_is_scored():
    """The numbers in templates/how_riichi.html."""
    start = riichi.START
    draw = lambda *tenpai: riichi.score({"winner": None, "riichi": [], "tenpai": list(tenpai)}, state=start)[1]  # noqa: E731
    assert (draw(0), draw(0, 1), draw(0, 1, 2), draw(), draw(0, 1, 2, 3)) == ([3000, -1000, -1000, -1000], [1500, 1500, -1500, -1500], [1000, 1000, 1000, -3000], [0] * 4, [0] * 4)
    after = lambda tenpai: riichi.after(start, {"winner": None, "riichi": [1], "tenpai": tenpai})  # noqa: E731
    assert (after([0])["deals"], after([1])["deals"], after([1])["counters"], after([1])["bets"]) == (0, 1, 1, 1)
    # Seats 1 and 3 win on a tile of seat 0, with two counters and a bet from before. Seats 2 and 3 have declared riichi.
    state = start | {"counters": 2, "bets": 1}
    first = {"winner": 1, "discarder": 0, "responsible": "discarder", "riichi": [2, 3], "more": True, "han": 1, "fu": 30}
    second = {"winner": 3, "discarder": 0, "responsible": "discarder", "riichi": [], "han": 1, "fu": 30}
    one = riichi.score(dict(first), state=state)[1]
    two = riichi.score(dict(second), state=riichi.after(state, first))[1]
    assert [a + b for a, b in zip(one, two)] == [-3200, 1600 + 2000, -1000, 1600]

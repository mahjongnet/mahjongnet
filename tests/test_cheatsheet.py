"""The lists of patterns at /patterns, and the way to them."""

import re

import pytest

from mahjongnet import tournaments
from mahjongnet.scoring import mcr, orama, riichi, zung_jung
from test_casual import opened

RULES = {"zung-jung": zung_jung, "mcr": mcr, "riichi": riichi, "orama-108": orama}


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
    assert 'href="/patterns"' in b.get("/").text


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

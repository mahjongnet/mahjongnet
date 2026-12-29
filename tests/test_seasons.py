"""Seasons of a club."""

import re
from datetime import date, timedelta

import pytest
from sqlalchemy import select

from mahjongnet import seasons
from mahjongnet.db import SessionLocal
from mahjongnet.models import CasualGame, Club, Season
from test_play import WIN
from test_statistics import FOUR, game
from test_web import a_club

TODAY = date.today()
NOW = {"title": "Musim 1", "starts": (TODAY - timedelta(days=30)).isoformat(), "ends": (TODAY + timedelta(days=30)).isoformat(), "counts": "total", "least": ""}
LOST = {"winner": 1, "discarder": 0, "points": 60}


@pytest.fixture
def boss(browser):
    browser("sari")
    b = browser("budi")
    a_club(b)
    return b


def ranks(page):
    """Names with their places."""
    return {re.search(r'row">(?:<a[^>]*>)?([^<]+)', row)[1].strip(): re.search(r'rank">([^<]+)', row)[1] for row in page.split("<tr>")[2:]}


def test_a_season(boss, browser):
    guest = browser()
    assert "Musim" not in guest.get("/c/jakarta").text and guest.get("/c/jakarta/seasons").status_code == 303
    game(boss, FOUR, WIN, WIN, club="jakarta")
    with SessionLocal() as db:                                       # long ago
        db.scalar(select(CasualGame)).created_at -= timedelta(days=100)
        db.commit()
    game(boss, FOUR, LOST, club="jakarta")
    path = boss.submit("/c/jakarta/seasons", **NOW).headers["location"]
    assert path == "/c/jakarta/leaderboard?season=1"
    everything, now = guest.get("/c/jakarta/leaderboard").text, guest.get(path).text
    assert ranks(everything)["budi"] == "1" and ranks(now)["sari"] == "1" and ranks(now)["budi"] == "4"
    assert "Season: Musim 1" in guest.get("/c/jakarta").text and "Season champions" not in guest.get("/c/jakarta/hall-of-fame").text
    boss.submit("/c/jakarta/seasons/1", **NOW | {"ends": (TODAY + timedelta(days=30)).isoformat(), "least": "2"})
    page = guest.get(path).text
    assert set(ranks(page).values()) == {"–"} and "Games: 1 of 2" in page
    game(boss, FOUR, LOST, club="jakarta")
    assert ranks(guest.get(path).text)["sari"] == "1"
    boss.submit("/c/jakarta/seasons/1", **NOW | {"counts": "tournament"})
    assert set(ranks(guest.get(path).text).values()) == {"–"}
    assert guest.get("/c/jakarta/leaderboard?season=9").status_code == 404 and browser("wei").submit("/c/jakarta/seasons", **NOW).status_code == 403


def test_the_champion(boss, browser):
    game(boss, FOUR, WIN, club="jakarta")
    boss.submit("/c/jakarta/seasons", **NOW)
    with SessionLocal() as db:
        db.scalar(select(CasualGame)).created_at -= timedelta(days=5)
        db.scalar(select(Season)).ends = (TODAY - timedelta(days=1)).isoformat()
        db.commit()
    page = browser().get("/c/jakarta/hall-of-fame").text
    assert "Season champions" in page and page.index("Musim 1") < page.index('href="/u/budi"') < page.index("Records")
    assert "Season:" not in browser().get("/c/jakarta").text
    boss.submit("/c/jakarta/seasons/1/delete")
    assert "Season champions" not in browser().get("/c/jakarta/hall-of-fame").text


def test_the_next_one(boss):
    boss.submit("/c/jakarta/seasons", **NOW | {"starts": "2027-01-01", "ends": "2027-03-31", "least": "3"})
    with SessionLocal() as db:
        club = db.scalar(select(Club))
        assert seasons.values_of(club, None) == {"name": "", "starts": "2027-04-01", "ends": "2027-06-30", "counts": "total", "least": "3"}
        club.seasons[0].starts, club.seasons[0].ends = "2027-01-10", "2027-01-19"
        assert (seasons.values_of(club, None)["starts"], seasons.values_of(club, None)["ends"]) == ("2027-01-20", "2027-01-29")
    for wrong in ({"title": " "}, {"starts": "x"}, {"ends": "2020-01-01"}, {"least": "-1"}, {"least": "999"}, {"counts": "luck"}):
        assert boss.submit("/c/jakarta/seasons", **NOW | wrong).status_code == 400

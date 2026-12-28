"""How somebody plays, and the picture of the results."""

import html
import json
import re

from sqlalchemy import select

from mahjongnet import statistics
from mahjongnet.db import SessionLocal
from mahjongnet.models import Entry, Tournament, User
from test_casual import opened, send
from test_play import WIN, event  # noqa: F401  (a fixture)
from test_riichi import draw, win


def numbers(name, ruleset=""):
    with SessionLocal() as db:
        return statistics.of(db, db.scalar(select(User).where(User.username == name)), ruleset)


def picture(page):
    found = re.search(r'data-picture="([^"]*)"', page)
    return found and json.loads(html.unescape(found[1]))


def game(b, names, *hands, end=True, **values):
    path = opened(b, names, **values)
    for n, hand in enumerate(hands, 1):
        answer = send(b, path, n, **hand)
        assert answer.status_code == 200, answer.text
    if end:
        b.submit(f"{path}/end", ended="1")
    return path


FOUR = ["@budi", "@sari", "Joko", "Dewi"]


def test_counting(browser):
    b, _ = browser("budi"), browser("sari")
    patterns = {"winner": 0, "discarder": 1, "patterns": {"all-triplets": 1}}
    path = game(b, FOUR, WIN, patterns, {"winner": 1, "discarder": 0, "points": 40}, {"winner": 0, "discarder": None, "points": 100}, {"winner": None})
    s = numbers("budi")
    assert (s.ruleset, s.games, s.hands, s.wins, s.drawn, s.given, s.known) == ("zung-jung", 1, 5, 3, 1, 1, 1)
    assert s.best.value == 100 and s.best.path == path and not s.best.patterns
    assert [key for key, _ in s.patterns] == ["all-triplets"] and s.places == [1, 0, 0, 0]
    dewi, joko, sari = s.others                                      # as many hands: by name
    assert (sari.name, sari.user.username, sari.games, sari.ahead, sari.behind, sari.hands, sari.won, sari.lost) == ("sari", "sari", 1, 1, 0, 5, 2, 1)
    assert (dewi.name, joko.name, joko.user, joko.won, joko.lost) == ("Dewi", "Joko", None, 0, 0)
    other = numbers("sari")
    budi = other.others[0]
    assert (other.hands, other.wins, other.given, budi.name, budi.won, budi.lost) == (5, 1, 2, "budi", 1, 2)
    game(b, ["@budi", "@sari", "Joko", "Rina"], WIN)                 # the same guest, and another
    assert [(o.name, o.games) for o in numbers("budi").others] == [("Joko", 2), ("sari", 2), ("Dewi", 1), ("Rina", 1)]


def test_only_finished_games_and_what_counts(browser):
    b, _ = browser("budi"), browser("sari")
    path = game(b, FOUR, WIN, end=False)
    assert numbers("budi").hands == 0 and "They&#39;re made from" in b.get("/u/budi/statistics").text
    b.submit(f"{path}/end", ended="1")
    assert numbers("budi").hands == 1
    b.submit(f"{path}/end")                                          # they play on, so it isn't over any more
    assert numbers("budi").hands == 0
    send(b, path, 2, winner=None)
    b.submit(f"{path}/end", ended="1")
    assert numbers("budi").hands == 2                                # and not what was known before


def test_changed_players(browser):
    b, _ = browser("budi"), browser("sari")
    path = game(b, FOUR, WIN, end=False)
    b.submit(f"{path}/seats", seat0="Rina", seat1="@sari", seat2="Joko", seat3="Dewi")
    assert send(b, path, 2, **WIN).status_code == 200
    b.submit(f"{path}/end", ended="1")
    assert numbers("budi").hands == 1 and sum(numbers("budi").places) == 0 and "Rina" not in [o.name for o in numbers("budi").others]
    assert numbers("sari").hands == 2 and numbers("sari").given == 2


def test_riichi(browser):
    b, _ = browser("budi"), browser("sari")
    simple = {"patterns": {"all-simples": 1, "dora": 2}, "fu": 30}
    first = {"winner": 2, "discarder": 1, "riichi": [0], "more": True, **simple}
    again = {"winner": 0, "discarder": 1, "riichi": [], **simple}
    game(b, FOUR, first, again, draw([0], [0]), {"winner": None, "chombo": 0}, win(3, 0), ruleset="riichi")
    s = numbers("budi")
    assert (s.ruleset, s.hands, s.wins, s.given, s.declared, s.declared_won) == ("riichi", 3, 1, 1, 2, 1)                 # two wins on one tile, and a chombo
    assert dict(s.patterns) == {"riichi": 1, "all-simples": 1}       # no dora
    assert (numbers("sari").hands, numbers("sari").given) == (3, 1)
    page = b.get("/u/budi/statistics").text
    assert "Declared riichi" in page and "67%" in page and "50% of these won" in page


def test_tournaments(event):  # noqa: F811
    boss = event.boss
    event.browser("sari")
    with SessionLocal() as db:
        t = db.get(Tournament, 1)
        seat = next(s for s in t.rounds[0].seats if s.table == 1 and s.seat == 0)
        db.get(Entry, seat.entry_id).user_id = db.scalar(select(User.id).where(User.username == "sari"))
        db.commit()
    boss.post(f"{event.path}/round/1/table/1/hands", json={"id": "phone-hand-1", **WIN}, headers={"X-MahjongNet": "1"})
    assert picture(boss.get(event.path).text) is None                # it can still change
    boss.submit(f"{event.path}/round/1/close", sure="1")
    found = picture(boss.get(event.path).text)
    assert found["headline"] == "After round 1 of 3" and found["title"] == "Piala Jakarta" and len(found["rows"]) == 8 and found["rows"][0][0] == 1
    assert numbers("sari").hands == 0
    boss.submit(f"{event.path}/finish", done="1")
    assert picture(boss.get(event.path).text)["headline"] == "Final results"
    s = numbers("sari")
    assert (s.games, s.hands, s.wins, s.places) == (1, 1, 1, [1, 0, 0, 0]) and s.best.path.endswith("/table/1") and len(s.others) == 3


def test_pages(browser):
    b, _ = browser("budi"), browser("sari")
    game(b, FOUR, WIN)
    game(b, FOUR, win(1, 0), win(1, 0), ruleset="riichi")
    guest = browser()
    assert "/u/budi/statistics" in guest.get("/u/budi").text
    page = guest.get("/u/budi/statistics").text                      # anyone can see it
    assert "Riichi" in page and 'aria-current="page"' in page and numbers("budi").ruleset == "riichi"
    assert ">100%<" in guest.get("/u/budi/statistics?ruleset=zung-jung").text and guest.get("/u/budi/statistics?ruleset=x").status_code == 200
    assert guest.get("/u/nobody/statistics").status_code == 404
    guest.submit("/language", code="id", back="/")
    assert "Statistik" in guest.get("/u/budi/statistics").text


def test_the_picture_of_a_game(browser):
    b, _ = browser("budi"), browser("sari")
    path = game(b, ["@budi", "@sari", '<b>"Joko"', "Dewi"], WIN, end=False)
    assert picture(b.get(path).text) is None and "share.js" not in b.get(path).text
    b.submit(f"{path}/end", ended="1")
    page = b.get(path).text
    found = picture(page)
    assert "share.js" in page and found["headline"] == "Final scores" and found["rows"][0] == [1, "budi", "+210"] and found["more"] == ""
    assert '<b>"Joko"' in [row[1] for row in found["rows"]] and "<b>" not in page


def test_long_lists_are_cut():
    from mahjongnet.web import sharing
    rows = [(n, f"P{n}", "0") for n in range(1, 31)]
    assert len(sharing._picture("T", [], "H", rows[:11], None)["rows"]) == 11
    long = sharing._picture("T", [], "H", rows, None)
    assert len(long["rows"]) == 10 and long["more"] == "and 20 more"

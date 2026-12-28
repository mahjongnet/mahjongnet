"""Players who put themselves on the list, copying a tournament, and deleting a club."""

import re
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta

import pytest
from sqlalchemy import select

from conftest import PASSWORD
from mahjongnet import ratelimit, tournaments
from mahjongnet.db import SessionLocal
from mahjongnet.models import Entry, Tournament, User
from test_web import RULES, a_club, a_tournament

SOON = (date.today() + timedelta(days=3)).isoformat()


def people(tid=1):
    with SessionLocal() as db:
        return {e.name: e.kind for e in db.scalars(select(Entry).where(Entry.tournament_id == tid).order_by(Entry.number))}


@pytest.fixture
def boss(browser):
    b = browser("budi")
    a_club(b)
    return b


def test_with_an_account(boss, browser):
    path = a_tournament(boss, 3, signup="accounts", places="4", date=SOON)
    guest = browser()
    page = guest.get(path).text
    assert "Create an account" in page and "Sign-up is open" in page and 'action="%s/sign-up"' % path not in page
    assert guest.submit(f"{path}/sign-up", name="Me").status_code == 403
    r = guest.submit("/register", username="sari", password=PASSWORD, next=path)
    assert r.headers["location"] == path                             # back to where they were
    wei = browser("wei")
    assert "Places left: 1 of 4" in guest.get(path).text
    guest.submit(f"{path}/sign-up", name="Sari")
    assert guest.submit(f"{path}/sign-up", name="Sari again").status_code == 409
    assert "All places are taken" in wei.get(path).text
    wei.submit(f"{path}/sign-up", name="Wei")
    assert "number 1 on the waiting list" in wei.get(path).text
    assert people() == {"Player 1": "player", "Player 2": "player", "Player 3": "player", "Sari": "player", "Wei": "waiting"}
    assert "Piala Jakarta" in guest.get("/u/sari").text and "Piala Jakarta" not in guest.get("/u/wei").text
    guest.submit(f"{path}/cancel")
    assert people()["Wei"] == "player" and "Sari" not in people()
    assert guest.submit(f"{path}/cancel").status_code == 409


def test_without_an_account(boss, browser):
    path, guest = a_tournament(boss, 0, signup="anyone", date=SOON), browser()
    guest.submit(f"{path}/sign-up", name="  Sari   S. ")
    assert guest.submit(f"{path}/sign-up", name="sari s.").status_code == 409                        # tapped twice
    assert guest.submit(f"{path}/sign-up", name=" ").status_code == 400
    assert guest.submit(f"{path}/sign-up", name="Wei").status_code == 303                            # a friend, on the same phone
    assert people() == {"Sari S.": "player", "Wei": "player"}


def test_when_its_closed(boss, browser):
    old = (date.today() - timedelta(days=5)).isoformat()
    for n, values in enumerate(({"date": SOON}, {"signup": "anyone", "date": old}), 1):
        path = a_tournament(boss, 0, **values)
        assert "Sign up to play" not in browser().get(path).text
        assert browser().submit(f"{path}/sign-up", name="Me").status_code == 403
    path = a_tournament(boss, 4, signup="anyone", date=SOON)
    boss.submit(f"{path}/sign-up", name="Budi")
    boss.submit(f"{path}/round/1/draw", seating="random")
    assert browser().submit(f"{path}/sign-up", name="Late").status_code == 403                       # it mustn't undo the draw
    assert boss.submit(f"{path}/cancel").status_code == 409 and boss.get(f"{path}/round/1").status_code == 200


def test_the_waiting_list(boss, browser):
    path, guest = a_tournament(boss, 4, signup="anyone", places="4", date=SOON), browser()
    for name in "ABC":
        guest.submit(f"{path}/sign-up", name=name)
    ids = {}
    with SessionLocal() as db:
        ids = {e.name: e.id for e in db.scalars(select(Entry))}
    boss.submit(f"{path}/players/{ids['Player 1']}", action="remove")
    assert (people()["A"], people()["B"]) == ("player", "waiting")
    boss.submit(f"{path}/players/{ids['Player 2']}", name="Player 2", kind="withdrawn")
    assert (people()["B"], people()["C"]) == ("player", "waiting")
    boss.submit(f"{path}/players/{ids['B']}", name="B", kind="waiting")
    assert people()["B"] == "waiting"                                # the organizer's word counts
    with SessionLocal() as db:
        t = db.get(Tournament, 1)
        assert not {"B", "C"} & {s.player.name for s in tournaments.leaderboard(t)}
    boss.submit(f"{path}/settings", **RULES | {"signup": "anyone", "places": "5", "date": SOON})
    assert (people()["B"], people()["C"]) == ("player", "player")
    boss.submit(f"{path}/round/1/draw", seating="random")
    assert boss.get(f"{path}/round/1").status_code == 200


def test_many_at_once(boss):
    a_tournament(boss, 0, signup="anyone", places="8", date=SOON)

    def join(n):
        with SessionLocal() as db:
            tournaments.sign_up(db, db.get(Tournament, 1), None, f"P{n}")
    with ThreadPoolExecutor(12) as pool:
        list(pool.map(join, range(40)))
    kinds = list(people().values())
    assert kinds == ["player"] * 8 + ["waiting"] * 32


def test_too_many_in_a_row(boss, browser):
    path, guest = a_tournament(boss, 0, signup="anyone", date=SOON), browser()
    for _ in range(ratelimit.joining_address.limit):
        ratelimit.joining_address.count("testclient")
    assert guest.submit(f"{path}/sign-up", name="Me").status_code == 429


def test_details(boss, browser):
    path = a_tournament(boss, 0, time="19:00", about="Rp 50.000\n<b>Bring</b> tiles")
    page = browser().get(path).text
    assert "19:00" in page and "Rp 50.000\n&lt;b&gt;Bring" in page
    for wrong in ({"time": "25:00"}, {"time": "soon"}, {"places": "3"}, {"signup": "x"}, {"date": "9999-12-31"}):
        assert boss.submit("/c/jakarta/new", **RULES | wrong).status_code == 400


def test_another_like_it(boss, browser):
    old = date.today() - timedelta(days=9)
    path = a_tournament(boss, 5, date=old.isoformat(), ranking="raw", time="19:00")
    with SessionLocal() as db:
        first, second = db.scalars(select(Entry).order_by(Entry.number)).all()[:2]
        first.user_id = db.scalar(select(User.id))
        db.commit()
    boss.submit(f"{path}/players/{second.id}", name="Player 2", kind="withdrawn")
    form = boss.get("/c/jakarta/new?copy=1").text
    then = date.fromisoformat(re.search(r'name="date" value="([^"]+)"', form)[1])
    assert date.today() < then <= date.today() + timedelta(days=7) and then.weekday() == old.weekday()
    assert re.search(r'value="raw" checked', form) and 'value="19:00"' in form and "same players as Piala Jakarta" in form
    assert boss.submit("/c/jakarta/new", **RULES | {"copy": "1", "players": "1", "name": ""}).text.count('name="copy" value="1"') == 1
    boss.submit("/c/jakarta/new", **RULES | {"copy": "1", "players": "1", "name": "Next"})
    assert list(people(2)) == ["Player 1", "Player 3", "Player 4", "Player 5"]
    boss.submit("/c/jakarta/new", **RULES | {"copy": "1", "name": "Empty"})
    assert people(3) == {} and len(people(1)) == 5
    other = browser("sari")                                          # somebody else's tournament can't be copied
    other.submit("/new-club", title="Bandung", name="bandung")
    assert "same players" not in other.get("/c/bandung/new?copy=1").text
    other.submit("/c/bandung/new", **RULES | {"copy": "1", "players": "1"})
    assert people(4) == {}


def test_deleting_a_club(boss, browser):
    path = a_tournament(boss, 0)
    assert "Delete the club" not in boss.get("/c/jakarta/settings").text
    assert boss.submit("/c/jakarta/delete", sure="1").status_code == 400
    boss.submit(f"{path}/delete", sure="1")
    assert boss.submit("/c/jakarta/delete").status_code == 400
    assert browser("sari").submit("/c/jakarta/delete", sure="1").status_code == 403
    assert boss.submit("/c/jakarta/delete", sure="1").headers["location"] == "/"
    assert boss.get("/c/jakarta").status_code == 404
    assert boss.submit("/new-club", title="Again", name="jakarta").status_code == 400

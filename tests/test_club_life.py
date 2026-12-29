"""A club's calendar, its statistics and the hall of fame."""

import re
from datetime import date, timedelta

import pytest
from sqlalchemy import select

from mahjongnet import club_statistics, nights, records
from mahjongnet.db import SessionLocal
from mahjongnet.models import CasualGame, CasualHand, Club, GameNight, Role, Tournament

from test_casual import opened, send
from test_play import WIN, event  # noqa: F401  (a fixture)
from test_statistics import FOUR, game
from test_web import a_club, a_tournament

NIGHT = {"title": "Malam Jumat; seru", "date": (date.today() + timedelta(days=5)).isoformat(), "time": "19:00", "until": "01:00", "place": "Glodok, lt. 2", "about": "Bawa camilan"}
BIG = {"winner": 0, "discarder": 1, "patterns": {"big-three-dragons": 1}}


@pytest.fixture
def boss(browser):
    browser("admin1")
    b = browser("budi")
    a_club(b)
    return b


def a_night(b, **values):
    return b.submit("/c/jakarta/events/new", **NIGHT | values).headers["location"]


def test_calendar(boss, browser):
    path, t = a_night(boss), a_tournament(boss)
    guest = browser()
    page = guest.get(f"/c/jakarta/calendar?month={NIGHT['date'][:7]}").text
    assert path in page and f'href="#day-{int(NIGHT["date"][8:])}"' in page and "New game night" not in page
    with SessionLocal() as db:
        month = db.scalar(select(Tournament)).date[:7]
    assert t in guest.get(f"/c/jakarta/calendar?month={month}").text and path in guest.get("/c/jakarta").text and path in boss.get("/").text and path not in guest.get("/").text
    assert "Nothing is planned" in guest.get("/c/jakarta/calendar?month=2001-02").text
    for strange in ("", "x", "2027-13", "9999-01", "0000-00"):
        assert guest.get(f"/c/jakarta/calendar?month={strange}").status_code == 200
    assert guest.get("/c/jakarta/events/99").status_code == 404
    assert (nights.moved(date(2027, 1, 1), -1), nights.moved(date(2026, 12, 1), 1)) == ("2026-12", "2027-01")


def test_only_organizers_plan(boss, browser):
    path, sari = a_night(boss), browser("sari")
    for b, status in ((sari, 403), (browser(), 303)):
        assert b.submit("/c/jakarta/events/new", **NIGHT).status_code == status
        for action in ("edit", "cancel", "delete"):
            assert b.submit(f"{path}/{action}", **NIGHT).status_code == status
    for wrong in ({"title": " "}, {"date": "x"}, {"time": "25:00"}, {"time": ""}):
        assert boss.submit("/c/jakarta/events/new", **NIGHT | wrong).status_code == 400
    boss.submit(f"{path}/edit", **NIGHT | {"title": "Lain"})
    assert "<h1>Lain</h1>" in boss.get(path).text
    later = (date.today() + timedelta(days=12)).isoformat()
    assert f'value="{later}"' in boss.get(f"/c/jakarta/events/new?copy={path.rsplit('/', 1)[1]}").text
    boss.submit(f"{path}/delete")
    assert boss.get(path).status_code == 404


def test_coming(boss, browser):
    path, sari, rina = a_night(boss), browser("sari"), browser("rina")
    assert "I&#39;m coming" in sari.get(path).text or "I'm coming" in sari.get(path).text
    for _ in range(2):
        sari.submit(f"{path}/coming", come="yes")
    assert "(1)" in browser().get(path).text
    for b, sees in ((sari, True), (boss, True), (rina, False), (browser(), False)):          # who is where is not for everybody
        assert ('href="/u/sari"' in b.get(path).text.split("<h2>")[1]) == sees
    assert browser().submit(f"{path}/coming", come="yes").headers["location"].startswith("/login")
    sari.submit(f"{path}/coming", come="no")
    assert "(0)" in sari.get(path).text
    boss.submit(f"{path}/cancel", off="yes")
    assert sari.submit(f"{path}/coming", come="yes").status_code == 400 and "This is cancelled." in sari.get(path).text and path not in sari.get("/c/jakarta").text
    boss.submit(f"{path}/cancel", off="no")
    boss.submit(f"{path}/edit", **NIGHT | {"date": "2020-01-01"})
    assert sari.submit(f"{path}/coming", come="yes").status_code == 400


def test_calendar_files(boss, browser):
    path, t = a_night(boss), a_tournament(boss)
    answer = browser().get(f"{path}/calendar.ics")
    assert answer.headers["content-type"].startswith("text/calendar")
    text, day = answer.text.replace("\r\n ", ""), NIGHT["date"].replace("-", "")
    after = (date.today() + timedelta(days=6)).strftime("%Y%m%d")
    assert f"DTSTART:{day}T190000\r\nDTEND:{after}T010000" in text and "SUMMARY:Malam Jumat\\; seru" in text and "LOCATION:Glodok\\, lt. 2" in text
    assert all(len(line.encode()) <= 75 for line in answer.text.split("\r\n")) and path in text
    assert "BEGIN:VEVENT" in browser().get(f"{t}/calendar.ics").text
    boss.submit(f"{path}/edit", **NIGHT | {"time": "", "until": ""})
    assert f"DTSTART;VALUE=DATE:{day}" in browser().get(f"{path}/calendar.ics").text


def test_deleting_the_club(boss):
    boss.submit(f"{a_night(boss)}/coming", come="yes")
    boss.submit("/c/jakarta/delete", sure="1")
    with SessionLocal() as db:
        assert db.scalar(select(Club)) is None and db.scalar(select(GameNight)) is None


# ---- statistics

def test_club_statistics(boss, browser):
    browser("sari")
    assert "There are none yet." in boss.get("/c/jakarta/statistics").text
    game(boss, FOUR, BIG, WIN, {"winner": None}, club="jakarta")
    game(boss, FOUR, WIN, club="-")                                       # not the club's
    with SessionLocal() as db:
        club = db.scalar(select(Club))
        found = club_statistics.of(db, club)
        assert (found.tables, found.hands, found.players, found.tournaments, found.new) == (1, 3, 4, 0, 1)
        assert len(found.months) == 12 and found.months[-1][2] == sum(found.weekdays) == 1 and found.patterns[0] == ("big-three-dragons", 1)
        assert {(r.name, r.hands) for r in found.regulars} == {("budi", 3), ("sari", 3), ("Joko", 3), ("Dewi", 3)}
        db.scalar(select(Role)).since = None
        assert club_statistics.of(db, club).new == 0
    assert "Big Three Dragons" in browser().get("/c/jakarta/statistics").text
    boss.submit("/c/jakarta/people", username="sari", role="member")
    assert "new in 30 days" in boss.get("/c/jakarta/statistics").text and "new in 30 days" not in browser().get("/c/jakarta/statistics").text


# ---- the hall of fame

def hall(club=False):
    with SessionLocal() as db:
        found = records.of(db, db.scalar(select(Club)) if club else None)
        return {r.kind: (r.value, [who.name for who in r.who]) for r in found.records}, found


def test_hall_of_fame(boss, browser):
    browser("sari")
    assert "There are no records yet." in browser().get("/hall-of-fame").text
    behind = {"winner": 1, "discarder": 0, "points": 60}
    game(boss, FOUR, behind, {"winner": None}, BIG, BIG, BIG, club="jakarta")
    game(boss, FOUR, {"winner": 1, "discarder": None, "patterns": {"big-three-dragons": 1}}, club="-")               # as high, but later
    found, whole = hall()
    assert found["hand"] == (130, ["budi"]) and found["streak"] == (3, ["budi"]) and found["wins"] == (3, ["budi"]) and found["drawn"] == (1, ["sari"])
    assert found["comeback"][1] == ["budi"] and found["comeback"][0] > 0 and "marathon" not in found and "champion" not in found
    assert [(one.pattern, one.count) for one in whole.rare] == [("big-three-dragons", 4)]
    assert "drawn" not in hall(club=True)[0]
    page = browser().get("/hall-of-fame").text
    assert 'href="/u/budi"' in page and "3 hands won in a row" in page and "/hall-of-fame" in browser().get("/leaderboard").text
    assert browser().get("/c/jakarta/hall-of-fame?ruleset=nonsense").status_code == 200


def test_champions(event):  # noqa: F811
    event.boss.post(f"{event.table()}/hands", json={"id": "phone-hand-1", **WIN}, headers={"X-MahjongNet": "1"})
    event.boss.submit(f"{event.path}/round/1/close", sure="1")
    assert hall()[0] == {}
    event.boss.submit(f"{event.path}/finish", done="1")
    found, whole = hall(club=True)
    assert found["champion"][0] == 1 and next(r for r in whole.records if r.kind == "champion").path == event.path


def test_breaking_a_record(boss, browser):
    browser("sari")
    path = opened(boss, FOUR, club="jakarta")
    send(boss, path, 1, **BIG)
    assert "New record" not in browser().get(path).text              # there was none to break
    boss.submit(f"{path}/end", ended="1")
    path = opened(boss, FOUR, club="jakarta")
    send(boss, path, 1, **BIG)
    assert "data-party" in browser().get(path).text and "New record" not in browser().get(path).text          # as high isn't higher
    send(boss, path, 2, winner=2, discarder=1, points=320)
    page = browser().get(path).text
    assert re.search(r"New record: the highest hand ever in Klub Jakarta!", page)
    with SessionLocal() as db:
        assert db.scalars(select(CasualHand)).all() and db.scalars(select(CasualGame)).all()

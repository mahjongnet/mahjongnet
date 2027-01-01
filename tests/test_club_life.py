"""A club's calendar, its statistics and the hall of fame."""

import re
from datetime import date, datetime, timedelta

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


def test_the_front_page_shows_what_is_next(boss, browser):
    """Only two things. The rest is in the calendar."""
    today, sari = date.today(), browser("sari")
    assert "Nothing is planned yet." in boss.get("/").text and "/calendar" in boss.get("/").text
    later, t = a_night(boss, date=(today + timedelta(days=20)).isoformat()), a_tournament(boss, date=(today + timedelta(days=9)).isoformat())
    first, off = a_night(boss, date=today.isoformat()), a_night(boss, date=(today + timedelta(days=1)).isoformat())
    boss.submit(f"{off}/cancel", off="yes")
    a_night(boss, date=(today - timedelta(days=1)).isoformat(), until="20:00")
    listed = lambda b: re.findall(r'<li><a href="(/c/jakarta/events/\d+|/tournament/\d+)"', b.get("/").text)
    assert listed(boss) == [first, t]
    assert "Coming tournaments" not in boss.get("/").text and listed(sari) == [t] and listed(browser()) == [t]          # without a club: any tournament
    boss.submit(f"{t}/settings", date=today.isoformat())
    month = f"{today + timedelta(days=20):%Y-%m}"
    assert later in boss.get(f"/calendar?month={month}").text and later in sari.get(f"/calendar?month={month}").text and "All clubs" not in sari.get("/calendar").text
    assert "All clubs" in boss.get("/calendar").text and browser().get("/calendar?whose=mine").status_code == 200


def test_a_night_ends_by_itself(boss, monkeypatch):
    """After four hours, if it doesn't say when. By the clock of whoever looks."""
    clock = [datetime.now()]
    monkeypatch.setattr(nights.zones, "now", lambda: clock[0])
    monkeypatch.setattr(nights.zones, "today", lambda: clock[0].date())
    today = date.today()
    at = lambda days, time: datetime.fromisoformat(f"{today + timedelta(days=days)}T{time}")
    for time, until, last, gone in (("20:00", "", at(0, "23:59"), at(1, "00:00")), ("19:00", "01:00", at(1, "00:59"), at(1, "01:00")), ("19:00", "20:30", at(0, "20:29"), at(0, "20:30")),
                                    ("", "", at(0, "23:59"), at(1, "00:00"))):
        path = a_night(boss, date=today.isoformat(), time=time, until=until)
        clock[0] = last
        assert all(path in boss.get(page).text for page in ("/", "/c/jakarta")) and "coming" in boss.get(path).text
        clock[0] = gone
        assert not any(path in boss.get(page).text for page in ("/", "/c/jakarta")) and path in boss.get(f"/c/jakarta/calendar?month={today:%Y-%m}").text
        assert f'action="{path}/coming"' not in boss.get(path).text
        boss.submit(f"{path}/delete")


# ---- game nights that repeat

def dates():
    with SessionLocal() as db:
        return [n.date for n in db.scalars(select(GameNight).order_by(GameNight.date))]


def test_repeating_every_week(boss):
    path, first = a_night(boss, every="week"), date.fromisoformat(NIGHT["date"])
    made = dates()
    assert made == [(first + timedelta(days=7 * n)).isoformat() for n in range(len(made))] and len(made) == 10
    assert "Every week" in boss.get(path).text and "Same again a week later" not in boss.get(path).text
    second, third = (f"/c/jakarta/events/{n}" for n in (2, 3))
    boss.submit(f"{second}/edit", **NIGHT | {"date": made[1], "place": "Kemang", "after": "1"})
    boss.submit(f"{third}/delete")
    with SessionLocal() as db:
        nights.extend_all(db)                                        # nothing new, and what was deleted stays so
        assert {n.id: n.place for n in db.scalars(select(GameNight))} == {1: NIGHT["place"]} | {n: "Kemang" for n in range(2, 11) if n != 3}
        assert {n.date for n in db.scalars(select(GameNight))} == set(made) - {made[2]}
    boss.submit(f"{path}/coming", come="yes")
    boss.submit("/c/jakarta/events/5/coming", come="yes")
    boss.submit(f"{second}/stop")
    assert dates() == made[:2] and "One person had said they were coming to a later one." in boss.get(second).text
    with SessionLocal() as db:
        nights.extend_all(db)
    assert dates() == made[:2]


def test_repeating_until(boss):
    first = date.fromisoformat(NIGHT["date"])
    a_night(boss, every="two-weeks", ends=(first + timedelta(days=30)).isoformat())
    assert len(dates()) == 3
    for wrong in ({"ends": NIGHT["date"]}, {"date": "2020-01-01"}):
        assert boss.submit("/c/jakarta/events/new", **NIGHT | {"every": "week"} | wrong).status_code == 400
    assert len(dates()) == 3


@pytest.mark.parametrize("first, then", [("2027-01-01", ["2027-02-05", "2027-03-05", "2027-04-02"]), ("2027-01-29", ["2027-02-26", "2027-03-26", "2027-04-30", "2027-05-28"]),
                                         ("2027-01-31", ["2027-02-28", "2027-03-28", "2027-04-25", "2027-05-30"])])
def test_the_same_weekday_each_month(first, then):
    from mahjongnet.models import NightSeries
    on = date.fromisoformat(first)
    series, found = NightSeries(every="month", nth=(on.day - 1) // 7 + 1), []
    for _ in then:
        on = nights._next(series, on)
        found.append(on.isoformat())
    assert found == then


# ---- clubs that invite each other

def two_clubs(boss, browser):
    """Budi runs jakarta and sari runs bogor, where rina is a member."""
    from mahjongnet.models import User
    sari, rina = browser("sari"), browser("rina")
    with SessionLocal() as db:
        db.scalar(select(User).where(User.username == "sari")).can_start_clubs = True
        db.commit()
    assert sari.submit("/new-club", title="Klub Bogor", name="bogor").status_code == 303
    sari.submit("/c/bogor/people", username="rina", role="member")
    return sari, rina


def test_inviting_a_club(boss, browser):
    sari, rina = two_clubs(boss, browser)
    assert 'value="bogor"' in boss.get("/c/jakarta/events/new").text and 'value="jakarta"' not in boss.get("/c/jakarta/events/new").text
    for wrong in ("nope", "jakarta"):
        assert boss.submit("/c/jakarta/events/new", **NIGHT, invited=wrong).status_code == 400
    path = a_night(boss, invited="bogor")
    month = f"/c/bogor/calendar?month={NIGHT['date'][:7]}"
    form = f'action="{path}/answer"'
    assert "without an answer yet: Klub Bogor" in boss.get(path).text and "Klub Bogor" not in browser().get(path).text                       # nobody else knows before they accept
    assert path not in rina.get(month).text and path not in rina.get("/").text and "invitation to a" not in rina.get("/c/bogor").text
    assert "1 invitation to a game night" in sari.get("/").text and form in sari.get("/c/bogor").text and form in sari.get(path).text and form not in boss.get(path).text
    for b in (boss, rina):
        assert b.submit(f"{path}/answer", guest="bogor", yes="1").status_code == 403
    assert sari.submit(f"{path}/answer", guest="nope", yes="1").status_code == 404

    rina.submit(f"{path}/coming", come="yes")
    rina.submit(f"{path}/coming", come="no")
    assert sari.submit(f"{path}/answer", guest="bogor", yes="1").headers["location"] == path
    for page in (month, "/c/bogor", "/", f"/calendar?month={NIGHT['date'][:7]}"):
        assert path in rina.get(page).text, page
    assert "Hosted by Klub Jakarta" in rina.get(month).text and "Hosted by" not in boss.get(f"/c/jakarta/calendar?month={NIGHT['date'][:7]}").text
    assert "Klub Jakarta with Klub Bogor" in boss.get("/").text and "invitation to" not in sari.get("/").text
    boss.submit(f"{path}/coming", come="yes")
    assert 'href="/u/budi"' in rina.get(path).text.split("<h2>")[1] and 'href="/c/bogor"' in browser().get(path).text
    assert sari.submit(f"{path}/edit", **NIGHT).status_code == sari.submit(f"{path}/cancel", off="yes").status_code == 403                # the host stays in charge

    boss.submit(f"{path}/edit", **NIGHT | {"title": "Lain"}, invited="bogor")
    assert path in rina.get(month).text                              # still accepted
    assert sari.submit(f"{path}/answer", guest="bogor").headers["location"] == "/c/bogor"
    assert path not in rina.get(month).text and sari.submit(f"{path}/answer", guest="bogor", yes="1").status_code == 409
    boss.submit(f"{path}/edit", **NIGHT, invited="bogor")
    boss.submit(f"{path}/edit", **NIGHT)
    assert form not in sari.get("/c/bogor").text and sari.submit(f"{path}/answer", guest="bogor", yes="1").status_code == 409
    boss.submit(f"{path}/edit", **NIGHT, invited="bogor")
    sari.submit("/c/bogor/delete", sure="1")
    assert boss.get(path).status_code == 200 and "Klub Bogor" not in boss.get(path).text


def test_inviting_ones_own_other_club(boss):
    boss.submit("/new-club", title="Klub Bogor", name="bogor")
    path = a_night(boss, invited="bogor")
    assert path in boss.get("/c/bogor").text and "Accept" not in boss.get("/c/bogor").text


def test_inviting_to_all_that_repeat(boss, browser):
    sari, rina = two_clubs(boss, browser)
    path = a_night(boss, every="week", invited="bogor")
    made = len(dates())

    def shared():
        with SessionLocal() as db:
            found = [g.accepted for n in db.scalars(select(GameNight).order_by(GameNight.date)) for g in n.guests]
            return len(found), sum(found)
    assert shared() == (made, 0) and sari.get("/c/bogor").text.count("/answer") == 1
    sari.submit(f"{path}/answer", guest="bogor", yes="1")
    assert shared() == (made, made)
    with SessionLocal() as db:                                       # those that are made later are theirs, too
        last = db.scalars(select(GameNight).order_by(GameNight.date.desc())).first()
        last.series.last_date = (date.fromisoformat(last.date) - timedelta(days=7)).isoformat()
        db.delete(last)
        db.flush()
        nights.extend_all(db)
    assert shared() == (made, made)
    boss.submit("/c/jakarta/events/3/edit", **NIGHT | {"date": dates()[2]})                                     # just this one without them
    assert shared() == (made - 1, made - 1)
    boss.submit("/c/jakarta/events/2/edit", **NIGHT | {"date": dates()[1]}, invited="bogor", after="1")
    assert shared() == (made, made - 1) and sari.get("/c/bogor").text.count("/answer") == 1
    sari.submit("/c/jakarta/events/3/answer", guest="bogor", yes="1")
    assert shared() == (made, made)
    sari.submit("/c/jakarta/events/2/answer", guest="bogor")
    assert shared() == (0, 0)
    with SessionLocal() as db:
        assert db.scalar(select(GameNight)).series.guests == {}
    boss.submit(f"{path}/stop")
    assert len(dates()) == 1


def test_tables_of_a_game_night(boss, browser):
    sari, rina = two_clubs(boss, browser)
    cafe = boss.submit("/venues/new", name="Kopi Naga", country="Indonesia", province="DKI", city="Jakarta").headers["location"]
    later, off, now = a_night(boss), a_night(boss, date=date.today().isoformat(), time="", until=""), a_night(boss, date=date.today().isoformat(), time="", until="", place="", venue=cafe.rsplit("/", 1)[1], invited="bogor")
    boss.submit(f"{off}/cancel", off="yes")
    number = lambda path: path.rsplit("/", 1)[1]
    new = lambda path: f"/play/new?night={number(path)}"
    seats = {f"seat{n}": name for n, name in enumerate(FOUR)}
    for path in (later, off):
        assert new(path) not in boss.get(path).text and boss.get(new(path)).status_code == boss.submit("/play/new", **seats, night=number(path)).status_code == 400
    assert new(now) in boss.get("/play/new").text and new(now) not in rina.get("/play/new").text            # not yet: bogor hasn't answered
    sari.submit(f"{now}/answer", guest="bogor", yes="1")
    rina.submit(f"{now}/coming", come="yes")
    assert new(now) in rina.get("/play/new").text and new(now) in rina.get(now).text
    page = rina.get(new(now)).text
    assert "This table is for:" in page and "Which club is it for?" not in page and 'name="venue"' not in page
    again = rina.submit("/play/new", seat0="@rina", night=number(now))
    assert again.status_code == 400 and f'name="night" value="{number(now)}"' in again.text

    path = rina.submit("/play/new", **seats, night=number(now)).headers["location"]
    send(rina, path, 1, **WIN)
    with SessionLocal() as db:
        game = db.scalar(select(CasualGame))
        assert game.club.name == "jakarta" and game.venue.name == "Kopi Naga" and game.night.path == now
    assert path in browser().get(now).text and now in browser().get(path).text and browser().get(f"/api/v1/games/{path.rsplit('/', 1)[1]}").json()["event"]["url"].endswith(now)
    rina.submit(f"{path}/club", club="+", other="bogor")
    rina.submit(f"{path}/club", club="bogor")
    assert path in browser().get(now).text                           # it can count for the other club instead
    rina.submit(f"{path}/club", club="-")
    assert path not in browser().get(now).text                       # but it isn't the evening's without one of them
    path = rina.submit("/play/new", **seats, night=number(now)).headers["location"]
    boss.submit(f"{path}/club/take-out", club="jakarta")
    assert path not in browser().get(now).text
    path = rina.submit("/play/new", **seats, night=number(now)).headers["location"]
    boss.submit(f"{now}/delete")
    assert browser().get(path).status_code == 200 and now not in browser().get(path).text

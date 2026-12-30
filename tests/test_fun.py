"""Celebrations, the score graph, the hand collection, achievements and rivals."""

import html
import re
from datetime import datetime, timedelta

import pytest
from sqlalchemy import select

from mahjongnet import achievements, grand, pace, statistics, timetable
from mahjongnet.db import SessionLocal
from mahjongnet.models import CasualHand, Round, Tournament, User, utcnow

from test_casual import opened, send
from test_play import WIN, event  # noqa: F401  (a fixture)
from test_riichi import win
from test_statistics import FOUR, game
from test_web import a_club, a_tournament

BIG = {"winner": 0, "discarder": 1, "patterns": {"big-three-dragons": 1}}
NONE = {"winner": None}


def achieved(name):
    with SessionLocal() as db:
        return {a.kind.key: a for a in achievements.of(db, db.scalar(select(User).where(User.username == name)))}


def test_big_hands():
    def big(ruleset, value=0, **patterns):
        return grand.big(ruleset, {"winner": 0, "patterns": {key.replace("_", "-"): 1 for key in patterns}}, value)
    assert big("zung-jung", 130, big_three_dragons=1, value_honor=1) == "big-three-dragons" and big("zung-jung", 45, mixed_one_suit=1) is None
    assert big("zung-jung", 200) == "" and grand.big("zung-jung", NONE, 0) is None
    assert big("mcr", 88, thirteen_orphans=1) == "thirteen-orphans" and big("orama-108", 22, four_jokers=1, joker_triplet=1) is None
    assert big("riichi", 32000, all_green=1) == "all-green" and big("riichi", 8000, riichi=1) is None
    assert grand.big("riichi", {"winner": 0, "han": 13, "fu": 30}, 32000) == ""


def test_celebrating(browser):
    b, _, guest = browser("budi"), browser("sari"), browser()
    path = opened(b, FOUR)
    send(b, path, 1, **WIN)
    assert "data-party" not in guest.get(path).text
    send(b, path, 2, **BIG)
    page = guest.get(path).text
    assert "data-party" in page and '<p class="shout">Big Three Dragons</p>' in page and '<p class="winner">budi</p>' in page
    with SessionLocal() as db:                                       # it isn't news for long
        for hand in db.scalars(select(CasualHand)):
            hand.created_at -= timedelta(minutes=5)
        db.commit()
    assert "data-party" not in guest.get(path).text


def test_celebrating_in_a_tournament(event):  # noqa: F811
    event.boss.post(f"{event.path}/round/1/table/1/hands", json={"id": "phone-hand-1", **BIG}, headers={"X-MahjongNet": "1"})
    guest = event.browser()
    for page in ("/screen", "/round/1", "/round/1/table/1"):
        assert guest.get(event.path + page).text.count("data-party") == 1
    assert "data-party" not in guest.get(f"{event.path}/round/1/table/2").text


def test_graph():
    names, seats = {n: f"P{n}" for n in range(1, 6)}, [1, 2, 3, 4]
    assert grand.graph(names, [(seats, [30, -10, -10, -10])]) is None
    found = grand.graph(names, [(seats, [30, -10, -10, -10]), ([5, 2, 3, 4], [-6, 2, 2, 2])])
    assert {line.name: line.values for line in found.lines} == {"P1": [0, 30, 30], "P2": [0, -10, -8], "P3": [0, -10, -8], "P4": [0, -10, -8], "P5": [0, 0, -6]}
    labels = sorted(line.label for line in found.lines)
    assert all(b - a >= grand.APART - .01 for a, b in zip(labels, labels[1:])) and labels[-1] <= grand.HEIGHT - grand.BOTTOM + .01
    assert [value for value, _ in found.marks] == [-20, 0, 20, 40]
    flat = grand.graph({1: "A"}, [([1], [0]), ([1], [0])])
    assert flat.lines[0].values == [0, 0, 0]


@pytest.mark.parametrize("ruleset, shown", [("zung-jung", "+"), ("riichi", "25,000")])
def test_graph_on_pages(browser, ruleset, shown):
    b, _ = browser("budi"), browser("sari")
    hand = WIN if ruleset == "zung-jung" else win(0, 1)
    path = game(b, FOUR, hand, end=False, ruleset=ruleset)
    assert 'class="graph"' not in b.get(path).text
    send(b, path, 2, **hand)
    page = b.get(path).text
    assert page.count("<polyline") == 4 and shown in re.search(r'data-values="([^"]*)"', page)[1]


def test_collection(browser):
    b, _ = browser("budi"), browser("sari")
    assert "of 44 patterns collected" in b.get("/u/budi/collection").text
    path = game(b, FOUR, BIG, BIG, {"winner": 1, "discarder": 0, "patterns": {"all-triplets": 1}}, WIN)
    with SessionLocal() as db:
        ruleset, rulesets, found = statistics.collection(db, db.scalar(select(User).where(User.username == "budi")))
    assert (ruleset, rulesets, set(found)) == ("zung-jung", ["zung-jung"], {"big-three-dragons"}) and (found["big-three-dragons"].count, found["big-three-dragons"].path) == (2, path)
    page = browser().get("/u/budi/collection").text
    assert "×2" in page and "New!" in page and page.count("Not yet") == 43
    assert "joker" not in b.get("/u/budi/collection?ruleset=orama-108").text.lower()
    assert b.get("/u/nobody/collection").status_code == 404


def test_achievements(browser):
    b, _ = browser("budi"), browser("sari")
    page = b.get("/u/budi/achievements").text
    assert "of 16 achieved" in page and 'class="badges"' not in b.get("/u/budi").text
    behind = {"winner": 1, "discarder": 0, "points": 60}
    game(b, FOUR, behind, NONE, NONE, NONE, BIG, {**BIG, "discarder": 2}, {**BIG, "discarder": 3}, {"winner": 0, "discarder": None, "points": 20})
    budi, sari, all_kinds = achieved("budi"), achieved("sari"), len(achievements.KINDS)
    assert {key for key, a in budi.items() if a.level} == {"wins", "firsts", "big", "streak", "comeback", "drawn", "everyone"}
    assert (budi["wins"].count, budi["hands"].count, budi["big"].count, budi["streak"].count, budi["people"].count, budi["marathon"].count) == (4, 8, 3, 1, 3, 8)
    assert budi["big"].level == 2 and budi["wins"].next == 10 and len(budi) == all_kinds
    assert {key for key, a in sari.items() if a.level} == {"wins"}
    page = browser().get("/u/budi").text
    assert 'class="badges"' in page and page.count('class="medal ') == 7


def test_quiet_achievements(browser):
    b, _ = browser("budi"), browser("sari")
    game(b, FOUR, *[{"winner": 1, "discarder": 2, "points": 20}] * 8)
    assert achieved("budi")["safe"].level == achieved("budi")["sport"].level == 1 and achieved("sari")["sport"].level == 0
    assert achieved("sari")["streak"].count == 2


def test_champion(event):  # noqa: F811
    from mahjongnet.models import Entry, Seat
    event.browser("sari")
    with SessionLocal() as db:
        seat = db.scalar(select(Seat).where(Seat.table == 1, Seat.seat == 0))
        db.get(Entry, seat.entry_id).user_id = db.scalar(select(User.id).where(User.username == "sari"))
        db.commit()
    event.boss.post(f"{event.path}/round/1/table/1/hands", json={"id": "phone-hand-1", **WIN}, headers={"X-MahjongNet": "1"})
    event.boss.submit(f"{event.path}/round/1/close", sure="1")
    event.boss.submit(f"{event.path}/finish", done="1")
    champion = achieved("sari")["champion"]
    assert (champion.count, champion.level, champion.path) == (1, 1, event.path)


def test_rivals(browser):
    b, sari = browser("budi"), browser("sari")
    game(b, FOUR, WIN, WIN, {"winner": 1, "discarder": 2, "points": 40})
    game(b, FOUR, {"winner": 1, "discarder": 0, "points": 60})
    with SessionLocal() as db:
        budi = db.scalar(select(User).where(User.username == "budi"))
        pair = statistics.against(db, budi, "sari")
        assert (pair.games, pair.hands, pair.me.ahead, pair.other.ahead, pair.me.wins, pair.other.wins, pair.me.took, pair.other.took) == (2, 4, 1, 1, 2, 2, 2, 1)
        assert pair.last[0][2] > 0 > pair.last[1][2] and pair.other.best.value == 60
        joko = next(o for o in statistics.of(db, budi).others if o.name == "Joko")
        assert joko.token.startswith("~") and statistics.against(db, budi, joko.token).name == "Joko"
        assert statistics.against(db, budi, "budi") is None and statistics.against(db, budi, "~nobody") is None
    page = browser().get("/u/budi/against/sari").text
    assert "It&#39;s a tie!" in page and "sari has discarded budi&#39;s winning tile 2 times!" in page
    assert f"/u/budi/against/{joko.token}" in b.get("/u/budi/statistics").text and "Joko" in b.get(f"/u/budi/against/{joko.token}").text
    assert "/u/sari/against/budi" in sari.get("/u/budi").text and "/against/" not in browser().get("/u/budi").text
    browser("rina")
    assert "finished a game together yet" in b.get("/u/budi/against/rina").text and b.get("/u/budi/against/nobody").status_code == 404


# ---- texts for WhatsApp

def text_of(page):
    return html.unescape(re.search(r'data-text="([^"]*)"', page)[1])


def test_text_of_a_tournament(browser):
    browser("admin1")
    boss = browser("budi")
    a_club(boss)
    path = a_tournament(boss, 9)
    text = text_of(browser().get(path).text)
    assert text.startswith("*") and "🀄 Zung Jung" in text and text.endswith(path) and "📅" in text
    boss.submit(f"{path}/round/1/draw", seating="random")
    assert "data-text" not in boss.get(f"{path}/round/1").text         # nobody knows the seats yet
    boss.submit(f"{path}/round/1/start")
    assert text_of(boss.get(path).text) == ""
    text = text_of(boss.get(f"{path}/round/1").text)
    assert "*Table 1*\nEast: " in text and "Sitting out: " in text and text.endswith(f"{path}/round/1")
    boss.post(f"{path}/round/1/table/1/hands", json={"id": "phone-hand-1", **WIN}, headers={"X-MahjongNet": "1"})
    boss.submit(f"{path}/round/1/close", sure="1")
    assert "East: " not in text_of(boss.get(f"{path}/round/1").text) and ": +210" in text_of(boss.get(f"{path}/round/1").text)
    text = text_of(boss.get(path).text)
    assert "🥇 " in text and "After round 1" in text and 'href="https://wa.me/?text=%2A' in boss.get(path).text


def test_text_of_a_game(browser):
    b, _ = browser("budi"), browser("sari")
    path = game(b, FOUR, WIN)
    text = text_of(b.get(path).text)
    assert "🥇 budi: +210" in text and text.splitlines()[0].startswith("*") and text.endswith(path)
    assert 'id="post"' not in b.get(game(b, FOUR, WIN, end=False)).text


# ---- the award ceremony

def test_ceremony(event):  # noqa: F811
    screen = lambda: event.browser().get(f"{event.path}/screen").text  # noqa: E731
    assert "data-ceremony=" not in screen()
    event.boss.post(f"{event.table()}/hands", json={"id": "phone-hand-1", **WIN}, headers={"X-MahjongNet": "1"})
    event.boss.submit(f"{event.path}/round/1/close", sure="1")
    assert "data-ceremony=" not in screen()                          # there are more rounds to come
    event.boss.submit(f"{event.path}/finish", done="1")
    page = screen()
    assert "data-recent" in page and page.index('data-rank="2"') < page.index('data-rank="1"') and "First place" in page
    with SessionLocal() as db:
        db.scalar(select(Tournament)).finished_at -= timedelta(days=2)
        db.commit()
    assert "data-recent" not in screen() and "data-ceremony=" in screen()


# ---- which tables are late

def played(event, at, **tables):
    """Hands of tables, by the minutes after the round began. `at`: how long ago that was."""
    now = utcnow()
    with SessionLocal() as db:
        r = db.scalar(select(Round))
        r.started_at = now - timedelta(minutes=at)
        for table, minutes in tables.items():
            for n, minute in enumerate(minutes):
                event.boss.post(f"{event.table(table[1:])}/hands", json={"id": f"phone-{table}-{n}xx", **WIN}, headers={"X-MahjongNet": "1"})
        db.commit()
        db.expire_all()
        for game_table in r.game_tables:
            for hand, minute in zip(game_table.hands, tables.get(f"t{game_table.number}", ())):
                hand.created_at = r.started_at + timedelta(minutes=minute)
        db.commit()
    return now


def test_pace(event):  # noqa: F811
    with SessionLocal() as db:
        assert pace.of(db.scalar(select(Round))).ends_at is None
    now = played(event, 40, t1=[8, 16, 24, 32, 40], t2=[8, 16])
    with SessionLocal() as db:
        found = pace.of(db.scalar(select(Round)), now)
        assert found.late == {2: ["no new hand for 24 minutes"]}      # 5 and 2 hands: 1.5 behind the middle
        assert timedelta(minutes=39) < found.ends_at - now < timedelta(minutes=41)
        assert pace.of(db.scalar(select(Round)), now + timedelta(minutes=30)).ends_at > found.ends_at
    page = event.boss.get(f"{event.path}/round/1").text
    assert "Tables to look at" in page and "Likely to end at about" in page
    page = event.browser().get(f"{event.path}/round/1").text
    assert "Tables to look at" not in page and "Likely to end at about" in page


def test_pace_against_the_clock(event):  # noqa: F811
    now = played(event, 40, t1=[8, 16, 24, 32, 40], t2=[20, 40])
    with SessionLocal() as db:
        r = db.scalar(select(Round))
        assert r.clock_left and pace.of(r, now).ends_at               # nobody started it
        r.clock_left = 600
        assert pace.of(r, now).ends_at is None and not pace.of(r, now).late                  # it's paused
        r.clock_left, r.clock_ends = None, now + timedelta(minutes=20)
        found = pace.of(r, now)
        assert list(found.late) == [2] and "probably no time for the last" in found.late[2][-1]
        assert found.ends_at - now <= timedelta(minutes=34)


def test_about():
    assert pace.about(datetime(2026, 12, 29, 9, 58)).strftime("%H:%M") == "10:00" and pace.about(datetime(2026, 12, 29, 9, 52, 20)).strftime("%H:%M") == "09:50"


# ---- the timetable

PLAN = {"start": "09:00", "until": "", "minutes": "60", "pause": "10", "after": "2", "lunch": "45", "closing": "15", "offset": "-420"}


def times(table):
    return [(row.kind, timetable.shown(row.start), timetable.shown(row.end)) for row in table.rows]


def test_timetable(browser):
    browser("admin1")
    boss = browser("budi")
    a_club(boss)
    path = a_tournament(boss, 10)
    assert "Timetable</h2>" not in boss.get(path).text and "2 tables, 2 people sit out" in " ".join(boss.get(f"{path}/timetable").text.split())
    assert boss.submit(f"{path}/timetable", **PLAN).status_code == 303
    with SessionLocal() as db:
        t = db.scalar(select(Tournament))
        t.rounds_planned, t.date = 4, (datetime.fromisoformat(t.date) + timedelta(days=2)).date().isoformat()       # today it would depend on the hour
        db.commit()
        midnight = datetime.fromisoformat(t.date) - timedelta(hours=7)                       # in UTC, for Jakarta
        at = lambda hour, minute=0: midnight + timedelta(hours=hour, minutes=minute)  # noqa: E731
        table = timetable.of(t, at(8))
        assert times(table) == [("round", "09:00", "10:00"), ("round", "10:10", "11:10"), ("lunch", "11:10", "11:55"), ("round", "11:55", "12:55"),
                                ("round", "13:05", "14:05"), ("closing", "14:05", "14:20")] and (table.late, table.over) == (0, 0)
        assert timetable.of(t, at(9, 20)).late == 20 and timetable.of(t, at(100)).late == 0  # on another day it says nothing
        t.rounds.append(Round(number=1, seating="random", started_at=at(9, 15), closed_at=at(10, 25)))
        table = timetable.of(t, at(10, 26))
        assert table.late == 25 and times(table)[1] == ("round", "10:35", "11:35") and table.rows[0].state == "done" and table.next.number == 2
        t.rounds.append(Round(number=2, seating="random", started_at=at(10, 5), closed_at=at(11, 0)))
        table = timetable.of(t, at(11, 1))
        assert table.late == 0 and times(table)[2:4] == [("lunch", "11:00", "11:55"), ("round", "11:55", "12:55")]            # nobody has to be back early
        t.rounds.append(Round(number=3, seating="random", started_at=at(12), clock_ends=at(13, 30)))
        table = timetable.of(t, at(12, 30))
        assert table.rows[3].state == "now" and times(table)[3:] == [("round", "12:00", "13:30"), ("round", "13:40", "14:40"), ("closing", "14:40", "14:55")] and table.late == 35
        t.plan = {**t.plan, "offset": None}
        assert timetable.of(t, at(12, 30)).late == 0
    page = browser().get(path).text
    assert "Timetable</h2>" in page and "09:00" in page and browser().get(f"{path}/timetable").status_code in (302, 303, 403)
    assert "10:10 Round 2" in text_of(page)
    boss.submit(f"{path}/timetable", remove="1")
    assert "Timetable</h2>" not in boss.get(path).text


def test_timetable_that_does_not_fit(browser):
    browser("admin1")
    boss = browser("budi")
    a_club(boss)
    path = a_tournament(boss, 8)
    boss.submit(f"{path}/timetable", **PLAN | {"until": "13:30"})
    with SessionLocal() as db:
        t = db.scalar(select(Tournament))
        t.rounds_planned = 4
        db.commit()
        assert timetable.of(t, datetime(2020, 1, 1)).over == 50 and timetable.fits(t) == (3, 45)
    assert "It would fit with 3 rounds, or with 45 minutes for each." in boss.get(f"{path}/timetable").text
    for wrong in ({"start": "9"}, {"minutes": "2"}, {"pause": "x"}, {"until": "25:00"}):
        assert boss.submit(f"{path}/timetable", **PLAN | wrong).status_code == 400

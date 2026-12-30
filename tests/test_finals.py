"""The semifinal and the final after a tournament's rounds."""

import pytest
from sqlalchemy import select

from mahjongnet import rankings, timetable, tournaments
from mahjongnet.db import SessionLocal
from mahjongnet.models import Entry, Round, Seat, Tournament

from test_web import a_club, a_tournament


class Cup:
    """Its scores are written straight into the database: how hands add up is tested elsewhere."""

    def __init__(self, browser, n=12, **values):
        self.boss, self.browser = browser("budi"), browser
        a_club(self.boss)
        self.path = a_tournament(self.boss, n, **{"rounds_planned": "1", "ranking": "raw", "finals": "final"} | values)

    def draw(self, n):
        return self.boss.submit(f"{self.path}/round/{n}/draw", seating="random")

    def play(self, n, points, close=True):
        """`points`: of each entry's number."""
        assert self.draw(n).status_code == 303
        self.boss.submit(f"{self.path}/round/{n}/start")
        with SessionLocal() as db:
            for seat in db.scalars(select(Seat).join(Round).where(Round.number == n)):
                seat.points = points.get(seat.entry.number, 0)
            db.commit()
        if close:
            self.boss.submit(f"{self.path}/round/{n}/close", sure="1")

    def at(self, n):
        with SessionLocal() as db:
            r = db.scalar(select(Round).where(Round.number == n))
            return r.stage, [sorted(seat.entry.number for seat in table) for table in r.tables]

    def board(self):
        with SessionLocal() as db:
            return [(s.rank, s.player.number, s.points) for s in tournaments.leaderboard(db.scalar(select(Tournament)))]


FIRST = {n: 130 - 10 * n for n in range(1, 13)}                      # 1 has 120, 2 has 110, and so on


@pytest.mark.parametrize("carry, top", [("zero", [(1, 4, 50), (2, 1, 0), (3, 2, 0), (4, 3, -50)]), ("half", [(1, 4, 95), (2, 1, 60), (3, 2, 55), (4, 3, 0)]),
                                        ("all", [(1, 4, 140), (2, 1, 120), (3, 2, 110), (4, 3, 50)])])
def test_final(browser, carry, top):
    cup = Cup(browser, carry=carry)
    cup.play(1, FIRST)
    page = browser().get(cup.path).text
    assert page.count('class="cut"') == 1 and "goes to the final" in page
    cup.play(2, {4: 50, 3: -50}, close=False)
    assert cup.at(2) == ("final", [[1, 2, 3, 4]])
    assert "Final is being played" in browser().get(cup.path).text and 'class="cut"' not in browser().get(cup.path).text
    cup.boss.submit(f"{cup.path}/round/2/close", sure="1")
    assert cup.board()[:4] == top and [n for _, n, _ in cup.board()[4:]] == list(range(5, 13)) and [r for r, _, _ in cup.board()[4:]] == list(range(5, 13))
    assert cup.draw(3).status_code == 400
    cup.boss.submit(f"{cup.path}/finish", done="1")
    with SessionLocal() as db:                                       # the leaderboard of all tournaments counts every point
        t = db.scalar(select(Tournament))
        assert {name: points for _, _, name, _, points, *_ in rankings._of_tournament(t)}["Player 1"] == 120
        assert [who[0].player.number for _, who in tournaments.podium(t, tournaments.leaderboard(t))] == [top[2][1], top[1][1], 4]
    for page in ("", "/round/2", "/screen", "/changes", "/print", "/print/results", "/settings", "/results.xlsx"):
        assert cup.boss.get(cup.path + page).status_code == 200


def test_semifinal(browser):
    cup = Cup(browser, finals="semifinal")
    cup.play(1, FIRST)
    cup.play(2, {1: 5, 4: 10, 5: 30, 8: 20, 2: 1, 3: 2, 6: -3, 7: 0}, close=False)
    assert cup.at(2) == ("semifinal", [[1, 4, 5, 8], [2, 3, 6, 7]])
    assert "best two at each table" in browser().get(f"{cup.path}/round/2").text
    assert [n for _, n, _ in cup.board()] == [5, 8, 4, 1, 3, 2, 7, 6, 9, 10, 11, 12]
    cup.boss.submit(f"{cup.path}/round/2/close", sure="1")
    with SessionLocal() as db:
        t = db.scalar(select(Tournament))
        assert not tournaments.podium(t, tournaments.leaderboard(t))                         # not before the final
    cup.play(3, {2: 40, 3: 30, 5: -30, 8: -40})
    assert cup.at(3) == ("final", [[2, 3, 5, 8]])
    assert [n for _, n, _ in cup.board()] == [2, 3, 5, 8, 4, 1, 7, 6, 9, 10, 11, 12]


def test_somebody_leaves(browser):
    cup = Cup(browser)
    cup.play(1, FIRST)
    cup.draw(2)
    with SessionLocal() as db:
        number = db.scalar(select(Entry.id).where(Entry.number == 2))
    cup.boss.submit(f"{cup.path}/players/{number}", name="Player 2", kind="withdrawn")
    cup.draw(2)
    assert cup.at(2) == ("final", [[1, 3, 4, 5]])


def test_equals(browser):
    cup = Cup(browser, rounds_planned="2")
    cup.play(1, {1: 90, 2: 80, 3: 70, 4: 30, 5: 50, 6: 10})
    cup.play(2, {4: 30, 5: 10, 6: 50})                               # 4, 5 and 6 all have 60
    cup.draw(3)
    names = cup.at(3)[1][0]
    assert names[:3] == [1, 2, 3] and names[3] in (5, 6) and "chance decided" in cup.boss.get(f"{cup.path}/round/3").text


def test_settings(browser):
    cup = Cup(browser, 4, finals="semifinal")
    cup.play(1, FIRST)
    assert cup.draw(2).status_code == 400                            # only four players
    assert cup.boss.submit(f"{cup.path}/settings", finals="cup").status_code == 400
    assert cup.boss.submit(f"{cup.path}/settings", finals="final", carry="half").status_code == 303
    assert "Rounds, then a final for the best 4" in browser().get(f"{cup.path}/changes").text
    assert cup.draw(2).status_code == 303
    for changed in ({"finals": "none"}, {"rounds_planned": "2"}, {"carry": "all"}):
        assert cup.boss.submit(f"{cup.path}/settings", **changed).status_code == 400
    assert cup.boss.submit(f"{cup.path}/settings", place="Menteng").status_code == 303


def test_timetable(browser):
    cup = Cup(browser, finals="semifinal")
    cup.boss.submit(f"{cup.path}/timetable", start="09:00", minutes="60", pause="10", after="0", lunch="0", closing="15", until="", offset="0")
    with SessionLocal() as db:
        t = db.scalar(select(Tournament))
        assert [(row.kind, row.stage) for row in timetable.of(t).rows] == [("round", ""), ("round", "semifinal"), ("round", "final"), ("closing", "")]
    page = browser().get(cup.path).text
    assert "Semifinal" in page and page.index("Semifinal</strong>") < page.index("Final</strong>")


def test_best_16(browser):
    cup = Cup(browser, 24, finals="best16", hands="8", minutes="60", final_hands="16", final_minutes="0")
    points = {n: 250 - 10 * n for n in range(1, 25)}
    cup.play(1, points)
    page = cup.boss.get(cup.path).text
    assert page.count('class="cut"') == 1 and "The best 16 on the leaderboard play it." in page and "Rounds before the cutoff" in page
    cup.play(2, points, close=False)
    stage, tables = cup.at(2)
    assert stage == "best16" and sorted(tables) == [[1, 8, 9, 16], [2, 7, 10, 15], [3, 6, 11, 14], [4, 5, 12, 13]]
    with SessionLocal() as db:
        t = db.scalar(select(Tournament))
        assert [(r.hands, r.minutes, r.clock_left) for r in t.rounds] == [(8, 60, t.rounds[0].clock_left), (16, None, None)] and t.all_rounds == 4
    assert "0 of 16" in cup.boss.get(f"{cup.path}/round/2").text
    cup.boss.submit(f"{cup.path}/round/2/close", sure="1")
    cup.play(3, points)
    stage, tables = cup.at(3)
    assert stage == "semifinal" and sorted(n for table in tables for n in table) == list(range(1, 9)) and all((1 in table) != (2 in table) for table in tables)
    assert not any({1, 8} <= set(table) or {4, 5} <= set(table) for table in tables)         # they've just met
    cup.play(4, points)
    assert cup.at(4)[0] == "final" and 1 in cup.at(4)[1][0] and 2 in cup.at(4)[1][0]
    assert [n for _, n, _ in cup.board()][:2] == [1, 2] and [n for _, n, _ in cup.board()][16:] == list(range(17, 25))
    for page in ("", "/screen", "/changes", "/print", "/print/sheets?round=2", "/settings"):
        assert cup.boss.get(cup.path + page).status_code == 200


def test_cutoff_needs_enough_players(browser):
    cup = Cup(browser, 12, finals="best16")
    assert "there are only 12" in cup.boss.get(cup.path).text
    cup.play(1, FIRST)
    assert cup.draw(2).status_code == 400
    assert cup.boss.submit(f"{cup.path}/settings", finals="best8").status_code == 400
    assert cup.boss.submit(f"{cup.path}/settings", final_hands="65").status_code == 400
    assert cup.boss.submit(f"{cup.path}/settings", finals="semifinal", final_hands="4").status_code == 303


def test_timetable_after_the_cut(browser):
    cup = Cup(browser, 24, finals="best16", final_minutes="90")
    cup.boss.submit(f"{cup.path}/timetable", start="09:00", minutes="60", pause="10", after="0", lunch="0", closing="0", until="13:00", offset="0")
    with SessionLocal() as db:
        t = db.scalar(select(Tournament))
        assert [row.end - row.start for row in timetable.of(t).rows] == [60, 90, 90, 90]
        assert timetable.fits(t)[1] == 0                             # shorter rounds before the cut aren't enough


def test_plan_on_the_page(browser):
    cup = Cup(browser, 16, finals="none", rounds_planned="5")
    cup.draw(1)
    assert "nobody meets the same opponent twice" in cup.boss.get(f"{cup.path}/round/1").text
    for n in range(1, 6):
        cup.play(n, FIRST) if n > 1 else (cup.boss.submit(f"{cup.path}/round/1/start"), cup.boss.submit(f"{cup.path}/round/1/close", sure="1"))
    with SessionLocal() as db:
        t = db.scalar(select(Tournament))
        assert len(t.started) == 5 and not any(tournaments.meeting_again(t, r) for r in t.started)

"""Tournaments where the best two at each table go on, and the second chance of the others."""

import pytest
from sqlalchemy import select

from mahjongnet import seating, tournaments
from mahjongnet.db import SessionLocal
from mahjongnet.models import Entry, Round, Tournament

from test_finals import Cup

PAGES = ("", "/settings", "/screen", "/changes", "/print", "/print/results", "/print/tables?round={n}", "/print/names?round={n}", "/round/{n}", "/results.xlsx", "/timetable")
BETTER = {n: 500 - 10 * n for n in range(1, 100)}                    # 1 is the best player, 2 the next, and so on


def look(cup, n):
    """What a round looks like: its stage, the knockout's players, the second chance's, and who sits out."""
    with SessionLocal() as db:
        r = db.scalar(select(Round).where(Round.number == n))
        tables = [[seat.entry.number for seat in table] for table in r.tables]
        return r.stage, tables[:r.main_tables], tables[r.main_tables:], [seat.entry.number for seat in r.sitting_out]


def entry(number):
    with SessionLocal() as db:
        return db.scalar(select(Entry.id).where(Entry.number == number))


def second():
    with SessionLocal() as db:
        return [(s.rank, s.player.number, s.points) for s in tournaments.second_board(db.scalar(select(Tournament)))]


def people(tables):
    return sorted(n for table in tables for n in table)


def test_sizes():
    assert [seating.knockout(n) for n in (4, 8, 12, 16, 32, 5, 7, 9, 13)] == [[4], [8, 4], [12, 8, 4], [16, 8, 4], [32, 16, 8, 4], [5, 4], [7, 4], [9, 4], [13, 8, 4]]
    for n in range(4, 401):
        sizes = seating.knockout(n)
        assert sizes[-1] == 4 and sizes == sorted(set(sizes), reverse=True) and not any(size % 4 for size in sizes[1:])


def test_knockout(browser):
    cup = Cup(browser, 16, finals="knockout")
    assert "Knockout" in browser().get(cup.path).text
    cup.play(1, BETTER)
    stage, first, side, out = look(cup, 1)
    assert (stage, len(first), side, out) == ("", 4, [], [])
    on = sorted(n for table in first for n in sorted(table)[:2])
    page = browser().get(cup.path).text
    assert page.count('class="cut"') == 1 and "goes on" in page and [n for _, n, _ in cup.board()[:8]] == sorted(min(t) for t in first) + sorted(sorted(t)[1] for t in first)
    assert not second() and "Second chance</h2>" not in page

    cup.play(2, BETTER, close=False)
    stage, main, side, out = look(cup, 2)
    assert (stage, people(main), out) == ("semifinal", on, []) and people(side) == sorted({*range(1, 17)} - {*on})
    assert all(sum(n in {min(t) for t in first} for n in table) == 2 for table in main)                  # winners are spread
    assert [n for _, n, _ in second()] == people(side) and "Second chance</h2>" in browser().get(cup.path).text
    for path in PAGES:
        assert cup.boss.get(cup.path + path.format(n=2)).status_code == 200, path
    assert "Second chance" in browser().get(f"{cup.path}/round/2/table/3").text and "Second chance" not in browser().get(f"{cup.path}/round/2/table/1").text
    cup.boss.submit(f"{cup.path}/round/2/close", sure="1")

    best = sorted(n for table in main for n in sorted(table)[:2])
    cup.play(3, {best[3]: 40, best[0]: 30, best[1]: 10, best[2]: -80} | {n: 5 for n in range(1, 17) if n not in best})
    stage, final, side, out = look(cup, 3)
    assert (stage, people(final), len(side), out) == ("final", best, 3, [])
    assert [(r, n, p) for r, n, p in cup.board()[:4]] == [(1, best[3], 40), (2, best[0], 30), (3, best[1], 10), (4, best[2], -80)]
    assert {n for _, n, _ in cup.board()[4:8]} == {*on} - {*best} and len({n for _, n, _ in second()}) == 12
    assert dict((n, p) for _, n, p in second())[min({*range(1, 17)} - {*on})] == BETTER[min({*range(1, 17)} - {*on})] + 5
    assert cup.draw(4).status_code == 400
    with SessionLocal() as db:
        t = db.scalar(select(Tournament))
        assert [who[0].player.number for _, who in tournaments.podium(t, tournaments.leaderboard(t))] == [best[1], best[0], best[3]]
    cup.boss.submit(f"{cup.path}/finish", done="1")
    found = browser().get(f"/api/v1{cup.path.replace('tournament', 'tournaments')}").json()
    assert [r["knockout_tables"] for r in found["rounds"]] == [4, 2, 1] and len(found["second_chance_leaderboard"]) == 12 and found["rounds_planned"] == 3


def test_a_second_place_with_few_points(browser):
    """It goes on, even if somebody who came third elsewhere has more."""
    cup = Cup(browser, 8, finals="knockout", second_chance="no")
    assert cup.draw(1).status_code == 303
    a, b = look(cup, 1)[1]
    cup.play(1, {})
    # The tables are drawn again by play(), so the scores are written for those.
    a, b = look(cup, 1)[1]
    with SessionLocal() as db:
        points = dict(zip(a + b, (90, 80, 70, -240, 10, 0, -4, -6)))
        for seat in db.scalar(select(Round)).seats:
            seat.points = points[seat.entry.number]
        db.commit()
    assert [n for _, n, _ in cup.board()] == [a[0], b[0], a[1], b[1], a[2], b[2], b[3], a[3]]
    cup.play(2, {})
    assert look(cup, 2) == ("final", look(cup, 2)[1], [], []) and people(look(cup, 2)[1]) == sorted([*a[:2], *b[:2]]) and not second()


@pytest.mark.parametrize("n", [5, 6, 7, 9, 10, 11, 13, 15, 18, 23])
def test_odd_numbers(browser, n):
    cup = Cup(browser, n, finals="knockout")
    for number, size in enumerate(sizes := seating.knockout(n), 1):
        cup.play(number, BETTER)
        stage, main, side, out = look(cup, number)
        assert len(people(main)) + (len(out) if number == 1 else 0) == size and len(people(main) + people(side) + out) == n
        assert stage == {len(sizes): "final", len(sizes) - 1: "semifinal"}.get(number, "")
        if number == 1:
            assert not side and ("Go on without playing" in browser().get(f"{cup.path}/round/1").text) == bool(out)
            free = out
        elif number == 2:
            assert {*free} <= {*people(main)}
    assert cup.boss.get(cup.path).status_code == 200 and cup.board()[0][1] == min(people(main))


def test_substitutes_do_not_go_on(browser):
    cup = Cup(browser, 8, finals="knockout")
    cup.boss.submit(f"{cup.path}/players/{entry(1)}", name="Player 1", kind="substitute")
    cup.play(1, BETTER)
    stage, main, _, out = look(cup, 1)
    assert stage == "semifinal" and len(main) == 2 and not out
    cup.play(2, BETTER)
    _, final, side, out = look(cup, 2)
    where = next(table for table in main if 1 in table)
    assert people(final) == sorted(sorted(set(where) - {1})[:2] + sorted(next(t for t in main if t != where))[:2])
    assert len(side) == 1 and 1 in side[0] and not out


def test_somebody_leaves(browser):
    cup = Cup(browser, 8, finals="knockout", second_chance="yes")
    cup.play(1, BETTER)
    cup.draw(2)
    table = sorted(next(t for t in look(cup, 1)[1] if 1 in t))
    cup.boss.submit(f"{cup.path}/players/{entry(1)}", name="Player 1", kind="withdrawn")
    cup.draw(2)
    _, final, side, out = look(cup, 2)
    assert {*table[1:3]} <= {*people(final)} and not side and len(out) == 3
    with SessionLocal() as db:
        r = db.scalar(select(Round).where(Round.number == 2))
        one, other = next(s.id for s in r.seats if s.table), r.sitting_out[0].id
    assert cup.boss.submit(f"{cup.path}/round/2/swap", one=one, other=other).status_code == 400


def test_equals(browser):
    cup = Cup(browser, 8, finals="knockout")
    cup.play(1, {n: 0 for n in range(1, 9)})
    first = cup.board()
    assert first == cup.board()                                      # chance decides once
    cup.draw(2)
    page = cup.boss.get(f"{cup.path}/round/2").text
    assert "chance decided" in page and people(look(cup, 2)[1]) == sorted(n for _, n, _ in first[:4])
    cup.draw(2)
    assert people(look(cup, 2)[1]) == sorted(n for _, n, _ in first[:4])


def test_settings(browser):
    cup = Cup(browser, 8, finals="none")
    cup.draw(1)
    assert "drawn again" in cup.boss.get(cup.boss.submit(f"{cup.path}/settings", **{"finals": "knockout"}, name="Cup", date="2027-01-09", rounds_planned="4", hands="8", ranking="raw").headers["location"]).text
    with SessionLocal() as db:
        assert not db.scalar(select(Round))
    cup.play(1, BETTER)
    for finals in ("none", "final"):
        assert cup.boss.submit(f"{cup.path}/settings", finals=finals).status_code == 400
    assert cup.boss.submit(f"{cup.path}/settings", rounds_planned="1", second_chance="no", place="Menteng").status_code == 303
    cup.boss.submit(f"{cup.path}/round/2/draw", seating="ladder")
    assert look(cup, 2)[2:] == ([], [])


@pytest.mark.parametrize("rules", [{"ruleset": "mcr", "ranking": "table-points"}, {"ruleset": "riichi", "ranking": "uma", "uma": "15-5"}, {"ruleset": "orama-108", "ranking": "raw", "ties": "wins"}, {"ranking": "square-root"}])
@pytest.mark.parametrize("how", ["score", "balanced"])
def test_rulesets(browser, rules, how):
    cup = Cup(browser, 16, finals="knockout", seating=how, **rules)
    for n in range(1, 4):
        cup.play(n, BETTER)
        cup.boss.submit(f"{cup.path}/round/{n + 1}/draw", seating=how)
        for path in ("", "/screen", f"/round/{n}"):
            assert browser().get(cup.path + path).status_code == 200
    assert cup.board()[0][1] == 1
    places = second()
    assert len(places) == 12 and [p for _, _, p in places] == sorted((p for _, _, p in places), reverse=True)


def test_penalties_stay_where_they_were_given(browser):
    cup = Cup(browser, 8, finals="knockout")
    cup.play(1, BETTER)
    cup.play(2, {}, close=False)
    _, final, side, _ = look(cup, 2)
    assert cup.boss.submit(f"{cup.path}/penalties", round="2", entry=str(entry(side[0][0])), points="7", off="raw", reason="Late").status_code in (302, 303)
    assert dict((n, p) for _, n, p in second())[side[0][0]] == -7 and {n: p for _, n, p in cup.board()}[side[0][0]] == BETTER[side[0][0]]


def test_sizes_of_an_orama_knockout():
    for n in range(128, 257):
        if n // 4 + n % 4 <= 64:
            assert seating.knockout(n, True) == [n, 64, 32, 16, 8, 4]
    assert seating.knockout(260, True)[1:] == seating.knockout(400, True)[1:] == [128, 64, 32, 16, 8, 4]
    assert [seating.knockout(n, True)[1] for n in (127, 100, 66, 16, 12, 8, 5)] == [64, 64, 32, 8, 8, 4, 4] and seating.knockout(4, True) == [4]
    for n in range(5, 401):
        first = seating.knockout(n, True)[1]
        assert n // 4 + n % 4 <= first < n


@pytest.mark.parametrize("n", [128, 130, 132, 144])
def test_orama_knockout(browser, n):
    cup = Cup(browser, n, finals="orama", ruleset="orama-108")
    before = cup.boss.get(cup.path).text
    assert "until there are 64 players" in before and "ORAMA knockout" in before
    points = {number: 1000 - number for number in range(1, n + 1)}
    cup.play(1, points)
    _, tables, side, free = look(cup, 1)
    assert len(tables) == n // 4 and not side and len(free) == n % 4
    winners = {min(table) for table in tables}
    others = sorted({number for table in tables for number in table} - winners)
    on = winners | {*free} | {*others[:64 - len(winners) - len(free)]}
    assert browser().get(cup.path).text.count('class="cut"') == 1 and {number for _, number, _ in cup.board()[:64]} == on
    for number, (size, stage) in enumerate([(64, ""), (32, ""), (16, ""), (8, "semifinal"), (4, "final")], 2):
        cup.play(number, points)
        found, main, side, out = look(cup, number)
        assert (found, people(main)) == (stage, sorted(on)) and len(on) == size and len(people(side) + out) == n - size
        on = {player for table in main for player in sorted(table)[:2]}
    assert cup.board()[0][1] == 1 and cup.draw(7).status_code == 400


def test_kinds_of_knockout(browser):
    cup = Cup(browser, 8, finals="knockout")
    assert cup.boss.submit(f"{cup.path}/settings", finals="orama", name="Cup", date="2027-01-09", rounds_planned="4", hands="8", ranking="raw").status_code == 303
    cup.play(1, BETTER)
    assert cup.boss.submit(f"{cup.path}/settings", finals="knockout").status_code == 400 and cup.boss.submit(f"{cup.path}/settings", place="Menteng").status_code == 303

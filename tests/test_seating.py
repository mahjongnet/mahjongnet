from collections import Counter
from random import Random

import pytest

from mahjongnet import seating
from mahjongnet.seating import Seating, draw, ladder, meeting_again


def everyone(seating):
    return sorted([p for table in seating.tables for p in table] + seating.sitting_out)


@pytest.mark.parametrize("n", [4, 5, 7, 8, 16, 30, 101])
def test_everyone_once(n):
    for ranks in (None, {p: p for p in range(n)}):
        found = draw(range(n), rng=Random(n), ranks=ranks)
        assert everyone(found) == list(range(n))
        assert len(found.sitting_out) == n % 4 and all(len(set(table)) == 4 for table in found.tables)


def test_nobody_meets_again():
    """Where there's room for it: 32 people for 4 rounds."""
    for seed in range(5):
        rng, rounds = Random(seed), []
        for _ in range(4):
            found = draw(range(32), rounds=rounds, rng=rng)
            assert not meeting_again(found, rounds)
            rounds.append(found)


def test_few_players():
    """With one table everybody meets again, and it still works."""
    rounds = [draw(range(4), rng=Random(1))]
    assert len(meeting_again(draw(range(4), rounds=rounds, rng=Random(2)), rounds)) == 6


def test_by_score():
    ranks = {p: p + 1 for p in range(12)}
    found = draw(range(12), ranks=ranks, rng=Random(3))
    assert [sorted(table) for table in found.tables] == [[0, 1, 2, 3], [4, 5, 6, 7], [8, 9, 10, 11]]


def test_equals_are_chance():
    orders = {tuple(sorted(draw(range(8), ranks=dict.fromkeys(range(8), 1), rng=Random(n)).tables[0])) for n in range(20)}
    assert len(orders) > 5


def test_winds_take_turns():
    rounds, rng = [], Random(4)
    for _ in range(4):
        rounds.append(draw(range(4), rounds=rounds, rng=rng))
    assert set(Counter((p, seat) for r in rounds for seat, p in enumerate(r.tables[0])).values()) == {1}


def test_sitting_out_takes_turns():
    for ranks in (None, {p: p for p in range(6)}):
        rounds, rng = [], Random(5)
        for _ in range(3):
            rounds.append(draw(range(6), rounds=rounds, ranks=ranks, rng=rng))
        assert set(Counter(p for r in rounds for p in r.sitting_out).values()) == {1}


def test_substitutes():
    assert not draw(range(6), [90, 91], rng=Random(6)).sitting_out
    assert everyone(draw(range(6), [90, 91, 92], rng=Random(6))) == [0, 1, 2, 3, 4, 5, 90, 91]
    few = draw(range(6), [90], rng=Random(6))                        # not enough to fill the table, so they don't play
    assert everyone(few) == list(range(6)) and len(few.sitting_out) == 2
    assert everyone(draw(range(8), [90], rng=Random(6))) == list(range(8))


def test_a_big_tournament_is_quick():
    from time import perf_counter
    rounds, rng, at = [], Random(7), perf_counter()
    for _ in range(4):
        rounds.append(draw(range(400), rounds=rounds, rng=rng))
        assert not meeting_again(rounds[-1], rounds[:-1])
    assert perf_counter() - at < 10


def test_past_is_read_from_seating():
    past = [Seating([(1, 2, 3, 4)])]
    assert len(meeting_again(Seating([(1, 2, 5, 6)]), past)) == 1


def test_balanced():
    """One of each quarter at every table, and still nobody meets again where there's room."""
    ranks, rng, rounds = {p: p + 1 for p in range(32)}, Random(8), []
    for _ in range(4):
        found = draw(range(32), rounds=rounds, ranks=ranks, rng=rng, balanced=True)
        assert all(sorted(p // 8 for p in table) == [0, 1, 2, 3] for table in found.tables)
        assert not meeting_again(found, rounds)
        rounds.append(found)
    assert everyone(draw(range(7), [90], ranks={p: p for p in range(7)}, rng=rng, balanced=True)) == [0, 1, 2, 3, 4, 5, 6, 90]
    assert len(draw(range(6), ranks={p: p for p in range(6)}, rng=rng, balanced=True).sitting_out) == 2


THREE = [(1, 2, 3, 4), (5, 6, 7, 8), (9, 10, 11, 12)]                # the best at each table first


def climbed(rounds, players, substitutes=()):
    places = ladder(rounds)
    found = draw(players, substitutes, ranks={p: places.get(p, (99, 0)) for p in players}, rng=Random(9))
    return [sorted(table) for table in found.tables], found.sitting_out


def test_ladder():
    assert climbed([THREE], range(1, 13)) == ([[1, 2, 3, 5], [4, 6, 7, 9], [8, 10, 11, 12]], [])
    assert climbed([[(1, 2, 3, 4)]], range(1, 5)) == ([[1, 2, 3, 4]], [])


def test_ladder_with_gaps():
    """When somebody leaves the top table, the second of the next one takes the place. Newcomers start at the bottom."""
    assert climbed([THREE], [2, *range(3, 14)]) == ([[2, 3, 5, 6], [4, 7, 9, 10], [8, 11, 12, 13]], [])
    assert climbed([THREE], range(1, 14))[1] == [13]


def test_ladder_after_sitting_out():
    """They come back to the table they'd earned, and the third there goes down instead."""
    rounds = [THREE, [(1, 2, 3, 4), (6, 7, 8, 9), (10, 11, 12, 13)]]
    assert ladder(rounds)[5] == (0, 2)
    assert climbed(rounds, range(1, 13))[0][0] == [1, 2, 5, 6]


@pytest.mark.parametrize("n", seating._FIRST)
def test_perfect_plans(n):
    """In the plans that are known by heart nobody meets anybody twice."""
    rounds = seating._known(list(range(n)))
    assert len(rounds) == seating.new_opponents(n) and all(sorted(p for table in r.tables for p in table) == list(range(n)) for r in rounds)
    assert not seating.meeting_again_in(rounds)


def _play(n, rounds, change=None, seed=1):
    """`change`: from a round's number to who plays from then on."""
    rng, players, played, plan = Random(seed), list(range(n)), [], []
    for number in range(1, rounds + 1):
        players = (change or {}).get(number, players)
        found, plan = seating.planned(players, [], played, plan, rounds, rng=rng)
        assert sorted([p for table in found.tables for p in table] + found.sitting_out) == sorted(players)
        assert len(plan) >= number and seating._same(plan[number - 1], found)
        played.append(found)
    return played


@pytest.mark.parametrize("n, rounds", [(16, 5), (20, 5), (24, 7), (28, 9), (32, 8), (40, 6)])
def test_only_new_opponents(n, rounds):
    assert not seating.meeting_again_in(_play(n, rounds))


def test_repeats_are_spread():
    played = _play(12, 4)                                            # only one round without any is possible
    met = seating._Past(played).met
    assert max(met.values()) == 2


def test_planned_with_changes():
    everyone = list(range(20))
    swapped = _play(20, 5, {3: [*everyone[1:], 99]})                 # somebody takes the place of somebody else
    assert not seating.meeting_again_in(swapped)
    fewer = _play(20, 4, {3: everyone[1:]})                          # three sit out, and the rest is planned again
    assert [len(r.sitting_out) for r in fewer] == [0, 0, 3, 3] and seating.meeting_again_in(fewer) <= 2


def test_planned_again():
    rng, players = Random(2), list(range(16))
    first, plan = seating.planned(players, [], [], [], 4, rng=rng)
    second, plan = seating.planned(players, [], [first], plan, 4, rng=rng)
    other, plan = seating.planned(players, [], [first], plan, 4, again=True, rng=rng)
    assert not seating._same(second, other) and not seating.meeting_again_in([first, other]) and not seating.meeting_again_in(plan)

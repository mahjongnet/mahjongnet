from collections import Counter
from random import Random

import pytest

from mahjongnet.seating import Seating, draw, meeting_again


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

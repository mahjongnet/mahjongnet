import pytest

from mahjongnet.scoring.standings import Options, Penalty, match_points, standings


def ranks(*args, **kwargs):
    return [(s.rank, s.player) for s in standings(*args, **kwargs)]


def test_square_root():
    assert [match_points(n) for n in (400, -100, 0)] == [20, -10, 0]
    [only] = standings(["Budi"], [{"Budi": 400}, {"Budi": -100}, {"Budi": 50}])
    assert round(only.points, 2) == 17.07 and only.raw == 350


def test_one_huge_hand():
    """Why square roots are the default."""
    rounds = [{"steady": 100, "lucky": 900}, {"steady": 100, "lucky": -100}, {"steady": 100, "lucky": -100}]
    assert ranks(["steady", "lucky"], rounds) == [(1, "steady"), (2, "lucky")]
    assert ranks(["steady", "lucky"], rounds, options=Options(ranking="raw")) == [(1, "lucky"), (2, "steady")]


def test_ties():
    rounds = [{"a": 400, "b": 100, "c": 100, "d": 0}, {"a": 0, "b": 100, "c": 100, "d": 0}]      # a, b and c have 20
    assert ranks("abcd", rounds) == [(1, "a"), (2, "b"), (2, "c"), (4, "d")]
    assert ranks("abcd", rounds, options=Options(ties="shared")) == [(1, "a"), (1, "b"), (1, "c"), (4, "d")]


def test_equal_on_paper():
    """2√2 is √8, whatever computers make of it."""
    rounds = [{"a": 2, "b": 8}, {"a": 2, "b": 0}]
    assert [s.rank for s in standings("ab", rounds, options=Options(ties="shared"))] == [1, 1]


def test_penalties():
    def score(*penalties, **options):
        [s] = standings("a", [{"a": 100}], penalties, Options(**options))
        return s.points, s.raw
    assert score(Penalty("a", 0, 19)) == (9, 81)
    assert score(Penalty("a", 0, 5), penalties="match") == (5, 100)
    assert score(Penalty("a", 0, 5, "match")) == (5, 100)
    assert score(Penalty("a", 0, 125)) == (-5, -25)
    assert score(Penalty("a", 0, 19), ranking="raw") == (81, 81)
    for wrong in (dict(points=0), dict(points=-5), dict(points=5, off="x")):
        with pytest.raises(ValueError):
            Penalty("a", 0, **wrong)


def test_missed_rounds():
    found = standings("ab", [{"a": 100, "b": -100}, {"a": 0}], [Penalty("b", 1, 15, "match")])
    assert [s.rounds for s in found] == [(10, 0), (-10, -15)]
    assert standings("a", [{}])[0].rounds == (None,)
    assert ranks("ab", []) == [(1, "a"), (1, "b")]


def test_strangers():
    for rounds, penalties in (([{"x": 5}], []), ([{}], [Penalty("x", 0, 5)]), ([{}], [Penalty("a", 1, 5)])):
        with pytest.raises(ValueError):
            standings("a", rounds, penalties)

import itertools

import pytest

from mahjongnet.errors import ScoreError
from mahjongnet.scoring import zung_jung as zj
from mahjongnet.scoring.zung_jung import Draw, Options, Win, evaluate, settle


def test_the_table():
    assert len(zj.PATTERNS) == 44
    assert zj.LISTED == [400, 480]
    assert {p.key for p in zj.PATTERNS.values() if p.points == 320} == {"small-four-winds", "all-honors"}


# The rulebook's own examples.

def test_rulebook_70_points():
    assert settle(Win(0, 70, discarder=1)) == (210, -160, -25, -25)


def test_rulebook_four_concealed_triplets():
    assert evaluate(["four-concealed-triplets", "concealed-hand", "all-triplets"]).points == 160


@pytest.mark.parametrize("dragons, honors, points", [("small-three-dragons", 2, 60), ("big-three-dragons", 3, 160)])
def test_rulebook_dragons(dragons, honors, points):
    assert evaluate({dragons: 1, "value-honor": honors}).points == points


# Payments

@pytest.mark.parametrize("win, changes", [
    (Win(0, 20, discarder=1), (60, -20, -20, -20)),
    (Win(0, 25, discarder=1), (75, -25, -25, -25)),
    (Win(0, 30, discarder=1), (90, -40, -25, -25)),
    (Win(2, 70), (-70, -70, 210, -70)),                              # self-draw
    (Win(3, 320, discarder=0), (-910, -25, -25, 960)),
    (Win(0, 70, discarder=1, responsible=2), (210, -25, -160, -25)), # somebody discarded the same tile before
    (Win(0, 70, discarder=1, responsible="nobody"), (210, -70, -70, -70)),
    (Win(0, 20, discarder=1, responsible=2), (60, -20, -20, -20)),
    (Win(0, []), (3, -1, -1, -1)),                                   # no patterns
    (Draw(), (0, 0, 0, 0)),
])
def test_payments(win, changes):
    assert settle(win) == changes


def test_nought_in_all():
    for points, winner, discarder in itertools.product([1, *range(5, 325, 5), 400, 480], range(4), [None, *range(4)]):
        if winner != discarder:
            changes = settle(Win(winner, points, discarder))
            assert sum(changes) == 0 and changes[winner] == 3 * points and all(c < 0 for i, c in enumerate(changes) if i != winner)


def test_total():
    assert zj.total([Win(0, 70, discarder=1), Draw(), Win(1, 20)]) == (190, -100, -45, -45)
    assert zj.total([]) == (0, 0, 0, 0)
    assert [zj.east_in(n) for n in range(5)] == [0, 1, 2, 3, 0]


@pytest.mark.parametrize("win", [
    Win(0, 70, discarder=0), Win(4, 70), Win(0, 70, discarder=4), Win(-1, 70), Win(0, 70, responsible=1),
    Win(0, 70, discarder=1, responsible=0), Win(0, 70, discarder=1, responsible=7),
    Win(0, ["final-draw"], discarder=1), Win(0, ["robbing-a-kong"]),
    Win(1, ["blessing-of-heaven"], east=0), Win(1, ["blessing-of-earth"], discarder=2, east=0),
])
def test_wins_that_cannot_be(win):
    with pytest.raises(ScoreError):
        settle(win)


# Values

def test_limits():
    compound = ["pure-one-suit", "four-concealed-triplets", "four-consecutive-triplets", "all-triplets", "concealed-hand"]
    value = evaluate(compound)
    assert (value.points, value.total, value.limit) == (320, 440, "compound")
    listed = ["nine-gates", "pure-one-suit", "concealed-hand"]
    assert (evaluate(listed).points, evaluate(listed).limit) == (480, "listed")
    assert evaluate(listed, Options(listed_limit="capped")).points == 320
    assert evaluate(["small-four-winds", "mixed-one-suit"]).points == 320


def test_minimum():
    assert evaluate([]).points == 1
    strict = Options(minimum=5)
    assert evaluate(["concealed-hand"], strict).points == 5
    for hand in ([], 1):
        with pytest.raises(ScoreError):
            settle(Win(0, hand), strict)


@pytest.mark.parametrize("points", [0, -5, 2, 72, 325, 480.0, True, 500])
def test_values_that_cannot_be(points):
    with pytest.raises(ScoreError):
        zj.check_value(points)


def test_typed_values_above_the_limit():
    assert zj.check_value(400) == 400
    with pytest.raises(ScoreError):
        zj.check_value(400, Options(listed_limit="capped"))


@pytest.mark.parametrize("hand", [
    ["mixed-one-suit", "pure-one-suit"],                             # the same series
    ["one-kong", "two-kong"],
    ["seven-pairs", "concealed-hand"],                               # the rulebook says so
    ["seven-pairs", "all-triplets"], ["seven-pairs", "two-identical-sequences"], ["seven-pairs", "mixed-lesser-terminals"],
    ["thirteen-terminals", "mixed-greater-terminals"], ["thirteen-terminals", "seven-pairs"],
    ["blessing-of-heaven", "one-kong"],
    ["all-sequences", "one-kong"], ["all-sequences", "value-honor"], ["all-triplets", "nine-tile-straight"],
    {"three-similar-sequences": 1, "value-honor": 2},
    ["no-terminals", "value-honor"], ["no-terminals", "nine-tile-straight"], ["no-terminals", "mixed-greater-terminals"],
    ["pure-one-suit", "three-similar-sequences"], ["pure-one-suit", "value-honor"],
    ["small-three-dragons", "small-three-winds"], ["final-draw", "robbing-a-kong"], ["win-on-kong", "final-discard"],
    {"value-honor": 5}, {"value-honor": 0}, {"all-triplets": 2}, ["all-triplets", "all-triplets"], ["no-such-pattern"],
])
def test_hands_that_cannot_be(hand):
    with pytest.raises(ScoreError):
        evaluate(hand)


@pytest.mark.parametrize("hand, points", [
    (["seven-pairs", "pure-one-suit", "no-terminals"], 115),
    (["seven-pairs", "mixed-greater-terminals"], 130),
    (["win-on-kong", "final-draw", "one-kong"], 25),                 # the rulebook allows both
    (["two-identical-sequences-twice", "all-sequences", "concealed-hand", "no-terminals"], 75),
    (["pure-one-suit", "nine-tile-straight", "all-sequences"], 125),
    ({"mixed-one-suit": 1, "all-triplets": 1, "value-honor": 2, "small-three-dragons": 1}, 130),
    (["mixed-greater-terminals", "all-triplets", "three-similar-triplets"], 250),
    (["thirteen-terminals"], 160),
])
def test_hands_that_can_be(hand, points):
    assert evaluate(hand).points == points


def test_forgotten_patterns():
    assert evaluate(["four-concealed-triplets"]).missing == ("concealed-hand", "all-triplets")
    assert evaluate({"big-three-dragons": 1, "value-honor": 2}).missing == ("value-honor",)
    assert evaluate(["win-on-kong"]).missing == ("one-kong",)
    assert evaluate(["win-on-kong", "two-kong"]).missing == ()
    assert evaluate(["mixed-greater-terminals", "seven-pairs"]).missing == ()


def test_what_is_missing_can_be_added():
    """A hint never leads to a hand that's then refused."""
    for a, b in itertools.combinations(zj.PATTERNS, 2):
        try:
            value = evaluate([a, b])
        except ScoreError:
            continue
        if value.missing and "value-honor" not in value.missing:
            evaluate([a, b, *value.missing])


def test_order_does_not_matter():
    def outcome(hand):
        try:
            return evaluate(hand).points
        except ScoreError:
            return None
    for a, b in itertools.combinations(zj.PATTERNS, 2):
        assert outcome([a, b]) == outcome([b, a])

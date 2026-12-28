"""Zung Jung, version 3.3: what a hand is worth, and who pays for it.

The rules are Alan Kwan's (https://zj-mahjong.info). Their text isn't free to reuse here, so none of it is copied.

Seats are numbers from 0 to 3. Seat 0 is East in a table's first hand, and the deal passes after every hand.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from typing import Literal

from ..errors import ScoreError
from ..lang import tr
from . import impossible

SEATS = range(4)
LIMIT = 320
SHARED = 25                                                          # what those who aren't responsible pay at most


@dataclass(frozen=True)
class Options:
    """What organizers choose. The first choice is the default."""

    minimum: Literal[0, 5] = 0                                       # points a hand needs to win
    listed_limit: Literal["full", "capped"] = "full"                 # whether single patterns can be worth more than LIMIT

    def __post_init__(self):
        if self.minimum not in (0, 5) or self.listed_limit not in ("full", "capped"):
            raise ValueError("unknown Zung Jung option")


@dataclass(frozen=True)
class Pattern:
    key: str
    number: str                                                      # in the rulebook. The first two parts are its series
    name: str
    chinese: str
    points: int
    # What it says about a hand, to catch combinations that can't exist.
    sequences: int = 0                                               # it has at least this many
    triplets: int = 0                                                # or kongs
    pair: bool = False                                               # it says what the pair is
    has: str = ""                                                    # h: honors, t: terminals, 3: all three suits
    lacks: str = ""                                                  # also s: sequences, 3: more than one suit
    sets: bool = False                                               # it needs four sets and a pair
    win: Literal["", "self-draw", "discard"] = ""

    @property
    def series(self) -> str:
        return ".".join(self.number.split(".")[:2])


_ALL = (
    Pattern("all-sequences", "1.1", "All Sequences", "平和", 5, sequences=4),
    Pattern("concealed-hand", "1.2", "Concealed Hand", "門前清", 5, sets=True),
    Pattern("no-terminals", "1.3", "No Terminals", "斷么九", 5, lacks="ht"),
    Pattern("mixed-one-suit", "2.1.1", "Mixed One-Suit", "混一色", 40, has="h", lacks="3"),
    Pattern("pure-one-suit", "2.1.2", "Pure One-Suit", "清一色", 80, lacks="h3"),
    Pattern("nine-gates", "2.2", "Nine Gates", "九蓮寶燈", 480, has="t", lacks="h3", sets=True),
    Pattern("value-honor", "3.1", "Value Honor", "番牌", 10, triplets=1, has="h"),
    Pattern("small-three-dragons", "3.2.1", "Small Three Dragons", "小三元", 40, triplets=2, pair=True, has="h"),
    Pattern("big-three-dragons", "3.2.2", "Big Three Dragons", "大三元", 130, triplets=3, has="h"),
    Pattern("small-three-winds", "3.3.1", "Small Three Winds", "小三風", 30, triplets=2, pair=True, has="h"),
    Pattern("big-three-winds", "3.3.2", "Big Three Winds", "大三風", 120, triplets=3, has="h"),
    Pattern("small-four-winds", "3.3.3", "Small Four Winds", "小四喜", 320, triplets=3, pair=True, has="h"),
    Pattern("big-four-winds", "3.3.4", "Big Four Winds", "大四喜", 400, triplets=4, has="h"),
    Pattern("all-honors", "3.4", "All Honors", "字一色", 320, has="h", lacks="st3"),
    Pattern("all-triplets", "4.1", "All Triplets", "對對和", 30, triplets=4),
    Pattern("two-concealed-triplets", "4.2.1", "Two Concealed Triplets", "二暗刻", 5, triplets=2),
    Pattern("three-concealed-triplets", "4.2.2", "Three Concealed Triplets", "三暗刻", 30, triplets=3),
    Pattern("four-concealed-triplets", "4.2.3", "Four Concealed Triplets", "四暗刻", 125, triplets=4),
    Pattern("one-kong", "4.3.1", "One Kong", "一槓", 5, triplets=1),
    Pattern("two-kong", "4.3.2", "Two Kong", "二槓", 20, triplets=2),
    Pattern("three-kong", "4.3.3", "Three Kong", "三槓", 120, triplets=3),
    Pattern("four-kong", "4.3.4", "Four Kong", "四槓", 480, triplets=4),
    Pattern("two-identical-sequences", "5.1.1", "Two Identical Sequences", "一般高", 10, sequences=2),
    Pattern("two-identical-sequences-twice", "5.1.2", "Two Identical Sequences Twice", "兩般高", 60, sequences=4),
    Pattern("three-identical-sequences", "5.1.3", "Three Identical Sequences", "一色三同順", 120, sequences=3),
    Pattern("four-identical-sequences", "5.1.4", "Four Identical Sequences", "一色四同順", 480, sequences=4),
    Pattern("three-similar-sequences", "6.1", "Three Similar Sequences", "三色同順", 35, sequences=3, has="3"),
    Pattern("small-three-similar-triplets", "6.2.1", "Small Three Similar Triplets", "三色小同刻", 30, triplets=2, pair=True, has="3"),
    Pattern("three-similar-triplets", "6.2.2", "Three Similar Triplets", "三色同刻", 120, triplets=3, has="3"),
    Pattern("nine-tile-straight", "7.1", "Nine-Tile Straight", "一氣通貫", 40, sequences=3, has="t"),
    Pattern("three-consecutive-triplets", "7.2.1", "Three Consecutive Triplets", "三連刻", 100, triplets=3),
    Pattern("four-consecutive-triplets", "7.2.2", "Four Consecutive Triplets", "四連刻", 200, triplets=4),
    Pattern("mixed-lesser-terminals", "8.1.1", "Mixed Lesser Terminals", "混全帶么", 40, sets=True),
    Pattern("pure-lesser-terminals", "8.1.2", "Pure Lesser Terminals", "純全帶么", 50, has="t", lacks="h", sets=True),
    Pattern("mixed-greater-terminals", "8.1.3", "Mixed Greater Terminals", "混么九", 100, lacks="s"),
    Pattern("pure-greater-terminals", "8.1.4", "Pure Greater Terminals", "清么九", 400, has="t", lacks="hs"),
    Pattern("final-draw", "9.1.1", "Final Draw", "海底撈月", 10, win="self-draw"),
    Pattern("final-discard", "9.1.2", "Final Discard", "河底撈魚", 10, win="discard"),
    Pattern("win-on-kong", "9.2", "Win on Kong", "嶺上開花", 10, triplets=1, win="self-draw"),
    Pattern("robbing-a-kong", "9.3", "Robbing a Kong", "搶槓", 10, win="discard"),
    Pattern("blessing-of-heaven", "9.4.1", "Blessing of Heaven", "天和", 155, win="self-draw"),
    Pattern("blessing-of-earth", "9.4.2", "Blessing of Earth", "地和", 155, win="discard"),
    Pattern("thirteen-terminals", "10.1", "Thirteen Terminals", "十三么九", 160, has="ht3", lacks="s"),
    Pattern("seven-pairs", "10.2", "Seven Pairs", "七對子", 30, lacks="s"),
)
PATTERNS = {p.key: p for p in _ALL}
IRREGULAR = ("thirteen-terminals", "seven-pairs")
KONGS = ("one-kong", "two-kong", "three-kong", "four-kong")
LISTED = sorted({p.points for p in _ALL if p.points > LIMIT})
MOST_HONORS = 4                                                      # three dragons and the player's own wind

# Pairs that the facts in the table don't rule out by themselves.
_NEVER = [{"final-discard", "robbing-a-kong"}, {"thirteen-terminals", "mixed-greater-terminals"}, set(IRREGULAR)]
_NEVER += [{"no-terminals", other} for other in ("mixed-lesser-terminals", "mixed-greater-terminals")]
_NEVER += [{blessing, other} for blessing in ("blessing-of-heaven", "blessing-of-earth")
           for other in (*KONGS, "win-on-kong", "final-draw", "final-discard", "robbing-a-kong")]


@dataclass(frozen=True)
class HandValue:
    points: int                                                      # what the hand is worth
    total: int                                                       # its patterns added up, before any limit
    limit: Literal["", "compound", "listed"] = ""
    missing: tuple[str, ...] = ()                                    # patterns that such a hand always has too


def _clash(a: Pattern, b: Pattern) -> bool:
    regular = a.sets or a.sequences or a.triplets
    return (a.series == b.series
            or {a.key, b.key} in _NEVER
            or a.sequences + b.triplets > 4
            or a.pair and b.pair
            or any(fact in b.lacks for fact in a.has)
            or bool(a.sequences) and "s" in b.lacks
            or b.key in IRREGULAR and bool(regular)
            or bool(a.win and b.win) and a.win != b.win)


def _missing(chosen: Mapping[str, int]) -> tuple[str, ...]:
    always: list[str] = []
    if "four-concealed-triplets" in chosen:
        always += ["concealed-hand", "all-triplets"]
    if "four-consecutive-triplets" in chosen or "mixed-greater-terminals" in chosen and "seven-pairs" not in chosen:
        always.append("all-triplets")
    if "two-identical-sequences-twice" in chosen:
        always.append("all-sequences")
    if "win-on-kong" in chosen and not any(kong in chosen for kong in KONGS):
        always.append("one-kong")
    honors = 3 if "big-three-dragons" in chosen else 2 if "small-three-dragons" in chosen else 0
    if chosen.get("value-honor", 0) < honors:
        always.append("value-honor")
    return tuple(key for key in dict.fromkeys(always) if key not in chosen or key == "value-honor")


def evaluate(patterns: Mapping[str, int] | Iterable[str], options: Options = Options(), facts: Iterable[str] = ()) -> HandValue:
    """What a hand with these patterns is worth. Only Value Honor can count more than once.

    Combinations that break the rules or can't exist are refused. `facts`: from impossible.facts.
    """
    chosen: dict[str, int] = {}
    for key, times in patterns.items() if isinstance(patterns, Mapping) else ((key, 1) for key in patterns):
        chosen[key] = chosen.get(key, 0) + times
    for key, times in chosen.items():
        if key not in PATTERNS:
            raise ScoreError(tr("There's no pattern called “{name}”.", name=key))
        if not 1 <= times <= (MOST_HONORS if key == "value-honor" else 1):
            raise ScoreError(tr("{name} can't be counted {n} times.", name=tr(PATTERNS[key].name), n=times))
    found = [replace(PATTERNS[key], triplets=times) if key == "value-honor" else PATTERNS[key] for key, times in chosen.items()]
    for i, a in enumerate(found):
        for b in found[i + 1:]:
            if _clash(a, b) or _clash(b, a):
                raise ScoreError(tr("{a} and {b} can't be counted together.", a=tr(a.name), b=tr(b.name)))
    impossible.check("zung-jung", PATTERNS, chosen, facts)

    total = sum(PATTERNS[key].points * times for key, times in chosen.items())
    highest = max((p.points for p in found), default=0)
    if highest >= LIMIT:                                             # it counts alone
        return HandValue(highest if options.listed_limit == "full" else LIMIT, total, "listed")
    if total >= LIMIT:
        return HandValue(LIMIT, total, "compound", _missing(chosen))
    if total < options.minimum:
        raise ScoreError(tr("A hand needs at least {n} points to win here.", n=options.minimum))
    return HandValue(total or 1, total, "", _missing(chosen))


def for_page(options: Options) -> dict:
    """What a phone needs to work out a hand by itself: see static/zung_jung.js."""
    def most_honors(p: Pattern) -> int:
        honor = PATTERNS["value-honor"]
        return max((n for n in range(MOST_HONORS + 1)
                    if n == 0 or not (_clash(p, h := replace(honor, triplets=n)) or _clash(h, p))), default=0)
    return {
        "limit": LIMIT, "shared": SHARED, "minimum": options.minimum, "listed": LISTED if options.listed_limit == "full" else [],
        "full": options.listed_limit == "full",
        "patterns": {p.key: {
            "points": p.points, "win": p.win, "lucky": p.number.startswith("9."),
            "clashes": [q.key for q in _ALL if q is not p and (_clash(p, q) or _clash(q, p))],
            "honors": MOST_HONORS if p.key == "value-honor" else most_honors(p),
            "always": [key for key in _missing({p.key: 1}) if key != "value-honor"],
            "alwaysHonors": {"small-three-dragons": 2, "big-three-dragons": 3}.get(p.key, 0),
        } for p in _ALL},
    }


def check_value(points: int, options: Options = Options()) -> int:
    """A value that someone added up themselves, if a hand can be worth that."""
    most = LISTED if options.listed_limit == "full" else []
    if type(points) is not int or not (points in most or points == 1 or 5 <= points <= LIMIT and points % 5 == 0):
        raise ScoreError(tr("A hand can't be worth {n} points.", n=points))
    if points < options.minimum:
        raise ScoreError(tr("A hand needs at least {n} points to win here.", n=options.minimum))
    return points


@dataclass(frozen=True)
class Win:
    """A hand that somebody won."""

    winner: int
    hand: int | Mapping[str, int] | Iterable[str]                    # its value, or its patterns
    discarder: int | None = None                                     # None: the winner drew the tile. Robbing a kong is a discard
    # Who is responsible, if not the discarder: the first to discard the same tile since the winner's last turn, or
    # "nobody" if the winner did.
    responsible: int | Literal["discarder", "nobody"] = "discarder"
    east: int | None = None                                          # to check the blessings, if it's known


@dataclass(frozen=True)
class Draw:
    """A hand that nobody won."""


def east_in(hand: int) -> int:
    """Who is East in a table's hand. The first is 0."""
    return hand % 4


def _check(win: Win) -> None:
    if win.winner not in SEATS or win.discarder is not None and win.discarder not in SEATS:
        raise ScoreError(tr("There's nobody in that seat."))
    if win.discarder == win.winner:
        raise ScoreError(tr("The winner can't be the one who discarded the tile."))
    if win.responsible in ("discarder", "nobody"):
        if win.discarder is None and win.responsible == "nobody":
            return                                                   # true of every self-draw
    elif win.discarder is None:
        raise ScoreError(tr("Nobody is responsible when the winner draws the tile."))
    elif win.responsible not in SEATS:
        raise ScoreError(tr("There's nobody in that seat."))
    elif win.responsible == win.winner:
        raise ScoreError(tr("If the winner discarded the same tile first, nobody is responsible."))


def _check_patterns(win: Win, keys: Iterable[str]) -> None:
    for key in keys:
        if key not in PATTERNS:
            continue                                                 # evaluate() says so
        needs = PATTERNS[key].win
        if needs == "self-draw" and win.discarder is not None:
            raise ScoreError(tr("{name} needs a self-drawn win.", name=tr(PATTERNS[key].name)))
        if needs == "discard" and win.discarder is None:
            raise ScoreError(tr("{name} needs a win on another player's tile.", name=tr(PATTERNS[key].name)))
        if win.east is None:
            continue
        if key == "blessing-of-heaven" and win.winner != win.east:
            raise ScoreError(tr("Only East can have {name}.", name=tr(PATTERNS[key].name)))
        if key == "blessing-of-earth" and win.discarder != win.east:
            raise ScoreError(tr("{name} needs East's first discard.", name=tr(PATTERNS[key].name)))


def value_of(win: Win, options: Options = Options()) -> HandValue:
    if isinstance(win.hand, int):
        points = check_value(win.hand, options)
        return HandValue(points, points)
    hand = win.hand if isinstance(win.hand, Mapping) else tuple(win.hand)
    _check_patterns(win, hand)
    return evaluate(hand, options, impossible.facts(win.discarder is None, None if win.east is None else (win.winner - win.east) % 4))


def settle(result: Win | Draw, options: Options = Options()) -> tuple[int, int, int, int]:
    """What each seat gains or loses. It always adds up to nought."""
    if isinstance(result, Draw):
        return (0, 0, 0, 0)
    _check(result)
    points = value_of(result, options).points
    payer = result.discarder if result.responsible == "discarder" else result.responsible
    changes = [-points] * 4
    if payer in SEATS and points > SHARED:
        changes = [-SHARED] * 4
        changes[payer] = 2 * SHARED - 3 * points
    changes[result.winner] = 3 * points
    return tuple(changes)


def total(results: Iterable[Win | Draw], options: Options = Options()) -> tuple[int, int, int, int]:
    """What each seat has after these hands."""
    hands = [settle(result, options) for result in results]
    return tuple(sum(hand[seat] for hand in hands) for seat in SEATS)

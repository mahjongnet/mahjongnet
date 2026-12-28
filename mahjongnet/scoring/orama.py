"""ORAMA 108: what a hand is worth, and what everyone at the table gets for it.

These are PB ORAMA's rules for Indonesian sport mahjong ("Peraturan Poin 108", championship version 2026), as summed up at
https://mahyong.club/wiki/Orama_108 and https://majiang.id/aturan/olahraga-orama/. Nobody loses points, so a hand's changes
don't add up to nought.

PB ORAMA's short and long documents differ on whether "No jokers" also counts with the higher values of patterns 8 to 16.
Here it does, as in the short one.

The words are theirs too: ZI-MO for a self-drawn win, HU for one on another player's tile, and CHI, PONG and KANG.

Seats are numbers from 0 to 3, as in zung_jung.py. The deal passes after every hand here too.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Literal

from ..errors import ScoreError
from ..lang import later, tr
from . import impossible

SEATS = range(4)
SELF_DRAW, DISCARD, OTHERS = 8, 6, 1                                 # what the points are multiplied by
CLOSED_KONG, OPEN_KONG, FOUL = 6, 3, 5                               # added as they are, whoever wins
MOST_FOULS = 3                                                       # that one player can make in a hand
MOST_POINTS = 200                                                    # more than any hand can have


@dataclass(frozen=True)
class Options:
    """What organizers choose. The first choice is the default."""

    minimum: Literal[0, 5] = 0                                       # points a hand needs to win: 5 for advanced players

    def __post_init__(self):
        if self.minimum not in (0, 5):
            raise ValueError("unknown ORAMA 108 option")


@dataclass(frozen=True)
class Pattern:
    key: str
    number: int                                                      # in the rules
    name: str
    points: int
    clean: int = 0                                                   # its points in a hand without jokers, if that's different
    most: int = 1                                                    # how often it can count
    apart: tuple[int, ...] = ()                                      # numbers of patterns that the rules don't let it count with
    # What it says about a hand, to catch combinations that can't exist.
    sequences: int = 0                                               # it has at least this many
    triplets: int = 0                                                # or kongs
    dragons: int = 0                                                 # triplets of them
    winds: int = 0
    has: str = ""                                                    # d: dragons, w: winds, h: either, t: 1 or 9, m: 2 to 8, 3: all suits, f: flowers
    lacks: str = ""                                                  # also s: sequences, 3: more than one suit
    pair: str = ""                                                   # what the pair is: one of the letters above
    irregular: bool = False                                          # it isn't four sets and a pair
    win: Literal["", "self-draw", "discard"] = ""
    auto: bool = False                                               # it's added without being asked for
    old: bool = False                                                # only in hands from before the form told the two dragons apart

    def worth(self, jokers: bool) -> int:
        return self.points if jokers or not self.clean else self.clean


_ALL = (
    Pattern("all-sequences", 1, "All sequences", 2, sequences=4, lacks="d"),
    Pattern("all-triplets", 2, "All triplets", 3, triplets=4),
    Pattern("mixed-flush", 3, "Mixed flush", 3, has="h", lacks="3"),
    Pattern("pure-sequence", 4, "1 to 9 in one suit", 3, sequences=3, has="tm"),
    Pattern("mixed-terminals", 5, "Mixed terminals", 3, has="th", lacks="ms"),
    Pattern("small-three-dragons", 6, "Small three dragons", 3, triplets=2, dragons=2, has="d", pair="d"),
    Pattern("seven-pairs", 7, "Seven pairs", 10, 20, apart=(24,), irregular=True),
    Pattern("all-flush", 8, "Full flush", 15, 25, lacks="dwh3"),
    Pattern("big-three-dragons", 9, "Big three dragons", 20, 30, apart=(20, 21), triplets=3, dragons=3, has="d"),
    Pattern("all-honors", 10, "All honors", 20, 30, apart=(2, 20, 21, 22, 23), has="h", lacks="tm3s"),
    Pattern("all-terminals", 11, "All terminals", 20, 30, has="t", lacks="mdwhs"),
    Pattern("small-four-winds", 12, "Small four winds", 25, 35, apart=(22, 23), triplets=3, winds=3, has="w", pair="w"),
    Pattern("big-four-winds", 13, "Big four winds", 30, 40, apart=(2, 22, 23), triplets=4, winds=4, has="w"),
    Pattern("thirteen-orphans", 14, "Thirteen orphans", 30, 40, has="tdwh3", lacks="ms", irregular=True),
    Pattern("nine-gates", 15, "Nine gates", 30, 40, apart=(8,), sequences=2, triplets=1, has="tm", lacks="dwh3"),
    Pattern("all-kongs", 16, "All KANG", 40, 50, apart=(2,), triplets=4),
    Pattern("self-drawn", 17, "Self-drawn (ZI-MO)", 1, win="self-draw", auto=True),
    Pattern("closed-hand", 18, "Closed hand", 1, win="discard"),     # with a self-draw it's the next one
    Pattern("all-from-wall", 19, "Every tile from the wall", 3, apart=(17, 18), win="self-draw"),
    Pattern("red-dragon", 20, "Triplet of red dragons", 2, triplets=1, dragons=1, has="d"),
    Pattern("white-dragon", 21, "Triplet of white dragons", 1, triplets=1, dragons=1, has="d"),
    Pattern("green-dragon", 21, "Triplet of green dragons", 1, triplets=1, dragons=1, has="d"),
    Pattern("other-dragon", 21, "Triplet of white or green dragons", 1, most=2, triplets=1, dragons=1, has="d", old=True),
    Pattern("table-wind", 22, "Triplet of the table's wind", 1, triplets=1, winds=1, has="w"),
    Pattern("seat-wind", 23, "Triplet of the winner's wind", 1, triplets=1, winds=1, has="w"),
    Pattern("pair-of-2-or-8", 24, "Pair of 2s or 8s", 1, has="m", pair="m"),
    Pattern("joker", 25, "Joker", 1, most=3),
    Pattern("no-joker", 26, "No jokers", 2, auto=True),
    Pattern("joker-pair", 27, "Two jokers as the pair", 10, apart=(24,)),
    Pattern("joker-triplet", 28, "Three jokers as a triplet", 20, apart=(25,), triplets=1),
    Pattern("four-jokers", 29, "Four jokers", 10, apart=(25, 27, 28)),
    Pattern("red-flower", 30, "Red flower", 1, most=3, has="f"),
    Pattern("seat-flower", 31, "Flower with the winner's number", 1, most=2, has="f"),
    Pattern("four-black-flowers", 32, "Four black flowers", 3, has="f"),
    Pattern("four-red-flowers", 33, "Four red flowers", 7, apart=(30,), has="f"),
    Pattern("eight-flowers", 34, "All eight flowers", 10, apart=(30, 31, 32, 33), has="f"),
    Pattern("no-flowers-or-honors", 35, "No flowers, winds or dragons", 2, lacks="fdwh"),
)
PATTERNS = {p.key: p for p in _ALL}
DRAGONS = ("red-dragon", "white-dragon", "green-dragon", "other-dragon")
JOKERS = ("joker", "joker-pair", "joker-triplet", "four-jokers")
_NEVER = [{6, 9}, {12, 13}, {7, 14}, {27, 28}, {32, 33}]             # what the facts in the table don't rule out

# How often a pattern can still count beside another one: with the third joker, or the flower of the other color.
_BESIDE = {"joker": {"joker-pair": 1}, "seat-flower": {"four-black-flowers": 1, "four-red-flowers": 1}}


def _clash(a: Pattern, b: Pattern) -> bool:
    return (b.number in a.apart
            or a.old and a is not b and a.number == b.number
            or {a.number, b.number} in _NEVER
            or a.sequences + b.triplets > 4
            or a.dragons + b.winds > 4
            or bool(a.pair and b.pair) and a.pair != b.pair
            or any(fact in b.lacks for fact in a.has + a.pair)
            or bool(a.sequences) and "s" in b.lacks
            or a.irregular and bool(b.sequences or b.triplets)
            or bool(a.win and b.win) and a.win != b.win)


def _fits(chosen: Mapping[str, int]) -> bool:
    """Whether four sets are enough for all of them. static/orama.js does the same."""
    found = [PATTERNS[key] for key in chosen]
    triplets = sum(chosen.get(key, 0) for key in DRAGONS)
    if triplets > 2 and "small-three-dragons" in chosen:             # the third is the pair
        return False
    dragons = max(max((p.dragons for p in found), default=0), triplets)
    return max((p.sequences for p in found), default=0) + dragons + max((p.winds for p in found), default=0) <= 4


def complete(patterns: Mapping[str, int], self_draw: bool) -> dict[str, int]:
    """Also with the patterns that follow from the others and from how the hand was won."""
    chosen = {key: n for key, n in patterns.items() if key not in PATTERNS or not PATTERNS[key].auto}
    if self_draw and "all-from-wall" not in chosen:
        chosen["self-drawn"] = 1
    if "seven-pairs" not in chosen and not any(key in chosen for key in JOKERS):
        chosen["no-joker"] = 1
    return {key: chosen[key] for key in [*(k for k in PATTERNS if k in chosen), *(k for k in chosen if k not in PATTERNS)]}


def points_of(patterns: Mapping[str, int]) -> dict[str, int]:
    """What each pattern of a complete hand counts for."""
    jokers = any(key in patterns for key in JOKERS)
    return {key: PATTERNS[key].worth(jokers) * n for key, n in patterns.items()}


def evaluate(patterns: Mapping[str, int], self_draw: bool, options: Options = Options(), facts: Iterable[str] = ()) -> dict[str, int]:
    """The hand's patterns, completed. Combinations that break the rules or can't exist are refused. `facts`: from impossible.facts."""
    chosen = complete(patterns, self_draw)
    for key, times in chosen.items():
        if key not in PATTERNS:
            raise ScoreError(tr("There's no pattern called “{name}”.", name=key))
        name, needs = tr(PATTERNS[key].name), PATTERNS[key].win
        if not 1 <= times <= min([PATTERNS[key].most, *(n for other, n in _BESIDE.get(key, {}).items() if other in chosen)]):
            raise ScoreError(tr("{name} can't be counted {n} times.", name=name, n=times))
        if needs == "self-draw" and not self_draw:
            raise ScoreError(tr("{name} only counts with ZI-MO.", name=name))
        if needs == "discard" and self_draw:
            raise ScoreError(tr("{name} only counts with HU.", name=name))
    found = [PATTERNS[key] for key in chosen]
    for i, a in enumerate(found):
        for b in found[i + 1:]:
            if _clash(a, b) or _clash(b, a):
                raise ScoreError(tr("{a} and {b} can't be counted together.", a=tr(a.name), b=tr(b.name)))
    if not _fits(chosen):
        raise ScoreError(tr("These patterns need more than four sets."))
    impossible.check("orama-108", PATTERNS, chosen, {*facts, *impossible.facts(self_draw)})
    check_value(sum(points_of(chosen).values()), options)
    return chosen


def check_value(points: int, options: Options = Options()) -> int:
    if type(points) is not int or not 1 <= points <= MOST_POINTS:
        raise ScoreError(tr("A hand can't be worth {n} points.", n=points))
    if points < options.minimum:
        raise ScoreError(tr("A hand needs at least {n} points to win here.", n=options.minimum))
    return points


def read(data: Mapping) -> dict:
    """A result as it's kept: {"winner": None} if nobody won. Otherwise with the discarder (None: the winner drew the tile),
    and either the patterns, the points or the tiles. With tiles, `score` adds the patterns and the winner's kongs.

    There can also be `kongs`, with each seat's concealed and open ones, `fouls`, with how many penalties each seat got, such as
    for calling a win that wasn't one, and `dead`, with whose hand was dead. After a penalty it always is, also without being in it."""
    wrong = ScoreError(tr("That can't be done."))

    def seat(key: str) -> int | None:
        value = data.get(key)
        if value is not None and (type(value) is not int or value not in SEATS):
            raise wrong
        return value

    def numbers(found, length: int, most: int) -> list[int]:
        if not isinstance(found, list) or len(found) != length or not all(type(n) is int and 0 <= n <= most for n in found):
            raise wrong
        return list(found)
    winner, extras = seat("winner"), {}
    if data.get("kongs") is not None:
        if not isinstance(data["kongs"], list) or len(data["kongs"]) != 4:
            raise wrong
        kongs = [numbers(each, 2, 4) for each in data["kongs"]]
        if any(sum(each) > 4 for each in kongs):
            raise ScoreError(tr("Nobody can have more than four KANG."))
        if any(map(any, kongs)):
            extras["kongs"] = kongs
    if data.get("fouls") is not None and any(fouls := numbers(data["fouls"], 4, MOST_FOULS)):
        if winner is not None and fouls[winner]:
            raise ScoreError(tr("Whoever has a dead hand can't win."))
        extras["fouls"] = fouls
    if data.get("dead") is not None:
        dead = data["dead"]
        if not isinstance(dead, list) or len(dead) != 4 or not all(type(each) is bool for each in dead):
            raise wrong
        if winner is not None and dead[winner]:
            raise ScoreError(tr("Whoever has a dead hand can't win."))
        if any(dead):
            extras["dead"] = list(dead)
    if winner is None:
        return {"winner": None} | extras
    discarder = seat("discarder")
    if discarder == winner:
        raise ScoreError(tr("The winner can't be the one who discarded the tile."))
    result = {"winner": winner, "discarder": discarder, "responsible": "discarder"} | extras
    patterns, points = data.get("patterns"), data.get("points")
    if data.get("tiles") is not None:
        if patterns is not None or points is not None:
            raise wrong
        from . import orama_tiles                                    # which needs this file
        return result | {"tiles": orama_tiles.read(data["tiles"])}
    if isinstance(patterns, dict) and points is None:
        if len(patterns) > len(PATTERNS) or not all(isinstance(k, str) and type(n) is int for k, n in patterns.items()):
            raise wrong
        return result | {"patterns": dict(patterns)}
    if type(points) is int and patterns is None:
        return result | {"points": points}
    raise wrong


def score(result: dict, options: Options = Options(), number: int = 0) -> tuple[int, list[int]]:
    """What a hand from `read` is worth, and what each seat gets. Its patterns are completed.

    `number`: which of the table's hands it is, the first being 0. The table's wind changes after every four."""
    changes, points = [0] * 4, 0
    winner = result["winner"]
    if winner is not None:
        self_draw = result["discarder"] is None
        if "tiles" in result:
            from . import orama_tiles
            result["patterns"] = orama_tiles.patterns(result["tiles"], (winner - number) % 4, number // 4 % 4, self_draw)
            kongs = [list(each) for each in result.pop("kongs", [[0, 0]] * 4)]
            kongs[winner] = orama_tiles.kongs(result["tiles"])
            if any(map(any, kongs)):
                result["kongs"] = kongs
        if "patterns" in result:
            result["patterns"] = evaluate(result["patterns"], self_draw, options, impossible.facts(self_draw, (winner - number) % 4, number // 4 % 4))
            points = sum(points_of(result["patterns"]).values())
        else:
            points = check_value(result["points"], options)
        changes = [0 if self_draw or seat == result["discarder"] else points * OTHERS for seat in SEATS]
        changes[winner] = points * (SELF_DRAW if self_draw else DISCARD)
    for seat, (closed, opened) in enumerate(result.get("kongs", ())):
        changes[seat] += CLOSED_KONG * closed + OPEN_KONG * opened
    for seat, fouls in enumerate(result.get("fouls", ())):
        for other in SEATS:
            changes[other] += FOUL * fouls if other != seat else 0
    return points, changes


def for_page(options: Options) -> dict:
    """What a phone needs to work out a hand by itself: see static/orama.js."""
    return {
        "minimum": options.minimum, "most": MOST_POINTS, "times": [SELF_DRAW, DISCARD, OTHERS], "extra": [CLOSED_KONG, OPEN_KONG, FOUL],
        "jokers": JOKERS, "triplets": DRAGONS,
        "patterns": {p.key: {
            "points": p.points, "clean": p.clean or p.points, "win": p.win, "auto": p.auto, "most": p.most,
            "sequences": p.sequences, "dragons": p.dragons, "winds": p.winds, "beside": _BESIDE.get(p.key, {}),
            "clashes": [q.key for q in _ALL if q is not p and (_clash(p, q) or _clash(q, p))],
        } for p in _ALL},
    }


# What the form for a hand lists. It asks for jokers and flowers by themselves, and counts 25 to 34 from them.
GROUPS = {later("How it was won"): range(17, 20), later("Structure"): range(1, 17), later("Special sets"): range(20, 25)}

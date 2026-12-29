"""Mahjong Competition Rules (MCR), the Chinese official rules: what a hand is worth, and who pays for it.

The rules are the World Mahjong Organization's (edition of 2006, which EMA tournaments use). Their text isn't free to reuse here,
so none of it is copied. Where that book leaves open whether a pattern implies another, it doesn't count both.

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
MINIMUM = 8                                                          # points a hand needs to win, without its flowers
BASE = 8                                                             # what everyone pays the winner, whatever the hand
FOUL = 10                                                            # to each of the others
MOST_FOULS = 4                                                       # that one player can make in a hand
MOST_POINTS = 500                                                    # more than any hand can have


@dataclass(frozen=True)
class Options:
    """There's nothing to choose."""


@dataclass(frozen=True)
class Pattern:
    key: str
    points: int
    name: str
    without: str = ""                                                # patterns that it implies, so they don't count with it
    most: int = 1                                                    # how often it can count
    # What it says about a hand, to catch combinations that can't exist.
    sequences: int = 0                                               # it has at least this many
    triplets: int = 0                                                # or kongs
    has: str = ""                                                    # h: honors, t: 1 or 9, m: 2 to 8, 3: all three suits
    lacks: str = ""                                                  # also 3: more than one suit
    irregular: bool = False                                          # it isn't four sets and a pair
    concealed: Literal["", "yes", "no"] = ""
    win: Literal["", "self-draw", "discard"] = ""
    lucky: bool = False                                              # tiles don't show it
    auto: bool = False                                               # it's added without being asked for


_ALL = (
    Pattern("big-four-winds", 88, "Big Four Winds", "big-three-winds little-four-winds all-pungs prevalent-wind seat-wind pung-of-terminals", triplets=4, has="h"),
    Pattern("big-three-dragons", 88, "Big Three Dragons", "little-three-dragons two-dragon-pungs dragon-pung", triplets=3, has="h"),
    Pattern("all-green", 88, "All Green", has="m", lacks="t3"),
    Pattern("nine-gates", 88, "Nine Gates", "full-flush concealed-hand pung-of-terminals no-honors", sequences=2, has="tm", lacks="h3", concealed="yes"),
    Pattern("four-kongs", 88, "Four Kongs", "three-kongs two-concealed-kongs two-melded-kongs two-mixed-kongs concealed-kong melded-kong all-pungs single-wait", triplets=4),
    Pattern("seven-shifted-pairs", 88, "Seven Shifted Pairs", "seven-pairs full-flush concealed-hand single-wait no-honors", has="m", lacks="h3", irregular=True, concealed="yes"),
    Pattern("thirteen-orphans", 88, "Thirteen Orphans", "all-terminals-and-honors all-types concealed-hand single-wait", has="ht3", lacks="m", irregular=True, concealed="yes"),
    Pattern("all-terminals", 64, "All Terminals", "all-terminals-and-honors all-pungs outside-hand pung-of-terminals no-honors", has="t", lacks="hm"),
    Pattern("little-four-winds", 64, "Little Four Winds", "big-three-winds", triplets=3, has="h"),
    Pattern("little-three-dragons", 64, "Little Three Dragons", "two-dragon-pungs dragon-pung", triplets=2, has="h"),
    Pattern("all-honors", 64, "All Honors", "all-terminals-and-honors all-pungs outside-hand pung-of-terminals", has="h", lacks="tm3"),
    Pattern("four-concealed-pungs", 64, "Four Concealed Pungs", "three-concealed-pungs two-concealed-pungs all-pungs concealed-hand", triplets=4, concealed="yes"),
    Pattern("pure-terminal-chows", 64, "Pure Terminal Chows", "seven-pairs full-flush all-chows pure-double-chow two-terminal-chows no-honors", sequences=4, has="tm", lacks="h3"),
    Pattern("quadruple-chow", 48, "Quadruple Chow", "pure-shifted-pungs pure-triple-chow tile-hog pure-double-chow", sequences=4),
    Pattern("four-pure-shifted-pungs", 48, "Four Pure Shifted Pungs", "pure-triple-chow pure-shifted-pungs all-pungs", triplets=4, has="m"),
    Pattern("four-pure-shifted-chows", 32, "Four Pure Shifted Chows", "pure-shifted-chows short-straight two-terminal-chows", sequences=4),
    Pattern("three-kongs", 32, "Three Kongs", "two-concealed-kongs two-melded-kongs two-mixed-kongs concealed-kong melded-kong", triplets=3),
    Pattern("all-terminals-and-honors", 32, "All Terminals and Honors", "all-pungs outside-hand pung-of-terminals", has="ht", lacks="m"),
    Pattern("seven-pairs", 24, "Seven Pairs", "concealed-hand single-wait", irregular=True, concealed="yes"),
    Pattern("greater-honors-and-knitted", 24, "Greater Honors and Knitted Tiles", "lesser-honors-and-knitted all-types concealed-hand single-wait", has="h3", irregular=True, concealed="yes"),
    Pattern("all-even-pungs", 24, "All Even Pungs", "all-pungs all-simples no-honors", triplets=4, has="m", lacks="ht"),
    Pattern("full-flush", 24, "Full Flush", "no-honors", lacks="h3"),
    Pattern("pure-triple-chow", 24, "Pure Triple Chow", "pure-shifted-pungs pure-double-chow", sequences=3),
    Pattern("pure-shifted-pungs", 24, "Pure Shifted Pungs", "pure-triple-chow", triplets=3, has="m"),
    Pattern("upper-tiles", 24, "Upper Tiles", "upper-four no-honors", has="m", lacks="h"),
    Pattern("middle-tiles", 24, "Middle Tiles", "all-simples no-honors", has="m", lacks="ht"),
    Pattern("lower-tiles", 24, "Lower Tiles", "lower-four no-honors", has="m", lacks="h"),
    Pattern("pure-straight", 16, "Pure Straight", sequences=3, has="tm"),
    Pattern("three-suited-terminal-chows", 16, "Three-Suited Terminal Chows", "all-chows pure-double-chow mixed-double-chow two-terminal-chows no-honors", sequences=4, has="tm3", lacks="h"),
    Pattern("pure-shifted-chows", 16, "Pure Shifted Chows", sequences=3),
    Pattern("all-fives", 16, "All Fives", "all-simples no-honors", has="m", lacks="ht"),
    Pattern("triple-pung", 16, "Triple Pung", "double-pung", triplets=3, has="3"),
    Pattern("three-concealed-pungs", 16, "Three Concealed Pungs", "two-concealed-pungs", triplets=3),
    Pattern("lesser-honors-and-knitted", 12, "Lesser Honors and Knitted Tiles", "all-types concealed-hand single-wait", has="h3", irregular=True, concealed="yes"),
    Pattern("knitted-straight", 12, "Knitted Straight", has="tm3"),
    Pattern("upper-four", 12, "Upper Four", "no-honors", has="m", lacks="h"),
    Pattern("lower-four", 12, "Lower Four", "no-honors", has="m", lacks="h"),
    Pattern("big-three-winds", 12, "Big Three Winds", triplets=3, has="h"),
    Pattern("mixed-straight", 8, "Mixed Straight", sequences=3, has="tm3"),
    Pattern("reversible-tiles", 8, "Reversible Tiles", "one-voided-suit"),
    Pattern("mixed-triple-chow", 8, "Mixed Triple Chow", sequences=3, has="3"),
    Pattern("mixed-shifted-pungs", 8, "Mixed Shifted Pungs", triplets=3, has="m3"),
    Pattern("chicken-hand", 8, "Chicken Hand", win="discard"),          # drawing the tile is worth a point already
    Pattern("last-tile-draw", 8, "Last Tile Draw", "self-drawn", win="self-draw", lucky=True),
    Pattern("last-tile-claim", 8, "Last Tile Claim", win="discard", lucky=True),
    Pattern("replacement-tile", 8, "Out with Replacement Tile", "self-drawn", triplets=1, win="self-draw", lucky=True),
    Pattern("robbing-the-kong", 8, "Robbing the Kong", "last-tile", win="discard", lucky=True),
    Pattern("two-concealed-kongs", 8, "Two Concealed Kongs", "two-mixed-kongs two-concealed-pungs concealed-kong melded-kong", triplets=2),
    Pattern("all-pungs", 6, "All Pungs", triplets=4),
    Pattern("half-flush", 6, "Half Flush", has="h", lacks="3"),
    Pattern("mixed-shifted-chows", 6, "Mixed Shifted Chows", sequences=3, has="m3"),
    Pattern("all-types", 6, "All Types", has="h3"),
    Pattern("melded-hand", 6, "Melded Hand", "single-wait", concealed="no", win="discard"),
    Pattern("two-dragon-pungs", 6, "Two Dragon Pungs", "dragon-pung", triplets=2, has="h"),
    Pattern("two-mixed-kongs", 6, "Melded Kong and Concealed Kong", "two-melded-kongs concealed-kong melded-kong", triplets=2),
    Pattern("outside-hand", 4, "Outside Hand"),
    Pattern("fully-concealed", 4, "Fully Concealed Hand", "self-drawn", concealed="yes", win="self-draw"),
    Pattern("two-melded-kongs", 4, "Two Melded Kongs", "melded-kong concealed-kong", triplets=2, concealed="no"),
    Pattern("last-tile", 4, "Last Tile", lucky=True),
    Pattern("dragon-pung", 2, "Dragon Pung", triplets=1, has="h"),
    Pattern("prevalent-wind", 2, "Prevalent Wind", triplets=1, has="h"),
    Pattern("seat-wind", 2, "Seat Wind", triplets=1, has="h"),
    Pattern("concealed-hand", 2, "Concealed Hand", concealed="yes", win="discard"),
    Pattern("all-chows", 2, "All Chows", "no-honors", sequences=4, lacks="h"),
    Pattern("tile-hog", 2, "Tile Hog", most=3),
    Pattern("double-pung", 2, "Double Pung", most=2, triplets=2),
    Pattern("two-concealed-pungs", 2, "Two Concealed Pungs", triplets=2),
    Pattern("concealed-kong", 2, "Concealed Kong", "melded-kong", triplets=1),
    Pattern("all-simples", 2, "All Simples", "no-honors", has="m", lacks="ht"),
    Pattern("pure-double-chow", 1, "Pure Double Chow", most=2, sequences=2),
    Pattern("mixed-double-chow", 1, "Mixed Double Chow", most=3, sequences=2),
    Pattern("short-straight", 1, "Short Straight", most=3, sequences=2, has="m"),
    Pattern("two-terminal-chows", 1, "Two Terminal Chows", most=2, sequences=2, has="tm"),
    Pattern("pung-of-terminals", 1, "Pung of Terminals or Honors", most=4, triplets=1),
    Pattern("melded-kong", 1, "Melded Kong", triplets=1, concealed="no"),
    Pattern("one-voided-suit", 1, "One Voided Suit"),
    Pattern("no-honors", 1, "No Honors", lacks="h"),
    Pattern("edge-wait", 1, "Edge Wait", "closed-wait single-wait", sequences=1, has="tm"),
    Pattern("closed-wait", 1, "Closed Wait", "single-wait", sequences=1, has="m"),
    Pattern("single-wait", 1, "Single Wait"),
    Pattern("self-drawn", 1, "Self-Drawn", win="self-draw", auto=True),
    Pattern("flower", 1, "Flower Tiles", most=8, lucky=True),
)
PATTERNS = {p.key: p for p in _ALL}
IMPLIED = {p.key: frozenset(p.without.split()) for p in _ALL}
LUCKY = tuple(p.key for p in _ALL if p.lucky)
GROUPS = {name: [p for p in _ALL if p.lucky == (not least) and least <= p.points <= most and not p.auto] for name, least, most in (
    (later("How it was won"), 0, 88), (later("1 to 4 points"), 1, 4), (later("6 and 8 points"), 6, 8), (later("12 and 16 points"), 12, 16),
    (later("24 to 48 points"), 24, 48), (later("64 and 88 points"), 64, 88))}
_PAIRS = ("pure-double-chow", "mixed-double-chow", "short-straight", "two-terminal-chows")
_NEVER = [{"last-tile-draw", "replacement-tile"}, {"last-tile-claim", "robbing-the-kong"}, {"knitted-straight", "all-pungs"}]
_NEVER += [{"chicken-hand", p.key} for p in _ALL if p.key not in ("chicken-hand", "flower")]
_NEVER += [{a, b} for tiles in (("upper-tiles", "upper-four", "middle-tiles", "lower-tiles", "lower-four"),) for a in tiles for b in tiles if a < b]
_NEVER += [{"knitted-straight", p.key} for p in _ALL if p.sequences > 1 and p.key != "all-chows" or p.triplets > 1]


def _clash(a: Pattern, b: Pattern) -> bool:
    return (b.key in IMPLIED[a.key]
            or {a.key, b.key} in _NEVER
            or a.sequences + b.triplets > 4
            or any(fact in b.lacks for fact in a.has)
            or a.irregular and bool(b.sequences or b.triplets)
            or a.irregular and b.irregular and {a.key, b.key} != {"greater-honors-and-knitted", "lesser-honors-and-knitted"}
            or bool(a.concealed and b.concealed) and a.concealed != b.concealed
            or bool(a.win and b.win) and a.win != b.win)


def _fits(chosen: Mapping[str, int]) -> bool:
    """Whether there are enough sets. After a pattern of three sequences, the fourth can count once more with one of them, and
    four sequences can make three pairs at most. static/mcr.js does the same."""
    found = [PATTERNS[key] for key in chosen]
    longest = max((p.sequences for p in found if p.key != "all-chows"), default=0)
    pairs, triplets = sum(chosen.get(key, 0) for key in _PAIRS), max((p.triplets for p in found), default=0)
    if pairs > {4: 0, 3: 1}.get(longest, 3):
        return False
    winds = bool(chosen.get("prevalent-wind")) + bool(chosen.get("seat-wind"))                       # they can be the same one
    ends = chosen.get("pung-of-terminals", 0) + (winds > 0) + bool(chosen.get("dragon-pung")) + 2 * bool(chosen.get("two-dragon-pungs"))
    sequences = max((p.sequences for p in found), default=0)
    return sequences + max(triplets, ends) <= 4


def complete(patterns: Mapping[str, int], self_draw: bool) -> dict[str, int]:
    """Also with what follows from how the hand was won."""
    chosen = {key: n for key, n in patterns.items() if key != "self-drawn"}
    if self_draw and not any("self-drawn" in IMPLIED.get(key, ()) for key in chosen):
        chosen["self-drawn"] = 1
    return {key: chosen[key] for key in [*(k for k in PATTERNS if k in chosen), *(k for k in chosen if k not in PATTERNS)]}


def points_of(patterns: Mapping[str, int]) -> dict[str, int]:
    return {key: PATTERNS[key].points * n for key, n in patterns.items()}


def check_value(points: int, flowers: int = 0) -> int:
    if type(points) is not int or not 1 <= points <= MOST_POINTS:
        raise ScoreError(tr("A hand can't be worth {n} points.", n=points))
    if points - flowers < MINIMUM:
        raise ScoreError(tr("A hand needs at least {n} points to win here, without its flowers.", n=MINIMUM))
    return points


def evaluate(patterns: Mapping[str, int], self_draw: bool, facts: Iterable[str] = ()) -> dict[str, int]:
    """The hand's patterns, completed. Combinations that break the rules or can't exist are refused. `facts`: from impossible.facts."""
    chosen = complete(patterns, self_draw)
    for key, times in chosen.items():
        if key not in PATTERNS:
            raise ScoreError(tr("There's no pattern called “{name}”.", name=key))
        name, needs = tr(PATTERNS[key].name), PATTERNS[key].win
        if not 1 <= times <= PATTERNS[key].most:
            raise ScoreError(tr("{name} can't be counted {n} times.", name=name, n=times))
        if needs == "self-draw" and not self_draw:
            raise ScoreError(tr("{name} needs a self-drawn win.", name=name))
        if needs == "discard" and self_draw:
            raise ScoreError(tr("{name} needs a win on another player's tile.", name=name))
    found = [PATTERNS[key] for key in chosen]
    for i, a in enumerate(found):
        for b in found[i + 1:]:
            if _clash(a, b) or _clash(b, a):
                raise ScoreError(tr("{a} and {b} can't be counted together.", a=tr(a.name), b=tr(b.name)))
    if not _fits(chosen):
        raise ScoreError(tr("These patterns need more than four sets."))
    impossible.check("mcr", PATTERNS, chosen, {*facts, *impossible.facts(self_draw)})
    return chosen


def read(data: Mapping) -> dict:
    """A result as it's kept: {"winner": None} if nobody won. Otherwise with the discarder (None: the winner drew the tile), and
    either the patterns, the points or the tiles. With tiles there's also `lucky`, with what they don't show, each flower
    included, and `score` adds the patterns. `fouls`: how many each seat made, one for each 10 points to everyone else."""
    from . import mcr_tiles                                          # which needs this file
    wrong = ScoreError(tr("That can't be done."))

    def seat(key: str) -> int | None:
        value = data.get(key)
        if value is not None and (type(value) is not int or value not in SEATS):
            raise wrong
        return value
    winner, extras, fouls = seat("winner"), {}, data.get("fouls")
    if fouls is not None:
        if not isinstance(fouls, list) or len(fouls) != 4 or not all(type(n) is int and 0 <= n <= MOST_FOULS for n in fouls):
            raise wrong
        if winner is not None and fouls[winner]:
            raise ScoreError(tr("Whoever makes a foul can't win that hand."))
        if any(fouls):
            extras["fouls"] = list(fouls)
    if winner is None:
        return {"winner": None} | extras
    discarder = seat("discarder")
    if discarder == winner:
        raise ScoreError(tr("The winner can't be the one who discarded the tile."))
    result = {"winner": winner, "discarder": discarder, "responsible": "discarder"} | extras
    patterns, points = data.get("patterns"), data.get("points")
    if data.get("tiles") is not None:
        lucky = data.get("lucky", [])
        if patterns is not None or points is not None or not isinstance(lucky, list) or len(lucky) > 12 or not all(key in LUCKY for key in lucky):
            raise wrong
        tiles = mcr_tiles.read(data["tiles"])
        if flowers := mcr_tiles.read_flowers(data["tiles"]):         # they say how many there are. Otherwise `lucky` may
            tiles["flowers"], lucky = flowers, [key for key in lucky if key != "flower"] + ["flower"] * len(flowers)
        return result | {"tiles": tiles, "lucky": sorted(lucky, key=LUCKY.index)}
    if isinstance(patterns, dict) and points is None:
        if len(patterns) > len(PATTERNS) or not all(isinstance(k, str) and type(n) is int for k, n in patterns.items()):
            raise wrong
        return result | {"patterns": dict(patterns)}
    if type(points) is int and patterns is None:
        return result | {"points": points}
    raise wrong


def score(result: dict, options: Options = Options(), number: int = 0) -> tuple[int, list[int]]:
    """What a hand from `read` is worth, and what each seat gets. Its patterns are completed.

    `number`: which of the table's hands it is, the first being 0. The prevalent wind changes after every four."""
    changes, points = [0] * 4, 0
    winner = result["winner"]
    if winner is not None:
        self_draw = result["discarder"] is None
        if "tiles" in result:
            from . import mcr_tiles
            result["patterns"] = mcr_tiles.patterns(result["tiles"], (winner - number) % 4, number // 4 % 4, self_draw, result["lucky"])
            impossible.check("mcr", PATTERNS, result["patterns"], impossible.facts(self_draw, (winner - number) % 4, number // 4 % 4))
        if "patterns" in result:
            if "tiles" not in result:
                result["patterns"] = evaluate(result["patterns"], self_draw, impossible.facts(self_draw, (winner - number) % 4, number // 4 % 4))
            points = check_value(sum(points_of(result["patterns"]).values()), result["patterns"].get("flower", 0))
        else:
            points = check_value(result["points"])
        changes = [-BASE - (points if self_draw or seat == result["discarder"] else 0) for seat in SEATS]
        changes[winner] = 3 * (BASE + points) if self_draw else 3 * BASE + points
    for seat, fouls in enumerate(result.get("fouls", ())):
        for other in SEATS:
            changes[other] += FOUL * fouls * (1 if other != seat else -3)
    return points, changes


def for_page(options: Options) -> dict:
    """What a phone needs to work out a hand by itself: see static/mcr.js."""
    return {
        "minimum": MINIMUM, "base": BASE, "foul": FOUL, "most": MOST_POINTS, "pairs": _PAIRS,
        "patterns": {p.key: {
            "points": p.points, "win": p.win, "lucky": p.lucky, "auto": p.auto, "most": p.most, "sequences": p.sequences, "triplets": p.triplets,
            "implied": sorted(IMPLIED[p.key]), "clashes": [q.key for q in _ALL if q is not p and (_clash(p, q) or _clash(q, p))],
        } for p in _ALL},
    }

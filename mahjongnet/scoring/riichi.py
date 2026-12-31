"""Riichi (Japanese mahjong): what a hand is worth, who pays, and what's left on the table for the next one.

The rules are EMA's, edition of 2025, though a game can have red fives: 4 han with 30 fu (and 3 with 60) count as a mangan, no counted yakuman, one
yakuman at most, and every winner on a discard is paid. Their text isn't free to reuse here, so none of it is copied.

Seats are numbers from 0 to 3, as in zung_jung.py. Points are gains and losses, so everyone starts at 0 instead of 30,000.
"""

from __future__ import annotations

from collections.abc import Hashable, Iterable, Mapping
from dataclasses import dataclass
from typing import Literal

from ..errors import ScoreError
from ..lang import later, tr
from . import impossible

SEATS = range(4)
BET, COUNTER, NOTEN = 1000, 100, 3000                                # a counter is paid by each of the three, or all by the discarder
# At the end of a game, for the four places at the table. Oka: everyone starts with 25,000 and pays back 30,000, and the first gets those 20,000.
UMA = {"15-5": (15_000, 5_000), "10-5": (10_000, 5_000), "20-10": (20_000, 10_000), "30-10": (30_000, 10_000), "none": (0, 0)}
OKA = {"none": 0, "20": 20_000}
RED_FIVES = ("no", "yes")                                           # the default first
CHOMBO = 20_000                                                      # off the tournament score, after the uma
MOST_HAN = 13                                                        # means a yakuman
FU = (20, 25, 30, 40, 50, 60, 70, 80, 90, 100, 110, 120, 130, 140)
MOST_DORA = 20
START_POINTS = 25_000                                                # what everyone has at first. Only shown: the scores are kept as changes
TARGET = 30_000                                                      # what somebody has to reach in sudden death
START = {"deals": 0, "counters": 0, "bets": 0, "same": None}


@dataclass(frozen=True)
class Options:
    # What a chombo costs. "score": points off the tournament's score. "mangan": the others get what a mangan would have cost them.
    chombo: Literal["score", "mangan"] = "score"
    uma: str = "15-5"
    oka: str = "none"
    red_fives: Literal["no", "yes"] = "no"                          # one 5 of each suit is red, and counts 1 han. EMA has none

    def __post_init__(self):
        if self.chombo not in ("score", "mangan") or self.uma not in UMA or self.oka not in OKA or self.red_fives not in RED_FIVES:
            raise ValueError("unknown Riichi option")

    @property
    def bonus(self) -> tuple[int, ...]:
        """What each place gets at the end, uma and oka together."""
        (first, second), oka = UMA[self.uma], OKA[self.oka]
        return first + oka - oka // 4, second - oka // 4, -second - oka // 4, -first - oka // 4


@dataclass(frozen=True)
class Pattern:
    """A yaku, or something else that has to be known."""
    key: str
    han: int                                                         # 13: a yakuman
    name: str
    opened: int = 0                                                  # han in an open hand. 0: it needs a concealed one
    without: str = ""                                                # what can't be counted with it
    win: Literal["", "self-draw", "discard"] = ""
    lucky: bool = False                                              # tiles don't show it
    auto: bool = False                                               # it follows from something else that was entered
    most: int = 1

    @property
    def points(self) -> int:
        return self.han


Y = MOST_HAN
_ALL = (
    Pattern("riichi", 1, "Riichi", lucky=True, auto=True),
    Pattern("double-riichi", 2, "Double Riichi", without="riichi", lucky=True),
    Pattern("ippatsu", 1, "Ippatsu", without="after-a-quad", lucky=True),
    Pattern("fully-concealed", 1, "Menzen Tsumo", win="self-draw"),
    Pattern("after-a-quad", 1, "Rinshan Kaihou", 1, "under-the-sea pinfu seven-pairs", win="self-draw", lucky=True),
    Pattern("robbing-a-quad", 1, "Chankan", 1, "under-the-river", win="discard", lucky=True),
    Pattern("under-the-sea", 1, "Haitei", 1, win="self-draw", lucky=True),
    Pattern("under-the-river", 1, "Houtei", 1, win="discard", lucky=True),
    Pattern("pinfu", 1, "Pinfu", without="seven-pairs triple-triplet three-concealed three-quads all-triplets little-dragons terminals-and-honors "
            "dragon-triplet seat-wind round-wind"),
    Pattern("double-sequence", 1, "Iipeikou", without="seven-pairs triple-triplet three-concealed three-quads all-triplets "
            "terminals-and-honors twice-double-sequence"),
    Pattern("all-simples", 1, "Tanyao", 1, "dragon-triplet seat-wind round-wind straight half-outside little-dragons terminals-and-honors half-flush full-outside"),
    Pattern("dragon-triplet", 1, later("Yakuhai: dragons"), 1, "seven-pairs full-flush full-outside twice-double-sequence", most=2),
    Pattern("seat-wind", 1, later("Yakuhai: seat wind"), 1, "seven-pairs full-flush full-outside twice-double-sequence"),
    Pattern("round-wind", 1, later("Yakuhai: round wind"), 1, "seven-pairs full-flush full-outside twice-double-sequence"),
    Pattern("seven-pairs", 2, "Chiitoitsu", without="triple-sequence straight half-outside triple-triplet three-concealed three-quads all-triplets "
            "little-dragons twice-double-sequence full-outside"),
    Pattern("triple-sequence", 2, "Sanshoku Doujun", 1, "straight triple-triplet three-concealed three-quads all-triplets little-dragons "
            "terminals-and-honors twice-double-sequence half-flush full-flush"),
    Pattern("straight", 2, "Ittsuu", 1, "half-outside triple-triplet three-concealed three-quads all-triplets little-dragons terminals-and-honors "
            "twice-double-sequence full-outside"),
    Pattern("half-outside", 2, "Chanta", 1, "all-triplets terminals-and-honors full-outside full-flush"),
    Pattern("triple-triplet", 2, "Sanshoku Doukou", 2, "little-dragons twice-double-sequence half-flush full-flush"),
    Pattern("three-concealed", 2, "San'ankou", 2, "twice-double-sequence"),
    Pattern("three-quads", 2, "Sankantsu", 2, "twice-double-sequence"),
    Pattern("all-triplets", 2, "Toitoi", 2, "twice-double-sequence full-outside"),
    Pattern("little-dragons", 2, "Shousangen", 2, "twice-double-sequence full-outside full-flush"),
    Pattern("terminals-and-honors", 2, "Honroutou", 2, "twice-double-sequence full-outside full-flush"),
    Pattern("twice-double-sequence", 3, "Ryanpeikou"),
    Pattern("half-flush", 3, "Honitsu", 2, "full-outside full-flush"),
    Pattern("full-outside", 3, "Junchan", 2),
    Pattern("blessing-of-man", 5, "Renhou", win="discard", lucky=True),
    Pattern("full-flush", 6, "Chinitsu", 5),
    Pattern("dora", 1, "Dora", 1, lucky=True, most=MOST_DORA),
    Pattern("red-five", 1, "Aka Dora", 1, lucky=True, most=3),
    Pattern("thirteen-orphans", Y, "Kokushi Musou"),
    Pattern("nine-gates", Y, "Chuuren Poutou"),
    Pattern("blessing-of-heaven", Y, "Tenhou", win="self-draw", lucky=True),
    Pattern("blessing-of-earth", Y, "Chiihou", win="self-draw", lucky=True),
    Pattern("four-concealed", Y, "Suuankou"),
    Pattern("four-quads", Y, "Suukantsu", Y),
    Pattern("all-green", Y, "Ryuuiisou", Y),
    Pattern("all-terminals", Y, "Chinroutou", Y),
    Pattern("all-honors", Y, "Tsuuiisou", Y),
    Pattern("big-dragons", Y, "Daisangen", Y),
    Pattern("little-winds", Y, "Shousuushii", Y),
    Pattern("big-winds", Y, "Daisuushii", Y),
    Pattern("open-hand", 0, later("Open hand")),
)
PATTERNS = {p.key: p for p in _ALL}
LUCKY = tuple(p.key for p in _ALL if p.lucky and not p.auto)
YAKUMAN = tuple(p.key for p in _ALL if p.han == Y)
LIABLE = ("big-dragons", "big-winds")
BONUS = ("dora", "red-five")                                         # han, but not a yaku
ALONE = "blessing-of-man"                                            # it doesn't combine with anything
# The two ways in which the form sorts the yaku. What isn't a yaku, or follows from something else, has a place of its own there.
_YAKU = [p for p in _ALL if p.key not in ("riichi", "open-hand", *BONUS)]
_CATEGORIES = {
    later("Sequences"): "pinfu double-sequence twice-double-sequence triple-sequence straight",
    later("Triplets and kong"): "all-triplets triple-triplet three-concealed three-quads four-concealed four-quads",
    later("Winds and dragons"): "dragon-triplet seat-wind round-wind little-dragons big-dragons little-winds big-winds all-honors",
    later("Ends of the suits"): "all-simples half-outside full-outside terminals-and-honors all-terminals",
    later("One suit or color"): "half-flush full-flush nine-gates all-green",
    later("Not four sets and a pair"): "seven-pairs thirteen-orphans",
}
LUCKY_GROUP = later("How it was won")
SORTS = {
    "category": {LUCKY_GROUP: [p for p in _YAKU if p.lucky or p.key == "fully-concealed"], **{name: [PATTERNS[key] for key in keys.split()] for name, keys in _CATEGORIES.items()}},
    "han": {name: [p for p in _YAKU if p.han in worth] for name, worth in ((later("1 han"), (1,)), (later("2 han"), (2,)), (later("3 han"), (3,)), (later("5 and 6 han"), (5, 6)), (later("Yakuman"), (Y,)))},
}


class OrderError(ScoreError):
    """A hand doesn't fit to the ones before it."""


def _clash(a: Pattern, b: Pattern) -> bool:
    return (b.key in a.without.split()
            or a.key == ALONE and b.key != "riichi"
            or a.han == Y and (b.han == Y or not b.lucky and b.key not in ("open-hand", "fully-concealed") or b.key in BONUS)
            or a.key == "open-hand" and not b.opened
            or bool(a.win and b.win) and a.win != b.win)


# ---- what a hand is worth


def complete(patterns: Mapping[str, int], self_draw: bool, declared: bool) -> dict[str, int]:
    """Also with what follows from what else was entered. Nothing counts beside a yakuman."""
    chosen = {key: n for key, n in patterns.items() if key != "riichi"}
    if yakuman := next((key for key in chosen if key in YAKUMAN), None):
        return {yakuman: 1} | {key: 1 for key in ("open-hand",) if key in chosen}
    if declared and "double-riichi" not in chosen and ALONE not in chosen:
        chosen["riichi"] = 1
    if "little-dragons" in chosen:
        chosen["dragon-triplet"] = 2
    if "terminals-and-honors" in chosen and "seven-pairs" not in chosen:
        chosen["all-triplets"] = 1
    if self_draw and "open-hand" not in chosen and any(key in PATTERNS and not PATTERNS[key].opened for key in chosen):
        chosen["fully-concealed"] = 1
    return {key: chosen[key] for key in [*(k for k in PATTERNS if k in chosen), *(k for k in chosen if k not in PATTERNS)]}


def points_of(patterns: Mapping[str, int]) -> dict[str, int]:
    """The han of each pattern."""
    opened = "open-hand" in patterns
    return {key: (PATTERNS[key].opened if opened else PATTERNS[key].han) * n for key, n in patterns.items()}


def fu_of(patterns: Mapping[str, int], self_draw: bool, fu: int) -> int:
    """Two patterns settle it."""
    if "seven-pairs" in patterns:
        return 25
    return (20 if self_draw else 30) if "pinfu" in patterns else fu


def check_fu(han: int, fu: int, self_draw: bool) -> None:
    if type(han) is not int or not 1 <= han <= MOST_HAN or fu not in FU:
        raise ScoreError(tr("That can't be done."))
    if han < 5 and (fu == 20 and (not self_draw or han < 2) or fu == 25 and han < (3 if self_draw else 2)):
        raise ScoreError(tr("A hand can't have {han} han and {fu} fu.", han=han, fu=fu))


def name_of(han: int, fu: int) -> str:
    """Such as Mangan, or "" for a smaller hand."""
    return {8000: "Yakuman", 6000: "Sanbaiman", 4000: "Baiman", 3000: "Haneman", 2000: "Mangan"}.get(base(han, fu), "")


def base(han: int, fu: int) -> int:
    for least, value in ((MOST_HAN, 8000), (11, 6000), (8, 4000), (6, 3000), (5, 2000)):
        if han >= least:
            return value
    value = fu * 2 ** (han + 2)
    return 2000 if value > 1900 else value


def _up(points: int) -> int:
    return -(-points // 100) * 100


def payments(value: int, winner: int, discarder: int | None, east: int) -> list[int]:
    """What each seat pays for a hand with that base, without counters."""
    paid = [0] * 4
    if discarder is not None:
        paid[discarder] = _up(value * (6 if winner == east else 4))
    else:
        for seat in SEATS:
            if seat != winner:
                paid[seat] = _up(value * (2 if east in (winner, seat) else 1))
    return paid


def evaluate(patterns: Mapping[str, int], self_draw: bool, declared: bool = False, facts: Iterable[str] = ()) -> dict[str, int]:
    """The hand's patterns, completed. Combinations that can't be are refused. `facts`: from impossible.facts."""
    for key, times in patterns.items():
        if key not in PATTERNS:
            raise ScoreError(tr("There's no pattern called “{name}”.", name=key))
        name, needs = tr(PATTERNS[key].name), PATTERNS[key].win
        if not 1 <= times <= PATTERNS[key].most:
            raise ScoreError(tr("{name} can't be counted {n} times.", name=name, n=times))
        if needs == "self-draw" and not self_draw:
            raise ScoreError(tr("{name} needs a self-drawn win.", name=name))
        if needs == "discard" and self_draw:
            raise ScoreError(tr("{name} needs a win on another player's tile.", name=name))
    if not declared and (key := next((key for key in ("double-riichi", "ippatsu") if key in patterns), None)):
        raise ScoreError(tr("{name} needs a winner who declared riichi.", name=tr(PATTERNS[key].name)))
    found = [PATTERNS[key] for key in {**patterns, **complete(patterns, self_draw, declared)}]
    for i, a in enumerate(found):
        for b in found[i + 1:]:
            if _clash(a, b) or _clash(b, a):
                raise ScoreError(tr("{a} and {b} can't be counted together.", a=tr(a.name), b=tr(b.name)))
    chosen = complete(patterns, self_draw, declared)
    impossible.check("riichi", PATTERNS, {**patterns, **chosen}, {*facts, *impossible.facts(self_draw, declared=declared)})
    if not any(key != "open-hand" and key not in BONUS for key in chosen):
        raise ScoreError(tr("A hand needs at least one yaku to win. Dora aren't one."))
    return chosen


def han_of(patterns: Mapping[str, int]) -> int:
    """Without a yakuman it's never 13: more than 11 make no difference."""
    if any(key in YAKUMAN for key in patterns):
        return MOST_HAN
    return min(11, sum(points_of(patterns).values()))


# ---- the hands at a table


def _winners(state: Mapping, result: Mapping) -> list[int]:
    return [*(state["same"]["winners"] if state["same"] else ()), result["winner"]]


def after(state: Mapping, result: Mapping) -> dict:
    """What the next hand starts with.

    `more` in a result: somebody else won on the same tile, and that's the next hand. Until then nothing moves on, and `same` has the
    discarder, who has won so far, and who had declared riichi.
    """
    east = state["deals"] % 4
    if result["winner"] is None:
        if "chombo" in result:
            return dict(state)
        return {"deals": state["deals"] + (east not in result["tenpai"]), "counters": state["counters"] + 1,
                "bets": state["bets"] + len(result["riichi"]), "same": None}
    winners = _winners(state, result)
    if result.get("more"):
        same = {"discarder": result["discarder"], "winners": winners, "riichi": state["same"]["riichi"] if state["same"] else result["riichi"]}
        return {"deals": state["deals"], "counters": state["counters"], "bets": 0, "same": same}
    stays = east in winners
    return {"deals": state["deals"] + (not stays), "counters": state["counters"] + 1 if stays else 0, "bets": 0, "same": None}


def on_top(state: Mapping, result: Mapping) -> dict:
    """What a winner gets besides the hand's value, in points: the `counters`, and the `bets` they collect, with `own` if theirs is among them.
    When several win on a tile, the first collects all bets, and the others only get their own back."""
    if result["winner"] is None:
        return {"bets": 0, "own": False, "counters": 0}
    same = state["same"]
    declared = same["riichi"] if same else result["riichi"]
    own = result["winner"] in declared
    return {"bets": BET * (own if same else state["bets"] + len(declared)), "own": own, "counters": 3 * COUNTER * state["counters"]}


def collect(points: Mapping[Hashable, int], state: Mapping) -> dict[Hashable, int]:
    """Everyone's points at the end of a game: the bets that nobody won go to whoever is first."""
    best = max(points.values())
    first = [player for player, n in points.items() if n == best]
    return {player: n + (state["bets"] * BET // len(first) if player in first else 0) for player, n in points.items()}


def read(data: Mapping) -> dict:
    """A result as it's kept.

    Somebody won: {"winner", "discarder" (None: they drew the tile), "riichi": who had declared it}, perhaps "more" (see `after`) and
    "liable" (who fed the last set of a yakuman), and either the patterns with the fu, the han with the fu, or the tiles. With tiles
    there's `lucky`, with what they don't show, each dora and red five included, and `score` adds the patterns, the fu and the han.
    A draw: {"winner": None, "riichi", "tenpai"}. A chombo: {"winner": None, "chombo": who}.
    """
    from . import riichi_tiles                                       # which needs this file
    wrong = ScoreError(tr("That can't be done."))

    def seat(key: str) -> int | None:
        value = data.get(key)
        if value is not None and (type(value) is not int or value not in SEATS):
            raise wrong
        return value

    def seats(key: str) -> list[int]:
        value = data.get(key, [])
        if not isinstance(value, list) or not all(type(n) is int and n in SEATS for n in value):
            raise wrong
        return sorted(set(value))
    winner, declared = seat("winner"), seats("riichi")
    if winner is None:
        if (chombo := seat("chombo")) is not None:
            return {"winner": None, "chombo": chombo}
        return {"winner": None, "riichi": declared, "tenpai": sorted({*seats("tenpai"), *declared})}
    discarder, liable = seat("discarder"), seat("liable")
    if discarder == winner:
        raise ScoreError(tr("The winner can't be the one who discarded the tile."))
    result = {"winner": winner, "discarder": discarder, "responsible": "discarder", "riichi": declared}
    if data.get("more"):
        if discarder is None:
            raise ScoreError(tr("Only a discarded tile can be won on by more than one player."))
        result["more"] = True
    if liable is not None:
        if liable == winner:
            raise wrong
        if liable != discarder:
            result["liable"] = liable
    patterns, fu, han, lucky = data.get("patterns"), data.get("fu"), data.get("han"), data.get("lucky", [])
    if data.get("tiles") is not None:
        if patterns is not None or not isinstance(lucky, list) or len(lucky) > MOST_DORA + 12 or not all(isinstance(key, str) and key in LUCKY for key in lucky):
            raise wrong
        return result | {"tiles": riichi_tiles.read(data["tiles"]), "lucky": sorted(lucky, key=LUCKY.index)}
    if type(fu) is not int or fu not in FU:
        raise wrong
    if isinstance(patterns, dict):
        if len(patterns) > len(PATTERNS) or not all(isinstance(k, str) and type(n) is int for k, n in patterns.items()):
            raise wrong
        return result | {"patterns": dict(patterns), "fu": fu}
    if type(han) is int:
        return result | {"han": han, "fu": fu}
    raise wrong


def score(result: dict, options: Options = Options(), state: Mapping = START) -> tuple[int, list[int]]:
    """What a hand from `read` is worth without counters and bets, and what each seat gains or loses with them.

    Whoever has declared riichi pays their bet here, also if they get it back at once. A result's patterns are completed."""
    changes, east, winner = [0] * 4, state["deals"] % 4, result["winner"]
    same = state["same"]
    if winner is None:
        if same:
            raise OrderError(tr("The hand before says that somebody else won on the same tile. Enter their hand, or correct that one."))
        if "chombo" in result:
            seat = result["chombo"]
            if options.chombo == "mangan":
                changes = [4000 if east in (seat, n) else 2000 for n in SEATS]
                changes[seat] -= sum(changes)
            return 0, changes
        waiting = result["tenpai"]
        if 0 < len(waiting) < 4:
            changes = [NOTEN // len(waiting) if n in waiting else -NOTEN // (4 - len(waiting)) for n in SEATS]
        for seat in result["riichi"]:
            changes[seat] -= BET
        return 0, changes

    discarder, self_draw = result["discarder"], result["discarder"] is None
    if same:
        if discarder != same["discarder"]:
            raise OrderError(tr("The hand before says that somebody else won on the same tile. Enter their hand, or correct that one."))
        if winner in same["winners"] or (winner - discarder) % 4 < (same["winners"][-1] - discarder) % 4:
            raise OrderError(tr("When several players win on a tile, enter them in turn order after whoever discarded it."))
    if result.get("more") and (winner - discarder) % 4 == 3:
        raise OrderError(tr("When several players win on a tile, enter them in turn order after whoever discarded it."))
    declared = same["riichi"] if same else result["riichi"]
    if "tiles" in result:
        from . import riichi_tiles
        result["patterns"], result["fu"] = riichi_tiles.patterns(
            result["tiles"], (winner - east) % 4, state["deals"] // 4 % 4, self_draw, winner in declared, result["lucky"])
    if "patterns" in result:
        if options.red_fives == "no" and "red-five" in result["patterns"]:
            raise ScoreError(tr("This game is played without red fives."))
        facts = impossible.facts(self_draw, (winner - east) % 4, state["deals"] // 4 % 4, winner in declared)
        if "tiles" in result:
            impossible.check("riichi", PATTERNS, result["patterns"], facts)
        else:
            result["patterns"] = evaluate(result["patterns"], self_draw, winner in declared, facts)
        if "blessing-of-heaven" in result["patterns"] and winner != east:
            raise ScoreError(tr("Only East can win with {name}.", name=tr(PATTERNS["blessing-of-heaven"].name)))
        if "blessing-of-earth" in result["patterns"] and winner == east:
            raise ScoreError(tr("East can't win with {name}.", name=tr(PATTERNS["blessing-of-earth"].name)))
        result["fu"], result["han"] = fu_of(result["patterns"], self_draw, result["fu"]), han_of(result["patterns"])
    check_fu(result["han"], result["fu"], self_draw)

    paid = payments(base(result["han"], result["fu"]), winner, discarder, east)
    value = sum(paid)
    if (liable := result.get("liable")) is not None:
        if result["han"] < MOST_HAN or "patterns" in result and not any(key in LIABLE for key in result["patterns"]):
            raise ScoreError(tr("Only for {a} and {b} can somebody be liable.", a=tr(PATTERNS[LIABLE[0]].name), b=tr(PATTERNS[LIABLE[1]].name)))
        paid = [value * (seat == liable) if self_draw else value // 2 * (seat in (liable, discarder)) for seat in SEATS]
    counters = COUNTER * state["counters"]
    for seat in SEATS:
        extra = 0 if seat == winner else counters if self_draw and liable is None else 3 * counters if seat == (liable if self_draw else discarder) else 0
        changes[seat] -= paid[seat] + extra
    changes[winner] += value + 3 * counters
    if same:                                                         # the first winner has collected all the bets
        if winner in declared:
            changes[winner] += BET
            changes[same["winners"][0]] -= BET
    else:
        for seat in declared:
            changes[seat] -= BET
        changes[winner] += BET * (state["bets"] + len(declared))
    return value, changes


def for_page(options: Options) -> dict:
    """What a phone needs to work out a hand by itself: see static/riichi.js."""
    return {
        "minimum": 0, "chombo": options.chombo, "yakuman": YAKUMAN, "liable": LIABLE, "alone": ALONE, "fu": FU, "mostHan": MOST_HAN,
        "redFives": options.red_fives == "yes",
        "patterns": {p.key: {
            "points": p.han, "opened": p.opened, "win": p.win, "lucky": p.lucky, "auto": p.auto, "most": p.most,
            "clashes": [q.key for q in _ALL if q is not p and (_clash(p, q) or _clash(q, p))],
        } for p in _ALL},
    }

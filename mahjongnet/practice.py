"""What the tools are made of: the worth of a hand outside of any game, and hands to practice with.

Each question has a number, and the same number always gives the same question. So nothing has to be kept.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from functools import lru_cache
from random import Random
from types import SimpleNamespace

from . import play, tournaments
from .errors import ScoreError
from .lang import later, tr
from .scoring import mcr, riichi, shape, tiles
from .scoring.tiles import HONOR, TILES

QUESTIONS = 1_000_000
LEVELS = {"easy": later("Easy"), "medium": later("Medium"), "hard": later("Hard")}                # the hand is ready after the right throw, or one or two tiles away
# What tiles don't show, for each ruleset: those that somebody can tick.
LUCKY = {"zung-jung": tiles.LUCKY, "mcr": tuple(key for key in mcr.LUCKY if key != "flower"),
         "riichi": tuple(key for key in riichi.LUCKY if key not in riichi.BONUS), "orama-108": ()}


@dataclass(frozen=True)
class Worth:
    """What a hand is worth. The seats are the winds: East is 0."""
    points: int
    changes: Sequence[int]
    result: Mapping                                                  # as a game keeps it, with the patterns

    @property
    def others(self) -> list[tuple[str, int]]:
        """What the other three gain or lose, those who get the same together: "discarder", "east", "each" or "rest" (after one of the first two)."""
        winner, discarder = self.result["winner"], self.result["discarder"]
        rest = {n: change for n, change in enumerate(self.changes) if n != winner}
        first = [("discarder", rest.pop(discarder))] if discarder is not None else [("east", rest.pop(0))] if winner and rest[0] != rest[max(rest)] else []
        return [*first, ("rest" if first else "each", next(iter(rest.values())))]


def worth(ruleset: str, data: Mapping) -> Worth:
    """`data`: "tiles" and "lucky" as in a game, "seat" and "table" (the winds, from 0 for East), "self_draw", and in Riichi "declared"."""
    seat, table = data.get("seat", 0), data.get("table", 0)
    if any(type(n) is not int or n not in range(4) for n in (seat, table)):
        raise ScoreError(tr("That can't be done."))
    game = SimpleNamespace(ruleset=ruleset, scoring=tournaments.scoring_of({"ruleset": ruleset, "minimum": "0", "listed_limit": "full", "uma": "none", "oka": "none", "red_fives": "yes"}, True))
    sent = {"winner": seat, "discarder": None if data.get("self_draw") else 0 if seat else 1, "tiles": data.get("tiles") or {}}
    if ruleset != "orama-108":
        sent["lucky"] = data.get("lucky", [])
    if ruleset == "riichi" and data.get("declared"):
        sent["riichi"] = [seat]
    result = play.read(game, sent)
    points, changes = play.score(game, result, riichi.START | {"deals": 4 * table})
    return Worth(points, changes, result)


# ---- how many points? -----------------------------------------------------------------------------


@dataclass(frozen=True)
class Question:
    data: Mapping                                                    # see worth
    worth: Worth
    choices: list[int]


def _tiles_of(kind: str, tile: int) -> list[int]:
    return tiles.Set(kind, tile).tiles


def _sets(rng: Random, how_many: int, runs: float, among: Sequence[int]) -> list[tuple[str, int]] | None:
    """Sets, with the pair at the end as ("pair", tile). `runs`: how likely each is a sequence. None if there aren't enough tiles for them."""
    starts = [i for i in among if i < HONOR and i % 9 <= 6 and i + 1 in among and i + 2 in among]
    found = [("sequence", rng.choice(starts)) if starts and rng.random() < runs else ("triplet", rng.choice(among)) for _ in range(how_many)] + [("pair", rng.choice(among))]
    used = Counter(i for kind, tile in found for i in ([tile] * 2 if kind == "pair" else _tiles_of(kind, tile)))
    return found if max(used.values()) <= 4 else None


def _hand(rng: Random, ruleset: str) -> dict | None:
    """Something that may be a winning hand."""
    suit = 9 * rng.randrange(3)
    among = rng.choice([range(34), range(27), [i for i in range(27) if i % 9 not in (0, 8)], [*range(suit, suit + 9), *range(27, 34)]])
    data = {"seat": rng.randrange(4), "table": rng.randrange(2), "self_draw": rng.random() < .4, "lucky": []}
    hand, melds = [], []
    if rng.random() < .06:
        hand = [i for i in rng.sample(list(among), 7) for _ in range(2)]
    else:
        sets = _sets(rng, 4, rng.choice([1, .8, .6, .15]), among)
        if sets is None:
            return None
        closed = rng.random() < .5
        for kind, tile in sets:
            is_open = not closed and rng.random() < .5
            if kind == "triplet" and rng.random() < .1 and sum(tile in _tiles_of(k, t) for k, t in sets if k != "pair") == 1 and ("pair", tile) not in sets:
                melds.append({"kind": "kong", "tile": TILES[tile], "open": is_open})
            elif kind != "pair" and is_open:
                melds.append({"kind": kind, "tile": TILES[tile], "open": True})
            else:
                hand += [tile] * 2 if kind == "pair" else _tiles_of(kind, tile)
    kept = {"hand": [TILES[i] for i in sorted(hand)], "melds": melds}
    if ruleset == "orama-108":
        kept |= {"jokers": 0, "flowers": sorted(rng.sample(tiles.FLOWERS, rng.choice([0, 0, 1, 2])), key=tiles.FLOWERS.index)}
        if rng.random() < .5:
            used = {*hand, *(i for m in melds for i in _tiles_of(m["kind"], tiles.NUMBER[m["tile"]]))}
            kept |= {"joker": TILES[rng.choice([i for i in range(34) if i not in used])], "jokers": rng.choice([1, 1, 2])}
            for _ in range(kept["jokers"]):
                kept["hand"].remove(rng.choice(kept["hand"]))
    else:
        kept["win"] = rng.choice(kept["hand"])
    if ruleset == "riichi":
        data["declared"] = not any(m["open"] for m in melds) and rng.random() < .6
        data["lucky"] = ["dora"] * rng.choice([0, 0, 1, 1, 2, 3])
    return data | {"tiles": kept}


def _choices(rng: Random, ruleset: str, found: Worth) -> list[int]:
    """What it's worth and three other numbers that somebody may arrive at, the lowest first."""
    result, right = found.result, found.points
    if ruleset == "riichi":
        han, fu, at = result["han"], result["fu"], riichi.FU.index(result["fu"])
        ways = [(han + a, riichi.FU[max(2, at + b)]) for a, b in ((1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (2, 0), (-2, 0), (1, -1), (3, 0), (4, 0), (6, 0)) if 1 <= han + a <= riichi.MOST_HAN]
        ways += [(n, 30) for n in (11, 8, 6, 5, 3)]                  # a yakuman has nothing above it
        pool = [sum(riichi.payments(riichi.base(*way), result["winner"], result["discarder"], 0)) for way in ways]
    else:
        parts = [n for n in _points(ruleset, result["patterns"]) if n]
        pool = [right + sign * n for n in rng.sample(parts, len(parts)) for sign in rng.sample((1, -1), 2)]
        step = 5 if ruleset == "zung-jung" else 1
        pool += [right + step * n for n in (1, -1, 2, -2, 3, 4)]
    least = 8 if ruleset == "mcr" else 1
    others = [n for n in dict.fromkeys(pool) if n >= least and n != right][:3]
    return sorted([right, *others])


def _points(ruleset: str, patterns: Mapping[str, int]) -> list[int]:
    """What each pattern counts for."""
    if ruleset == "zung-jung":
        return [tournaments.RULES[ruleset].PATTERNS[key].points * n for key, n in patterns.items()]
    return list(tournaments.RULES[ruleset].points_of(patterns).values())


@lru_cache(500)
def question(ruleset: str, number: int) -> Question:
    rng = Random(f"{ruleset} {number}")
    while True:
        data = _hand(rng, ruleset)
        if data is None:
            continue
        try:
            found = worth(ruleset, data)
        except ScoreError:                                           # such as one without a yaku, or with fewer than 8 points
            continue
        if ruleset == "riichi" or len(found.result["patterns"]) > 1:
            return Question(data, found, _choices(rng, ruleset, found))


# ---- which tile to throw? -------------------------------------------------------------------------


@dataclass(frozen=True)
class Puzzle:
    hand: list[str]
    throws: list[shape.Throw]                                        # the best first, and none is as good as that one


@lru_cache(500)
def puzzle(level: str, number: int) -> Puzzle:
    """14 tiles, of which several can be thrown without getting further away, but one of them leaves clearly more tiles that help.
    Now and then four are the same. Then a kong is the best, or clearly not."""
    rng, target = Random(f"{level} {number}"), list(LEVELS).index(level)
    four = rng.random() < .15
    while True:
        sets = _sets(rng, 4, .8, range(34) if rng.random() < .4 else range(27))
        if sets is None:
            continue
        hand = [i for kind, tile in sets for i in ([tile] * 2 if kind == "pair" else _tiles_of(kind, tile))]
        for at in rng.sample(range(14), target + 1):                 # some of them haven't come yet
            hand[at] = rng.randrange(34) if rng.random() < .3 else min(26, max(0, hand[at] + rng.choice((-2, -1, 1, 2))))
        counts = [hand.count(i) for i in range(34)]
        if (max(counts) == 4) != four or max(counts) > 4 or shape.away(counts) != target or shape.away_from_others(counts) <= target:
            continue
        throws = shape.throws(counts)
        good = [t for t in throws if t.away == target]
        if good[0].kong:                                             # it's as good as every throw, and brings a tile
            clear = len(good) > 1
        else:                                                        # a kong with a few tiles less that help would be hard to compare
            clear = len(good) >= 2 + bool(target) and good[0].count >= good[1].count + 2 and not any(t.kong for t in good)
        if clear:
            return Puzzle([TILES[i] for i in sorted(hand)], throws)

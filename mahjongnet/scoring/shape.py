"""How far a hand is from four sets and a pair, and which tile to throw, or which kong to declare, to get there soonest.

Tiles are numbers from 0 to 33, as in tiles.py. A hand that's 0 away is ready: it wins with the next good tile. -1 has won.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from functools import lru_cache

from .tiles import ENDS

# For a part of a hand: with a pair set apart or not, and with 0 to 4 sets, how many sets are begun besides, at most. -1: that can't be.
Parts = tuple[int, ...]
NOTHING: Parts = (0, -1, -1, -1, -1) + (-1,) * 5
A_SET: Parts = (-1, 0, -1, -1, -1) + (-1,) * 5
SUITS = ((0, 9), (9, 18), (18, 27), (27, 34))


@dataclass(frozen=True)
class Throw:
    tile: int
    away: int                                                        # after throwing it, or after the kong and before its extra tile
    helps: tuple[int, ...]                                           # the tiles that bring the hand closer then
    count: int                                                       # how many of those can still be drawn, as far as the player can see
    kong: bool = False                                               # instead of throwing it, all four are laid down


@lru_cache(20_000)
def _parts(counts: tuple[int, ...]) -> Parts:
    """Of one suit, or of the honors, which have 7 kinds and make no sequences."""
    first = next((i for i, n in enumerate(counts) if n), None)
    if first is None:
        return NOTHING
    best = list(_parts(_without(counts, first)))                     # it's of no use

    def take(offsets: tuple[int, ...], pair: int = 0, sets: int = 0, begun: int = 0) -> None:
        for at, n in enumerate(_parts(_without(counts, *(first + i for i in offsets)))):
            if n >= 0 and at % 5 + sets < 5 and not (pair and at >= 5):
                to = at + 5 * pair + sets
                best[to] = max(best[to], min(4, n + begun))
    if counts[first] >= 3:
        take((0, 0, 0), sets=1)
    if counts[first] >= 2:
        take((0, 0), pair=1)
        take((0, 0), begun=1)
    if len(counts) == 9:
        near, far = first + 1 < 9 and counts[first + 1], first + 2 < 9 and counts[first + 2]
        if near and far:
            take((0, 1, 2), sets=1)
        if near:
            take((0, 1), begun=1)
        if far:
            take((0, 2), begun=1)
    return tuple(best)


def _without(counts: tuple[int, ...], *tiles: int) -> tuple[int, ...]:
    rest = list(counts)
    for i in tiles:
        rest[i] -= 1
    return tuple(rest)


def _join(a: Parts, b: Parts) -> Parts:
    best = [-1] * 10
    for x, n in enumerate(a):
        if n < 0:
            continue
        for y, m in enumerate(b):
            if m >= 0 and x % 5 + y % 5 < 5 and not (x >= 5 and y >= 5):
                to = x + y
                best[to] = max(best[to], min(4, n + m))
    return tuple(best)


def _away(parts: Parts) -> int:
    return min(8 - 2 * (at % 5) - min(n, 4 - at % 5) - at // 5 for at, n in enumerate(parts) if n >= 0)


def _suits(counts: Sequence[int]) -> list[Parts]:
    return [_parts(tuple(counts[start:end])) for start, end in SUITS]


def away(counts: Sequence[int]) -> int:
    """Of 13 or 14 tiles, from four sets and a pair."""
    a, b, c, d = _suits(counts)
    return _away(_join(_join(a, b), _join(c, d)))


def away_from_others(counts: Sequence[int]) -> int:
    """The same from seven pairs, or from one of each terminal and honor and a pair of them, whichever is closer."""
    pairs, kinds = sum(n >= 2 for n in counts), sum(n > 0 for n in counts)
    ends = [counts[i] for i in ENDS]
    return min(6 - pairs + max(0, 7 - kinds), 13 - sum(n > 0 for n in ends) - any(n >= 2 for n in ends))


def helping(counts: Sequence[int], kongs: Sequence[int] = ()) -> tuple[int, tuple[int, ...]]:
    """How far 13 tiles are away, and which tiles bring them closer. `kongs`: tiles of which all four are laid down, each in place of three of
    the 13. Without any, seven pairs and thirteen orphans count too. Four of the same tile aren't two pairs."""
    parts, laid = _suits(counts), NOTHING
    for _ in kongs:
        laid = _join(laid, A_SET)
    left, right = _join(parts[0], parts[1]), _join(parts[2], parts[3])
    now, found = _away(_join(_join(left, right), laid)), []
    if not kongs:
        now = min(now, away_from_others(counts))
    for n, (start, end) in enumerate(SUITS):
        others = _join(_join(parts[n ^ 1], right if n < 2 else left), laid)          # everything but this suit
        for i in range(start, end):
            if counts[i] < 4 and i not in kongs:
                more = list(counts)
                more[i] += 1
                if _away(_join(others, _parts(tuple(more[start:end])))) < now or not kongs and away_from_others(more) < now:
                    found.append(i)
    return now, tuple(found)


def throws(counts: Sequence[int], thrown: Sequence[int] = (), kongs: Sequence[int] = ()) -> list[Throw]:
    """What happens after throwing each of 14 tiles, or declaring a kong, the best first: the closest to winning, and then the one that most tiles
    help. If a kong is as good as a throw it's better, as it brings another tile at once. `thrown`: what the player has thrown before."""
    found = []
    for i in range(34):
        if counts[i]:
            for kong in (False, True) if counts[i] == 4 else (False,):
                rest = list(counts)
                rest[i] -= 4 if kong else 1
                now, helps = helping(rest, (*kongs, i) if kong else kongs)
                gone = (*thrown, i) if not kong else thrown
                found.append(Throw(i, now, helps, sum(4 - rest[tile] - gone.count(tile) for tile in helps), kong))
    return sorted(found, key=lambda t: (t.away, -t.count, not t.kong, t.tile))

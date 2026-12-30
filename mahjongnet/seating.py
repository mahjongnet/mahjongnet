"""Who sits where. Nothing here knows about the database: people are ids, and a table is four of them, East first."""

from __future__ import annotations

from collections import Counter
from collections.abc import Hashable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from itertools import combinations, permutations
from random import Random

Table = tuple[Hashable, ...]


@dataclass(frozen=True)
class Seating:
    tables: list[Table]
    sitting_out: list[Hashable] = field(default_factory=list)


class _Past:
    def __init__(self, rounds: Iterable[Seating]):
        rounds = list(rounds)
        tables = [table for r in rounds for table in r.tables]
        self.met = Counter(frozenset(pair) for table in tables for pair in combinations(table, 2))
        self.sat = Counter((player, seat) for table in tables for seat, player in enumerate(table))
        self.out = Counter(player for r in rounds for player in r.sitting_out)

    def repeats(self, table: Iterable[Hashable]) -> int:
        """How bad a table is: a pair that met twice before counts for more than two that met once."""
        return sum(self.met[frozenset(pair)] ** 2 for pair in combinations(table, 2))


def _who_plays(order: list, substitutes: Sequence, past: _Past) -> tuple[list, list]:
    """Fill the last table with substitutes if there are enough. Otherwise somebody sits out: whoever has done so least,
    and among them the last in order."""
    over = len(order) % 4
    if over and len(substitutes) >= 4 - over:
        return order + list(substitutes[:4 - over]), []
    last_first = sorted(reversed(range(len(order))), key=lambda i: past.out[order[i]])
    out = set(last_first[:over])
    return [p for i, p in enumerate(order) if i not in out], [p for i, p in enumerate(order) if i in out]


def _seats(table: Sequence, past: _Past, rng: Random) -> Table:
    """In an order that gives each the winds they've started with least."""
    orders = list(permutations(table))
    rng.shuffle(orders)
    return min(orders, key=lambda order: sum(past.sat[player, seat] ** 2 for seat, player in enumerate(order)))


def _mix(players: list, past: _Past, rng: Random, balanced: bool = False) -> list[list]:
    """Tables at random, then swaps between them for as long as fewer people meet again.

    `balanced`: `players` are in order of rank, and each table gets one from every quarter of them."""
    n = len(players) // 4
    quarters = [players[i * n:(i + 1) * n] for i in range(4)]
    best, least = [], None
    for _ in range(4):
        if balanced:
            for quarter in quarters:
                rng.shuffle(quarter)
            tables = [list(table) for table in zip(*quarters)]
        else:
            rng.shuffle(players)
            tables = [players[i:i + 4] for i in range(0, len(players), 4)]
        costs = [past.repeats(table) for table in tables]
        for _ in range(min(400 * len(players), 20_000) if len(tables) > 1 else 0):
            if not sum(costs):
                break
            a = rng.choices(range(len(tables)), costs)[0]            # a table where people meet again
            b = rng.randrange(len(tables))
            if a == b:
                continue
            i = rng.randrange(4)
            j = i if balanced else rng.randrange(4)                  # the same quarter
            tables[a][i], tables[b][j] = tables[b][j], tables[a][i]
            now = past.repeats(tables[a]), past.repeats(tables[b])
            if sum(now) <= costs[a] + costs[b]:
                costs[a], costs[b] = now
            else:
                tables[a][i], tables[b][j] = tables[b][j], tables[a][i]
        if least is None or sum(costs) < least:
            best, least = [list(table) for table in tables], sum(costs)
        if not least:
            break
    return best


def ladder(rounds: Iterable[Sequence[Sequence[Hashable]]]) -> dict[Hashable, tuple[int, int]]:
    """Everyone's place for the next round, to draw with as `ranks`. Each round is its tables, the top one first, and a table is its players, the best first.

    Whoever is first moves up a table and whoever is last moves down one. At either end they stay. Somebody who sat out keeps the place they'd earned before.
    The second number decides who moves when a table has too many or too few because people came or left: the second at a table is the first
    to go up, and the third is the first to go down.
    """
    found = {}
    for tables in rounds:
        for n, table in enumerate(tables):
            for place, player in enumerate(table):
                if place == 0:
                    found[player] = (n - 1, 2) if n else (n, 0)
                elif place == len(table) - 1:
                    found[player] = (n + 1, 3) if n < len(tables) - 1 else (n, 5)
                else:
                    found[player] = (n, 1 if place == 1 else 4)
    return found


def draw(players: Iterable[Hashable], substitutes: Iterable[Hashable] = (), rounds: Iterable[Seating] = (),
         ranks: Mapping[Hashable, object] | None = None, rng: Random | None = None, balanced: bool = False) -> Seating:
    """Tables for the next round.

    With `ranks`, the best four play each other, then the next four, and so on; who comes first among equals is chance.
    If it's `balanced` too, each table gets one of the best quarter, one of the next, and so on, who haven't met yet where that's possible.
    Without, it's random, but people meet those they haven't met yet where that's possible.
    """
    rng = rng or Random()
    past = _Past(rounds)
    order = list(players)
    rng.shuffle(order)
    if ranks is not None:
        order.sort(key=lambda player: ranks[player])
    order, out = _who_plays(order, list(substitutes), past)
    tables = [order[i:i + 4] for i in range(0, len(order), 4)] if ranks is not None and not balanced else _mix(order, past, rng, balanced)
    return Seating([_seats(table, past, rng) for table in tables], out)


def seat(tables: Iterable[Sequence[Hashable]], rounds: Iterable[Seating] = (), rng: Random | None = None) -> Seating:
    """For when it's known who plays whom: only the winds are drawn."""
    past, rng = _Past(rounds), rng or Random()
    return Seating([_seats(table, past, rng) for table in tables])


def going_on(players: int) -> int:
    """In a knockout, how many of them play in the next round: the best two of each table and whoever had no opponents, and then the best of the others,
    until all tables are full. With odd numbers of players that can be too many, and then not all who came second."""
    tables, free = divmod(players, 4)
    sure = 2 * tables + free
    size = -(-sure // 4) * 4
    return size if size - sure <= tables and size < players else max(4, size - 4)


def first_cut(players: int) -> int:
    """How many go on from the first round of an ORAMA knockout: the best of each table and then the best of all others, until there are 64.

    With so many tables that their winners alone are more than that, it's 128. With fewer than 128 players it's the power of two that's closest to half of them.
    """
    tables, free = divmod(players, 4)
    sizes = [size for size in (4, 8, 16, 32, 64, 128) if tables + free <= size < players]
    return next(size for size in sizes if size >= 64) if players >= 128 else min(sizes, key=lambda size: (abs(2 * size - players), -size))


def knockout(players: int, orama: bool = False) -> list[int]:
    """How many play in each round, until there are four in the final. `orama`: with the first round of an ORAMA knockout."""
    sizes = [players]
    if orama and players > 4:
        sizes.append(first_cut(players))
    while sizes[-1] > 4:
        sizes.append(going_on(sizes[-1]))
    return sizes


def meeting_again(seating: Seating, rounds: Iterable[Seating]) -> list[tuple[Hashable, Hashable]]:
    """Pairs at the same table who've played each other before."""
    past = _Past(rounds)
    return [pair for table in seating.tables for pair in combinations(table, 2) if past.met[frozenset(pair)]]

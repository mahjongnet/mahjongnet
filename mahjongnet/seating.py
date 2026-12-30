"""Who sits where. Nothing here knows about the database: people are ids, and a table is four of them, East first."""

from __future__ import annotations

from collections import Counter
from collections.abc import Hashable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from itertools import combinations, permutations
from math import comb, exp
from time import monotonic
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


# ---- all rounds at once ---------------------------------------------------------------------------


# For so many players: in how many rounds nobody meets anybody twice, and the first of them, table after table. In each round after it, everyone below 3 times
# that number moves on by one within their third (the last of a third becomes its first), and the others stay where they are. Found by trying; the tests check them.
_FIRST = {
    16: (5, "10 14 5 7 13 2 3 11 9 1 8 4 0 6 15 12"),
    20: (5, "8 14 18 1 9 3 16 12 4 7 15 11 19 10 0 5 17 2 6 13"),
    24: (7, "0 3 16 2 6 17 11 22 21 9 5 20 19 7 14 15 4 10 12 13 18 8 1 23"),
    28: (9, "9 13 23 4 18 20 16 3 7 15 14 17 22 10 25 26 5 27 19 11 12 1 21 0 6 24 2 8"),
    32: (9, "29 11 2 21 9 15 16 20 1 30 12 18 10 31 19 7 27 24 17 4 6 13 3 5 28 14 26 8 25 22 23 0"),
    36: (11, "1 35 31 11 7 14 10 9 4 17 8 30 16 12 24 26 29 22 18 23 15 34 32 3 28 5 25 0 19 21 2 13 33 27 20 6"),
    40: (11, "30 15 36 3 24 21 38 10 1 27 6 4 7 31 37 13 23 34 5 14 0 39 16 22 20 33 2 32 11 17 9 19 28 18 26 29 12 8 25 35"),
    44: (13, "8 3 10 22 24 1 27 19 9 33 12 0 18 11 36 14 20 5 39 34 38 13 23 25 7 35 42 16 32 2 40 15 17 6 28 43 21 41 31 4 26 30 29 37"),
    48: (13, "37 9 43 14 4 44 34 20 30 24 7 47 18 39 12 26 31 27 33 28 41 23 0 32 35 6 17 40 38 1 46 22 11 2 10 8 25 21 13 15 45 16 29 3 5 19 42 36"),
    52: (15, "41 50 18 13 10 16 48 42 11 3 26 32 15 30 4 46 33 23 6 37 31 43 38 44 9 25 45 34 24 20 27 29 49 28 1 35 40 5 7 2 51 17 36 14 47 19 0 39 21 8 12 22"),
    56: (16, "32 28 0 41 27 6 45 48 5 10 1 4 11 40 24 30 55 38 23 8 34 52 31 13 2 49 18 46 7 42 17 9 33 47 44 43 3 53 20 37 26 19 21 22 16 39 51 12 36 54 25 14 29 15 50 35"),
    60: (17, "18 11 38 57 4 29 53 41 24 52 34 3 30 19 17 31 13 22 45 56 5 44 33 55 59 48 15 32 49 47 35 39 1 12 2 16 14 54 40 27 51 10 26 50 58 37 9 23 20 8 0 46 42 25 7 43 21 36 6 28"),
    64: (19, "40 22 62 10 0 19 39 28 11 34 9 17 14 18 13 56 30 45 60 1 47 50 38 46 43 57 12 33 54 35 23 49 24 6 52 59 3 44 61 36 41 5 15 8 53 21 63 16 32 29 37 2 42 7 20 55 58 4 51 26 48 31 27 25"),
}
STEPS, SECONDS = 400_000, 2                                          # at most, to look for a better plan


def new_opponents(players: int) -> int | None:
    """In how many rounds everyone can surely meet only new opponents, or none if that isn't known."""
    return 1 if players in (4, 8, 12) else _FIRST[players][0] if players in _FIRST else None


def _known(players: list) -> list[Seating]:
    rounds, first = _FIRST[len(players)]
    order = [int(n) for n in first.split()]
    return [Seating([tuple(players[n if n >= 3 * rounds else n // rounds * rounds + (n + r) % rounds] for n in order[i:i + 4]) for i in range(0, len(order), 4)])
            for r in range(rounds)]


def _improve(plan: list[Seating], past: _Past, rng: Random) -> list[Seating]:
    """Swaps people within rounds for as long as fewer meet again. Now and then a swap that makes it worse is allowed, and ever fewer of those, or it would get stuck."""
    everyone = list({player for r in plan for table in r.tables for player in table})
    number, size = {player: i for i, player in enumerate(everyone)}, len(everyone)
    met = [[past.met[frozenset((a, b))] if a != b else 0 for b in everyone] for a in everyone]
    rounds = [[number[player] for table in r.tables for player in table] for r in plan]
    for order in rounds:
        for i in range(0, len(order), 4):
            for a, b in combinations(order[i:i + 4], 2):
                met[a][b] += 1
                met[b][a] += 1
    # Whoever meets more people than there are has to meet some again. It can't get better than if those are spread evenly.
    spread = [divmod(sum(row), max(1, size - 1)) for row in met]
    least = sum((size - 1 - over) * comb(each, 2) + over * comb(each + 1, 2) for each, over in spread) / 2
    cost = sum(comb(n, 2) for row in met for n in row) // 2
    best, found, steps, until = cost, [order[:] for order in rounds], min(STEPS, 1500 * size * len(rounds)), monotonic() + SECONDS
    movable = [order for order in rounds if len(order) > 4]
    for step in range(steps if movable else 0):
        if best <= least or not step % 1000 and monotonic() > until:
            break
        order = rng.choice(movable)
        i, j = int(rng.random() * len(order)), int(rng.random() * len(order))
        if i // 4 == j // 4:
            continue
        a, b = order[i], order[j]
        with_a, with_b = met[a], met[b]
        those = [order[n] for n in range(i // 4 * 4, i // 4 * 4 + 4) if n != i]
        these = [order[n] for n in range(j // 4 * 4, j // 4 * 4 + 4) if n != j]
        worse = sum(with_b[c] - with_a[c] + 1 for c in those) + sum(with_a[c] - with_b[c] + 1 for c in these)
        if worse <= 0 or rng.random() < exp(-worse / (.12 + .5 * (1 - step / steps))):
            order[i], order[j] = b, a
            for c in those:
                with_a[c] -= 1
                met[c][a] -= 1
                with_b[c] += 1
                met[c][b] += 1
            for c in these:
                with_b[c] -= 1
                met[c][b] -= 1
                with_a[c] += 1
                met[c][a] += 1
            cost += worse
            if cost < best:
                best, found = cost, [order[:] for order in rounds]
    return [Seating([tuple(everyone[n] for n in order[i:i + 4]) for i in range(0, len(order), 4)], r.sitting_out) for order, r in zip(found, plan)]


def _plan(players: list, played: list[Seating], rounds: int, rng: Random) -> list[Seating]:
    """The next rounds, at least so many of them if there's a known way for all, in which as few as possible meet again."""
    players = players[:]
    rng.shuffle(players)
    if not played and len(players) in _FIRST:
        known = _known(players)
        rng.shuffle(known)
        if rounds <= len(known):
            return known
    else:
        known = []
    plan: list[Seating] = known
    for _ in range(rounds - len(known)):                                        # one after the other, which is good enough for many players
        plan.append(draw(players, (), [*played, *plan], rng=rng))
    return _improve(plan, _Past(played), rng) if meeting_again_in(played + plan) else plan


def _same(one: Seating, other: Seating) -> bool:
    return {frozenset(table) for table in one.tables} == {frozenset(table) for table in other.tables}


def planned(players: Sequence[Hashable], substitutes: Sequence[Hashable], played: list[Seating], plan: list[Seating], rounds: int, again: bool = False,
            rng: Random | None = None) -> tuple[Seating, list[Seating]]:
    """The next round, and the plan that it's from: all rounds, with those that were played.

    `plan`: the one from before. It's kept as long as it was followed, and somebody new takes the place of somebody who left. `rounds`: how many there will be.
    `again`: the organizers want other tables than those of the plan.
    """
    rng, missing = rng or Random(), -len(players) % 4
    everyone, done = [*players, *(substitutes[:missing] if len(substitutes) >= missing else ())], len(played)
    rest = _rest(everyone, played, plan)
    if rest and not again:
        return _settled(rest[0], played), [*played, *rest]
    if again and played and len(rest) > 1:                           # the other rounds are just as good
        rest = [*rest[1:], rest[0]]
    elif again and not played or not rest:
        rest = _plan(everyone, played, max(1, rounds - done), rng)
    tables = rest[0].tables[:]
    rng.shuffle(tables)
    past = _Past(played)
    return Seating([_seats(table, past, rng) for table in tables], rest[0].sitting_out), [*played, *rest]


def ahead(players: Sequence[Hashable], substitutes: Sequence[Hashable], played: list[Seating], plan: list[Seating]) -> list[Seating]:
    """The rounds of the plan that are still to come, just as `planned` will draw them if nothing changes."""
    missing, found = -len(players) % 4, []
    everyone = [*players, *(substitutes[:missing] if len(substitutes) >= missing else ())]
    while rest := _rest(everyone, [*played, *found], plan):
        found.append(_settled(rest[0], [*played, *found]))
    return found


def _settled(planned: Seating, played: list[Seating]) -> Seating:
    """The tables' numbers and the winds of a round in the plan. They're always the same, because they may have been printed: the chance was in making the plan."""
    order, past = list(enumerate(planned.tables)), _Past(played)
    Random(f"tables {len(played)}").shuffle(order)
    return Seating([_seats(table, past, Random(f"winds {len(played)} {n}")) for n, table in order], planned.sitting_out)


def _rest(everyone: list[Hashable], played: list[Seating], plan: list[Seating]) -> list[Seating]:
    """What's left of a plan, or nothing if it wasn't followed or doesn't fit those who play now."""
    done = len(played)
    rest = plan[done:] if all(_same(one, other) for one, other in zip(plan, played)) else []
    if rest:
        before = [player for table in rest[0].tables for player in table] + rest[0].sitting_out
        gone, new = [p for p in before if p not in everyone], [p for p in everyone if p not in before]
        if len(gone) == len(new):
            to = dict(zip(gone, new))
            rest = [Seating([tuple(to.get(p, p) for p in table) for table in r.tables], [to.get(p, p) for p in r.sitting_out]) for r in rest]
        else:
            rest = []
    return rest


def meeting_again_in(rounds: Sequence[Seating]) -> int:
    """How many pairs meet more than once."""
    return sum(n > 1 for n in _Past(rounds).met.values())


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

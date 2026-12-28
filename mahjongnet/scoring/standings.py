"""Who is winning a tournament, from what each player has scored in its rounds.

A round is what some rulebooks call a session: several hands at one table.
"""

from __future__ import annotations

from collections.abc import Hashable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from math import copysign, fsum, sqrt
from typing import Literal


@dataclass(frozen=True)
class Options:
    """What organizers choose. The first choice is the default."""

    ranking: Literal["square-root", "raw", "table-points", "uma"] = "square-root"
    ties: Literal["raw-total", "wins", "shared"] = "raw-total"               # what's looked at before a rank is shared
    penalties: Literal["raw", "match"] = "raw"                       # what they come off, unless a penalty says otherwise

    def __post_init__(self):
        if (self.ranking not in ("square-root", "raw", "table-points", "uma") or self.ties not in ("raw-total", "wins", "shared")
                or self.penalties not in ("raw", "match")):
            raise ValueError("unknown ranking option")


@dataclass(frozen=True)
class Penalty:
    """Points a player loses. Nobody else gets them."""

    player: Hashable
    round: int                                                       # the first is 0
    points: float
    off: Literal["", "raw", "match"] = ""                            # empty: as the tournament's options say

    def __post_init__(self):
        if not self.points > 0 or self.round < 0 or self.off not in ("", "raw", "match"):
            raise ValueError("a penalty takes points off a round")


@dataclass(frozen=True)
class Standing:
    rank: int
    player: Hashable
    points: float                                                    # what they're ranked by
    raw: float
    rounds: tuple[float | None, ...]                                 # points from each round. None: they didn't play it


TABLE_POINTS = (4, 2, 1, 0)                                          # what the first, second, third and fourth at a table get


def match_points(raw: float) -> float:
    """The square root, with the sign kept."""
    return copysign(sqrt(abs(raw)), raw) if raw else 0.0


def places(points: Mapping[Hashable, float], bonus: Sequence[float]) -> dict[Hashable, float]:
    """What the players of one table get for their places. Those who tie share what their places get together."""
    order = sorted(points.values(), reverse=True)
    each = {n: [b for m, b in zip(order, bonus) if m == n] for n in order}
    return {player: fsum(each[n]) / len(each[n]) for player, n in points.items()}


def standings(players: Iterable[Hashable], rounds: Sequence[Mapping[Hashable, int]], penalties: Iterable[Penalty] = (),
              options: Options = Options(), wins: Mapping[Hashable, tuple[int, int]] | None = None,
              tables: Sequence[Sequence[Mapping[Hashable, int]]] = (), uma: Sequence[int] = (0, 0, 0, 0)) -> list[Standing]:
    """Everyone in order. People who tie have the same rank, and the ranks after it are skipped: 1, 2, 2, 4.

    `rounds` has each player's total for a round, and leaves out those who didn't play it. A round that isn't over can be
    included, which makes the result provisional. `wins` has how many hands each player won, and how many others won on their
    tiles: with that option, more of the first and then fewer of the second go before. `tables` has the scores at each table of
    each round, also of people who aren't ranked. It's needed where places at a table count. `uma`: what they're worth
    with that ranking, on top of the points.
    """
    players = list(dict.fromkeys(players))
    penalties = list(penalties)
    strangers = ({p for scores in rounds for p in scores} | {p.player for p in penalties}) - set(players)
    if strangers or any(p.round >= len(rounds) for p in penalties):
        raise ValueError("a score or penalty is for somebody, or a round, that isn't in the tournament")

    def taken(player: Hashable, n: int, off: str) -> float:
        return fsum(p.points for p in penalties if p.player == player and p.round == n and (p.off or options.penalties) == off)

    bonus = {"table-points": TABLE_POINTS, "uma": uma}.get(options.ranking)
    placed = [{player: n for table in at for player, n in places({p: m - taken(p, r, "raw") for p, m in table.items()}, bonus).items()}
              for r, at in enumerate(tables)] if bonus else []
    if bonus and (len(placed) != len(rounds) or any(p not in placed[n] for n, scores in enumerate(rounds) for p in scores)):
        raise ValueError("places at a table count, but somebody has none")

    def worth(player: Hashable, n: int, raw: float) -> float:
        if options.ranking == "square-root":
            return match_points(raw)
        place = placed[n].get(player, 0) if bonus else 0
        return place if options.ranking == "table-points" else raw + place

    found = []
    for player in players:
        raws, points = [], []
        for n, scores in enumerate(rounds):
            raw = scores.get(player, 0) - taken(player, n, "raw")
            off = taken(player, n, "match")
            raws.append(raw)
            played = player in scores or raw or off
            points.append(worth(player, n, raw) - off if played else None)
        # Rounded far below what's shown, so that sums that are equal on paper are equal here too.
        found.append((round(fsum(p for p in points if p is not None), 9), round(fsum(raws), 9), player, tuple(points)))

    def order(entry) -> tuple:
        if options.ties == "wins":
            won, given = (wins or {}).get(entry[2], (0, 0))
            return -entry[0], -won, given
        return (-entry[0], -entry[1]) if options.ties == "raw-total" else (-entry[0],)

    found.sort(key=order)
    result: list[Standing] = []
    for i, entry in enumerate(found):
        rank = result[-1].rank if i and order(entry) == order(found[i - 1]) else i + 1
        result.append(Standing(rank, entry[2], entry[0], entry[1], entry[3]))
    return result

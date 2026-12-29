"""What somebody has achieved, from the same finished games as their statistics. Nothing is kept: a game that's corrected or deleted counts differently at once."""

from __future__ import annotations

from collections import Counter
from collections.abc import Hashable
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy.orm import Session

from . import grand, statistics
from .lang import later
from .models import User

WHOLE = 8                                                            # hands that a game needs for some of them
ROW = 3                                                              # wins in a row


@dataclass(frozen=True)
class Kind:
    key: str
    name: str
    about: str                                                       # what's counted
    levels: tuple[int, ...]
    tile: str


KINDS = (
    Kind("wins", later("Winner"), later("Hands won"), (1, 10, 100, 1000), "7z"),
    Kind("hands", later("Regular"), later("Hands played"), (10, 100, 1000), "1z"),
    Kind("firsts", later("Top of the table"), later("Games finished in first place"), (1, 10, 50), "1m"),
    Kind("champion", later("Champion"), later("Tournaments won"), (1, 3, 10), "6z"),
    Kind("big", later("Big hand"), later("Rare and very valuable hands won"), (1, 3, 10), "9m"),
    Kind("streak", later("On a roll"), later("Three hands won in a row"), (1, 5, 25), "3s"),
    Kind("comeback", later("Comeback"), later("Last halfway through a game, and first at the end"), (1, 5, 25), "1s"),
    Kind("safe", later("Steel wall"), later("Games of 8 hands or more without discarding a winning tile"), (1, 5, 25), "8s"),
    Kind("drawn", later("Own luck"), later("Winning tiles they drew themselves"), (1, 25, 250), "1p"),
    Kind("everyone", later("Tax collector"), later("Games with a win on a tile from each of the other three"), (1, 5, 25), "3p"),
    Kind("patterns", later("Collector"), later("Different patterns won with"), (10, 25, 50), "9s"),
    Kind("rulesets", later("All-rounder"), later("Rulesets they've won a hand in"), (2, 3, 4), "4z"),
    Kind("people", later("Many faces"), later("Different people they've played with"), (10, 25, 100), "4p"),
    Kind("friend", later("Old friends"), later("Games with the same person"), (5, 25, 100), "2p"),
    Kind("marathon", later("Marathon"), later("Hands in a single game"), (16, 32, 64), "9p"),
    Kind("sport", later("Good sport"), later("Games of 8 hands or more without a win, played to the end"), (1, 5, 25), "2z"),
)


@dataclass(frozen=True)
class Achievement:
    kind: Kind
    count: int
    level: int                                                       # how many of the kind's levels are reached
    at: datetime | None                                              # when the last of them was
    path: str

    @property
    def next(self) -> int:
        """The level to reach, or the last one."""
        return self.kind.levels[min(self.level, len(self.kind.levels) - 1)]


def of(db: Session, user: User) -> list[Achievement]:
    """All of them, also those that aren't reached yet."""
    tables = sorted(((ruleset, table) for ruleset, found in statistics.played(db, user).items() for table in found), key=lambda one: one[1].deals[0].at)
    hits: dict[str, list[tuple[datetime, str]]] = {kind.key: [] for kind in KINDS}
    met: Counter[Hashable] = Counter()
    seen: set = set()
    for ruleset, table in tables:
        _add(hits, met, seen, ruleset, table, user.id)
    found = []
    for kind in KINDS:
        got = hits[kind.key]
        level = sum(len(got) >= n for n in kind.levels)
        at, path = got[kind.levels[level - 1] - 1] if level else (None, "")
        found.append(Achievement(kind, len(got), level, at, path))
    return found


def _add(hits: dict[str, list], met: Counter, seen: set, ruleset: str, table: statistics.Table, me: int) -> None:
    deals = [deal for deal in table.deals if me in deal.seats]
    end = deals[-1].at

    def hit(key: str, at: datetime = end, once: Hashable = None, path: str = table.path) -> None:
        if once is None or (key, once) not in seen:
            seen.add((key, once))
            hits[key].append((at, path))

    def record(key: str, count: int) -> None:
        hits[key].extend([(end, table.path)] * (count - len(hits[key])))
    row, won, on, given, hands = 0, False, set(), 0, 0
    for n, deal in enumerate(deals):
        seat = deal.seats.index(me)
        if not deal.again:
            hands, won = hands + 1, False
            hit("hands", deal.at)
        given += deal.winner is not None and deal.discarder == seat
        if deal.winner == seat:
            won = True
            hit("wins", deal.at)
            hit("rulesets", deal.at, ruleset)
            if deal.discarder is None:
                hit("drawn", deal.at)
            else:
                on.add(deal.seats[deal.discarder])
            for key in deal.patterns:
                if key not in statistics.LEFT_OUT[ruleset]:
                    hit("patterns", deal.at, (ruleset, key))
            if deal.big:
                hit("big", deal.at)
        if n + 1 == len(deals) or not deals[n + 1].again:            # other wins on the same tile are the same hand
            row = row + 1 if won else 0
            if row and row % ROW == 0:
                hit("streak", deal.at)
    others = {key for deal in deals for key in deal.seats if key != me}
    for key in others:
        hit("people", end, key)
        met[key] += 1
    record("friend", max(met.values()))
    record("marathon", hands)
    if len(on) >= 3:
        hit("everyone")
    if me in table.champions:
        hit("champion", end, table.event, table.event)
    if me in table.places:                                           # they played all of it
        if table.places[me] == 1:
            hit("firsts")
            half = Counter()
            for deal in deals[:len(deals) // 2]:
                half.update(dict(zip(deal.seats, deal.changes)))
            if len(deals) >= WHOLE // 2 and all(half[me] < half[key] for key in others):
                hit("comeback")
        if hands >= WHOLE:
            if not given:
                hit("safe")
            if not any(deal.winner == deal.seats.index(me) for deal in deals):
                hit("sport")

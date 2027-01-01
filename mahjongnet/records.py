"""The hall of fame, of the whole server or a club: records from the tournaments and casual games that are over. Each ruleset has its own,
and whoever was the first keeps a record until somebody does better."""

from __future__ import annotations

from collections import Counter
from collections.abc import Hashable, Sequence
from dataclasses import dataclass, field
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session, object_session

from . import statistics, tournaments
from .lang import later
from .models import CasualHand, Club, Hand, User

KINDS = {                                                            # in this order. What the number is, if there's one of them or more
    "hand": (later("Highest hand"), "", ""),
    "streak": (later("Longest winning streak"), "", later("{n} hands won in a row")),
    "points": (later("Most points in one game"), "", ""),
    "comeback": (later("Biggest comeback"), later("{n} point behind, and first at the end"), later("{n} points behind, and first at the end")),
    "wins": (later("Most hands won"), later("{n} hand"), later("{n} hands")),
    "drawn": (later("Luckiest draws"), later("{n} win with a tile they drew"), later("{n} wins with a tile they drew")),
    "big": (later("Most big hands"), later("{n} rare or very valuable hand"), later("{n} rare or very valuable hands")),
    "champion": (later("Most tournaments won"), later("{n} tournament"), later("{n} tournaments")),
    "marathon": (later("Longest game"), "", later("{n} hands")),
}
LEAST = {"streak": 2, "champion": 1, "marathon": 8}                  # less than that isn't a record. 1 for the others
RAREST = 5


@dataclass
class Holder:
    name: str
    user: User | None = None


@dataclass
class Record:
    kind: str
    value: int
    path: str
    at: datetime
    keys: tuple[Hashable, ...]
    patterns: Sequence[str] = ()
    who: list[Holder] = field(default_factory=list)


@dataclass
class Rare:
    """A pattern that hardly anybody has won with."""
    pattern: str
    count: int
    first: Record


@dataclass
class Hall:
    ruleset: str
    rulesets: Sequence[str]
    records: list[Record]
    rare: list[Rare]


def of(db: Session, club: Club | None = None, ruleset: str = "") -> Hall:
    tables = statistics.every(db, club)
    ruleset, rulesets = statistics.choose(tables, ruleset)
    best: dict[str, Record] = {}
    names: dict[Hashable, str] = {}
    totals: dict[str, Counter] = {kind: Counter() for kind in ("wins", "drawn", "big", "champion")}
    counts, first, seen = Counter(), {}, set()

    def reached(kind: str, value: int, path: str, at: datetime, *keys: Hashable, patterns: Sequence[str] = ()) -> None:
        if value >= LEAST.get(kind, 1) and (kind not in best or value > best[kind].value):
            best[kind] = Record(kind, value, path, at, keys, patterns)

    for table in sorted(tables.get(ruleset, ()), key=lambda table: table.deals[0].at):
        names.update(table.names)
        points, lowest, row, hands = Counter(), Counter(), Counter(), 0
        for n, deal in enumerate(table.deals):
            hands += not deal.again
            if not deal.again:
                won = set()
            if deal.winner is not None:
                who = deal.seats[deal.winner]
                won.add(who)
                patterns = [key for key in deal.patterns if key not in statistics.LEFT_OUT[ruleset]]
                reached("hand", deal.value, table.path, deal.at, who, patterns=patterns)
                for kind, counted in (("wins", True), ("drawn", deal.discarder is None), ("big", deal.big)):
                    if counted:
                        totals[kind][who] += 1
                        reached(kind, totals[kind][who], table.path, deal.at, who)
                for key in patterns:
                    counts[key] += 1
                    first.setdefault(key, Record("", 0, table.path, deal.at, (who,)))
            for key, change in zip(deal.seats, deal.changes):
                points[key] += change
            for key in deal.seats:
                lowest[key] = min(lowest[key], points[key] - max(points[other] for other in deal.seats))
            if n + 1 == len(table.deals) or not table.deals[n + 1].again:              # other wins on the same tile are the same hand
                for key in deal.seats:
                    row[key] = row[key] + 1 if key in won else 0
                    reached("streak", row[key], table.path, deal.at, key)
        end = table.deals[-1].at
        for key, value in points.items():
            reached("points", value, table.path, end, key)
            if table.places.get(key) == 1:
                reached("comeback", -lowest[key], table.path, end, key)
        reached("marathon", hands, table.path, end, *points)
        if table.event and table.event not in seen:
            seen.add(table.event)
            for key in table.champions:
                totals["champion"][key] += 1
                reached("champion", totals["champion"][key], table.event, end, key)
    rare = [Rare(key, n, first[key]) for key, n in sorted(counts.items(), key=lambda item: (item[1], first[item[0]].at))[:RAREST]]
    records = [best[kind] for kind in KINDS if kind in best]
    for tables_of in tables.get(ruleset, ()):
        names.update({key: name for key, name in tables_of.names.items() if key not in names})
    _name(db, [*records, *(one.first for one in rare)], names)
    return Hall(ruleset, rulesets, records, rare)


def _name(db: Session, records: Sequence[Record], names: dict[Hashable, str]) -> None:
    users = {u.id: u for u in db.scalars(select(User).where(User.id.in_({key for record in records for key in record.keys if isinstance(key, int)})))}
    for record in records:
        record.who = [Holder(users[key].label, users[key]) if key in users else Holder(names.get(key, "?")) for key in record.keys]


def breaks(hand: Hand | CasualHand) -> Club | bool:
    """Whether a hand that was just played is worth more than any before it: the club where that's so, or True if it's for no club and the whole server.
    Only once there's a record to break."""
    db = object_session(hand)
    if isinstance(hand, CasualHand):
        game = hand.game
        if any(p.bot for p in game.players):
            return False
        ruleset, club, others = game.ruleset, game.club, game.hands
    else:
        game = hand.table.round.tournament
        ruleset, club, others = game.ruleset, game.club, [h for r in game.started for table in r.game_tables for h in table.hands]
    before = [deal.value for table in statistics.every(db, club).get(ruleset, ()) for deal in table.deals if deal.winner is not None]
    if not before or hand.value <= max([*before, *(h.value for h in others if h.id != hand.id and h.result.get("winner") is not None)]):
        return False
    return club or True


def ruleset_patterns(ruleset: str):
    return tournaments.RULES[ruleset].PATTERNS

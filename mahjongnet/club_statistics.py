"""What goes on in a club: how much is played there, when, by whom and with which patterns. From the games that are over, like everyone's own statistics."""

from __future__ import annotations

from collections import Counter
from collections.abc import Hashable, Sequence
from dataclasses import dataclass, field
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import statistics, tournaments
from .models import Club, User, utcnow

MONTHS = 12
MOST_PLAYERS = 10
NEW = timedelta(days=30)


@dataclass
class Regular:
    """Somebody who plays a lot there."""
    name: str
    user: User | None = None
    tables: int = 0
    hands: int = 0


@dataclass
class ClubStatistics:
    ruleset: str                                                     # of the patterns
    rulesets: Sequence[str]
    tables: int = 0
    hands: int = 0
    players: int = 0
    tournaments: int = 0
    new: int = 0                                                     # members
    months: list[tuple[int, int, int]] = field(default_factory=list)                     # year, month and how many tables
    weekdays: list[int] = field(default_factory=lambda: [0] * 7)     # from Monday on
    kinds: list[tuple[str, int]] = field(default_factory=list)       # how many tables of each ruleset
    regulars: list[Regular] = field(default_factory=list)
    patterns: list[tuple[str, int]] = field(default_factory=list)


def of(db: Session, club: Club, ruleset: str = "") -> ClubStatistics:
    """Days are those of UTC. In Indonesia they start at 7 in the morning or later, so a night that goes on after midnight stays one day."""
    every, now = statistics.every(db, club), utcnow()
    ruleset, rulesets = statistics.choose(every, ruleset)
    found = ClubStatistics(ruleset, rulesets, new=sum(role.since is not None and role.since > now - NEW for role in club.roles))
    months, events, people, patterns = Counter(), set(), {}, Counter()
    for rules, tables in every.items():
        for table in sorted(tables, key=lambda table: table.deals[0].at):
            at = table.deals[0].at
            found.tables += 1
            months[at.year, at.month] += 1
            found.weekdays[at.weekday()] += 1
            events |= {table.event} - {""}
            hands: Counter[Hashable] = Counter()
            for deal in table.deals:
                if not deal.again:
                    found.hands += 1
                    hands.update(deal.seats)
                if rules == ruleset and deal.winner is not None:
                    patterns.update(key for key in deal.patterns if key not in statistics.LEFT_OUT[rules])
            for key, n in hands.items():
                one = people.setdefault(key, Regular(""))
                one.name, one.tables, one.hands = table.names[key], one.tables + 1, one.hands + n
    found.tournaments, found.players = len(events), len(people)
    last = now.year * 12 + now.month - 1
    found.months = [(n // 12, n % 12 + 1, months[n // 12, n % 12 + 1]) for n in range(last - MONTHS + 1, last + 1)]
    found.kinds = sorted(((key, len(every[key])) for key in tournaments.RULESETS if key in every), key=lambda item: -item[1])
    found.patterns = patterns.most_common(statistics.MOST_PATTERNS)
    best = sorted(people.items(), key=lambda item: (-item[1].hands, item[1].name.casefold()))[:MOST_PLAYERS]
    users = {u.id: u for u in db.scalars(select(User).where(User.id.in_([key for key, _ in best if isinstance(key, int)])))}
    for key, one in best:
        if isinstance(key, int) and key in users:
            one.user, one.name = users[key], users[key].label
    found.regulars = [one for _, one in best]
    return found

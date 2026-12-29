"""Everyone's points from all the tournaments and casual games that are over: of the whole server, or of a club.

Points of different rulesets aren't comparable, so each has a leaderboard of its own. People without an account are only known by
their names: the same name in the same club is one person, or in games of the same owner if they aren't for a club.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Hashable, Sequence
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import casual, tournaments, watching
from .models import CasualGame, Club, Tournament, User

COLUMNS = ("tournament", "casual", "total")
PER_PAGE = 100


@dataclass
class Line:
    """Somebody's points. None: they never played one of those."""
    user: User | None
    name: str
    club: Club | None                                                # where they're known by that name
    tournament: int | None = None
    casual: int | None = None
    tournaments: int = 0                                             # how many they played
    games: int = 0
    rank: int | None = None

    @property
    def total(self) -> int:
        return (self.tournament or 0) + (self.casual or 0)


@dataclass(frozen=True)
class Board:
    ruleset: str
    rulesets: Sequence[str]                                          # that have been played
    lines: Sequence[Line]
    more: bool


Result = tuple[int | None, str, Hashable, int]                       # an account or none, a name, what tells it from others, and points

# Finished games don't change, except if they're opened again, which gives them another stamp. There's only one server process.
_known: dict[tuple[bool, int], tuple[str, list[Result]]] = {}


def _of_tournament(t: Tournament) -> list[Result]:
    names = Counter(e.name.casefold() for e in t.entries if e.user_id is None and e.kind not in ("substitute", "waiting"))
    return [(s.player.user_id, s.player.name, s.player.id if names[s.player.name.casefold()] > 1 else None,
             round(s.points if t.ranking["ranking"] == "uma" else s.raw))
            for s in tournaments.totals(t, t.started) if any(n is not None for n in s.rounds)]


def _of_game(game: CasualGame) -> list[Result]:
    return [(s.player.user_id, s.player.name, None, s.points) for s in casual.totals(game) if s.hands]


def _results(db: Session, is_casual: bool, number: int, stamp: str) -> list[Result]:
    known = _known.get((is_casual, number))
    if known is None or known[0] != stamp:
        known = stamp, _of_game(db.get_one(CasualGame, number)) if is_casual else _of_tournament(db.get_one(Tournament, number))
        _known[is_casual, number] = known
    return known[1]


def board(db: Session, club: Club | None = None, local: bool = False, ruleset: str = "", by: str = "total", up: bool = False, page: int = 1) -> Board:
    """`local`: only people with an account on this server. `ruleset`: the one that's played the most if it's empty. `up`: the fewest points first."""
    over = watching.over()
    rows = [(False, *row, None) for row in db.execute(select(Tournament.id, Tournament.stamp, Tournament.ruleset, Tournament.club_id)
                                                      .where(Tournament.id.in_(select(over.c.id).where(~over.c.casual))))]
    rows += [(True, *row) for row in db.execute(select(CasualGame.id, CasualGame.stamp, CasualGame.ruleset, CasualGame.club_id, CasualGame.owner_id)
                                                .where(CasualGame.id.in_(select(over.c.id).where(over.c.casual))))]
    for gone in set(_known) - {(row[0], row[1]) for row in rows}:
        _known.pop(gone, None)
    rows = [row for row in rows if club is None or row[4] == club.id]
    played = Counter(row[3] for row in rows)
    rulesets = [key for key in tournaments.RULESETS if played[key]]
    if ruleset not in tournaments.RULESETS:
        ruleset = max(rulesets, key=played.get, default=next(iter(tournaments.RULESETS)))

    users = {}
    clubs = {c.id: c for c in db.scalars(select(Club))}
    lines: dict[Hashable, Line] = {}
    for is_casual, number, stamp, rules, club_id, owner in rows:
        if rules != ruleset:
            continue
        for user_id, name, apart, points in _results(db, is_casual, number, stamp):
            if user_id is None and local:
                continue
            key = user_id or (club_id, owner if club_id is None else None, name.casefold(), apart)
            if key not in lines:
                lines[key] = Line(None, name, clubs.get(club_id))
                if user_id:
                    users[user_id] = lines[key]
            line = lines[key]
            if is_casual:
                line.casual, line.games = (line.casual or 0) + points, line.games + 1
            else:
                line.tournament, line.tournaments = (line.tournament or 0) + points, line.tournaments + 1
    if users:
        for user in db.scalars(select(User)):
            if user.id in users:
                users[user.id].user, users[user.id].name = user, user.label
    found = [line for line in lines.values() if not local or line.user.local]

    by = by if by in COLUMNS else "total"
    with_points = sorted((line for line in found if getattr(line, by) is not None), key=lambda line: (-getattr(line, by), line.name.casefold()))
    ranks: dict[int, int] = {}
    for n, line in enumerate(with_points, 1):
        line.rank = ranks.setdefault(getattr(line, by), n)
    if up:
        with_points.sort(key=lambda line: getattr(line, by))
    without = sorted((line for line in found if getattr(line, by) is None), key=lambda line: line.name.casefold())             # last either way
    shown = [*with_points, *without][(page - 1) * PER_PAGE:page * PER_PAGE + 1]
    return Board(ruleset, rulesets, shown[:PER_PAGE], len(shown) > PER_PAGE)

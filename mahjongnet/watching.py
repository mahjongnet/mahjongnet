"""What anyone can watch, without an account: the games that are being played now, and the log of those that are over."""

from __future__ import annotations

import hashlib
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import func, literal, select, union_all
from sqlalchemy.orm import Session

from . import casual, tournaments
from .models import CasualGame, CasualHand, Round, Tournament, utcnow

IDLE = timedelta(days=1)                                             # a table that nobody ended isn't being played any more after this
MOST_NOW = 30
PER_PAGE = 30


@dataclass(frozen=True)
class Now:
    tournaments: Sequence[Tournament]
    games: Sequence[CasualGame]

    @property
    def stamp(self) -> str:
        """Another one after each change, as with one game: see deps.unchanged."""
        return hashlib.sha256("|".join(f"{type(one).__name__}{one.id}{one.stamp}" for one in [*self.tournaments, *self.games]).encode()).hexdigest()[:16]


@dataclass(frozen=True)
class Record:
    """Something in the log. `best`: the places, names and points of those at the top."""
    at: datetime
    of: Tournament | CasualGame
    casual: bool
    best: list[tuple[int, str, float]]


def _recent():
    since = utcnow() - IDLE
    return (CasualGame.created_at > since) | CasualGame.all_hands.any(CasualHand.created_at > since)


def now(db: Session) -> Now:
    return Now(db.scalars(select(Tournament).where(Tournament.finished_at.is_(None), Tournament.rounds.any(Round.started_at.is_not(None) & Round.closed_at.is_(None)))
                          .order_by(Tournament.id.desc()).limit(MOST_NOW)).all(),
               db.scalars(select(CasualGame).where(CasualGame.ended_at.is_(None), _recent()).order_by(CasualGame.id.desc()).limit(MOST_NOW)).all())


def over():
    """A subquery of everything that's over: whether it's `casual`, its `id`, and `at` what time. Casual games count once they've been left alone
    for a day, too, unless nobody played a hand."""
    last = select(func.max(CasualHand.created_at)).where(CasualHand.game_id == CasualGame.id, CasualHand.removed.is_(False)).correlate(CasualGame).scalar_subquery()
    games = select(literal(True).label("casual"), CasualGame.id.label("id"), func.coalesce(CasualGame.ended_at, last).label("at")).where(
        last.is_not(None), CasualGame.ended_at.is_not(None) | ~_recent())
    finished = select(literal(False).label("casual"), Tournament.id.label("id"), Tournament.finished_at.label("at")).where(Tournament.finished_at.is_not(None))
    return union_all(games, finished).subquery()


def log(db: Session, page: int = 1) -> tuple[list[Record], bool]:
    """The latest first, and whether there are more."""
    every = over()
    found = db.execute(select(every).order_by(every.c.at.desc(), every.c.id.desc()).offset((page - 1) * PER_PAGE).limit(PER_PAGE + 1)).all()
    records = []
    for row in found[:PER_PAGE]:
        if row.casual:
            game = db.get_one(CasualGame, row.id)
            records.append(Record(row.at, game, True, [(s.rank, s.player.label, s.points) for s in casual.totals(game)[:4]]))
        else:
            t = db.get_one(Tournament, row.id)
            records.append(Record(row.at, t, False, [(s.rank, s.player.name, s.points if t.ranking["ranking"] == "uma" else s.raw) for s in tournaments.leaderboard(t)[:3]]))
    return records, len(found) > PER_PAGE

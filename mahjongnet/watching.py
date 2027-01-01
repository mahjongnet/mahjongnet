"""What anyone can watch, without an account: the games that are being played now, and the log of those that are over."""

from __future__ import annotations

import hashlib
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import false, func, literal, select, true, union_all
from sqlalchemy.orm import Session

from . import casual, tournaments
from .models import CasualGame, CasualHand, CasualPlayer, Club, Entry, Round, Seat, Tournament, User, Venue, utcnow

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


@dataclass(frozen=True)
class Played:
    """Something that somebody took part in. `rank` is None for substitutes, who have no place."""
    at: datetime
    of: Tournament | CasualGame
    casual: bool
    rank: int | None
    points: int
    all: int                                                         # how many have a place
    hands: int                                                       # that they played, in a casual game
    others: list[str]                                                # who else played, in a casual game


def _recent():
    since = utcnow() - IDLE
    return (CasualGame.created_at > since) | CasualGame.all_hands.any(CasualHand.created_at > since)


def with_bots():
    """Games in which a computer plays. They stay at their address and in their players' lists, but aren't in the log, and don't count for anything."""
    return CasualGame.players.any(CasualPlayer.bot)


def now(db: Session) -> Now:
    return Now(db.scalars(select(Tournament).where(Tournament.finished_at.is_(None), Tournament.rounds.any(Round.started_at.is_not(None) & Round.closed_at.is_(None)))
                          .order_by(Tournament.id.desc()).limit(MOST_NOW)).all(),
               db.scalars(select(CasualGame).where(CasualGame.ended_at.is_(None), _recent(), ~with_bots()).order_by(CasualGame.id.desc()).limit(MOST_NOW)).all())


def playing(db: Session, user: User) -> tuple[list[tuple[Tournament, Seat]], Sequence[CasualGame]]:
    """What somebody is in the middle of: their seats in tournaments, and the casual games that they play in or enter the scores of."""
    rows = db.scalars(select(Seat).join(Seat.entry).join(Seat.round).where(Entry.user_id == user.id, Seat.table > 0, Round.started_at.is_not(None), Round.closed_at.is_(None)).order_by(Round.started_at.desc())).all()
    theirs = (CasualGame.owner_id == user.id) | CasualGame.players.any((CasualPlayer.user_id == user.id) & CasualPlayer.seat.is_not(None))
    return [(seat.round.tournament, seat) for seat in rows if not seat.round.tournament.finished_at], db.scalars(select(CasualGame).where(CasualGame.ended_at.is_(None), _recent(), theirs).order_by(CasualGame.id.desc()).limit(3)).all()


def over():
    """A subquery of everything that's over: whether it's `casual`, its `id`, the ids of its `club` and its `venue` if it has them, and `at` what time. Casual games count once they've been left alone
    for a day, too, unless nobody played a hand. Those with bots never do."""
    last = select(func.max(CasualHand.created_at)).where(CasualHand.game_id == CasualGame.id, CasualHand.removed.is_(False)).correlate(CasualGame).scalar_subquery()
    games = select(literal(True).label("casual"), CasualGame.id.label("id"), CasualGame.club_id.label("club"), CasualGame.venue_id.label("venue"), func.coalesce(CasualGame.ended_at, last).label("at")).where(
        last.is_not(None), CasualGame.ended_at.is_not(None) | ~_recent(), ~with_bots())
    finished = select(literal(False).label("casual"), Tournament.id.label("id"), Tournament.club_id.label("club"), Tournament.venue_id.label("venue"), Tournament.finished_at.label("at")).where(Tournament.finished_at.is_not(None))
    return union_all(games, finished).subquery()


def holders(db: Session) -> tuple[Sequence[Club], bool]:
    """The clubs that have something in the log, by their titles, and whether there are games without a club, too."""
    ids = set(db.scalars(select(over().c.club).distinct()))
    return db.scalars(select(Club).where(Club.id.in_(ids)).order_by(func.lower(Club.title), Club.id)).all(), None in ids


def log(db: Session, page: int = 1, clubs: Sequence[Club] = (), clubless: bool = False, venue: Venue | None = None) -> tuple[list[Record], bool]:
    """The latest first, and whether there are more. Only what's from one of the `clubs`, or if it's `clubless` from none; everything if neither is given.
    `venue`: only what was played there."""
    every = over()
    rows = select(every)
    if clubs or clubless:
        rows = rows.where(every.c.club.in_([club.id for club in clubs]) | (every.c.club.is_(None) if clubless else false()))
    if venue:
        rows = rows.where(every.c.venue == venue.id)
    found = db.execute(rows.order_by(every.c.at.desc(), every.c.id.desc()).offset((page - 1) * PER_PAGE).limit(PER_PAGE + 1)).all()
    records = []
    for row in found[:PER_PAGE]:
        records.append(record(db.get_one(CasualGame if row.casual else Tournament, row.id), row.at))
    return records, len(found) > PER_PAGE


def record(of: Tournament | CasualGame, at: datetime) -> Record:
    if isinstance(of, CasualGame):
        return Record(at, of, True, [(s.rank, s.player.label, s.points) for s in casual.totals(of)[:4]])
    return Record(at, of, False, [(s.rank, s.player.name, s.points if of.ranking["ranking"] == "uma" else s.raw) for s in tournaments.leaderboard(of)[:3]])


def played_by(user: User):
    """What somebody played that's over, the latest first: rows as in `over`."""
    every, seats = over(), func.json_each(CasualHand.seats).table_valued("value")
    hand = select(literal(1)).select_from(CasualHand).join(seats, true()).where(
        CasualHand.game_id == CasualPlayer.game_id, CasualHand.removed.is_(False), seats.c.value == CasualPlayer.id).correlate(CasualPlayer).exists()
    games = select(CasualPlayer.game_id).where(CasualPlayer.user_id == user.id, hand)
    joined = select(Entry.tournament_id).where(Entry.user_id == user.id, Entry.seats.any((Seat.table > 0) & Seat.round.has(Round.started_at.is_not(None))))
    return select(every).where((every.c.casual & every.c.id.in_(games)) | (~every.c.casual & every.c.id.in_(joined))).order_by(every.c.at.desc(), every.c.id.desc())


def held_by(club: Club):
    """The same for what's over in a club."""
    every = over()
    return select(every).where(every.c.club == club.id).order_by(every.c.at.desc(), every.c.id.desc())


def finished(db: Session, of: User | Club, most: int = 500, since: datetime = datetime.min) -> list[tuple[Tournament | CasualGame, datetime]]:
    """What somebody played, or a club held, and when it was over. The latest first."""
    rows = db.execute((played_by(of) if isinstance(of, User) else held_by(of)).limit(most)).all()
    return [(db.get_one(CasualGame if row.casual else Tournament, row.id), row.at) for row in rows if row.at > since]


def count_played(db: Session, user: User) -> int:
    """How many games they played that are over. A tournament is one."""
    return db.scalar(select(func.count()).select_from(played_by(user).order_by(None).subquery())) or 0


def history(db: Session, user: User, page: int = 1) -> tuple[list[Played], bool]:
    """What somebody played, and whether there are more."""
    found = db.execute(played_by(user).offset((page - 1) * PER_PAGE).limit(PER_PAGE + 1)).all()
    played = []
    for row in found[:PER_PAGE]:
        if row.casual:
            game = db.get_one(CasualGame, row.id)
            board = casual.totals(game)
            mine = next(s for s in board if s.player.user_id == user.id)
            played.append(Played(row.at, game, True, mine.rank, mine.points, len(board), mine.hands, [s.player.label for s in board if s is not mine]))
        else:
            t = db.get_one(Tournament, row.id)
            places = tournaments.leaderboard(t)
            mine = next((s for s in places if s.player.user_id == user.id), None)
            points = 0 if mine is None else round(mine.points if t.ranking["ranking"] == "uma" else mine.raw)
            played.append(Played(row.at, t, False, mine and mine.rank, points, len(places), 0, []))
    return played, len(found) > PER_PAGE

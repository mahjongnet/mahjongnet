"""Tables. Times are naive UTC. Rows for things on other servers have local=False."""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import JSON, ForeignKey, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .config import settings
from .db import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class KeyValue(Base):
    __tablename__ = "key_values"
    key: Mapped[str] = mapped_column(primary_key=True)
    value: Mapped[str] = mapped_column(Text)


class User(Base):
    __tablename__ = "users"
    __table_args__ = (UniqueConstraint("username", "domain"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str]
    domain: Mapped[str]
    local: Mapped[bool] = mapped_column(default=False)
    ap_id: Mapped[str] = mapped_column(unique=True)
    display_name: Mapped[str] = mapped_column(default="")
    inbox: Mapped[str | None]
    public_key_pem: Mapped[str | None] = mapped_column(Text)
    private_key_pem: Mapped[str | None] = mapped_column(Text)
    password_hash: Mapped[str | None]
    session_version: Mapped[int] = mapped_column(default=0)
    is_admin: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)

    @property
    def label(self) -> str:
        return self.display_name or self.username

    @property
    def path(self) -> str:
        return f"/u/{self.username}"


class Club(Base):
    __tablename__ = "clubs"
    __table_args__ = (UniqueConstraint("name", "domain"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str]
    domain: Mapped[str]
    local: Mapped[bool] = mapped_column(default=False)
    ap_id: Mapped[str] = mapped_column(unique=True)
    title: Mapped[str]
    description: Mapped[str] = mapped_column(Text, default="")       # plain text
    inbox: Mapped[str | None]
    public_key_pem: Mapped[str | None] = mapped_column(Text)
    private_key_pem: Mapped[str | None] = mapped_column(Text)
    preset: Mapped[dict | None] = mapped_column(JSON)                # the rules its next tournament starts with
    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(default=utcnow)

    roles: Mapped[list[Role]] = relationship(back_populates="club", cascade="all, delete-orphan", order_by="Role.id")
    tournaments: Mapped[list[Tournament]] = relationship(back_populates="club", order_by="Tournament.date.desc(), Tournament.id.desc()")

    @property
    def address(self) -> str:
        return f"!{self.name}@{self.domain}"

    @property
    def path(self) -> str:
        return f"/c/{self.name}"


class Role(Base):
    """What someone does in a club: one of clubs.ROLES."""
    __tablename__ = "roles"
    __table_args__ = (UniqueConstraint("club_id", "user_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    club_id: Mapped[int] = mapped_column(ForeignKey("clubs.id"))
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    role: Mapped[str]

    club: Mapped[Club] = relationship(back_populates="roles")
    user: Mapped[User] = relationship()


class Tournament(Base):
    __tablename__ = "tournaments"

    id: Mapped[int] = mapped_column(primary_key=True)
    club_id: Mapped[int] = mapped_column(ForeignKey("clubs.id"), index=True)
    name: Mapped[str]
    date: Mapped[str]                                                # such as 2026-12-28, where it's played
    place: Mapped[str] = mapped_column(default="")
    ruleset: Mapped[str] = mapped_column(default="zung-jung")
    rounds_planned: Mapped[int]
    hands: Mapped[int]                                               # in each round
    minutes: Mapped[int | None]                                      # for each round
    seating: Mapped[str]                                             # these four: see tournaments.CHOICES
    score_entry: Mapped[str]
    scoring: Mapped[dict] = mapped_column(JSON)                      # the ruleset's options
    ranking: Mapped[dict] = mapped_column(JSON)                      # the options of scoring.standings
    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(default=utcnow)

    club: Mapped[Club] = relationship(back_populates="tournaments")
    entries: Mapped[list[Entry]] = relationship(back_populates="tournament", cascade="all, delete-orphan", order_by="Entry.number")
    rounds: Mapped[list[Round]] = relationship(back_populates="tournament", cascade="all, delete-orphan", order_by="Round.number")

    @property
    def ap_id(self) -> str:
        return f"{settings.base_url}{self.path}"

    @property
    def path(self) -> str:
        return f"/tournament/{self.id}"

    @property
    def draft(self) -> Round | None:
        """The round that's being prepared."""
        return next((r for r in self.rounds if not r.started_at), None)

    @property
    def started(self) -> list[Round]:
        return [r for r in self.rounds if r.started_at]


class Entry(Base):
    """Someone in a tournament. They don't need an account."""
    __tablename__ = "entries"
    __table_args__ = (UniqueConstraint("tournament_id", "number"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    tournament_id: Mapped[int] = mapped_column(ForeignKey("tournaments.id"))
    number: Mapped[int]                                              # tells people with the same name apart
    name: Mapped[str]
    kind: Mapped[str] = mapped_column(default="player")              # one of tournaments.KINDS

    tournament: Mapped[Tournament] = relationship(back_populates="entries")
    seats: Mapped[list[Seat]] = relationship(back_populates="entry")


class Round(Base):
    __tablename__ = "rounds"
    __table_args__ = (UniqueConstraint("tournament_id", "number"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    tournament_id: Mapped[int] = mapped_column(ForeignKey("tournaments.id"))
    number: Mapped[int]
    seating: Mapped[str]                                             # how it was drawn
    started_at: Mapped[datetime | None]                              # until then only officials see it

    tournament: Mapped[Tournament] = relationship(back_populates="rounds")
    seats: Mapped[list[Seat]] = relationship(back_populates="round", cascade="all, delete-orphan", order_by="Seat.table, Seat.seat")

    @property
    def tables(self) -> list[list[Seat]]:
        """Each table's seats, East first."""
        found: dict[int, list[Seat]] = {}
        for seat in self.seats:
            if seat.table:
                found.setdefault(seat.table, []).append(seat)
        return list(found.values())

    @property
    def sitting_out(self) -> list[Seat]:
        return [seat for seat in self.seats if not seat.table]


class Seat(Base):
    """Where someone sits in a round."""
    __tablename__ = "seats"
    __table_args__ = (UniqueConstraint("round_id", "entry_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    round_id: Mapped[int] = mapped_column(ForeignKey("rounds.id"))
    entry_id: Mapped[int] = mapped_column(ForeignKey("entries.id"), index=True)
    table: Mapped[int]                                               # the first is 1. 0: they sit this round out
    seat: Mapped[int]                                                # 0 is East in the first hand
    points: Mapped[int | None]                                       # their total for the round, once there are scores

    round: Mapped[Round] = relationship(back_populates="seats")
    entry: Mapped[Entry] = relationship(back_populates="seats")

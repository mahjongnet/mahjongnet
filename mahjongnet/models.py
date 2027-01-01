"""Tables. Times are naive UTC. Rows for things on other servers have local=False."""

from __future__ import annotations

import secrets
from datetime import datetime, timezone

from sqlalchemy import JSON, ForeignKey, LargeBinary, Text, UniqueConstraint, event
from sqlalchemy.orm import Mapped, Session, mapped_column, relationship

from . import seating
from .config import settings
from .db import Base
from .scoring import deals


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
    can_start_clubs: Mapped[bool] = mapped_column(default=False)     # on a server where not everyone can
    invited_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    about: Mapped[str] = mapped_column(Text, default="")             # plain text that they wrote about themselves
    link: Mapped[str] = mapped_column(default="")                    # to them somewhere else, with https:// in front
    avatar: Mapped[str] = mapped_column(default="")                  # changes whenever the picture does; empty without one
    mode: Mapped[str] = mapped_column(default="")                    # "light" or "dark"; empty: as their device is set
    suspended: Mapped[bool] = mapped_column(default=False)           # by an admin: they can't log in
    bot: Mapped[bool] = mapped_column(default=False)                 # a computer plays with this account. It can't be in clubs or tournaments: see clubs.mark_bot
    seen_at: Mapped[datetime | None]                                 # when they last used the site, to about an hour
    color: Mapped[str] = mapped_column(default="")                   # #rrggbb that they see the site in; empty for the usual one
    zone: Mapped[str] = mapped_column(default="")                    # the time zone that they picked, such as Asia/Makassar; empty: as their device is set
    language: Mapped[str] = mapped_column(default="")                # in which they last used the site, for their apps: see deps.current_user. Empty: not known yet
    country: Mapped[str] = mapped_column(default="")                 # where they play. Only they see it: see venues.py
    province: Mapped[str] = mapped_column(default="")
    city: Mapped[str] = mapped_column(default="")
    unwanted: Mapped[list | None] = mapped_column(JSON(none_as_null=True))                                  # kinds of notifications: see push.KINDS
    followable: Mapped[bool] = mapped_column(default=True)           # others can follow them, and see their name in results on other servers
    hide_following: Mapped[bool] = mapped_column(default=False)      # how many they follow, from others. Whom is never shown to others
    hide_followers: Mapped[bool] = mapped_column(default=False)      # how many follow them: likewise
    created_at: Mapped[datetime] = mapped_column(default=utcnow)

    invited_by: Mapped[User | None] = relationship(remote_side=[id])
    picture: Mapped[UserAvatar | None] = relationship(cascade="all, delete-orphan")

    powers = 0                                                       # not kept: for how many seconds an admin still uses their powers. See current_user

    @property
    def can_be_followed(self) -> bool:
        return self.followable and not self.suspended

    @property
    def label(self) -> str:
        return self.display_name or self.username

    @property
    def path(self) -> str:
        return f"/u/{self.username}"

    @property
    def avatar_path(self) -> str:
        return f"{self.path}/avatar?v={self.avatar}"


class UserAvatar(Base):
    """Apart from the person, so that lists of people don't load the pictures."""
    __tablename__ = "user_avatars"

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), primary_key=True)
    data: Mapped[bytes] = mapped_column(LargeBinary)                 # a PNG made by logos.clean


class ApiKey(Base):
    """With which a program acts as somebody: see apikeys.py."""
    __tablename__ = "api_keys"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    name: Mapped[str]                                                # what they wrote that it's for
    may_write: Mapped[bool]                                          # or else it can only read
    games_only: Mapped[bool] = mapped_column(default=False)          # it can only write in the casual games that were opened with it
    hash: Mapped[str] = mapped_column(unique=True)
    session_version: Mapped[int]                                     # the user's when it was made. It only works while that's the same
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    used_at: Mapped[datetime | None]                                 # to about an hour

    user: Mapped[User] = relationship()


class Device(Base):
    """A browser that shows somebody notifications: see push.py."""
    __tablename__ = "devices"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    address: Mapped[str] = mapped_column(unique=True)                # at the browser's maker
    key: Mapped[str]
    auth: Mapped[str]
    language: Mapped[str]
    offset: Mapped[int]                                              # minutes that its clock is ahead of UTC
    session_version: Mapped[int]                                     # as with an ApiKey
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class Message(Base):
    """From one person to another: see messages.py."""
    __tablename__ = "messages"

    id: Mapped[int] = mapped_column(primary_key=True)
    sender_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    to_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    text: Mapped[str] = mapped_column(Text)
    at: Mapped[datetime] = mapped_column(default=utcnow)
    read_at: Mapped[datetime | None]
    club: Mapped[str] = mapped_column(default="", index=True)        # the name of the club if it was sent to everyone there. The club may be gone
    sender_deleted: Mapped[bool] = mapped_column(default=False)      # each of the two deletes it only for themselves
    to_deleted: Mapped[bool] = mapped_column(default=False)


class Block(Base):
    """`blocked` can't write to `user`."""
    __tablename__ = "blocks"

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), primary_key=True)
    blocked_id: Mapped[int] = mapped_column(ForeignKey("users.id"), primary_key=True)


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
    logo: Mapped[str] = mapped_column(default="")                    # changes whenever the picture does; empty without one
    members_public: Mapped[bool] = mapped_column(default=False)      # who's only a member; who runs it always is
    adding: Mapped[str] = mapped_column(default="members")           # who can add and invite people: one of clubs.WHO
    joining: Mapped[str] = mapped_column(default="added")            # how people get in by themselves: one of clubs.JOINING
    approving: Mapped[str] = mapped_column(default="organizers")     # who answers those who ask: one of clubs.WHO
    talk: Mapped[bool] = mapped_column(default=True)                 # whether people can comment on what it holds
    country: Mapped[str] = mapped_column(default="")                 # where it is. Everyone sees it
    province: Mapped[str] = mapped_column(default="")
    city: Mapped[str] = mapped_column(default="")
    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(default=utcnow)

    roles: Mapped[list[Role]] = relationship(back_populates="club", cascade="all, delete-orphan", order_by="Role.id")
    applications: Mapped[list[Application]] = relationship(back_populates="club", cascade="all, delete-orphan", order_by="Application.at")
    picture: Mapped[ClubLogo | None] = relationship(cascade="all, delete-orphan")
    invites: Mapped[list[Invite]] = relationship(back_populates="club", cascade="all, delete-orphan")
    tournaments: Mapped[list[Tournament]] = relationship(back_populates="club", order_by="Tournament.date.desc(), Tournament.id.desc()")
    nights: Mapped[list[GameNight]] = relationship(back_populates="club", cascade="all, delete-orphan", order_by="GameNight.date, GameNight.id")
    seasons: Mapped[list[Season]] = relationship(back_populates="club", cascade="all, delete-orphan", order_by="Season.starts.desc(), Season.id.desc()")
    series: Mapped[list[NightSeries]] = relationship(back_populates="club", cascade="all, delete-orphan")
    guest_nights: Mapped[list[NightGuest]] = relationship(back_populates="club", cascade="all, delete-orphan")
    casual_games: Mapped[list[CasualGame]] = relationship(back_populates="club", order_by="CasualGame.id")      # they stay if it's deleted
    venues: Mapped[list[Venue]] = relationship(back_populates="club", order_by="Venue.name")                    # so do these

    @property
    def address(self) -> str:
        return f"!{self.name}@{self.domain}"

    @property
    def path(self) -> str:
        return f"/c/{self.name}"

    @property
    def logo_path(self) -> str:
        return f"{self.path}/logo?v={self.logo}"


class ClubLogo(Base):
    """Apart from the club, so that lists of clubs don't load the pictures."""
    __tablename__ = "club_logos"

    club_id: Mapped[int] = mapped_column(ForeignKey("clubs.id"), primary_key=True)
    data: Mapped[bytes] = mapped_column(LargeBinary)                 # a PNG made by logos.clean


class Comment(Base):
    """Under one of the three. Without relationships from here, so that a comment doesn't look like a change of the game: see _stamp."""
    __tablename__ = "comments"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    tournament_id: Mapped[int | None] = mapped_column(ForeignKey("tournaments.id"), index=True)
    game_id: Mapped[int | None] = mapped_column(ForeignKey("casual_games.id"), index=True)
    night_id: Mapped[int | None] = mapped_column(ForeignKey("game_nights.id"), index=True)
    text: Mapped[str] = mapped_column(Text)
    at: Mapped[datetime] = mapped_column(default=utcnow)

    user: Mapped[User] = relationship()


class Reaction(Base):
    __tablename__ = "reactions"
    __table_args__ = (UniqueConstraint("user_id", "tournament_id", "kind"), UniqueConstraint("user_id", "game_id", "kind"), UniqueConstraint("user_id", "night_id", "kind"))

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    tournament_id: Mapped[int | None] = mapped_column(ForeignKey("tournaments.id"), index=True)
    game_id: Mapped[int | None] = mapped_column(ForeignKey("casual_games.id"), index=True)
    night_id: Mapped[int | None] = mapped_column(ForeignKey("game_nights.id"), index=True)
    kind: Mapped[str]                                                # one of comments.REACTIONS


class Season(Base):
    """From one day to another, in which a club counts points anew: see seasons.py."""
    __tablename__ = "seasons"

    id: Mapped[int] = mapped_column(primary_key=True)
    club_id: Mapped[int] = mapped_column(ForeignKey("clubs.id"), index=True)
    name: Mapped[str]
    starts: Mapped[str]                                              # such as 2027-01-01. Both days belong to it
    ends: Mapped[str]
    counts: Mapped[str]                                              # which points: one of rankings.COLUMNS
    least: Mapped[int]                                               # how many games somebody needs for a place

    club: Mapped[Club] = relationship(back_populates="seasons")

    @property
    def path(self) -> str:
        return f"{self.club.path}/leaderboard?season={self.id}"


class Role(Base):
    """Who belongs to a club, and what they do there: one of clubs.ROLES."""
    __tablename__ = "roles"
    __table_args__ = (UniqueConstraint("club_id", "user_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    club_id: Mapped[int] = mapped_column(ForeignKey("clubs.id"))
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    role: Mapped[str]
    since: Mapped[datetime | None] = mapped_column(default=utcnow)   # None for those who were there before this was kept

    club: Mapped[Club] = relationship(back_populates="roles")
    user: Mapped[User] = relationship()


class Application(Base):
    """Somebody asks to join a club. It's gone once it's answered."""
    __tablename__ = "applications"

    club_id: Mapped[int] = mapped_column(ForeignKey("clubs.id"), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), primary_key=True, index=True)
    text: Mapped[str] = mapped_column(Text, default="")
    at: Mapped[datetime] = mapped_column(default=utcnow)

    club: Mapped[Club] = relationship(back_populates="applications")
    user: Mapped[User] = relationship()


class NightSeries(Base):
    """A game night that repeats. Each of its evenings is a GameNight of its own, put into the calendar some weeks ahead: see nights.extend."""
    __tablename__ = "night_series"

    id: Mapped[int] = mapped_column(primary_key=True)
    club_id: Mapped[int] = mapped_column(ForeignKey("clubs.id"), index=True)
    every: Mapped[str]                                               # one of nights.EVERY
    nth: Mapped[int]                                                 # for months: 1 is the first Friday, or whatever day it is, and 5 the last
    last_date: Mapped[str]                                           # up to which they've been made, also if some were moved or deleted since
    ends: Mapped[str]                                                # the last day that there can be one, or empty
    details: Mapped[dict] = mapped_column(JSON)                      # of those to come: title, time, until, place and about
    guests: Mapped[dict] = mapped_column(JSON, default=dict)         # of those to come, too: the ids of the clubs that are invited, and whether they've accepted

    club: Mapped[Club] = relationship(back_populates="series")
    nights: Mapped[list[GameNight]] = relationship(back_populates="series", order_by="GameNight.date, GameNight.id")


class Venue(Base):
    """Where people play. Everyone can see it: see venues.py."""
    __tablename__ = "venues"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str]
    country: Mapped[str]
    province: Mapped[str] = mapped_column(default="")
    city: Mapped[str]
    address: Mapped[str] = mapped_column(default="")
    lat: Mapped[float | None]                                        # both or neither
    lon: Mapped[float | None]
    hours: Mapped[str] = mapped_column(Text, default="")             # when it's open, in their own words
    fee: Mapped[str] = mapped_column(default="")                     # what an hour costs, in their own words
    fee_per: Mapped[str] = mapped_column(default="table")            # or "person"
    about: Mapped[str] = mapped_column(Text, default="")             # plain text
    link: Mapped[str] = mapped_column(default="")                    # with https:// in front
    club_id: Mapped[int | None] = mapped_column(ForeignKey("clubs.id"), index=True)      # if any: its organizers can change this
    owner_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), index=True)     # who looks after this: whoever added it, until they hand it over
    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(default=utcnow)

    club: Mapped[Club | None] = relationship(back_populates="venues")
    owner: Mapped[User | None] = relationship(foreign_keys=owner_id)
    tournaments: Mapped[list[Tournament]] = relationship(back_populates="venue")          # these stay if it's deleted
    nights: Mapped[list[GameNight]] = relationship(back_populates="venue")
    casual_games: Mapped[list[CasualGame]] = relationship(back_populates="venue")

    @property
    def path(self) -> str:
        return f"/venues/{self.id}"

    @property
    def town(self) -> str:
        return ", ".join(dict.fromkeys(filter(None, [self.city, self.province, self.country])))  # Singapore is only said once

    @property
    def spot(self) -> str:
        """For the place of an event, in one line."""
        return f"{self.name}, {self.city}"[:120]


class GameNight(Base):
    """In a club's calendar: see nights.py."""
    __tablename__ = "game_nights"

    id: Mapped[int] = mapped_column(primary_key=True)
    club_id: Mapped[int] = mapped_column(ForeignKey("clubs.id"), index=True)
    series_id: Mapped[int | None] = mapped_column(ForeignKey("night_series.id"), index=True)
    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    title: Mapped[str]
    date: Mapped[str]                                                # these three as with a tournament
    time: Mapped[str] = mapped_column(default="")
    until: Mapped[str] = mapped_column(default="")                   # may be after midnight
    place: Mapped[str] = mapped_column(default="")
    venue_id: Mapped[int | None] = mapped_column(ForeignKey("venues.id"), index=True)                       # if any: `place` has its name then
    about: Mapped[str] = mapped_column(Text, default="")             # plain text
    cancelled: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)

    club: Mapped[Club] = relationship(back_populates="nights")
    venue: Mapped[Venue | None] = relationship(back_populates="nights")
    series: Mapped[NightSeries | None] = relationship(back_populates="nights")
    comments: Mapped[list[Comment]] = relationship(cascade="all, delete-orphan")
    reactions: Mapped[list[Reaction]] = relationship(cascade="all, delete-orphan")
    coming: Mapped[list[Attendance]] = relationship(back_populates="night", cascade="all, delete-orphan", order_by="Attendance.at")
    guests: Mapped[list[NightGuest]] = relationship(back_populates="night", cascade="all, delete-orphan")
    games: Mapped[list[CasualGame]] = relationship(back_populates="night", order_by="CasualGame.id")            # they stay if it's deleted

    @property
    def path(self) -> str:
        return f"{self.club.path}/events/{self.id}"


class NightGuest(Base):
    """A club that another one has invited to its game night. Once one of its organizers accepts, it's in that club's calendar, too."""
    __tablename__ = "night_guests"

    night_id: Mapped[int] = mapped_column(ForeignKey("game_nights.id"), primary_key=True)
    club_id: Mapped[int] = mapped_column(ForeignKey("clubs.id"), primary_key=True, index=True)
    accepted: Mapped[bool] = mapped_column(default=False)

    night: Mapped[GameNight] = relationship(back_populates="guests")
    club: Mapped[Club] = relationship(back_populates="guest_nights")


class Attendance(Base):
    """Somebody is coming to a game night."""
    __tablename__ = "attendances"

    night_id: Mapped[int] = mapped_column(ForeignKey("game_nights.id"), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), primary_key=True, index=True)
    at: Mapped[datetime] = mapped_column(default=utcnow)
    reminded_at: Mapped[datetime | None]

    night: Mapped[GameNight] = relationship(back_populates="coming")
    user: Mapped[User] = relationship()


class Invite(Base):
    """A link that lets people in: see invites.py."""
    __tablename__ = "invites"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(unique=True)
    club_id: Mapped[int | None] = mapped_column(ForeignKey("clubs.id"), index=True)          # none: from an admin, or a friend
    kind: Mapped[str]                                                # one of invites.KINDS, or FOUNDER or FRIEND
    uses: Mapped[int]                                                # how many people it's for
    used: Mapped[int] = mapped_column(default=0)
    created_by_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    expires_at: Mapped[datetime]

    club: Mapped[Club | None] = relationship(back_populates="invites")
    created_by: Mapped[User] = relationship()


LAST_STAGES = ("best32", "best16", "semifinal", "final")


class Tournament(Base):
    __tablename__ = "tournaments"

    id: Mapped[int] = mapped_column(primary_key=True)
    club_id: Mapped[int] = mapped_column(ForeignKey("clubs.id"), index=True)
    name: Mapped[str]
    date: Mapped[str]                                                # such as 2026-12-28, where it's played
    time: Mapped[str] = mapped_column(default="")                    # such as 19:00, or nothing
    place: Mapped[str] = mapped_column(default="")
    venue_id: Mapped[int | None] = mapped_column(ForeignKey("venues.id"), index=True)                       # if any: `place` has its name then
    about: Mapped[str] = mapped_column(Text, default="")             # plain text
    signup: Mapped[str] = mapped_column(default="closed")            # see tournaments.CHOICES
    places: Mapped[int | None]                                       # how many can sign up before there's a waiting list
    fee: Mapped[str] = mapped_column(default="")                     # what it costs, in the organizers' own words. If it's empty nobody has to pay
    check_in: Mapped[str] = mapped_column(default="")                # in the address of the page where people check in: see arrivals.py
    checking_in: Mapped[bool] = mapped_column(default=False)         # whether they can now
    ruleset: Mapped[str] = mapped_column(default="zung-jung")
    rounds_planned: Mapped[int]                                      # without those after the cut
    finals: Mapped[str] = mapped_column(default="none")              # what comes after them: see tournaments.CHOICES
    carry: Mapped[str] = mapped_column(default="zero")               # how much of their points people take into those
    schedule: Mapped[list | None] = mapped_column(JSON)              # who meets whom in all rounds, once they're planned: each is [tables of entries, who sits out]
    second_chance: Mapped[str] = mapped_column(default="yes")        # whether those who are out of a knockout go on playing
    hands: Mapped[int]                                               # in each round
    minutes: Mapped[int | None]                                      # for each round
    final_hands: Mapped[int | None]                                  # in each round after the cut. None: as before it
    final_minutes: Mapped[int | None]                                # and for each of those. None: as before it, and 0: no limit
    seating: Mapped[str]                                             # these four: see tournaments.CHOICES
    elsewhere: Mapped[str] = mapped_column(default="no")             # "yes": people from other servers can sign up as well
    score_entry: Mapped[str]
    scoring: Mapped[dict] = mapped_column(JSON)                      # the ruleset's options
    ranking: Mapped[dict] = mapped_column(JSON)                      # the options of scoring.standings
    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    finished_at: Mapped[datetime | None]
    plan: Mapped[dict | None] = mapped_column(JSON(none_as_null=True))  # the timetable: see timetable.py
    stamp: Mapped[str] = mapped_column(default="")                   # another one after each change: see _stamp

    club: Mapped[Club] = relationship(back_populates="tournaments")
    venue: Mapped[Venue | None] = relationship(back_populates="tournaments")
    codes: Mapped[list[TableCode]] = relationship(back_populates="tournament", cascade="all, delete-orphan", order_by="TableCode.number")
    comments: Mapped[list[Comment]] = relationship(cascade="all, delete-orphan")
    reactions: Mapped[list[Reaction]] = relationship(cascade="all, delete-orphan")
    entries: Mapped[list[Entry]] = relationship(back_populates="tournament", cascade="all, delete-orphan", order_by="Entry.number")
    rounds: Mapped[list[Round]] = relationship(back_populates="tournament", cascade="all, delete-orphan", order_by="Round.number")
    edits: Mapped[list[Edit]] = relationship(back_populates="tournament", cascade="all, delete-orphan", order_by="Edit.id")

    @property
    def ap_id(self) -> str:
        return f"{settings.base_url}{self.path}"

    @property
    def path(self) -> str:
        return f"/tournament/{self.id}"

    @property
    def last_stages(self) -> tuple[str, ...]:
        """The rounds after the cut, in which only the best play."""
        return LAST_STAGES[LAST_STAGES.index(self.finals):] if self.finals in LAST_STAGES else ()

    def length_at(self, stage: str) -> tuple[int, int | None]:
        """The hands and minutes of a round."""
        if not stage or self.knockout:
            return self.hands, self.minutes
        return self.final_hands or self.hands, self.minutes if self.final_minutes is None else self.final_minutes or None

    @property
    def knockout(self) -> bool:
        return self.finals in ("knockout", "orama")

    def winners_only(self, number: int) -> bool:
        """Whether only the best of each table is sure to go on from a round, and all others are compared with each other. Otherwise the best two are."""
        return self.finals == "orama" and number == 1

    @property
    def bracket(self) -> list[int]:
        """How many play in each round of a knockout. Before the first is drawn it depends on who has signed up."""
        if drawn := [len(r.main) for r in self.rounds]:
            return drawn[:-1] + seating.knockout(drawn[-1], self.winners_only(len(drawn)))
        kinds = [e.kind for e in self.entries]
        players, missing = kinds.count("player"), -kinds.count("player") % 4
        if players < 4 or self.places and self.signup != "closed":    # people are still coming
            return seating.knockout(self.places or 4, self.winners_only(1))
        return seating.knockout(players + missing if kinds.count("substitute") >= missing else players, self.winners_only(1))

    @property
    def all_rounds(self) -> int:
        """How many are planned, with the semifinal and the final."""
        if self.knockout:
            return len(self.bracket)
        return self.rounds_planned + len(self.last_stages)

    def stage_at(self, number: int) -> str:
        """Whether a round is the "semifinal" or the "final", also before it's drawn. Empty for the others."""
        if r := next((r for r in self.rounds if r.number == number), None):
            return r.stage
        if self.knockout:
            return {0: "final", 1: "semifinal"}.get(len(self.bracket) - number, "")
        return dict(enumerate(self.last_stages, self.rounds_planned + 1)).get(number, "")

    @property
    def draft(self) -> Round | None:
        """The round that's being prepared."""
        return next((r for r in self.rounds if not r.started_at), None)

    @property
    def started(self) -> list[Round]:
        return [r for r in self.rounds if r.started_at]

    @property
    def open_round(self) -> Round | None:
        """The round that's being played."""
        return next((r for r in self.rounds if r.started_at and not r.closed_at), None)


class Entry(Base):
    """Someone in a tournament. They don't need an account."""
    __tablename__ = "entries"
    __table_args__ = (UniqueConstraint("tournament_id", "number"), UniqueConstraint("tournament_id", "user_id"))

    id: Mapped[int] = mapped_column(primary_key=True)
    tournament_id: Mapped[int] = mapped_column(ForeignKey("tournaments.id"))
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), index=True)          # if they signed up with an account
    number: Mapped[int]                                              # tells people with the same name apart
    name: Mapped[str]
    kind: Mapped[str] = mapped_column(default="player")              # one of tournaments.KINDS
    came_at: Mapped[datetime | None]                                 # when they checked in
    paid_at: Mapped[datetime | None]
    paid_to: Mapped[str] = mapped_column(default="")                 # who ticked that they've paid
    reminded_at: Mapped[datetime | None]
    actor_id: Mapped[int | None] = mapped_column(ForeignKey("remote_actors.id"), index=True)                # if they signed up from another server

    actor: Mapped[RemoteActor | None] = relationship()
    tournament: Mapped[Tournament] = relationship(back_populates="entries")
    seats: Mapped[list[Seat]] = relationship(back_populates="entry")
    user: Mapped[User | None] = relationship()


class Round(Base):
    __tablename__ = "rounds"
    __table_args__ = (UniqueConstraint("tournament_id", "number"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    tournament_id: Mapped[int] = mapped_column(ForeignKey("tournaments.id"))
    number: Mapped[int]
    seating: Mapped[str]                                             # how it was drawn
    stage: Mapped[str] = mapped_column(default="")                   # one of LAST_STAGES, in which only the best play
    main_tables: Mapped[int] = mapped_column(default=0)              # in a knockout, how many tables it has. Those after them are the second chance
    started_at: Mapped[datetime | None]                              # until then only officials see it
    closed_at: Mapped[datetime | None]                               # from then on only officials change its scores
    clock_left: Mapped[int | None]                                   # seconds, while the clock isn't running
    clock_ends: Mapped[datetime | None]                              # when it runs out, while it's running. Without both there's no clock

    tournament: Mapped[Tournament] = relationship(back_populates="rounds")
    seats: Mapped[list[Seat]] = relationship(back_populates="round", cascade="all, delete-orphan", order_by="Seat.table, Seat.seat")
    game_tables: Mapped[list[GameTable]] = relationship(back_populates="round", cascade="all, delete-orphan", order_by="GameTable.number")
    penalties: Mapped[list[Penalty]] = relationship(back_populates="round", cascade="all, delete-orphan", order_by="Penalty.id")

    @property
    def hands(self) -> int:
        return self.tournament.length_at(self.stage)[0]

    @property
    def minutes(self) -> int | None:
        return self.tournament.length_at(self.stage)[1]

    @property
    def seconds_left(self) -> int | None:
        """On the clock, or none if there isn't one."""
        return self.clock_left if self.clock_ends is None else max(0, round((self.clock_ends - utcnow()).total_seconds()))

    @property
    def tables(self) -> list[list[Seat]]:
        """Each table's seats, East first."""
        found: dict[int, list[Seat]] = {}
        for seat in self.seats:
            if seat.table:
                found.setdefault(seat.table, []).append(seat)
        return list(found.values())

    @property
    def main(self) -> list[Seat]:
        """Who's in a knockout. In its first round that's also whoever goes on without playing."""
        return [seat for seat in self.seats if 0 < seat.table <= self.main_tables or not seat.table and self.number == 1]

    @property
    def sitting_out(self) -> list[Seat]:
        return [seat for seat in self.seats if not seat.table]

    @property
    def climbs(self) -> dict[int, int]:
        """In a ladder, how many tables higher (or lower, below 0) people sit than in the round before."""
        before = next((r for r in self.tournament.rounds if r.number == self.number - 1), None) if self.seating == "ladder" else None
        was = {seat.entry_id: seat.table for seat in before.seats if seat.table} if before else {}
        return {seat.entry_id: was[seat.entry_id] - seat.table for seat in self.seats if seat.table and seat.entry_id in was}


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


class TableCode(Base):
    """What the QR code on a table leads to. It's the same in every round, so that it's printed once."""
    __tablename__ = "table_codes"
    __table_args__ = (UniqueConstraint("tournament_id", "number"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    tournament_id: Mapped[int] = mapped_column(ForeignKey("tournaments.id"))
    number: Mapped[int]
    code: Mapped[str] = mapped_column(unique=True)

    tournament: Mapped[Tournament] = relationship(back_populates="codes")


class GameTable(Base):
    """A table in a round that has started."""
    __tablename__ = "game_tables"
    __table_args__ = (UniqueConstraint("round_id", "number"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    round_id: Mapped[int] = mapped_column(ForeignKey("rounds.id"))
    number: Mapped[int]
    scorer_id: Mapped[int | None] = mapped_column(ForeignKey("entries.id"))
    scorer_key: Mapped[str | None]                                   # the scorer's phone has the same one
    done_at: Mapped[datetime | None]                                 # when they said they were finished
    version: Mapped[int] = mapped_column(default=0)

    round: Mapped[Round] = relationship(back_populates="game_tables")
    scorer: Mapped[Entry | None] = relationship()
    all_hands: Mapped[list[Hand]] = relationship(back_populates="table", cascade="all, delete-orphan", order_by="Hand.id")
    flags: Mapped[list[Flag]] = relationship(back_populates="table", cascade="all, delete-orphan", order_by="Flag.id")

    @property
    def hands(self) -> list[Hand]:
        return [h for h in self.all_hands if not h.removed]

    @property
    def removed(self) -> list[Hand]:
        return [h for h in self.all_hands if h.removed]

    @property
    def seats(self) -> list[Seat]:
        return [s for s in self.round.seats if s.table == self.number]

    @property
    def open_flags(self) -> list[Flag]:
        return [f for f in self.flags if not f.resolved_by and not f.call]

    @property
    def open_call(self) -> Flag | None:
        """The table is waiting for a referee."""
        return next((f for f in self.flags if f.call and not f.resolved_by), None)

    @property
    def done(self) -> bool:
        return self.done_at is not None or self.played >= self.round.hands

    @property
    def states(self) -> list[dict]:
        """See scoring/deals.py."""
        return deals.states(self.round.tournament.ruleset, [h.result for h in self.hands])

    @property
    def played(self) -> int:
        """How many hands count towards the round's. In Riichi, those that are repeated don't."""
        return self.states[-1]["deals"]

    @property
    def path(self) -> str:
        return f"{self.round.tournament.path}/round/{self.round.number}/table/{self.number}"


class Hand(Base):
    """A hand that has been played. The first at a table has the lowest id."""
    __tablename__ = "hands"
    __table_args__ = (UniqueConstraint("table_id", "client_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    table_id: Mapped[int] = mapped_column(ForeignKey("game_tables.id"))
    client_id: Mapped[str]                                           # chosen by the phone, so that sending it twice does no harm
    result: Mapped[dict] = mapped_column(JSON)                       # see play.read
    value: Mapped[int]                                               # 0: nobody won
    changes: Mapped[list] = mapped_column(JSON)                      # what each seat gained or lost
    revision: Mapped[int] = mapped_column(default=1)
    removed: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    created_by: Mapped[str]

    table: Mapped[GameTable] = relationship(back_populates="all_hands")
    history: Mapped[list[HandChange]] = relationship(back_populates="hand", cascade="all, delete-orphan", order_by="HandChange.id")

    @property
    def corrections(self) -> list[HandChange]:
        """Without those that only removed it or put it back."""
        return [c for c in self.history if c.after and "restored" not in c.after]

    @property
    def removed_at(self) -> datetime | None:
        return self.history[-1].at if self.removed and self.history else None


class HandChange(Base):
    """A correction. `before` and `after` have a hand's result, value and changes. No `after`: it was removed. With `restored` in it, it was put back."""
    __tablename__ = "hand_changes"

    id: Mapped[int] = mapped_column(primary_key=True)
    hand_id: Mapped[int] = mapped_column(ForeignKey("hands.id"), index=True)
    at: Mapped[datetime] = mapped_column(default=utcnow)
    who: Mapped[str]
    before: Mapped[dict] = mapped_column(JSON)
    after: Mapped[dict | None] = mapped_column(JSON(none_as_null=True))

    hand: Mapped[Hand] = relationship(back_populates="history")


class Flag(Base):
    """Somebody at a table says that something is wrong, or calls a referee."""
    __tablename__ = "flags"

    id: Mapped[int] = mapped_column(primary_key=True)
    table_id: Mapped[int] = mapped_column(ForeignKey("game_tables.id"), index=True)
    hand_id: Mapped[int | None] = mapped_column(ForeignKey("hands.id"))
    note: Mapped[str]
    at: Mapped[datetime] = mapped_column(default=utcnow)
    resolved_by: Mapped[str] = mapped_column(default="")
    call: Mapped[bool] = mapped_column(default=False)
    coming: Mapped[str] = mapped_column(default="")                  # the name of the referee who's on the way

    table: Mapped[GameTable] = relationship(back_populates="flags")
    hand: Mapped[Hand | None] = relationship()


class Penalty(Base):
    __tablename__ = "penalties"

    id: Mapped[int] = mapped_column(primary_key=True)
    round_id: Mapped[int] = mapped_column(ForeignKey("rounds.id"), index=True)
    entry_id: Mapped[int] = mapped_column(ForeignKey("entries.id"))
    points: Mapped[int]
    off: Mapped[str]                                                 # raw or match points, or others: in ORAMA 108 the points go to the others at the table
    reason: Mapped[str]
    at: Mapped[datetime] = mapped_column(default=utcnow)
    who: Mapped[str]
    removed_by: Mapped[str] = mapped_column(default="")

    round: Mapped[Round] = relationship(back_populates="penalties")
    entry: Mapped[Entry] = relationship()


# ---- casual play ----------------------------------------------------------------------------------


class CasualGame(Base):
    """One table without a tournament. Anyone can watch it: see watching.py."""
    __tablename__ = "casual_games"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(unique=True)                   # its address
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    club_id: Mapped[int | None] = mapped_column(ForeignKey("clubs.id"), index=True)      # if any: those who run it can end the game
    venue_id: Mapped[int | None] = mapped_column(ForeignKey("venues.id"), index=True)                       # where it's played, if they said so
    night_id: Mapped[int | None] = mapped_column(ForeignKey("game_nights.id"), index=True)                  # the game night that it's part of, if any
    key_id: Mapped[int | None] = mapped_column(ForeignKey("api_keys.id", ondelete="SET NULL"), index=True)  # the key that it was opened with, if any and while that exists
    ruleset: Mapped[str]
    scoring: Mapped[dict] = mapped_column(JSON)                      # the ruleset's options
    length: Mapped[int | None]                                       # hands until it's over, without those that are repeated. None: until it's ended
    endings: Mapped[list] = mapped_column(JSON, default=list)        # which of casual.ENDINGS it's played with
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    ended_at: Mapped[datetime | None]
    version: Mapped[int] = mapped_column(default=0)
    stamp: Mapped[str] = mapped_column(default="")                   # another one after each change
    swaps: Mapped[list] = mapped_column(JSON, default=list)          # when the players changed: `at`, the last `hand` before it, and the new `seats`

    owner: Mapped[User] = relationship()
    club: Mapped[Club | None] = relationship(back_populates="casual_games")
    venue: Mapped[Venue | None] = relationship(back_populates="casual_games")
    night: Mapped[GameNight | None] = relationship(back_populates="games")
    comments: Mapped[list[Comment]] = relationship(cascade="all, delete-orphan")
    reactions: Mapped[list[Reaction]] = relationship(cascade="all, delete-orphan")
    players: Mapped[list[CasualPlayer]] = relationship(back_populates="game", cascade="all, delete-orphan", order_by="CasualPlayer.id")
    all_hands: Mapped[list[CasualHand]] = relationship(back_populates="game", cascade="all, delete-orphan", order_by="CasualHand.id")
    edits: Mapped[list[Edit]] = relationship(back_populates="game", cascade="all, delete-orphan", order_by="Edit.id")

    @property
    def path(self) -> str:
        return f"/play/{self.code}"

    @property
    def hands(self) -> list[CasualHand]:
        return [h for h in self.all_hands if not h.removed]

    @property
    def removed(self) -> list[CasualHand]:
        return [h for h in self.all_hands if h.removed]

    @property
    def handed(self) -> bool:
        """Whether its owner isn't who opened it, or wasn't always."""
        return any(e.what == "handed" for e in self.edits)

    @property
    def lots(self) -> dict | None:
        """If lots were drawn for the seats: `draw` (one of casual.DRAWS) and the names from East to North in `after`."""
        return next((e.data for e in self.edits if e.what == "lots"), None)

    @property
    def states(self) -> list[dict]:
        return deals.states(self.ruleset, [h.result for h in self.hands])

    @property
    def seated(self) -> list[CasualPlayer]:
        """The four at the table, East in the first hand first."""
        return sorted((p for p in self.players if p.seat is not None), key=lambda p: p.seat)


class CasualPlayer(Base):
    """Somebody who plays, or played, in a casual game."""
    __tablename__ = "casual_players"
    __table_args__ = (UniqueConstraint("game_id", "user_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    game_id: Mapped[int] = mapped_column(ForeignKey("casual_games.id"))
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), index=True)          # none: a guest
    name: Mapped[str]
    seat: Mapped[int | None]                                         # 0 to 3. None: they aren't at the table now
    bot: Mapped[bool] = mapped_column(default=False)                 # a computer plays here, as a guest or with an account that was a bot by then. Such games don't count: see watching.with_bots

    game: Mapped[CasualGame] = relationship(back_populates="players")
    user: Mapped[User | None] = relationship()

    @property
    def label(self) -> str:
        return self.user.label if self.user else self.name

    @property
    def written(self) -> str:
        """As it's written in forms."""
        return f"@{self.user.username}" if self.user else self.name


class CasualHand(Base):
    __tablename__ = "casual_hands"
    __table_args__ = (UniqueConstraint("game_id", "client_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    game_id: Mapped[int] = mapped_column(ForeignKey("casual_games.id"))
    client_id: Mapped[str]                                           # as in Hand, like the next columns
    seats: Mapped[list] = mapped_column(JSON)                        # the four players' ids, as they may be others in the next hand
    result: Mapped[dict] = mapped_column(JSON)
    value: Mapped[int]
    changes: Mapped[list] = mapped_column(JSON)
    revision: Mapped[int] = mapped_column(default=1)
    removed: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    history: Mapped[list] = mapped_column(JSON, default=list)        # corrections, each with `at` and what it was before. `gone`: it was removed. `restored`: it was put back

    game: Mapped[CasualGame] = relationship(back_populates="all_hands")

    @property
    def corrections(self) -> list[dict]:
        """Without those that only removed it or put it back."""
        return [c for n, c in enumerate(self.history) if not c.get("gone") and not c.get("restored") and not (self.removed and n == len(self.history) - 1)]

    @property
    def removed_at(self) -> datetime | None:
        return datetime.fromisoformat(self.history[-1]["at"]) if self.removed and self.history else None


class AdminNote(Base):
    """Something that an admin did with their powers, apart from what the change logs of games say. For admins: see admin.py."""
    __tablename__ = "admin_notes"

    id: Mapped[int] = mapped_column(primary_key=True)
    at: Mapped[datetime] = mapped_column(default=utcnow)
    who: Mapped[str]
    what: Mapped[str]                                                # one of admin.WHAT
    about: Mapped[str]                                               # whom or what it was done to
    data: Mapped[dict] = mapped_column(JSON)


class Edit(Base):
    """Something that was changed in a tournament or a casual game, apart from its hands. Everyone can see it: see changelog.py."""
    __tablename__ = "edits"

    id: Mapped[int] = mapped_column(primary_key=True)
    tournament_id: Mapped[int | None] = mapped_column(ForeignKey("tournaments.id"), index=True)
    game_id: Mapped[int | None] = mapped_column(ForeignKey("casual_games.id"), index=True)
    round: Mapped[int | None]                                        # their numbers, if it's about one
    table: Mapped[int | None]
    at: Mapped[datetime] = mapped_column(default=utcnow)
    who: Mapped[str]                                                 # empty: whoever runs the casual game
    what: Mapped[str]                                                # see edit_text in macros.html
    data: Mapped[dict] = mapped_column(JSON)

    tournament: Mapped[Tournament | None] = relationship(back_populates="edits")
    game: Mapped[CasualGame | None] = relationship(back_populates="edits")


def _tournament_of(obj) -> Tournament | None:
    for step in ("hand", "table", "round", "tournament"):
        if isinstance(obj, Tournament):
            return obj
        if step in type(obj).__mapper__.relationships:
            obj = getattr(obj, step)
            if obj is None:
                return None
    return obj if isinstance(obj, Tournament) else None


@event.listens_for(Session, "before_flush")
def _stamp(session: Session, _context, _instances) -> None:
    """Pages that update by themselves ask whether a tournament's stamp is still the same."""
    changed = {_tournament_of(obj) for obj in [*session.new, *session.dirty, *session.deleted] if isinstance(obj, Base)}
    for t in changed - {None}:
        if t not in session.deleted:
            t.stamp = secrets.token_hex(4)


# ---- other servers --------------------------------------------------------------------------------


class RemoteActor(Base):
    """A person or club on another server, that somebody here follows or that follows somebody here. They aren't in the tables of people
    and clubs, so that nothing on this server takes them for somebody with an account."""
    __tablename__ = "remote_actors"

    id: Mapped[int] = mapped_column(primary_key=True)
    ap_id: Mapped[str] = mapped_column(unique=True)
    kind: Mapped[str]                                                # "club", "person" or "other"
    name: Mapped[str]
    domain: Mapped[str] = mapped_column(index=True)
    title: Mapped[str]
    about: Mapped[str] = mapped_column(Text, default="")
    url: Mapped[str]
    inbox: Mapped[str]
    shared_inbox: Mapped[str] = mapped_column(default="")            # one for everybody on that server
    outbox: Mapped[str] = mapped_column(default="")
    public_key_pem: Mapped[str] = mapped_column(Text, default="")
    shares: Mapped[bool] = mapped_column(default=False)              # results, as MahjongNet does
    fetched_at: Mapped[datetime]
    looked_at: Mapped[datetime | None]                               # when what they shared was last fetched

    @property
    def address(self) -> str:
        return f"{'!' if self.kind == 'club' else '@'}{self.name}@{self.domain}"

    @property
    def path(self) -> str:
        return f"/remote/{self.id}"


class SignUp(Base):
    """Somebody here signed up for a tournament on another server: see elsewhere.py."""
    __tablename__ = "sign_ups"
    __table_args__ = (UniqueConstraint("user_id", "ap_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    actor_id: Mapped[int] = mapped_column(ForeignKey("remote_actors.id"), index=True)                      # the club
    ap_id: Mapped[str]                                               # the tournament
    code: Mapped[str] = mapped_column(unique=True)                   # in the id of what was sent
    state: Mapped[str]                                               # one of elsewhere.STATES
    name: Mapped[str]
    date: Mapped[str]
    time: Mapped[str]
    place: Mapped[str]
    finished: Mapped[bool] = mapped_column(default=False)
    rank: Mapped[int | None]
    of: Mapped[int] = mapped_column(default=0)                       # how many played
    round_number: Mapped[int | None]                                 # where they play just now
    table_number: Mapped[int | None]
    reminded_at: Mapped[datetime | None]
    looked_at: Mapped[datetime] = mapped_column(default=utcnow)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)

    user: Mapped[User] = relationship()
    actor: Mapped[RemoteActor] = relationship()

    @property
    def path(self) -> str:
        return f"/elsewhere/{self.id}"


class Partner(Base):
    """Another server whose totals count in a leaderboard together with this one: see partners.py."""
    __tablename__ = "partners"

    domain: Mapped[str] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(default="")
    data: Mapped[dict | None] = mapped_column(JSON(none_as_null=True))
    error: Mapped[str] = mapped_column(default="")
    fetched_at: Mapped[datetime | None]
    asked_at: Mapped[datetime | None]
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class Follow(Base):
    """Somebody here follows one of the three: somebody elsewhere, or a person or club here."""
    __tablename__ = "follows"
    __table_args__ = (UniqueConstraint("follower_id", "actor_id"), UniqueConstraint("follower_id", "user_id"), UniqueConstraint("follower_id", "club_id"))

    id: Mapped[int] = mapped_column(primary_key=True)
    follower_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    actor_id: Mapped[int | None] = mapped_column(ForeignKey("remote_actors.id"), index=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), index=True)
    club_id: Mapped[int | None] = mapped_column(ForeignKey("clubs.id"), index=True)
    code: Mapped[str] = mapped_column(unique=True)                   # in its id
    state: Mapped[str]                                               # "sent", "accepted" or "refused"
    created_at: Mapped[datetime] = mapped_column(default=utcnow)

    actor: Mapped[RemoteActor | None] = relationship()
    user: Mapped[User | None] = relationship(foreign_keys=[user_id])
    club: Mapped[Club | None] = relationship()


class Follower(Base):
    """Somebody elsewhere follows a person or a club here."""
    __tablename__ = "followers"
    __table_args__ = (UniqueConstraint("actor_id", "user_id"), UniqueConstraint("actor_id", "club_id"))

    id: Mapped[int] = mapped_column(primary_key=True)
    actor_id: Mapped[int] = mapped_column(ForeignKey("remote_actors.id"))
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), index=True)
    club_id: Mapped[int | None] = mapped_column(ForeignKey("clubs.id"), index=True)
    code: Mapped[str]                                                # the id of their request
    created_at: Mapped[datetime] = mapped_column(default=utcnow)

    def is_of(self, followee: User | Club) -> bool:
        return (self.user_id if isinstance(followee, User) else self.club_id) == followee.id


class RemoteResult(Base):
    """A finished game or tournament elsewhere, as somebody shared it. If several did, there are several."""
    __tablename__ = "remote_results"

    id: Mapped[int] = mapped_column(primary_key=True)
    ap_id: Mapped[str] = mapped_column(unique=True)
    actor_id: Mapped[int] = mapped_column(ForeignKey("remote_actors.id"), index=True)
    at: Mapped[datetime]
    url: Mapped[str]
    data: Mapped[dict] = mapped_column(JSON)                         # see ap.remote._read

    actor: Mapped[RemoteActor] = relationship()


class Shared(Base):
    """What followers elsewhere were told, to find out what changed since: see ap.outbound.share."""
    __tablename__ = "shared"
    __table_args__ = (UniqueConstraint("user_id", "key"), UniqueConstraint("club_id", "key"))

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    club_id: Mapped[int | None] = mapped_column(ForeignKey("clubs.id"))
    key: Mapped[str]                                                 # see ap.serialize.key, or "actor" for the profile
    digest: Mapped[str]
    stamp: Mapped[str]
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class Delivery(Base):
    """Something that another server has yet to get."""
    __tablename__ = "deliveries"

    id: Mapped[int] = mapped_column(primary_key=True)
    inbox: Mapped[str] = mapped_column(index=True)
    signer: Mapped[str]                                              # the id of a person or club here
    key: Mapped[str] = mapped_column(Text, default="")               # their private one, only if they were deleted
    payload: Mapped[str] = mapped_column(Text)
    attempts: Mapped[int] = mapped_column(default=0)
    error: Mapped[str] = mapped_column(default="")
    failed: Mapped[bool] = mapped_column(default=False)              # it isn't tried any more
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    next_at: Mapped[datetime] = mapped_column(default=utcnow)


class BlockedServer(Base):
    __tablename__ = "blocked_servers"

    domain: Mapped[str] = mapped_column(primary_key=True)            # and those below it
    why: Mapped[str] = mapped_column(default="")
    created_at: Mapped[datetime] = mapped_column(default=utcnow)

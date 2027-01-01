"""Giving a guest's old results to the account that they have by now.

Guests are only known by their names, and two people can have the same one. So whoever does this picks the games. It's for a club's
organizers in the club's games, and in games without a club for whoever opened them. It can be undone, and the account's owner can
always take it out of a game: see casual.leave and tournaments.leave.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date, datetime

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from . import accounts, casual, changelog, clubs, tournaments, zones
from .errors import ServiceError
from .lang import tr
from .models import CasualGame, CasualPlayer, Club, Edit, Entry, Tournament, User


@dataclass(frozen=True)
class Place:
    """A guest in one game. `key`: "g" and a CasualPlayer's id, or "t" and an Entry's."""
    key: str
    who: CasualPlayer | Entry

    @property
    def of(self) -> Tournament | CasualGame:
        return self.who.game if self.casual else self.who.tournament

    @property
    def casual(self) -> bool:
        return isinstance(self.who, CasualPlayer)

    @property
    def day(self) -> date:
        return zones.local(self.of.created_at).date() if self.casual else date.fromisoformat(self.of.date)

    @property
    def others(self) -> list[str]:
        return [p.label for p in self.of.players if p is not self.who] if self.casual else []

    @property
    def twice(self) -> bool:
        """Whether somebody else in the tournament has the same name."""
        return not self.casual and sum(e.user_id is None and e.name.casefold() == self.who.name.casefold() for e in self.of.entries) > 1


@dataclass
class Guest:
    name: str
    places: list[Place] = field(default_factory=list)                # the latest first

    @property
    def games(self) -> int:
        return sum(place.casual for place in self.places)

    @property
    def tournaments(self) -> int:
        return len(self.places) - self.games


@dataclass
class Joined:
    """What was given to an account at some time and still belongs to it."""
    name: str
    user: User
    at: datetime
    keys: list[str] = field(default_factory=list)


def _casual_in(where: Club | User):
    return CasualGame.club_id == where.id if isinstance(where, Club) else CasualGame.club_id.is_(None) & (CasualGame.owner_id == where.id)


def _places(db: Session, where: Club | User) -> list[Place]:
    """Everybody in the games of a club, or of a person's games without one."""
    found = [Place(f"g{p.id}", p) for p in db.scalars(select(CasualPlayer).join(CasualGame).where(_casual_in(where), CasualGame.all_hands.any()))]
    if isinstance(where, Club):
        found += [Place(f"t{e.id}", e) for e in db.scalars(select(Entry).join(Tournament).where(Tournament.club_id == where.id, Entry.kind != "waiting")) if e.tournament.started]
    return sorted(found, key=lambda place: (place.day, place.who.id), reverse=True)


def of(db: Session, where: Club | User) -> list[Guest]:
    found: dict[str, Guest] = {}
    for place in _places(db, where):
        if place.who.user_id is None and getattr(place.who, "actor_id", None) is None and not getattr(place.who, "bot", False):
            found.setdefault(place.who.name.casefold(), Guest(place.who.name)).places.append(place)
    return [guest for _, guest in sorted(found.items())]


def joined(db: Session, where: Club | User) -> list[Joined]:
    """The latest first."""
    query = select(Edit).where(Edit.what == "linked").order_by(Edit.id.desc())
    if isinstance(where, Club):
        query = query.where(Edit.game.has(_casual_in(where)) | Edit.tournament.has(Tournament.club_id == where.id))
    else:
        query = query.where(Edit.game.has(_casual_in(where)))
    owners, found, seen = {place.key: place.who.user for place in _places(db, where)}, {}, set()
    for edit in db.scalars(query):
        key, user = edit.data["key"], owners.get(edit.data["key"])
        if user and user.id == edit.data["user"] and key not in seen:
            found.setdefault((user.id, edit.data["name"].casefold()), Joined(edit.data["name"], user, edit.at)).keys.append(key)
        seen.add(key)
    return list(found.values())


def _signature(where: Club | User, user: User) -> str:
    return clubs.signature(user, where.id == user.id if isinstance(where, User) else clubs.own_role(where, user) == "organizer")


def _start(db: Session, where: Club | User) -> None:
    """Keeps others from writing until this is done. What was read before may be out of date, so it's read again."""
    db.execute(update(CasualGame).where(_casual_in(where)).values(version=CasualGame.version + 1))
    db.expire_all()


def _touch(place: Place) -> None:
    """Pages and statistics find out that something changed. Tournaments do that by themselves."""
    if place.casual:
        place.of.stamp = casual.new_stamp()


def join(db: Session, where: Club | User, by: User, account: str, keys: Sequence[str]) -> tuple[User, int, int]:
    """Whom the results belong to now, how many, and how many couldn't be given to them because they're in those games already."""
    user = accounts.find(db, account.strip())
    if user is None or not account.strip():
        raise ServiceError(tr("There's nobody called {name} on this server.", name=account.strip()[:80] or "?"))
    if user.bot:                                                     # people played these
        raise ServiceError(tr("{name} is a bot. Games that somebody else played can't be given to it.", name=user.label))
    if not keys:
        raise ServiceError(tr("Pick at least one game."))
    done = left = 0
    with tournaments.alone(db):
        _start(db, where)
        who, places = _signature(where, by), {place.key: place for place in _places(db, where)}
        for key in dict.fromkeys(keys):
            place = places.get(key)
            if place is None or place.who.user_id is not None:
                raise ServiceError(tr("These games have changed. Look at them again first."), 409)
            if any(other.user_id == user.id for other in (place.of.players if place.casual else place.of.entries)):
                left += 1
                continue
            place.who.user = user
            place.who.user_id = user.id
            changelog.note(place.of, who, "linked", name=place.who.name, account=user.username, user=user.id, key=key)
            _touch(place)
            done += 1
        db.commit()
    return user, done, left


def separate(db: Session, where: Club | User, by: User, keys: Sequence[str]) -> int:
    """Undoes it. Only what was joined here, not what people signed up for with their accounts. Returns how many there were."""
    with tournaments.alone(db):
        _start(db, where)
        who, places = _signature(where, by), {place.key: place for place in _places(db, where)}
        known = {key: one for one in joined(db, where) for key in one.keys}
        found = [key for key in dict.fromkeys(keys) if key in known]
        for key in found:
            place, one = places[key], known[key]
            if place.casual:
                place.who.name = casual.free_name(place.of, place.who, one.name)
            place.who.user = None
            place.who.user_id = None
            changelog.note(place.of, who, "unlinked", name=one.name, account=one.user.username, user=one.user.id)
            _touch(place)
        db.commit()
    return len(found)

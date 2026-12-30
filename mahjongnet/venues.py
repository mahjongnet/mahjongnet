"""Where people play: cafés, club rooms and the like. Anyone with an account can add one, and everyone can see them.

A person or a club can say in which city they are. What they choose from then starts with what's there."""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import timedelta
from urllib.parse import urlencode

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from . import accounts, admin, clubs, positions, push
from .accounts import clean_line, clean_link, clean_text
from .errors import NotAllowed, ServiceError
from .lang import tr
from .models import Club, GameNight, NightSeries, Tournament, User, Venue, utcnow

LEVELS = ("country", "province", "city")
A_DAY = 10                                                           # that somebody can add
MOST = 1000                                                          # in a list to choose from


@dataclass(frozen=True)
class Group:
    """Those of one city, or with `ours` those of one's own clubs."""
    ours: bool
    town: str
    venues: list[Venue]
    close: bool = False                                              # in the same city as somebody's home, or their club's


# ---- cities ---------------------------------------------------------------------------------------


def towns(db: Session, but: User | Club | Venue | None = None) -> list[list[str]]:
    """Each country, province and city that somebody has written for a venue, a club or themselves, to be suggested. Nobody learns whose they are.
    `but`: without what this one has."""
    found = set()
    for kind in (Venue, Club, User):
        rows = select(kind.country, kind.province, kind.city).where(kind.country != "").distinct()
        found |= {tuple(row) for row in db.execute(rows.where(kind.id != but.id) if isinstance(but, kind) else rows)}
    return [list(town) for town in sorted(found, key=lambda town: [name.casefold() for name in town])]


def _home(db: Session, values: Mapping[str, str], of: User | Club | Venue | None) -> dict[str, str]:
    """Spelled as others have it already, apart from capitals."""
    others = towns(db, of)
    found = {level: clean_line(values.get(level, ""), 60) for level in LEVELS}
    if any(found.values()) and not found["country"]:
        raise ServiceError(tr("Say which country it's in, too."))
    return {level: next((town[n] for town in others if town[n].casefold() == name.casefold()), name) for n, (level, name) in enumerate(found.items())}


def set_home(db: Session, of: User | Club, values: Mapping[str, str]) -> None:
    for level, name in _home(db, values, of).items():
        setattr(of, level, name)
    db.commit()


def _near(venue: Venue, home: User | Club) -> int:
    """1: in the same city, 2: in the same province, 3: in the same country, 4: elsewhere."""
    same = {level: bool(getattr(home, level)) and getattr(home, level).casefold() == getattr(venue, level).casefold() for level in LEVELS}
    return 4 if not same["country"] else 1 if same["city"] else 2 if same["province"] else 3


# ---- venues ---------------------------------------------------------------------------------------


def find(db: Session, number: int | str) -> Venue | None:
    text = str(number)
    return db.get(Venue, int(text)) if re.fullmatch(r"[0-9]{1,15}", text) else None


def search(db: Session, text: str = "") -> Sequence[Venue]:
    """Those whose name, city or address has all of these words."""
    has = [or_(*(func.lower(column).contains(word, autoescape=True) for column in (Venue.name, Venue.city, Venue.province, Venue.address))) for word in clean_line(text, 80).lower().split()]
    return db.scalars(select(Venue).where(*has).order_by(func.lower(Venue.name), Venue.id).limit(MOST)).all()


def nearest(db: Session, user: User | None, club: Club | None = None, text: str = "") -> list[Group]:
    """All of them, city by city, and the closest first. `club`: whose event it is. Its own venues and city count before the user's."""
    mine = [role.club for role in clubs.of_user(db, user)] if user else []
    ours = {club.id} if club else {c.id for c in mine}
    homes = [home for home in (club, user, *mine) if home is not None]
    found: dict[tuple, list[Venue]] = {}
    order: dict[tuple, tuple] = {}
    for venue in search(db, text):
        own = venue.club_id is not None and venue.club_id in ours
        key = ("ours",) if own else tuple(getattr(venue, level).casefold() for level in LEVELS)
        found.setdefault(key, []).append(venue)
        closest = min(((_near(venue, home), n) for n, home in enumerate(homes)), default=(4, 0))
        order[key] = (0, 0) if own else closest if closest[0] < 4 else (4, 0)
    return [Group(key == ("ours",), found[key][0].town, found[key], order[key][0] < 2) for key in sorted(found, key=lambda key: (order[key], key))]


def may_change(venue: Venue, user: User | None) -> bool:
    """Its owner, the organizers of its club, and admins who use their powers."""
    return may_assign(venue, user) or venue.club is not None and clubs.own_role(venue.club, user) == "organizer"


def may_assign(venue: Venue, user: User | None) -> bool:
    """Whether they can make somebody else its owner."""
    return user is not None and (bool(user.powers) or venue.owner_id == user.id)


def clubs_for(db: Session, user: User, venue: Venue | None = None) -> list[Club]:
    """The clubs that somebody can say it belongs to: those that they run, and the one that it has. An admin who uses their powers has them all."""
    if user.powers:
        return list(db.scalars(select(Club).where(Club.local).order_by(func.lower(Club.title))))
    theirs = [role.club for role in clubs.of_user(db, user) if role.role == "organizer"]
    return [*([venue.club] if venue and venue.club and venue.club not in theirs else []), *theirs]


def _position(db: Session, text: str, home: Mapping[str, str]) -> dict[str, float | None]:
    """What the map or a person wrote: see positions.py. `home`: in which city it is, for a short plus code."""
    if not text.strip():
        return {"lat": None, "lon": None}
    known = db.scalar(select(Venue).where(Venue.lat.is_not(None), *(getattr(Venue, level) == home[level] for level in LEVELS)).order_by(Venue.id).limit(1))
    try:
        found = positions.read(text, (known.lat, known.lon) if known else None)
    except positions.NeedsTown:
        raise ServiceError(tr("This plus code is a short one. Tap the place on the map instead, or paste its coordinates.")) from None
    if found is None:
        raise ServiceError(tr("This isn't a position on the map. It looks like this: -2.15470, 117.49530"))
    return {"lat": found[0], "lon": found[1]}


def pins(groups: Sequence[Group]) -> list[dict]:
    """For static/map.js, which starts with those that are `near`, if there are any."""
    return [{"lat": v.lat, "lon": v.lon, "name": v.name, "path": v.path, "near": group.close} for group in groups for v in group.venues if v.lat is not None]


def around(db: Session, home: User | Club | Venue | None) -> list[float] | None:
    """Where the map of a new venue starts, and how close: at the nearest one that has a position."""
    found = [(_near(v, home), v) for v in db.scalars(select(Venue).where(Venue.lat.is_not(None)).order_by(Venue.id))] if home else []
    near, venue = min(found, key=lambda pair: pair[0], default=(4, None))
    return None if near == 4 else [venue.lat, venue.lon, {1: 13, 2: 8, 3: 5}[near]]


def values_of(venue: Venue | None, home: User | Club | None = None) -> dict[str, str]:
    """What the form shows. `home`: where a new one probably is."""
    if venue is None:
        return dict.fromkeys(("name", "address", "hours", "fee", "fee_per", "about", "link", "club", "at"), "") | {"fee_per": "table"} | {level: getattr(home, level, "") for level in LEVELS}
    return {key: getattr(venue, key) for key in ("name", "address", "hours", "fee", "fee_per", "about", "link", *LEVELS)} | {"club": venue.club.name if venue.club else "", "at": "" if venue.lat is None else f"{venue.lat:.5f}, {venue.lon:.5f}"}


def save(db: Session, user: User, venue: Venue | None, values: Mapping[str, str]) -> Venue:
    """A new one if there's no `venue`."""
    if venue is not None and not may_change(venue, user):
        raise NotAllowed(tr("Only the venue's owner and its club's organizers can change it."))
    name, home = clean_line(values.get("name", ""), 80), _home(db, values, venue)
    if not name:
        raise ServiceError(tr("The venue needs a name."))
    if not home["city"] or not home["country"]:
        raise ServiceError(tr("Say which country and city it's in."))
    twin = next((v for v in db.scalars(select(Venue).where(Venue.city == home["city"], Venue.country == home["country"])) if v.name.casefold() == name.casefold() and v is not venue), None)
    if twin:
        raise ServiceError(tr("{name} in {city} is in the list already.", name=twin.name, city=twin.city))
    asked = values.get("club", "")
    club = next((c for c in clubs_for(db, user, venue) if c.name == asked), None)
    if asked and club is None:
        raise ServiceError(tr("You can only choose a club that you run."))
    new = {"name": name, **home, "address": clean_line(values.get("address", ""), 200), **_position(db, values.get("at", ""), home), "hours": clean_text(values.get("hours", ""), 500), "fee": clean_line(values.get("fee", ""), 40), "fee_per": "person" if values.get("fee_per") == "person" else "table", "about": clean_text(values.get("about", "")), "link": clean_link(values.get("link", ""))}
    if venue is None:
        today = db.scalar(select(func.count()).select_from(Venue).where(Venue.created_by_id == user.id, Venue.created_at > utcnow() - timedelta(days=1)))
        if today >= A_DAY and not user.powers:
            raise ServiceError(tr("That's enough new venues for one day. Try again tomorrow."), 429)
        venue = Venue(created_by_id=user.id, owner_id=user.id, club=club, **new)
        db.add(venue)
        db.flush()
    else:
        before = venue.spot
        for key, value in new.items():
            setattr(venue, key, value)
        given, venue.club = club is not venue.club, club
        if venue.spot != before:
            _renamed(db, venue)
        _note(db, user, venue, "venue", given and club is not None and clubs.own_role(club, user) != "organizer")
    db.commit()
    return venue


def assign(db: Session, user: User, venue: Venue, name: str) -> User:
    """Somebody else owns it from now on, and can change what it says."""
    if not may_assign(venue, user):
        raise NotAllowed(tr("Only its owner can do that."))
    person = accounts.find(db, name) if name.strip() else None
    if person is None or person.suspended:
        raise ServiceError(tr("There's no account called {name} on this server.", name=name.strip()[:60] or "@"))
    if person.id != venue.owner_id:
        _note(db, user, venue, "venue-owner")
        venue.owner = person
        db.commit()
        push.tell(db, [person.id], "message", lambda: (venue.name, tr("{name} made you the owner of this venue. You can change what its page says.", name=user.label)), venue.path, but=user.id)
    return person


def _note(db: Session, user: User, venue: Venue, what: str, always: bool = False) -> None:
    """`always`: even if it's their own venue."""
    if user.powers and (always or venue.owner_id != user.id):
        admin.note(db, user, what, venue.name)


def _renamed(db: Session, venue: Venue) -> None:
    """What's still to come there says so. What's over keeps the name of that time."""
    today = (utcnow() - timedelta(days=1)).date().isoformat()
    for kind in (Tournament, GameNight):
        for one in db.scalars(select(kind).where(kind.venue_id == venue.id, kind.date >= today)):
            one.place = venue.spot
    for series in _series_at(db, venue):
        series.details = {**series.details, "place": venue.spot}


def _series_at(db: Session, venue: Venue) -> list[NightSeries]:
    return [series for series in db.scalars(select(NightSeries)) if series.details.get("venue_id") == venue.id]


def delete(db: Session, user: User, venue: Venue) -> None:
    """What was played there stays. Tournaments and game nights still say where they were."""
    if not may_change(venue, user):
        raise NotAllowed(tr("Only the venue's owner and its club's organizers can change it."))
    for series in _series_at(db, venue):
        series.details = {**series.details, "venue_id": None}
    _note(db, user, venue, "deleted-venue")
    db.delete(venue)
    db.commit()


def chosen(db: Session, values: Mapping[str, str]) -> dict:
    """`venue_id` and `place` from the form of an event: a venue's name and city, or what was written."""
    number, written = values.get("venue", ""), clean_line(values.get("place", ""), 120)
    if written:                                                      # what they see counts, also if they had chosen a venue before
        same = [v for v in db.scalars(select(Venue).where(func.instr(written, Venue.name) == 1).order_by(Venue.id)) if v.spot == written]
        venue = next((v for v in same if str(v.id) == number), same[0] if same else None)
        return {"venue_id": venue and venue.id, "place": written}
    if not number:
        return {"venue_id": None, "place": ""}
    venue = one(db, number)
    return {"venue_id": venue.id, "place": venue.spot}


def one(db: Session, number: str) -> Venue:
    venue = find(db, number)
    if venue is None:
        raise ServiceError(tr("This venue isn't in the list any more."))
    return venue


def maps(venue: Venue) -> str:
    """How to get there, or without a position a search. Phones open it in their app, which many people use to find their way."""
    if venue.lat is not None:
        return "https://www.google.com/maps/dir/?" + urlencode({"api": 1, "destination": f"{venue.lat},{venue.lon}"})
    return "https://www.google.com/maps/search/?" + urlencode({"api": 1, "query": ", ".join(filter(None, [venue.name, venue.address, venue.town]))})

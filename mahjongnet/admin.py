"""What the server's admins look after: people and their permissions, and the settings of the whole site.

Everything here needs an admin's powers, which the caller checks. Each change is noted, so that admins can see what others did."""

from __future__ import annotations

import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from . import accounts, clubs
from .accounts import clean_line
from .config import settings
from .errors import ServiceError
from .lang import later, tr
from .models import AdminNote, CasualGame, Club, KeyValue, Role, Tournament, User, utcnow

SWITCHES = ("open_signups", "open_invites", "open_clubs", "federation")
SETTINGS = ("name", "contact", "source_url", *SWITCHES, "clubs_per_day")
FROM_FILE = {key: getattr(settings, key) for key in SETTINGS}        # config.toml's, or the usual ones
PER_PAGE = 50
SHOW = {"": later("Everyone"), "admins": later("Admins"), "founders": later("Can start clubs"), "organizers": later("Organizers"),
        "referees": later("Referees"), "suspended": later("Suspended")}
WHAT = {
    "powers": later("turned on their admin powers"), "settings": later("changed the site's settings"),
    "admin-on": later("made {name} an admin"), "admin-off": later("took {name}'s admin role away"),
    "clubs-on": later("let {name} start clubs"), "clubs-off": later("no longer lets {name} start clubs"),
    "bot-on": later("marked {name} as a bot"), "bot-off": later("no longer marks {name} as a bot"),
    "suspended": later("suspended {name}"), "unsuspended": later("ended the suspension of {name}"),
    "password": later("reset the password of {name}"), "logged-out": later("logged {name} out everywhere"),
    "profile": later("changed the profile of {name}"), "emptied": later("emptied the profile of {name}"),
    "club-added": later("added {name} to a club"), "club-removed": later("removed {name} from a club"), "club-role": later("changed the club role of {name}"),
    "deleted-club": later("deleted the club {name}"), "deleted-tournament": later("deleted the tournament {name}"),
    "blocked-server": later("blocked the server {name}"), "unblocked-server": later("no longer blocks the server {name}"),
    "partner": later("added {name} to the leaderboard with other servers"), "no-partner": later("took {name} off the leaderboard with other servers"),
    "venue": later("changed the venue {name}"), "venue-owner": later("changed who owns the venue {name}"), "deleted-venue": later("deleted the venue {name}"),
    "deleted-game": later("deleted the casual game of {name}"), "backup": later("downloaded a backup of everything"),
}


def note(db: Session, by: User, what: str, about: str = "", **data) -> None:
    """The caller commits."""
    db.add(AdminNote(who=f"@{by.username}", what=what, about=about, data=data))


def notes(db: Session, page: int = 1, most: int = PER_PAGE) -> tuple[Sequence[AdminNote], bool]:
    """The latest first, and whether there are older ones."""
    found = db.scalars(select(AdminNote).order_by(AdminNote.id.desc()).offset((page - 1) * most).limit(most + 1)).all()
    return found[:most], len(found) > most


@dataclass(frozen=True)
class Numbers:
    people: int
    new: int                                                         # in the last 30 days
    active: int                                                      # in the last 7 days
    clubs: int
    tournaments: int
    games: int
    megabytes: float


def numbers(db: Session) -> Numbers:
    def count(of, *where) -> int:
        return db.scalar(select(func.count()).select_from(of).where(*where)) or 0
    size = sum(path.stat().st_size for end in ("", "-wal") if (path := Path(settings.db + end)).exists())
    return Numbers(count(User, User.local), count(User, User.local, User.created_at > utcnow() - timedelta(days=30)),
                   count(User, User.local, User.seen_at > utcnow() - timedelta(days=7)), count(Club, Club.local), count(Tournament), count(CasualGame), size / 1e6)


# ---- people ---------------------------------------------------------------------------------------


def people(db: Session, text: str = "", show: str = "", page: int = 1) -> tuple[Sequence[User], bool]:
    """The newest first, and whether there are more."""
    query = select(User).where(User.local)
    if text := clean_line(text, 80).lstrip("@").lower():
        query = query.where(or_(User.username.contains(text, autoescape=True), func.lower(User.display_name).contains(text, autoescape=True)))
    if show in ("organizers", "referees"):
        query = query.where(User.id.in_(select(Role.user_id).where(Role.role == show[:-1])))
    elif show in SHOW and show:
        query = query.where({"admins": User.is_admin, "founders": User.can_start_clubs, "suspended": User.suspended}[show])
    found = db.scalars(query.order_by(User.id.desc()).offset((page - 1) * PER_PAGE).limit(PER_PAGE + 1)).all()
    return found[:PER_PAGE], len(found) > PER_PAGE


def roles(db: Session, users: Sequence[User]) -> dict[int, list[Role]]:
    """What each of them does in clubs."""
    found: dict[int, list[Role]] = {user.id: [] for user in users}
    for role in db.scalars(select(Role).where(Role.user_id.in_(found)).options(selectinload(Role.club)).order_by(Role.id)):
        found[role.user_id].append(role)
    return found


def set_admin(db: Session, by: User, user: User, on: bool) -> None:
    if user.id == by.id:                                             # so there's always one left
        raise ServiceError(tr("You can't take your own admin role away. Another admin can."))
    if on and user.suspended:
        raise ServiceError(tr("This account is suspended."))
    if on and user.bot:
        raise ServiceError(tr("An admin's account can't be a bot."))
    if user.is_admin != on:
        user.is_admin = on
        note(db, by, "admin-on" if on else "admin-off", user.username)
    db.commit()


def set_bot(db: Session, by: User, user: User, on: bool) -> None:
    """Games that it played stay as they were: see CasualPlayer.bot."""
    if user.bot != on:
        if on:
            clubs.mark_bot(db, user)
        else:
            user.bot = False
        note(db, by, "bot-on" if on else "bot-off", user.username)
    db.commit()


def set_founder(db: Session, by: User, user: User, on: bool) -> None:
    if on:
        clubs.check_no_bot(user)
    if user.can_start_clubs != on:
        user.can_start_clubs = on
        note(db, by, "clubs-on" if on else "clubs-off", user.username)
    db.commit()


def set_club_role(db: Session, by: User, club: Club, name: str, role: str) -> User:
    """Add somebody to any club, change their role there, or with "" remove them."""
    before = {r.user_id: r.role for r in club.roles}
    user = clubs.set_role(db, club, name, role)
    if before.get(user.id, "") != role:
        note(db, by, "club-role" if role and user.id in before else "club-added" if role else "club-removed", f"{user.username} (!{club.name})")
        db.commit()
    return user


def _not_an_admin(user: User) -> None:
    if user.is_admin:
        raise ServiceError(tr("This can't be done to an admin. Take their admin role away first."))


def suspend(db: Session, by: User, user: User, on: bool) -> None:
    """They can't log in, and are logged out everywhere. What they did stays."""
    _not_an_admin(user)
    if user.suspended != on:
        user.suspended = on
        user.session_version += on
        note(db, by, "suspended" if on else "unsuspended", user.username)
    db.commit()


def reset_password(db: Session, by: User, user: User) -> str:
    """The code of a link with which they choose a new one."""
    _not_an_admin(user)
    if user.suspended:
        raise ServiceError(tr("This account is suspended."))
    note(db, by, "password", user.username)
    return accounts.reset_password(db, user)


def log_out(db: Session, by: User, user: User) -> None:
    _not_an_admin(user)
    user.session_version += 1
    note(db, by, "logged-out", user.username)
    db.commit()


# ---- settings -------------------------------------------------------------------------------------


def load(db: Session) -> None:
    """Those that were changed on the admin page count more than config.toml."""
    for kept in db.scalars(select(KeyValue).where(KeyValue.key.startswith("setting:"))):
        if (key := kept.key.partition(":")[2]) in SETTINGS:
            setattr(settings, key, json.loads(kept.value))


def changed(db: Session) -> list[str]:
    """Which settings aren't config.toml's."""
    return [kept.key.partition(":")[2] for kept in db.scalars(select(KeyValue).where(KeyValue.key.startswith("setting:")))]


def _read(values: Mapping[str, str]) -> dict:
    name, contact, source = clean_line(values.get("name", ""), 40), clean_line(values.get("contact", ""), 200), values.get("source_url", "").strip()
    if not name:
        raise ServiceError(tr("The site needs a name."))
    if not re.fullmatch(r"https?://[^\s\"'<>]{3,300}", source):
        raise ServiceError(tr("The source code needs an address that starts with https://. The license asks for it."))
    clubs = values.get("clubs_per_day", "").strip()
    if not re.fullmatch(r"[0-9]{1,3}", clubs):
        raise ServiceError(tr("Clubs per day is a number from 0 to 999."))
    return {"name": name, "contact": contact, "source_url": source, **{key: bool(values.get(key)) for key in SWITCHES}, "clubs_per_day": int(clubs)}


def change_settings(db: Session, by: User, values: Mapping[str, str] | None) -> None:
    """They count right away. None: all of config.toml's again."""
    new = _read(values) if values is not None else FROM_FILE
    if different := {key: [getattr(settings, key), value] for key, value in new.items() if getattr(settings, key) != value}:
        note(db, by, "settings", **different)
    for key, value in new.items():
        kept = db.get(KeyValue, f"setting:{key}")
        if value == FROM_FILE[key]:
            if kept:
                db.delete(kept)
        elif kept:
            kept.value = json.dumps(value)
        else:
            db.add(KeyValue(key=f"setting:{key}", value=json.dumps(value)))
    db.commit()
    for key, value in new.items():
        setattr(settings, key, value)

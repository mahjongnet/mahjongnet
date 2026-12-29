"""Clubs, and who does what in them. A club is what people on other servers follow."""

from __future__ import annotations

from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import accounts, urls
from .accounts import clean_line, clean_text
from .config import settings
from .errors import ServiceError
from .lang import later, tr
from .models import Club, KeyValue, Role, User, utcnow
from .security import generate_keypair

ROLES = {"organizer": later("Organizer"), "referee": later("Referee"), "member": later("Member")}
OFFICIALS = ("organizer", "referee")                                 # members have no say over tournaments


def _texts(title: str, description: str) -> dict:
    title = clean_line(title, 80)
    if not title:
        raise ServiceError(tr("The club needs a name."))
    return {"title": title, "description": clean_text(description)}


def may_start(user: User | None) -> bool:
    return user is not None and (settings.open_clubs or user.is_admin or user.can_start_clubs)


def check_may_start(user: User) -> None:
    if not may_start(user):
        raise ServiceError(tr("On this server, only people whom its admins allow can start a club."), 403)


def create(db: Session, user: User, name: str, title: str, description: str = "") -> Club:
    check_may_start(user)
    texts = _texts(title, description)
    name = accounts.check_name(db, name)
    today = db.scalar(select(func.count()).select_from(Club)
                      .where(Club.created_by_id == user.id, Club.created_at > utcnow() - timedelta(days=1)))
    if today >= settings.clubs_per_day and not user.is_admin:
        raise ServiceError(tr("That's enough new clubs for one day. Try again tomorrow."), 429)
    private, public = generate_keypair()
    club = Club(name=name, domain=settings.domain, local=True, ap_id=urls.club(name), inbox=f"{urls.base()}/ap/c/{name}/inbox",
                private_key_pem=private, public_key_pem=public, created_by_id=user.id, **texts)
    club.roles.append(Role(user=user, role="organizer"))
    db.add(club)
    db.commit()
    return club


def change(db: Session, club: Club, title: str, description: str, members: str = "") -> None:
    """`members`: who can see the list of them, "everyone" or "members". Without it that stays as it is."""
    for key, value in _texts(title, description).items():
        setattr(club, key, value)
    if members in ("everyone", "members"):
        club.members_public = members == "everyone"
    db.commit()


def delete(db: Session, club: Club) -> None:
    """Its name stays taken: to other servers, a new club with the same address would be the old one with the wrong key."""
    from . import following                                          # which needs this file
    if club.tournaments:
        raise ServiceError(tr("A club that has tournaments can't be deleted."))
    following.club_is_gone(db, club)
    db.add(KeyValue(key=f"gone:{club.name}", value=utcnow().isoformat()))
    db.delete(club)
    db.commit()


def find(db: Session, name: str) -> Club | None:
    """A club here, by name or address."""
    name, _, domain = name.strip().lower().lstrip("!").partition("@")
    if domain not in ("", settings.domain):
        return None
    return db.scalar(select(Club).where(Club.local, Club.name == name))


def role(club: Club, user: User | None) -> str:
    """What they may do: one of OFFICIALS, or "", also for members. Admins of the server can do what organizers can while they use their powers."""
    return "organizer" if user is not None and user.powers else own_role(club, user)


def own_role(club: Club, user: User | None) -> str:
    """The same without an admin's powers."""
    return "" if user is None else next((r.role for r in club.roles if r.user_id == user.id and r.role in OFFICIALS), "")


def signature(user: User, theirs: object) -> str:
    """What a history says about who changed something. `theirs`: whether they could do it without an admin's powers."""
    return f"@{user.username}" if theirs else f"@{user.username} (admin)"


def belongs(club: Club, user: User | None) -> bool:
    """Whether they're a member, or more than that."""
    return user is not None and any(r.user_id == user.id for r in club.roles)


def of_user(db: Session, user: User) -> list[Role]:
    """What they are in which clubs."""
    return list(db.scalars(select(Role).join(Club).where(Role.user_id == user.id).order_by(func.lower(Club.title))))


def may_add_to(club: Club, user: User | None) -> bool:
    """Any member can add people who have an account already. invites.may_invite_to is about people who may not have one."""
    return belongs(club, user) or role(club, user) == "organizer"


def add_member(db: Session, club: Club, name: str) -> User:
    """As a member only, and without changing anything for somebody who's in the club already."""
    user = _somebody(db, name)
    if belongs(club, user):
        raise ServiceError(tr("{name} is in the club already.", name=user.label))
    return set_role(db, club, user.username, "member")


def _somebody(db: Session, name: str) -> User:
    user = accounts.find(db, name)
    if user is None:
        raise ServiceError(tr("There's nobody called {name} on this server.", name=name.strip()[:80] or "?"))
    return user


def shows(club: Club, whose: Role, user: User | None) -> bool:
    """Whether `user` can see that somebody has this role. Who runs a club is public; its members are if the club wants that."""
    return whose.role in OFFICIALS or club.members_public or belongs(club, user) or user is not None and user.powers


def set_role(db: Session, club: Club, name: str, kind: str) -> User:
    """Give someone a role, or with "" take it away."""
    if kind and kind not in ROLES:
        raise ServiceError(tr("That can't be done."))
    user = _somebody(db, name)
    has = next((r for r in club.roles if r.user_id == user.id), None)
    others = [r for r in club.roles if r.role == "organizer" and r is not has]
    if has and has.role == "organizer" and kind != "organizer" and not others:
        raise ServiceError(tr("A club needs at least one organizer. Make somebody else one first."))
    if has and kind:
        has.role = kind
    elif has:
        club.roles.remove(has)
    elif kind:
        if user.suspended:
            raise ServiceError(tr("This account is suspended."))
        club.roles.append(Role(user=user, role=kind))
    db.commit()
    return user

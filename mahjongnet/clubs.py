"""Clubs, and who does what in them. A club is what people on other servers follow."""

from __future__ import annotations

from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import accounts, push, ratelimit, urls
from .accounts import clean_line, clean_text
from .config import settings
from .errors import ServiceError
from .lang import later, tr
from .models import Application, Club, Entry, KeyValue, Role, Tournament, User, utcnow
from .security import generate_keypair

ROLES = {"organizer": later("Organizer"), "referee": later("Referee"), "member": later("Member")}
OFFICIALS = ("organizer", "referee")                                 # members have no say over tournaments

WHO = {"members": later("All members"), "officials": later("Organizers and referees"), "organizers": later("Only organizers")}
_WHO = {"members": tuple(ROLES), "officials": OFFICIALS, "organizers": ("organizer",)}
JOINING = {"added": later("Only people who are added or invited"), "apply": later("People can ask to join"), "open": later("Anyone with an account here can join")}


def _texts(title: str, description: str) -> dict:
    title = clean_line(title, 80)
    if not title:
        raise ServiceError(tr("The club needs a name."))
    return {"title": title, "description": clean_text(description)}


def may_start(user: User | None) -> bool:
    return user is not None and not user.bot and (settings.open_clubs or user.is_admin or user.can_start_clubs)


def check_no_bot(user: User) -> None:
    if user.bot:
        raise ServiceError(tr("A bot can't be in a club."))


def mark_bot(db: Session, user: User) -> None:
    """A computer plays with this account. From now on its games don't count, and it's in no clubs. Only an admin can take that back: otherwise people could choose
    afterwards which of their games count. The caller commits."""
    if user.is_admin:
        raise ServiceError(tr("An admin's account can't be a bot."))
    ours = of_user(db, user)
    if needed := [r.club.title for r in ours if r.role == "organizer" and not any(other.role == "organizer" for other in r.club.roles if other is not r)]:
        raise ServiceError(tr("This account is the only organizer of {club}. Make somebody else one first.", club=", ".join(needed)))
    if cup := db.scalar(select(Tournament.name).join(Entry, Entry.tournament_id == Tournament.id).where(Entry.user_id == user.id, Entry.kind != "withdrawn", Tournament.finished_at.is_(None)).limit(1)):
        raise ServiceError(tr("This account is on the list of players of {tournament}, which isn't finished.", tournament=cup))
    for role in ours:
        role.club.roles.remove(role)
    for asked in db.scalars(select(Application).where(Application.user_id == user.id)):
        db.delete(asked)
    user.bot, user.can_start_clubs = True, False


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


def change(db: Session, club: Club, title: str, description: str, members: str = "", talk: str = "") -> None:
    """`members`: who can see the list of them, "everyone" or "members". `talk`: whether people can comment, "yes" or "no". Without them that stays as it is."""
    for key, value in _texts(title, description).items():
        setattr(club, key, value)
    if members in ("everyone", "members"):
        club.members_public = members == "everyone"
    if talk in ("yes", "no"):
        club.talk = talk == "yes"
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


def among(club: Club, user: User | None, who: str) -> bool:
    """Whether they're one of these (of WHO) in the club, without an admin's powers."""
    return user is not None and any(r.user_id == user.id and r.role in _WHO[who] for r in club.roles)


def may_add_to(club: Club, user: User | None) -> bool:
    """Add people who have an account already. invites.may_invite_to is about people who may not have one."""
    return among(club, user, club.adding) or role(club, user) == "organizer"


def may_approve(club: Club, user: User | None) -> bool:
    return among(club, user, club.approving) or role(club, user) == "organizer"


def change_joining(db: Session, club: Club, adding: str, joining: str, approving: str) -> None:
    """Those who asked already can still be answered, whatever it's changed to."""
    if adding not in WHO or joining not in JOINING or approving not in WHO:
        raise ServiceError(tr("That can't be done."))
    club.adding, club.joining, club.approving = adding, joining, approving
    db.commit()


def join(db: Session, club: Club, user: User, text: str = "") -> bool:
    """Join an open club, or ask to. Whether they're in it now."""
    if belongs(club, user):
        return True
    check_no_bot(user)
    if club.joining == "open":
        set_role(db, club, user.username, "member")
        return True
    if club.joining != "apply":
        raise ServiceError(tr("People can't join this club by themselves. Somebody in it can add you."), 403)
    if not application(club, user):
        if wait := ratelimit.applications.wait(user.id):
            raise ServiceError(tr("You've asked many clubs today. Try again in {time}.", time=ratelimit.minutes(wait)), 429)
        ratelimit.applications.count(user.id)
        club.applications.append(Application(user=user, text=clean_text(text, 300)))
        db.commit()
        push.tell(db, [r.user_id for r in club.roles if among(club, r.user, club.approving)], "club", lambda: (club.title, tr("{name} would like to join.", name=user.label)), club.path, tag=f"{club.path}/{user.username}")
    return False


def application(club: Club, user: User | None) -> Application | None:
    return next((a for a in club.applications if user is not None and a.user_id == user.id), None)


def waiting(club: Club) -> list[Application]:
    """Who asked to join and can be answered, the oldest first."""
    return [a for a in club.applications if not a.user.suspended]


def forget(club: Club, user: User) -> None:
    """They got an answer, or don't want to join any more. The caller commits."""
    if asked := application(club, user):
        club.applications.remove(asked)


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
    has, asked = next((r for r in club.roles if r.user_id == user.id), None), False
    others = [r for r in club.roles if r.role == "organizer" and r is not has]
    if has and has.role == "organizer" and kind != "organizer" and not others:
        raise ServiceError(tr("A club needs at least one organizer. Make somebody else one first."))
    if has and kind:
        has.role = kind
    elif has:
        club.roles.remove(has)
    elif kind:
        check_no_bot(user)
        if user.suspended:
            raise ServiceError(tr("This account is suspended."))
        club.roles.append(Role(user=user, role=kind))
        asked = application(club, user) is not None
        forget(club, user)
    db.commit()
    if asked:
        push.tell(db, [user.id], "club", lambda: (club.title, tr("You're a member of the club now.")), club.path)
    return user

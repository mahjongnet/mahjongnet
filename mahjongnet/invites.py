"""Invitations: links that let people make an account on a closed server, and give them something to do there."""

from __future__ import annotations

import secrets
from datetime import timedelta

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from . import clubs, ratelimit
from .config import settings
from .errors import ServiceError
from .lang import later, tr
from .models import Club, Invite, Role, User, utcnow

KINDS = {"player": later("Member"), "referee": later("Referee"), "organizer": later("Organizer")}      # in a club
FOUNDER = "founder"                                                  # from the server's admins: they can start clubs
FRIEND = "friend"                                                    # from anyone with an account: just an account
DAYS = {"1": later("1 day"), "7": later("7 days"), "30": later("30 days")}
MOST_USES = 200
MOST_LINKS = 50                                                      # that work at the same time, for a club
MOST_FRIENDS, MOST_FRIEND_LINKS = 10, 5                              # the same for people who don't run anything


def may_invite_friends(user: User | None) -> bool:
    return user is not None and (settings.open_invites or user.is_admin)


def _may_invite(user: User, club: Club | None, kind: str) -> bool:
    if kind == FRIEND:
        return may_invite_friends(user)
    if club and kind == "player" and may_invite_to(club, user):
        return True
    return clubs.role(club, user) == "organizer" if club else user.is_admin


def may_invite_to(club: Club, user: User | None) -> bool:
    """Invite members, that is."""
    return clubs.role(club, user) == "organizer" or settings.open_invites and clubs.among(club, user, club.adding)


def works(invite: Invite) -> bool:
    """It also stops when whoever made it couldn't make it any more. An admin always could."""
    return invite.used < invite.uses and invite.expires_at > utcnow() and not invite.created_by.suspended and (invite.created_by.is_admin or _may_invite(invite.created_by, invite.club, invite.kind))


def _shown(club: Club | None, by: User | None):
    """Which invitations a page shows: a club's (all, or somebody's own), somebody's own to friends, or else the admins'."""
    which = Invite.club_id == club.id if club else Invite.kind == (FRIEND if by else FOUNDER)
    return which & (Invite.created_by_id == by.id) if by else which


def working(db: Session, club: Club | None, by: User | None = None) -> list[Invite]:
    return [i for i in db.scalars(select(Invite).where(_shown(club, by)).order_by(Invite.id.desc())) if works(i)]


def create(db: Session, user: User, club: Club | None, kind: str, uses: str = "1", days: str = "7") -> Invite:
    if (kind not in KINDS if club else kind not in (FOUNDER, FRIEND)) or days not in DAYS:
        raise ServiceError(tr("That can't be done."))
    if not _may_invite(user, club, kind):
        raise ServiceError(tr("Only the club's organizers can do that.") if club else tr("Only the server's admins can do that."), 403)
    few = kind == FRIEND or club is not None and clubs.role(club, user) != "organizer"
    most, links = (MOST_FRIENDS, MOST_FRIEND_LINKS) if few else (MOST_USES, MOST_LINKS)
    if kind not in ("player", FRIEND):
        uses = "1"                                                   # so that a link that's passed on doesn't give power to many
    if not uses.isascii() or not uses.isdigit() or not 1 <= int(uses[:9]) <= most:
        raise ServiceError(tr("{what}: from {least} to {most}.", what=tr("People who can use it"), least=1, most=most))
    if len(working(db, club, user if few or club else None)) >= links:
        raise ServiceError(tr("There are many invitations already. Withdraw some first."))
    if few:
        if wait := ratelimit.invitations.wait(user.id):
            raise ServiceError(tr("That's many invitations in one day. Try again in {time}.", time=ratelimit.minutes(wait)), 429)
        ratelimit.invitations.count(user.id)
    invite = Invite(code=secrets.token_urlsafe(16), club=club, kind=kind, uses=int(uses), created_by=user, expires_at=utcnow() + timedelta(days=int(days)))
    db.add(invite)
    db.commit()
    return invite


def withdraw(db: Session, club: Club | None, number: int, by: User | None = None) -> None:
    if invite := db.scalar(select(Invite).where(Invite.id == number, _shown(club, by))):
        db.delete(invite)
        db.commit()


def find(db: Session, code: str) -> Invite:
    invite = db.scalar(select(Invite).where(Invite.code == code)) if code else None
    if invite is None or not works(invite):
        raise ServiceError(tr("This invitation doesn't work any more. Ask for a new one."), 404)
    return invite


def news(invite: Invite, user: User) -> bool:
    """Whether it would give someone who has an account anything."""
    if invite.kind in (FOUNDER, FRIEND):
        return invite.kind == FOUNDER and not clubs.may_start(user)
    has = next((r.role for r in invite.club.roles if r.user_id == user.id), "")
    order = ("", "member", "referee", "organizer")
    return order.index(_role(invite)) > order.index(has)


def _role(invite: Invite) -> str:
    return "member" if invite.kind == "player" else invite.kind


def use(db: Session, invite: Invite, user: User) -> None:
    """Gives someone what it's for. The caller commits."""
    clubs.check_no_bot(user)
    taken = db.execute(update(Invite).where(Invite.id == invite.id, Invite.used < Invite.uses).values(used=Invite.used + 1),
                       execution_options={"synchronize_session": False})
    if not taken.rowcount:                                           # somebody else was faster
        db.rollback()
        raise ServiceError(tr("This invitation doesn't work any more. Ask for a new one."), 404)
    if invite.kind == FOUNDER:
        user.can_start_clubs = True
    elif invite.club:
        role = next((r for r in invite.club.roles if r.user_id == user.id), None)
        if role:
            role.role = _role(invite)
        else:
            invite.club.roles.append(Role(user=user, role=_role(invite)))
            clubs.forget(invite.club, user)


def accept(db: Session, invite: Invite, user: User) -> None:
    if news(invite, user):
        use(db, invite, user)
        db.commit()

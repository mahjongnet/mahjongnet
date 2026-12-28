"""Invitations: links that let people make an account on a closed server, and give them something to do there."""

from __future__ import annotations

import secrets
from datetime import timedelta

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from . import clubs
from .errors import ServiceError
from .lang import later, tr
from .models import Club, Invite, Role, User, utcnow

KINDS = {"player": later("Player"), "referee": later("Referee"), "organizer": later("Organizer")}      # in a club
FOUNDER = "founder"                                                  # from the server's admins: they can start clubs
DAYS = {"1": later("1 day"), "7": later("7 days"), "30": later("30 days")}
MOST_USES = 200
MOST_LINKS = 50                                                      # that work at the same time, for a club


def _may_invite(user: User, club: Club | None) -> bool:
    return clubs.role(club, user) == "organizer" if club else user.is_admin


def works(invite: Invite) -> bool:
    """It also stops when whoever made it couldn't make it any more."""
    return invite.used < invite.uses and invite.expires_at > utcnow() and _may_invite(invite.created_by, invite.club)


def working(db: Session, club: Club | None) -> list[Invite]:
    return [i for i in db.scalars(select(Invite).where(Invite.club_id == (club.id if club else None)).order_by(Invite.id.desc())) if works(i)]


def create(db: Session, user: User, club: Club | None, kind: str, uses: str = "1", days: str = "7") -> Invite:
    if not _may_invite(user, club):
        raise ServiceError(tr("Only the club's organizers can do that."), 403)
    if (kind not in KINDS if club else kind != FOUNDER) or days not in DAYS:
        raise ServiceError(tr("That can't be done."))
    if kind != "player":
        uses = "1"                                                   # so that a link that's passed on doesn't give power to many
    if not uses.isascii() or not uses.isdigit() or not 1 <= int(uses[:9]) <= MOST_USES:
        raise ServiceError(tr("{what}: from {least} to {most}.", what=tr("People who can use it"), least=1, most=MOST_USES))
    if len(working(db, club)) >= MOST_LINKS:
        raise ServiceError(tr("There are many invitations already. Withdraw some first."))
    invite = Invite(code=secrets.token_urlsafe(16), club=club, kind=kind, uses=int(uses), created_by=user, expires_at=utcnow() + timedelta(days=int(days)))
    db.add(invite)
    db.commit()
    return invite


def withdraw(db: Session, club: Club | None, number: int) -> None:
    invite = db.get(Invite, number)
    if invite and invite.club_id == (club.id if club else None):
        db.delete(invite)
        db.commit()


def find(db: Session, code: str) -> Invite:
    invite = db.scalar(select(Invite).where(Invite.code == code)) if code else None
    if invite is None or not works(invite):
        raise ServiceError(tr("This invitation doesn't work any more. Ask for a new one."), 404)
    return invite


def news(invite: Invite, user: User) -> bool:
    """Whether it would give someone who has an account anything."""
    if invite.kind == FOUNDER:
        return not clubs.may_start(user)
    has = next((r.role for r in invite.club.roles if r.user_id == user.id), "player")
    return list(KINDS).index(invite.kind) > list(KINDS).index(has)


def use(db: Session, invite: Invite, user: User) -> None:
    """Gives someone what it's for. The caller commits."""
    taken = db.execute(update(Invite).where(Invite.id == invite.id, Invite.used < Invite.uses).values(used=Invite.used + 1),
                       execution_options={"synchronize_session": False})
    if not taken.rowcount:                                           # somebody else was faster
        db.rollback()
        raise ServiceError(tr("This invitation doesn't work any more. Ask for a new one."), 404)
    if invite.kind == FOUNDER:
        user.can_start_clubs = True
    elif invite.kind != "player":
        role = next((r for r in invite.club.roles if r.user_id == user.id), None)
        if role:
            role.role = invite.kind
        else:
            invite.club.roles.append(Role(user=user, role=invite.kind))


def accept(db: Session, invite: Invite, user: User) -> None:
    if news(invite, user):
        use(db, invite, user)
        db.commit()

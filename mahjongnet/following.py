"""Following people and clubs, here or on other servers, to see what they finished in one list. And which servers are blocked."""

from __future__ import annotations

import secrets
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from . import admin, watching
from .accounts import clean_line
from .ap import net, outbound, remote
from .config import settings
from .errors import ServiceError
from .lang import tr
from .models import BlockedServer, Club, Delivery, Follow, Follower, Partner, RemoteActor, RemoteResult, Shared, User

Followee = User | Club | RemoteActor
MOST, PER_PAGE = 500, 30


def _column(whom: Followee):
    return Follow.user_id if isinstance(whom, User) else Follow.club_id if isinstance(whom, Club) else Follow.actor_id


def of(db: Session, user: User) -> Sequence[Follow]:
    """Whom somebody follows, the latest first."""
    return db.scalars(select(Follow).where(Follow.follower_id == user.id).order_by(Follow.id.desc())).all()


def find(db: Session, user: User | None, whom: Followee) -> Follow | None:
    return db.scalar(select(Follow).where(Follow.follower_id == user.id, _column(whom) == whom.id)) if user else None


def count(db: Session, whom: User | Club) -> int:
    """How many follow them, from here and elsewhere."""
    there = Follower.user_id if isinstance(whom, User) else Follower.club_id
    return (db.scalar(select(func.count()).select_from(Follow).where(_column(whom) == whom.id)) or 0) + (db.scalar(select(func.count()).select_from(Follower).where(there == whom.id)) or 0)


def count_followed(db: Session, user: User) -> int:
    """How many people and clubs somebody follows."""
    return db.scalar(select(func.count()).select_from(Follow).where(Follow.follower_id == user.id, Follow.state != "refused")) or 0


@dataclass(frozen=True)
class Numbers:
    """What a profile says to whoever looks at it. None: they hide it from others."""
    following: int | None
    followers: int | None


def numbers(db: Session, person: User, viewer: User | None) -> Numbers:
    own = viewer is not None and viewer.id == person.id
    return Numbers(count_followed(db, person) if own or not person.hide_following else None, count(db, person) if own or not person.hide_followers else None)


def followers(db: Session, user: User) -> list[User | RemoteActor]:
    """Who follows somebody, the latest first. Only for themselves."""
    here = db.execute(select(User, Follow.created_at).join(Follow, Follow.follower_id == User.id).where(Follow.user_id == user.id)).all()
    there = db.execute(select(RemoteActor, Follower.created_at).join(Follower, Follower.actor_id == RemoteActor.id).where(Follower.user_id == user.id)).all()
    return [who for who, _ in sorted([*here, *there], key=lambda row: row[1], reverse=True)]


def follow(db: Session, user: User, whom: Followee) -> None:
    known = find(db, user, whom)
    if known and known.state != "refused":
        return
    if isinstance(whom, User) and (whom.id == user.id or not whom.can_be_followed):
        raise ServiceError(tr("{name} can't be followed.", name=whom.label), 403)
    if isinstance(whom, RemoteActor):
        check_on()
        if not whom.shares:
            raise ServiceError(tr("{name} isn't on a MahjongNet server, or on an older one, so there would be nothing to see here.", name=whom.title))
    if known:
        db.delete(known)
        db.flush()
    elif len(of(db, user)) >= MOST:
        raise ServiceError(tr("You can follow {n} people and clubs at most.", n=MOST))
    key = _column(whom).key
    new = Follow(follower_id=user.id, code=secrets.token_urlsafe(16), state="sent" if isinstance(whom, RemoteActor) else "accepted", **{key: whom.id})
    db.add(new)
    if isinstance(whom, RemoteActor):
        outbound.follow(db, user, new, whom)
    db.commit()
    outbound.wake()


def unfollow(db: Session, user: User, whom: Followee) -> None:
    if known := find(db, user, whom):
        if isinstance(whom, RemoteActor) and known.state != "refused":
            outbound.unfollow(db, user, known, whom)
        db.delete(known)
        db.flush()
        if isinstance(whom, RemoteActor) and not db.scalar(select(Follow.id).where(Follow.actor_id == whom.id).limit(1)):
            db.execute(delete(RemoteResult).where(RemoteResult.actor_id == whom.id))
            whom.looked_at = None
        db.commit()
        outbound.wake()


def remove_follower(db: Session, user: User, who: User | RemoteActor) -> None:
    """Somebody no longer follows `user`, who decided that. They can start again."""
    if isinstance(who, User):
        db.execute(delete(Follow).where(Follow.follower_id == who.id, Follow.user_id == user.id))
    elif row := db.scalar(select(Follower).where(Follower.actor_id == who.id, Follower.user_id == user.id)):
        outbound.end_follow(db, user, row, who)
    db.commit()
    outbound.wake()


def set_followable(db: Session, user: User, on: bool) -> None:
    if on != user.followable:
        user.followable = on
        if not on:
            outbound.withdraw(db, user)
            db.execute(delete(Follow).where(Follow.user_id == user.id))
        db.commit()
        outbound.wake()


def hide_numbers(db: Session, user: User, following: bool, followers: bool) -> None:
    user.hide_following, user.hide_followers = following, followers
    db.commit()


def club_is_gone(db: Session, club: Club) -> None:
    """Before it's deleted. The caller commits."""
    outbound.club_is_gone(db, club)
    for kind in (Follow, Follower, Shared):
        db.execute(delete(kind).where(kind.club_id == club.id))


def look_up(db: Session, text: str) -> RemoteActor:
    """Somebody on another server."""
    check_on()
    try:
        return remote.find(db, text)
    except net.NetError as e:
        db.rollback()
        if e.gone or not e.final:
            raise ServiceError(tr("Nobody was found at this address. Check how it's written, or try again later."), 404) from None
        raise ServiceError(tr("This address can't be used: it isn't on another MahjongNet server, or that server is blocked here."), 400) from None


def check_on() -> None:
    if not settings.federates:
        raise ServiceError(tr("This server doesn't connect with others."), 403)


# ---- what they finished ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Elsewhere:
    """A result from another server. `by`: who shared it."""
    at: datetime
    url: str
    data: dict
    by: list[RemoteActor]


def _together(found: Sequence[RemoteResult]) -> list[Elsewhere]:
    """A game that several of them shared is shown once."""
    games: dict[str, Elsewhere] = {}
    for r in found:
        if r.url in games:
            games[r.url].by.append(r.actor)
        else:
            games[r.url] = Elsewhere(r.at, r.url, r.data, [r.actor])
    return list(games.values())


def shared_by(db: Session, actor: RemoteActor) -> list[Elsewhere]:
    return _together(db.scalars(select(RemoteResult).where(RemoteResult.actor_id == actor.id).order_by(RemoteResult.at.desc()).limit(PER_PAGE)).all())


def feed(db: Session, user: User, page: int = 1) -> tuple[list[watching.Record | Elsewhere], bool]:
    """The latest first, and whether there are more."""
    follows, most = of(db, user), page * PER_PAGE + 1
    actors = [f.actor_id for f in follows if f.actor_id and f.state == "accepted"]
    there = _together(db.scalars(select(RemoteResult).where(RemoteResult.actor_id.in_(actors)).order_by(RemoteResult.at.desc()).limit(most * 4)).all()) if actors else []
    here = {}
    for f in follows:
        if whom := f.club or f.user:
            here |= {(type(thing), thing.id): (thing, at) for thing, at in watching.finished(db, whom, most)}
    # Only those on the page are worked out.
    found = sorted([*there, *here.values()], key=lambda one: one.at if isinstance(one, Elsewhere) else one[1], reverse=True)
    shown = found[(page - 1) * PER_PAGE:page * PER_PAGE]
    return [one if isinstance(one, Elsewhere) else watching.record(*one) for one in shown], len(found) > page * PER_PAGE


# ---- servers --------------------------------------------------------------------------------------


@dataclass
class Server:
    domain: str
    following: int = 0                                               # of theirs, by people here
    followers: int = 0                                               # of people and clubs here
    waiting: int = 0
    error: str = ""


def servers(db: Session) -> list[Server]:
    """All that this one has to do with."""
    found: dict[str, Server] = {}
    for column, kind in (("following", Follow), ("followers", Follower)):
        for domain, n in db.execute(select(RemoteActor.domain, func.count()).join(kind, kind.actor_id == RemoteActor.id).group_by(RemoteActor.domain)):
            setattr(found.setdefault(domain, Server(domain)), column, n)
    for inbox, failed, error, n in db.execute(select(Delivery.inbox, Delivery.failed, func.max(Delivery.error), func.count()).group_by(Delivery.inbox, Delivery.failed)):
        server = found.setdefault(net.host_of(inbox), Server(net.host_of(inbox)))
        server.waiting, server.error = server.waiting + (0 if failed else n), server.error or error
    return sorted(found.values(), key=lambda s: s.domain)


def blocked(db: Session) -> Sequence[BlockedServer]:
    return db.scalars(select(BlockedServer).order_by(BlockedServer.domain)).all()


def block(db: Session, by: User, text: str, why: str, on: bool) -> None:
    """Nothing is sent to it or taken from it any more, and what came from it is deleted."""
    text = text.strip().lower().lstrip("@!").rpartition("@")[2]
    domain = net.host_of(text if "://" in text else f"https://{text}").partition(":")[0]
    if "." not in domain:
        raise ServiceError(tr("Write the server's address, such as mahjong.example.com."))
    if domain == settings.domain.partition(":")[0] and not settings.allow_private:
        raise ServiceError(tr("That's this server."))
    known = db.get(BlockedServer, domain)
    if on and not known:
        db.add(BlockedServer(domain=domain, why=clean_line(why, 200)))
        db.flush()
        remote.forget(db, [n for n, host in db.execute(select(RemoteActor.id, RemoteActor.domain)) if remote.blocked(db, host)])
        for partner in db.scalars(select(Partner)):
            if remote.blocked(db, partner.domain):
                db.delete(partner)
        for d in db.scalars(select(Delivery)):
            if remote.blocked(db, net.host_of(d.inbox)):
                db.delete(d)
        admin.note(db, by, "blocked-server", domain)
    elif known and not on:
        db.delete(known)
        admin.note(db, by, "unblocked-server", domain)
    db.commit()

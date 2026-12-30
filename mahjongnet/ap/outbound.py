"""Putting what others should know into the queue, which worker.py sends."""

from __future__ import annotations

import hashlib
import json
import secrets
from collections.abc import Iterable
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import casual, urls, watching
from ..models import CasualGame, Club, Delivery, Follow, Follower, RemoteActor, Shared, SignUp, Tournament, User, utcnow
from . import PUBLIC, serialize

Followee = User | Club
WATCHED = timedelta(days=60)                                         # for how long corrections are sent


def wake() -> None:
    from .worker import worker
    worker.wake()


def which(followee: Followee) -> dict[str, int]:
    """For the rows that belong either to a person or to a club."""
    return {"user_id" if isinstance(followee, User) else "club_id": followee.id}


def send(db: Session, sender: Followee, inboxes: Iterable[str], activity: dict, key: str = "") -> None:
    """The caller commits, and wakes the worker. `key`: the sender's private one, if they won't be here any more by then."""
    text = json.dumps(serialize.with_context(activity), ensure_ascii=False)
    db.add_all([Delivery(inbox=inbox, signer=sender.ap_id, key=key, payload=text) for inbox in sorted(set(inboxes))])


def _new_id() -> str:
    return f"{urls.base()}/ap/activities/{secrets.token_urlsafe(16)}"


def answer(db: Session, followee: Followee, kind: str, request: dict, to: RemoteActor, **more) -> None:
    send(db, followee, [to.inbox], {"id": _new_id(), "type": kind, "actor": followee.ap_id, "to": [to.ap_id], "object": request, **more})


def _follow(user: User, follow: Follow, to: RemoteActor) -> dict:
    return {"id": f"{urls.base()}/ap/follows/{follow.code}", "type": "Follow", "actor": user.ap_id, "object": to.ap_id, "to": [to.ap_id]}


def follow(db: Session, user: User, follow: Follow, to: RemoteActor) -> None:
    send(db, user, [to.inbox], _follow(user, follow, to))


def unfollow(db: Session, user: User, follow: Follow, to: RemoteActor) -> None:
    send(db, user, [to.inbox], {"id": _new_id(), "type": "Undo", "actor": user.ap_id, "to": [to.ap_id], "object": _follow(user, follow, to)})


def _join(user: User, row: SignUp, to: RemoteActor) -> dict:
    return {"id": f"{urls.base()}/ap/joins/{row.code}", "type": "Join", "actor": user.ap_id, "object": row.ap_id, "to": [to.ap_id]}


def join(db: Session, user: User, row: SignUp, to: RemoteActor) -> None:
    """To a tournament's club."""
    send(db, user, [to.inbox], _join(user, row, to))


def leave(db: Session, user: User, row: SignUp, to: RemoteActor) -> None:
    send(db, user, [to.inbox], {"id": _new_id(), "type": "Leave", "actor": user.ap_id, "object": row.ap_id, "to": [to.ap_id]})


# ---- to everyone who follows ----------------------------------------------------------------------


def inboxes(db: Session, followee: Followee) -> list[str]:
    """Each server once, if it lets us."""
    rows = db.scalars(select(RemoteActor).join(Follower, Follower.actor_id == RemoteActor.id).where(
        Follower.user_id == followee.id if isinstance(followee, User) else Follower.club_id == followee.id))
    return sorted({actor.shared_inbox or actor.inbox for actor in rows})


def _tell(db: Session, followee: Followee, kind: str, what: dict | str, to: list[str], key: str = "") -> None:
    more = {"published": serialize.time(utcnow())} if kind == "Update" else {}
    send(db, followee, to, {"id": _new_id(), "type": kind, "actor": followee.ap_id, "to": [PUBLIC], "cc": [serialize.followers(followee)], **more, "object": what}, key)


def _digest(what: dict) -> str:
    return hashlib.sha256(json.dumps(what, sort_keys=True).encode()).hexdigest()


def _thing(db: Session, key: str) -> Tournament | CasualGame | None:
    return db.get(Tournament, int(key[1:])) if key[0] == "t" else casual.find(db, key[1:])


def _is_theirs(followee: Followee, thing: Tournament | CasualGame) -> bool:
    if isinstance(followee, Club):
        return thing.club_id == followee.id
    return any(p.user_id == followee.id for p in (thing.entries if isinstance(thing, Tournament) else thing.players))


def share(db: Session, settle: timedelta, everything: bool) -> None:
    """Tell followers what's over since the last time, and what was corrected or deleted.

    This compares instead of being called wherever something changes, so nothing can be forgotten. `settle`: what was over only this long
    may still be opened again. `everything`: also look for changes that a game's stamp doesn't show, such as somebody's new name.
    """
    for kind, column in ((User, Follower.user_id), (Club, Follower.club_id)):
        for followee in db.scalars(select(kind).where(kind.id.in_(select(column)))).all():
            if not isinstance(followee, User) or followee.can_be_followed:
                _share(db, followee, settle, everything)
                db.commit()


def _share(db: Session, followee: Followee, settle: timedelta, everything: bool) -> None:
    to, now = inboxes(db, followee), utcnow()
    mine = Shared.user_id == followee.id if isinstance(followee, User) else Shared.club_id == followee.id
    shared = {row.key: row for row in db.scalars(select(Shared).where(mine))}
    actor = _digest(serialize.actor(followee))
    if "actor" not in shared:
        db.add(Shared(key="actor", digest=actor, stamp="", **which(followee)))
    elif shared["actor"].digest != actor:
        shared["actor"].digest = actor
        _tell(db, followee, "Update", serialize.actor(followee), to)

    first = db.scalar(select(Follower.created_at).where(Follower.user_id == followee.id if isinstance(followee, User) else Follower.club_id == followee.id).order_by(Follower.created_at).limit(1)) or now
    found: dict[str, tuple[Tournament | CasualGame, datetime]] = {}
    for thing, at in watching.finished(db, followee, since=now - WATCHED):
        found[serialize.key(thing)] = thing, at
    for key, (thing, at) in found.items():
        row = shared.get(key)
        if row is None and not first < at < now - settle or row and row.stamp == thing.stamp and not everything:
            continue
        note = serialize.result(thing, followee, at)
        if row is None:
            db.add(Shared(key=key, digest=_digest(note), stamp=thing.stamp, **which(followee)))
            send(db, followee, to, serialize.created(note))
        else:
            if row.digest != _digest(note):
                _tell(db, followee, "Update", note | {"updated": serialize.time(now)}, to)
            row.digest, row.stamp = _digest(note), thing.stamp
    for key, row in shared.items():
        if key != "actor" and key not in found and row.created_at > now - WATCHED and ((thing := _thing(db, key)) is None or not _is_theirs(followee, thing)):
            _take_back(db, followee, key, to)
            db.delete(row)


def _take_back(db: Session, followee: Followee, key: str, to: list[str]) -> None:
    _tell(db, followee, "Delete", {"id": serialize.result_id(key, followee), "type": "Tombstone"}, to)


def withdraw(db: Session, user: User) -> None:
    """They don't want to be followed any more: take back what was shared, and tell those who did. The caller commits."""
    to = inboxes(db, user)
    for row in db.scalars(select(Shared).where(Shared.user_id == user.id)):
        if row.key != "actor":
            _take_back(db, user, row.key, to)
        db.delete(row)
    for row, actor in db.execute(select(Follower, RemoteActor).join(RemoteActor, Follower.actor_id == RemoteActor.id).where(Follower.user_id == user.id)).all():
        end_follow(db, user, row, actor)


def end_follow(db: Session, user: User, row: Follower, actor: RemoteActor) -> None:
    """Their server is told as if the request had been refused. The caller commits."""
    answer(db, user, "Reject", {"id": row.code, "type": "Follow", "actor": actor.ap_id, "object": user.ap_id}, actor)
    db.delete(row)


def club_is_gone(db: Session, club: Club) -> None:
    """Before it's deleted. The caller commits."""
    _tell(db, club, "Delete", club.ap_id, inboxes(db, club), club.private_key_pem or "")

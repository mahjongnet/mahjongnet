"""What other servers send. By the time it's here, it's certain that `sender` sent it."""

from __future__ import annotations

import json
from collections.abc import Mapping

from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import elsewhere, tournaments, urls
from ..config import settings
from ..errors import ServiceError
from ..models import Club, Follow, Follower, RemoteActor, SignUp, Tournament, User
from . import id_of, outbound, remote
from .net import NetError, host_of
from .signatures import SignatureError, verify

KINDS = ("Follow", "Undo", "Join", "Leave", "Accept", "Reject", "Create", "Update", "Delete")


class Refused(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


def receive(db: Session, target: str, headers: Mapping[str, str], body: bytes) -> None:
    """`target`: the path that it was sent to."""
    try:
        activity = json.loads(body)
    except (ValueError, RecursionError):
        activity = None
    sender_id = id_of(activity.get("actor")) if isinstance(activity, dict) else ""
    host = host_of(sender_id)
    if not host or remote.is_here(sender_id):
        raise Refused(400, "This isn't an activity from another server")
    if remote.blocked(db, host):
        raise Refused(403, "Your server is blocked here")
    kind = activity.get("type")
    if kind not in KINDS or kind == "Delete" and remote.known(db, sender_id) is None:            # Mastodon tells everyone about each deleted account
        return
    try:
        verify("POST", target, headers, body, settings.domain, lambda key, again: remote.key_of(db, sender_id, key, again))
    except SignatureError as e:
        raise Refused(401, f"Not accepted: {e}") from None
    except NetError as e:
        raise Refused(401, f"Your key can't be fetched: {e}") from None
    sender = remote.known(db, sender_id)
    if sender is None:
        raise Refused(401, "Not accepted")
    handle(db, activity, sender)
    db.commit()
    outbound.wake()


def handle(db: Session, activity: dict, sender: RemoteActor) -> None:
    kind, what = activity["type"], activity.get("object")
    if kind == "Follow":
        _on_follow(db, activity, sender)
    elif kind in ("Join", "Leave"):
        _on_join(db, activity, sender)
    elif kind == "Undo":
        code = id_of(what)
        followee = _here(db, id_of(what.get("object"))) if isinstance(what, dict) and what.get("type") == "Follow" else None
        for row in db.scalars(select(Follower).where(Follower.actor_id == sender.id)):
            if code and row.code == code or followee and row.is_of(followee):
                db.delete(row)
    elif kind in ("Accept", "Reject"):
        code = id_of(what).rpartition("/")[2]
        follow = db.scalar(select(Follow).where(Follow.code == code, Follow.actor_id == sender.id)) if code else None
        if follow:
            follow.state = "accepted" if kind == "Accept" else "refused"
            if kind == "Accept":
                sender.looked_at = None                              # so that the worker looks what they shared before
        elif code and (row := db.scalar(select(SignUp).where(SignUp.code == code, SignUp.actor_id == sender.id))):
            elsewhere.answered(db, row, kind == "Accept", activity.get("mahjongState"))
    elif kind == "Delete":
        if id_of(what) == sender.ap_id:
            remote.forget(db, [sender.id])
        else:
            remote.remove(db, sender, id_of(what))
    elif isinstance(what, dict):                                     # Create or Update
        if id_of(what) == sender.ap_id:
            if kind == "Update":
                remote.store(db, what)
        elif db.scalar(select(Follow.id).where(Follow.actor_id == sender.id, Follow.state == "accepted").limit(1)):
            remote.keep(db, sender, what)


def _here(db: Session, ap_id: str) -> User | Club | None:
    if not ap_id:
        return None
    return db.scalar(select(User).where(User.local, User.ap_id == ap_id)) or db.scalar(select(Club).where(Club.local, Club.ap_id == ap_id))


def _on_follow(db: Session, activity: dict, sender: RemoteActor) -> None:
    code, followee = id_of(activity), _here(db, id_of(activity.get("object")))
    if followee is None or host_of(code) != sender.domain:
        raise Refused(404, "There's nobody at this address")
    request = {"id": code, "type": "Follow", "actor": sender.ap_id, "object": followee.ap_id}
    if isinstance(followee, User) and not followee.can_be_followed:
        return outbound.answer(db, followee, "Reject", request, sender)
    row = next((row for row in db.scalars(select(Follower).where(Follower.actor_id == sender.id)) if row.is_of(followee)), None)
    if row is None:
        row = Follower(actor_id=sender.id, **outbound.which(followee))
        db.add(row)
    row.code = code
    outbound.answer(db, followee, "Accept", request, sender)


def _on_join(db: Session, activity: dict, sender: RemoteActor) -> None:
    """Somebody from another server signs up for a tournament here, or can't come after all."""
    code, what = id_of(activity), id_of(activity.get("object"))
    number = what.removeprefix(urls.tournament(0)[:-1])
    t = db.get(Tournament, int(number)) if what != number and number.isascii() and number.isdigit() and len(number) < 16 else None
    if t is None or host_of(code) != sender.domain or sender.kind != "person":
        raise Refused(404, "There's no such tournament at this address")
    if activity["type"] == "Leave":
        return tournaments.cancel_from(db, t, sender)
    request = {"id": code, "type": "Join", "actor": sender.ap_id, "object": t.ap_id}
    try:
        entry = tournaments.sign_up_from(db, t, sender)
    except ServiceError:
        return outbound.answer(db, t.club, "Reject", request, sender)
    outbound.answer(db, t.club, "Accept", request, sender, mahjongState="waiting" if entry.kind == "waiting" else "player")

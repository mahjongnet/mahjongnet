"""What happens in the background: sending the queue, sharing new results, and looking after what's kept from others."""

from __future__ import annotations

import json
import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

from sqlalchemy import delete, func, select, update

from ..config import settings
from ..db import SessionLocal
from ..models import Club, Delivery, Entry, Follow, Follower, RemoteActor, RemoteResult, SignUp, User, utcnow
from . import CONTENT_TYPE, net, outbound, remote
from .net import NetError
from .signatures import sign

log = logging.getLogger("uvicorn.error")
GIVE_UP, LONGEST_WAIT = timedelta(days=7), 12 * 3600
SETTLE = timedelta(minutes=2)
LOOK_AGAIN = timedelta(days=1)                                       # what was sent while this server was down for long is found then
KEPT_UNUSED = timedelta(days=7)


def _key(db, d: Delivery) -> str:
    if d.key:
        return d.key
    for kind in (User, Club):
        if key := db.scalar(select(kind.private_key_pem).where(kind.local, kind.ap_id == d.signer)):
            return key
    return ""


def _send(number: int) -> bool:
    """Whether the next one for this server can go."""
    with SessionLocal() as db:
        d = db.get(Delivery, number)
        if d is None or d.failed:
            return True
        inbox, body, signer, key = d.inbox, d.payload.encode(), d.signer, _key(db, d)
        stopped = not key or remote.blocked(db, net.host_of(inbox))
        db.rollback()                                                # nobody waits for us while we wait
        error, final = "", False
        if stopped:
            error, final = "it can't be sent any more", True
        else:
            try:
                status = net.request("POST", inbox, sign("POST", inbox, f"{signer}#main-key", key, body) | {"Content-Type": CONTENT_TYPE, "Accept": CONTENT_TYPE}, body).status
                if status >= 300:
                    error, final = f"HTTP {status}", status < 500 and status not in (401, 408, 409, 429)
            except NetError as e:
                error, final = str(e), e.final
        d = db.get(Delivery, number)
        if d is None:                                                # the server was blocked meanwhile
            return True
        if not error:
            db.delete(d)
        elif final or utcnow() - d.created_at > GIVE_UP:
            d.failed, d.error = True, error[:300]
            _tell_follower(db, d)
            log.info("Gave up sending to %s: %s", inbox, error)
        else:
            d.attempts, d.error = d.attempts + 1, error[:300]
            wait = min((1 if settings.allow_private else 60) * 2 ** min(d.attempts - 1, 20), LONGEST_WAIT)
            db.flush()                                               # later ones wait too, so that they arrive in order
            db.execute(update(Delivery).where(Delivery.inbox == inbox, Delivery.failed.is_(False)).values(next_at=utcnow() + timedelta(seconds=wait)))
        db.commit()
        return not error or final


def _tell_follower(db, d: Delivery) -> None:
    activity = json.loads(d.payload)
    if activity["type"] == "Follow":
        db.execute(update(Follow).where(Follow.code == activity["id"].rpartition("/")[2], Follow.state == "sent").values(state="refused"))
    elif activity["type"] == "Join":
        db.execute(update(SignUp).where(SignUp.code == activity["id"].rpartition("/")[2], SignUp.state == "sent").values(state="refused"))


def _send_in_order(numbers: list[int]) -> None:
    for number in numbers:
        if not _send(number):
            return


def deliver() -> int:
    """All that's due, each server's in order."""
    with SessionLocal() as db:
        due = db.execute(select(Delivery.id, Delivery.inbox).where(Delivery.failed.is_(False), Delivery.next_at <= utcnow()).order_by(Delivery.id).limit(500)).all()
    waiting: dict[str, list[int]] = {}
    for number, inbox in due:
        waiting.setdefault(inbox, []).append(number)
    if waiting:
        with ThreadPoolExecutor(min(8, len(waiting)), "mahjongnet-send") as pool:
            list(pool.map(_send_in_order, waiting.values()))
    return len(due)


def look(most: int = 10) -> None:
    """At those that people here follow."""
    with SessionLocal() as db:
        due = db.scalars(select(RemoteActor.id).where(RemoteActor.id.in_(select(Follow.actor_id).where(Follow.state == "accepted")),
                                                      RemoteActor.looked_at.is_(None) | (RemoteActor.looked_at < utcnow() - LOOK_AGAIN)).order_by(RemoteActor.looked_at).limit(most)).all()
        for number in due:
            actor = db.get_one(RemoteActor, number)
            try:
                remote.look(db, actor)
            except NetError as e:
                db.rollback()
                log.info("Couldn't look at %s: %s", actor.ap_id, e)
                db.execute(update(RemoteActor).where(RemoteActor.id == number).values(looked_at=utcnow() - LOOK_AGAIN + timedelta(hours=1)))
                db.commit()


def tidy() -> None:
    with SessionLocal() as db:
        db.execute(delete(Delivery).where(Delivery.failed, Delivery.created_at < utcnow() - timedelta(days=14)))
        used = select(Follow.actor_id).where(Follow.actor_id.is_not(None)).union(select(Follower.actor_id), select(Entry.actor_id).where(Entry.actor_id.is_not(None)), select(SignUp.actor_id))
        remote.forget(db, list(db.scalars(select(RemoteActor.id).where(RemoteActor.id.not_in(used), RemoteActor.fetched_at < utcnow() - KEPT_UNUSED))))
        for actor in db.scalars(select(RemoteResult.actor_id).group_by(RemoteResult.actor_id).having(func.count() > remote.MOST_KEPT)).all():
            kept = select(RemoteResult.id).where(RemoteResult.actor_id == actor).order_by(RemoteResult.at.desc()).limit(remote.MOST_KEPT)
            db.execute(delete(RemoteResult).where(RemoteResult.actor_id == actor, RemoteResult.id.not_in(kept)))
        db.commit()


class Worker:
    def __init__(self) -> None:
        self._stopping, self._wake, self._thread = threading.Event(), threading.Event(), None

    def start(self) -> None:
        """Nothing runs on a server that others can't reach, such as in tests."""
        if not settings.reachable or self._thread:
            return
        self._stopping.clear()
        self._thread = threading.Thread(target=self._run, name="mahjongnet-worker", daemon=True)
        self._thread.start()

    def wake(self) -> None:
        self._wake.set()

    def stop(self) -> None:
        self._stopping.set()
        self._wake.set()
        if self._thread:
            self._thread.join(3)                                     # what's being sent just now is sent again after the restart, which does no harm
            self._thread = None

    def _run(self) -> None:
        shared = checked = tidied = float("-inf")
        while not self._stopping.is_set():
            self._wake.clear()
            now = time.monotonic()
            try:
                if settings.federates:
                    if now - shared > (1 if settings.allow_private else 30):
                        everything = settings.allow_private or now - checked > 3600
                        shared, checked = now, now if everything else checked
                        with SessionLocal() as db:
                            outbound.share(db, timedelta(0) if settings.allow_private else SETTLE, everything)
                    look()
                    if now - tidied > 6 * 3600:
                        tidied = now
                        tidy()
                    if deliver() == 500:
                        continue
            except Exception:
                log.exception("Something went wrong between servers. It's tried again")
            self._wake.wait(1 if settings.allow_private else 10)


worker = Worker()

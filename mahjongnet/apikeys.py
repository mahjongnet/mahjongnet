"""Keys with which other programs act as somebody: see web/api_routes.py and docs/api.md.

A key can do what the person can do with games, but never uses an admin's powers, and can't reach messages, passwords or settings.
Only its hash is kept, so it's shown once. A new password or a suspension ends all of them, like everything else that's logged in.

People can also sign in to an app without seeing its key: the app shows a code, they type it on the page /app and allow it, and the app
fetches its key. An app with an address of its own sends them to a page of its request instead, where they only have to tap Allow. Anybody can send
somebody such a link, so there the key also takes a proof, which only the browser brings back to that address. What apps ask for is only in memory, as the server is one process: after a restart they ask again.
"""

from __future__ import annotations

import hashlib
import secrets
import threading
import time
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import timedelta
from ipaddress import ip_address
from urllib.parse import urlencode, urlsplit

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import ratelimit
from .accounts import clean_line
from .config import settings
from .errors import ServiceError
from .lang import tr
from .models import ApiKey, User, utcnow

PREFIX = "mjn_"                                                      # so that people and programs that look for leaked secrets recognize one
MOST = 20
ACCESS = ("read", "games", "write")                                  # what a key can do: see access_of
LETTERS = "BCDFGHJKLMNPQRSTVWXZ"                                     # of codes: none that look alike, and no words come out
MINUTES, INTERVAL, WAITING = 10, 5, 5_000                            # how long a code works, how many seconds apps wait between questions, and how many can be open


def _hash(key: str) -> str:
    """The keys are long and random, so a fast hash is enough."""
    return hashlib.sha256(key.encode()).hexdigest()


def of(db: Session, user: User) -> Sequence[ApiKey]:
    """Those that work, the latest first."""
    return db.scalars(select(ApiKey).where(ApiKey.user_id == user.id, ApiKey.session_version == user.session_version).order_by(ApiKey.id.desc())).all()


def access_of(key: ApiKey) -> str:
    return "read" if not key.may_write else "games" if key.games_only else "write"


def create(db: Session, user: User, name: str, access: str) -> str:
    """The key itself, which can't be shown again. `access`: one of ACCESS."""
    name = clean_line(name, 60)
    if not name:
        raise ServiceError(tr("Write what the key is for."))
    for old in db.scalars(select(ApiKey).where(ApiKey.user_id == user.id, ApiKey.session_version != user.session_version)):
        db.delete(old)
    check_room(db, user)
    key = PREFIX + secrets.token_urlsafe(32)
    db.add(ApiKey(user_id=user.id, name=name, may_write=access != "read", games_only=access == "games", hash=_hash(key), session_version=user.session_version))
    db.commit()
    return key


def check_room(db: Session, user: User) -> None:
    if len(of(db, user)) >= MOST:
        raise ServiceError(tr("You can have {n} keys at most. Delete one first.", n=MOST))


def delete(db: Session, user: User, number: int) -> None:
    key = db.get(ApiKey, number) if number < 2**63 else None
    if key and key.user_id == user.id:
        db.delete(key)
        db.commit()


def find(db: Session, text: str) -> ApiKey | None:
    """The key's record, if it works."""
    key = db.scalar(select(ApiKey).where(ApiKey.hash == _hash(text)))
    if key is None or key.session_version != key.user.session_version or key.user.suspended:
        return None
    if key.used_at is None or utcnow() - key.used_at > timedelta(hours=1):
        key.used_at = key.user.seen_at = utcnow()
        db.commit()
    return key


def link(key: str) -> str:
    """What the QR code says: the server, too, so that an app needs nothing else. After the #, as that's never sent anywhere."""
    return "mahjongnet://connect#" + urlencode({"server": settings.base_url, "key": key})


# ---- signing in to an app with a code -------------------------------------------------------------


@dataclass
class Asking:
    """An app that waits for somebody to allow it."""
    app: str                                                         # what it calls itself, which nobody checks
    access: str
    code: str
    until: float
    answer: str = "waiting"                                          # or "allowed" or "refused"
    user_id: int = 0                                                 # who allowed it
    session_version: int = 0
    link: str = ""                                                   # the last part of its page's address
    back: str = ""                                                   # the app's address, where the browser goes after that page
    proof: str = ""                                                  # what it brings there, if it was allowed on that page

    @property
    def host(self) -> str:
        return urlsplit(self.back).netloc

    @property
    def near(self) -> str:
        """"device" or "network" if the app's address is only known there, as people may wonder about the numbers."""
        name = urlsplit(self.back).hostname or ""
        try:
            where = ip_address(name)
        except ValueError:
            return "device" if name == "localhost" or name.endswith(".localhost") else ""
        return "device" if where.is_loopback else "network" if where.is_private else ""


_asking: dict[str, Asking] = {}                                      # by the hash of the app's secret
_lock = threading.Lock()


def _tidy() -> None:
    now = time.monotonic()
    for secret in [s for s, a in _asking.items() if a.until < now]:
        del _asking[secret]


def _is_address(text: str) -> bool:
    """Whether it's a whole web address that can be shown, and that something can be added to after a #."""
    try:
        parts = urlsplit(text)
        parts.port                                                   # fails if it's no number
    except ValueError:
        return False
    return (parts.scheme in ("http", "https") and bool(parts.hostname) and "@" not in parts.netloc and len(text) <= 300
            and all("!" <= c <= "~" and c not in "#\\\"'<>" for c in text))


def ask(app: str, access: str, address: str, back: str = "") -> tuple[str, str, str]:
    """For an app that wants a key: its secret, the code that it shows, and the last part of its page's address if the browser can come `back`."""
    app = clean_line(app, 60)
    if not app:
        raise ServiceError(tr("The app has to say what it's called."))
    if back and not _is_address(back):
        raise ServiceError(tr("The app's address doesn't work."))
    if wait := ratelimit.app_codes.wait(address):
        raise ServiceError(tr("Too many apps are asking. Try again in {time}.", time=ratelimit.minutes(wait)), 429)
    ratelimit.app_codes.count(address)
    secret, link = secrets.token_urlsafe(32), secrets.token_urlsafe(18) if back else ""
    with _lock:
        _tidy()
        if len(_asking) >= WAITING:
            raise ServiceError(tr("Too many apps are asking. Try again in {time}.", time=ratelimit.minutes(60)), 429)
        taken = {a.code for a in _asking.values()}
        while (code := "".join(secrets.choice(LETTERS) for _ in range(8))) in taken:
            pass
        _asking[_hash(secret)] = Asking(app, access, code, time.monotonic() + MINUTES * 60, link=link, back=back)
    return secret, f"{code[:4]}-{code[4:]}", link


def _by_code(user: User, text: str) -> Asking:
    if wait := ratelimit.wrong_app_codes.wait(user.id):
        raise ServiceError(tr("Too many wrong codes. Try again in {time}.", time=ratelimit.minutes(wait)), 429)
    code = "".join(c for c in text.upper() if c.isalnum())
    _tidy()
    for asking in _asking.values():
        if asking.code == code and asking.answer == "waiting":
            return asking
    ratelimit.wrong_app_codes.count(user.id)
    raise ServiceError(tr("This code doesn't work. It may be too old: get a new one in the app."), 404)


def asking_with(user: User, text: str) -> Asking:
    with _lock:
        return _by_code(user, text)


def answer(db: Session, user: User, text: str, allow: bool) -> Asking:
    if allow:
        check_room(db, user)
    with _lock:
        asking = _by_code(user, text)
        asking.answer = "allowed" if allow else "refused"
        asking.user_id, asking.session_version = user.id, user.session_version
        return asking


def _by_link(link: str) -> Asking:
    _tidy()
    for asking in _asking.values():
        if link and asking.link == link and asking.answer == "waiting":
            return asking
    raise ServiceError(tr("This page is too old, or was used already. Go back to the app and try again."), 404)


def asking_at(link: str) -> Asking:
    with _lock:
        return _by_link(link)


def answer_at(db: Session, user: User, link: str, allow: bool) -> str:
    """Where the browser goes then."""
    if allow:
        check_room(db, user)
    with _lock:
        asking = _by_link(link)
        asking.answer = "allowed" if allow else "refused"
        asking.user_id, asking.session_version = user.id, user.session_version
        asking.proof = secrets.token_urlsafe(32)
        return asking.back + (f"#allowed={asking.proof}" if allow else "#refused")


def collect(db: Session, secret: str, proof: str = "") -> tuple[str, str]:
    """What became of it: "waiting", "refused", or "allowed" and the key, which only comes once."""
    with _lock:
        _tidy()
        asking = _asking.get(_hash(secret))
        if asking is None:
            raise ServiceError(tr("This code doesn't work. It may be too old: get a new one in the app."), 404)
        if asking.answer == "waiting" or asking.answer == "allowed" and not secrets.compare_digest(asking.proof.encode(), proof.encode() if asking.proof else b""):
            return "waiting", ""                                     # without the proof, whoever asked may have sent the link to somebody else
        del _asking[_hash(secret)]
    user = db.get(User, asking.user_id)
    if asking.answer == "refused" or user is None or user.suspended or user.session_version != asking.session_version:       # or they have a new password since
        return "refused", ""
    return "allowed", create(db, user, asking.app, asking.access)

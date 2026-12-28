"""Keys with which other programs act as somebody: see web/api_routes.py and docs/api.md.

A key can do what the person can do with games, but never uses an admin's powers, and can't reach messages, passwords or settings.
Only its hash is kept, so it's shown once. A new password or a suspension ends all of them, like everything else that's logged in.
"""

from __future__ import annotations

import hashlib
import secrets
from collections.abc import Sequence
from datetime import timedelta
from urllib.parse import urlencode

from sqlalchemy import select
from sqlalchemy.orm import Session

from .accounts import clean_line
from .config import settings
from .errors import ServiceError
from .lang import tr
from .models import ApiKey, User, utcnow

PREFIX = "mjn_"                                                      # so that people and programs that look for leaked secrets recognize one
MOST = 20


def _hash(key: str) -> str:
    """The keys are long and random, so a fast hash is enough."""
    return hashlib.sha256(key.encode()).hexdigest()


def of(db: Session, user: User) -> Sequence[ApiKey]:
    """Those that work, the latest first."""
    return db.scalars(select(ApiKey).where(ApiKey.user_id == user.id, ApiKey.session_version == user.session_version).order_by(ApiKey.id.desc())).all()


def create(db: Session, user: User, name: str, may_write: bool) -> str:
    """The key itself, which can't be shown again."""
    name = clean_line(name, 60)
    if not name:
        raise ServiceError(tr("Write what the key is for."))
    for old in db.scalars(select(ApiKey).where(ApiKey.user_id == user.id, ApiKey.session_version != user.session_version)):
        db.delete(old)
    if len(of(db, user)) >= MOST:
        raise ServiceError(tr("You can have {n} keys at most. Delete one first.", n=MOST))
    key = PREFIX + secrets.token_urlsafe(32)
    db.add(ApiKey(user_id=user.id, name=name, may_write=may_write, hash=_hash(key), session_version=user.session_version))
    db.commit()
    return key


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

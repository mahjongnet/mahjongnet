"""Notifications on people's phones and computers, also while the site isn't open (Web Push: RFC 8030, 8291 and 8292).

A browser gives each site an address at the browser's maker, and a key. What's sent there is encrypted for that browser, so whoever passes
it on can't read it. Something that can't be delivered is left out: the pages say the same.
"""

from __future__ import annotations

import base64
import json
import logging
import os
import struct
import time
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from urllib.parse import urlsplit

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from . import lang, zones
from .ap import net
from .config import settings
from .db import SessionLocal
from .errors import ServiceError
from .lang import later, tr
from .models import Attendance, Device, Entry, GameNight, KeyValue, SignUp, Tournament, User, utcnow

log = logging.getLogger("uvicorn.error")
KINDS = {"table": later("My table, when a round of a tournament starts"), "event": later("Game nights and tournaments that I'm coming to: a reminder, and when something changes"),
         "message": later("Messages"), "comment": later("Comments on my casual games, on what I organize, and where I commented"), "club": later("People who want to join my club, answers when I ask to join one, and game nights that clubs invite each other to")}
MOST = 10                                                            # devices of one person. The oldest one goes
BEFORE = timedelta(hours=3)                                          # that something starts, there's a reminder
MORNING = "09:00"                                                    # as if it started then, if it doesn't say
LASTS = {"table": 3600}                                              # seconds that it's kept for a phone that's off
LONGEST = 160                                                        # characters of a text
_pool = ThreadPoolExecutor(4, "mahjongnet-push")


# ---- keys and encryption --------------------------------------------------------------------------


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _point(key: ec.EllipticCurvePublicKey) -> bytes:
    return key.public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)


def _server_key(db: Session) -> ec.EllipticCurvePrivateKey:
    """By which browsers know that it's always the same server. Made the first time."""
    row = db.get(KeyValue, "push-key")
    if row is None:
        made = ec.generate_private_key(ec.SECP256R1()).private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
        row = KeyValue(key="push-key", value=made.decode())
        db.add(row)
        db.commit()
    return serialization.load_pem_private_key(row.value.encode(), None)


def public_key(db: Session) -> str:
    return _b64(_point(_server_key(db).public_key()))


def _derive(secret: bytes, salt: bytes, info: bytes, length: int) -> bytes:
    return HKDF(hashes.SHA256(), length, salt, info).derive(secret)


def encrypt(text: bytes, key: bytes, auth: bytes, own: ec.EllipticCurvePrivateKey | None = None, salt: bytes = b"") -> bytes:
    """For one browser. `own` and `salt` are new each time, except in the test."""
    own, salt = own or ec.generate_private_key(ec.SECP256R1()), salt or os.urandom(16)
    mine = _point(own.public_key())
    shared = own.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), key))
    secret = _derive(shared, auth, b"WebPush: info\0" + key + mine, 32)
    sealed = AESGCM(_derive(secret, salt, b"Content-Encoding: aes128gcm\0", 16)).encrypt(_derive(secret, salt, b"Content-Encoding: nonce\0", 12), text + b"\2", None)
    return salt + struct.pack(">IB", 4096, len(mine)) + mine + sealed


def _signed(address: str, key: ec.EllipticCurvePrivateKey) -> str:
    """Says who sends it."""
    parts = urlsplit(address)
    about = {"aud": f"{parts.scheme}://{parts.netloc}", "exp": int(time.time()) + 12 * 3600, "sub": settings.base_url if settings.base_url.startswith("https://") else "mailto:nobody@localhost"}
    text = ".".join(_b64(json.dumps(part).encode()) for part in ({"typ": "JWT", "alg": "ES256"}, about))
    r, s = decode_dss_signature(key.sign(text.encode(), ec.ECDSA(hashes.SHA256())))
    return f"vapid t={text}.{_b64(r.to_bytes(32, 'big') + s.to_bytes(32, 'big'))}, k={_b64(_point(key.public_key()))}"


# ---- devices --------------------------------------------------------------------------------------


def add(db: Session, user: User, address: str, key: str, auth: str, offset: int) -> Device:
    """A browser that wants them. It may have been somebody else's before. `offset`: minutes that its clock is ahead of UTC."""
    try:
        good = len(address) <= 1000 and net.host_of(address) and (address.startswith("https://") or settings.allow_private) and len(_unb64(auth)) == 16
        ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), _unb64(key))
    except ValueError:
        good = False
    if not good:
        raise ServiceError(tr("This browser can't get notifications."))
    device = db.scalar(select(Device).where(Device.address == address))
    if device is None:
        device = Device(address=address)
        db.add(device)
    device.user_id, device.key, device.auth, device.session_version = user.id, key, auth, user.session_version
    device.language, device.offset = lang.current(), max(-900, min(900, offset))
    db.flush()
    others = db.scalars(select(Device.id).where(Device.user_id == user.id, Device.id != device.id).order_by(Device.id.desc()).offset(MOST - 1)).all()
    db.execute(delete(Device).where(Device.id.in_(others)))
    db.commit()
    return device


def remove(db: Session, user: User, address: str) -> None:
    db.execute(delete(Device).where(Device.address == address, Device.user_id == user.id))
    db.commit()


def of(db: Session, user: User) -> int:
    """How many devices get theirs."""
    return len(_devices(db, [user.id]))


def choose(db: Session, user: User, kinds: Iterable[str]) -> None:
    user.unwanted = [kind for kind in KINDS if kind not in set(kinds)]
    db.commit()


def _devices(db: Session, people: Iterable[int]) -> list[tuple[Device, User]]:
    """Not those that were logged out by a new password."""
    return [(device, user) for device, user in db.execute(select(Device, User).join(User, Device.user_id == User.id).where(User.id.in_(set(people)), ~User.suspended))
            if device.session_version == user.session_version]


# ---- sending --------------------------------------------------------------------------------------


def tell(db: Session, *args, **more) -> int:
    """See _tell. What it's about is done already, so a problem here doesn't stop anybody."""
    try:
        return _tell(db, *args, **more)
    except Exception:
        log.exception("Notifications couldn't be sent")
        db.rollback()
        return 0


def _tell(db: Session, people: Iterable[int | None], kind: str, say: Callable[[], tuple[str, str]], path: str, but: int | None = None, tag: str = "") -> int:
    """After what it's about was saved. `say`: its title and text, asked for in each device's language. `tag`: a newer one with the same takes the place of
    the one before. How many devices it goes to."""
    wanted = {who for who in people if who is not None and who != but}
    found = [device for device, user in _devices(db, wanted) if kind not in (user.unwanted or [])] if wanted else []
    if not found:
        return 0
    server = _server_key(db)
    for device in found:
        with lang.using(device.language):
            title, text = say()
        body = json.dumps({"title": title, "text": text if len(text) <= LONGEST else text[:LONGEST - 1] + "…", "path": path, "tag": tag or path}, ensure_ascii=False).encode()
        _pool.submit(_send, device.id, device.address, body, _unb64(device.key), _unb64(device.auth), server, LASTS.get(kind, 86400))
    return len(found)


def _post(address: str, headers: dict[str, str], body: bytes) -> int:
    return net.request("POST", address, headers, body).status


def _send(number: int, address: str, body: bytes, key: bytes, auth: bytes, server: ec.EllipticCurvePrivateKey, lasts: int) -> None:
    try:
        status = _post(address, {"Authorization": _signed(address, server), "Content-Encoding": "aes128gcm", "Content-Type": "application/octet-stream", "TTL": str(lasts), "Urgency": "high"},
                       encrypt(body, key, auth))
        if status in (404, 410):                                     # they turned it off in the browser
            with SessionLocal() as db:
                db.execute(delete(Device).where(Device.id == number, Device.address == address))
                db.commit()
        elif status >= 300:
            log.info("A notification wasn't taken by %s: HTTP %s", net.host_of(address), status)
    except net.NetError as e:
        log.info("A notification couldn't be sent: %s", e)
    except Exception:
        log.exception("A notification couldn't be sent")


# ---- reminders ------------------------------------------------------------------------------------


def _is_soon(on: str, at: str, now: datetime) -> bool:
    start = datetime.fromisoformat(f"{on}T{at or MORNING}")
    return start - BEFORE <= now < start


def remind(db: Session) -> None:
    """Of what starts in a few hours, by the clock of whoever is coming. Every minute: see chores.py."""
    days = [(date.today() + timedelta(days=n)).isoformat() for n in (-1, 0, 1)]
    offsets = dict(db.execute(select(Device.user_id, Device.offset).order_by(Device.id)).all())
    if not offsets:
        return
    nights = db.scalars(select(Attendance).join(GameNight).where(GameNight.date.in_(days), ~GameNight.cancelled, Attendance.reminded_at.is_(None), Attendance.user_id.in_(offsets))).all()
    entries = db.scalars(select(Entry).join(Tournament).where(Tournament.date.in_(days), Tournament.finished_at.is_(None), Entry.kind == "player", Entry.reminded_at.is_(None),
                                                              Entry.user_id.in_(offsets), ~Tournament.rounds.any())).all()
    away = db.scalars(select(SignUp).where(SignUp.date.in_(days), ~SignUp.finished, SignUp.state == "player", SignUp.reminded_at.is_(None), SignUp.round_number.is_(None), SignUp.user_id.in_(offsets))).all()
    due = [(s, s, s.name) for s in away] + [(a, a.night, a.night.title) for a in nights] + [(e, e.tournament, e.tournament.name) for e in entries]
    now = utcnow()
    for number, zone in db.execute(select(User.id, User.zone).where(User.id.in_({who.user_id for who, *_ in due}), User.zone.in_(zones.known()))):
        offsets[number] = zones.ahead(zone, now)                     # what they picked goes before the clock of their phone
    due = [(who, of, title) for who, of, title in due if _is_soon(of.date, of.time, now + timedelta(minutes=offsets[who.user_id]))]
    for who, of, title in due:
        who.reminded_at = utcnow()
    db.commit()                                                      # before anything is sent, so that nobody is told twice
    for who, of, title in due:
        tell(db, [who.user_id], "event", lambda: (title, " · ".join(filter(None, [tr("Today at {time}", time=of.time) if of.time else tr("Today"), of.place]))), of.path)

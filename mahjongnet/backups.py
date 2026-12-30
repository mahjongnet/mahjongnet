"""Copies of the database: one is made every night, admins can download them, and `mahjongnet restore` puts one back.

They're in a folder beside the database unless config.toml names another one, so on their own they don't help if the server's disk breaks.
What's in config.toml, and the secret that keeps people logged in, isn't in them.
"""

from __future__ import annotations

import gzip
import hashlib
import logging
import os
import re
import shutil
import sqlite3
import struct
import threading
import time
import zlib
from contextlib import closing
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import BinaryIO

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import db as database
from .config import settings
from .models import AdminNote, utcnow

log = logging.getLogger("uvicorn.error")
NAME = re.compile(r"mahjongnet-(\d{4}-\d\d-\d\d)\.db\.gz")
NIGHT = 3                                                            # o'clock, by the server's clock
DAYS, WEEKS, MONTHS = 7, 4, 12                                       # how many copies are kept: the last ones, and then one of each week and of each month
LATE = timedelta(hours=50)                                           # after which something is wrong
REMIND = timedelta(days=7)                                           # after which admins should download one again
STALE = 6 * 3600                                                     # seconds after which a file made for a download is left over
CHUNK = 2**20

_busy = threading.Lock()                                             # one copy at a time, as they take room
_problem = ""                                                        # why the last one failed


class BackupError(Exception):
    pass


@dataclass(frozen=True)
class Copy:
    path: Path
    on: date
    megabytes: float
    made_at: datetime                                                # in UTC, as in the database


@dataclass(frozen=True)
class Health:
    copies: list[Copy]                                               # the latest first
    late: bool                                                       # there's none from the last two nights
    problem: str
    downloaded: AdminNote | None                                     # the last time that an admin did
    remind: bool


def folder() -> Path:
    if settings.backups:
        return Path(settings.backups)
    source = Path(settings.db)
    return source.with_name(f"{source.stem}-backups")


def copies() -> list[Copy]:
    found = []
    for path in folder().glob("mahjongnet-*.db.gz"):
        try:
            if name := NAME.fullmatch(path.name):
                about = path.stat()
                found.append(Copy(path, date.fromisoformat(name[1]), about.st_size / 1e6, datetime.fromtimestamp(about.st_mtime, timezone.utc).replace(tzinfo=None)))
        except (OSError, ValueError):                                # it was just thinned out, or isn't one of these
            continue
    return sorted(found, key=lambda copy: copy.on, reverse=True)


def health(db: Session) -> Health:
    found, now = copies(), utcnow()
    downloaded = db.scalar(select(AdminNote).where(AdminNote.what == "backup").order_by(AdminNote.id.desc()).limit(1))
    return Health(found, not found or now - found[0].made_at > LATE, _problem, downloaded, downloaded is None or now - downloaded.at > REMIND)


def _new(path: Path) -> BinaryIO:
    """Only the server can read it: it has everyone's password hashes and messages."""
    path.unlink(missing_ok=True)
    return os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o600), "wb")


def _make(path: Path) -> None:
    """A compressed copy of the database as it is now. It's read again before it counts."""
    plain, part = path.with_name(path.name + ".plain"), path.with_name(path.name + ".part")
    try:
        database.copy(Path(settings.db), plain)
        before = hashlib.sha256()
        with plain.open("rb") as source, _new(part) as target:
            with gzip.GzipFile(filename="", mode="wb", fileobj=target) as packed:
                while piece := source.read(CHUNK):
                    before.update(piece)
                    packed.write(piece)
            target.flush()
            os.fsync(target.fileno())
        after = hashlib.sha256()
        with gzip.open(part) as packed:
            while piece := packed.read(CHUNK):
                after.update(piece)
        if before.digest() != after.digest():
            raise BackupError("the compressed copy is damaged")
        part.replace(path)
    finally:
        for left in (plain, part):
            left.unlink(missing_ok=True)


def make() -> Copy:
    """The copy of today. One that was made earlier today is replaced."""
    global _problem
    with _busy:
        try:
            folder().mkdir(mode=0o700, parents=True, exist_ok=True)
            _make(folder() / f"mahjongnet-{date.today()}.db.gz")
        except (OSError, sqlite3.Error, BackupError) as e:
            _problem = str(e)
            raise BackupError(f"the database couldn't be copied: {e}") from e
        _problem = ""
        _clean()
    return copies()[0]


def nightly(_: Session) -> None:
    """Every hour: see chores.py. If the server was off at night, it's made later. The first one is made at once."""
    found, now = copies(), datetime.now()
    if not found or found[0].on < now.date() and (now.hour >= NIGHT or found[0].on < now.date() - timedelta(days=1)):
        log.info("A backup was made: %s", make().path)


def kept(days: list[date]) -> set[date]:
    """Which copies stay: the last ones, and the latest of each week and month before."""
    days = sorted(days, reverse=True)
    weeks, months = {}, {}
    for on in days:
        weeks.setdefault(on.isocalendar()[:2], on)
        months.setdefault((on.year, on.month), on)
    return {*days[:DAYS], *list(weeks.values())[:WEEKS], *list(months.values())[:MONTHS]}


def _clean() -> None:
    found = copies()
    stay = kept([copy.on for copy in found])
    for copy in found:
        if copy.on not in stay:
            copy.path.unlink(missing_ok=True)
    for path in folder().iterdir():
        try:
            if path.name.startswith(("download-", "mahjongnet-")) and not NAME.fullmatch(path.name) and time.time() - path.stat().st_mtime > STALE:
                path.unlink()
        except OSError:                                              # it's still being sent
            pass


# ---- downloads ------------------------------------------------------------------------------------


def for_download(which: str, password: str) -> tuple[Path, str] | None:
    """A file that the caller deletes once it's sent, and its name for people. `which`: the day of a copy, or "" for one of now. `password`: to lock it with, if any."""
    known = next((copy for copy in copies() if copy.on.isoformat() == which), None)
    if which and known is None:
        return None
    path = folder() / f"download-{os.urandom(8).hex()}"
    with _busy:
        try:
            folder().mkdir(mode=0o700, parents=True, exist_ok=True)
            _clean()
            if known:
                shutil.copyfile(known.path, path)
            else:
                _make(path)
            if password:
                locked = path.with_name(path.name + "-locked")
                try:
                    with path.open("rb") as source, _new(locked) as target:
                        lock(source, target, password)
                    locked.replace(path)
                finally:
                    locked.unlink(missing_ok=True)
        except (OSError, sqlite3.Error, BackupError) as e:
            path.unlink(missing_ok=True)
            raise BackupError(str(e)) from e
    return path, f"mahjongnet-{which or f'{datetime.now():%Y-%m-%d-%H%M}'}.db.gz{'.locked' if password else ''}"


# A locked file: MAGIC, 16 bytes of salt, and pieces with 4 bytes for their length. Each is encrypted with a key made from the password and the salt. Its nonce
# is its number and whether it's the last, so that pieces can't be left out, swapped or cut off.
MAGIC = b"MahjongNet locked backup 1\n"


def _key(password: str, salt: bytes) -> AESGCM:
    return AESGCM(hashlib.scrypt(password.encode(), salt=salt, n=2**16, r=8, p=1, maxmem=2**27, dklen=32))


def lock(source: BinaryIO, target: BinaryIO, password: str) -> None:
    salt = os.urandom(16)
    key, n, piece = _key(password, salt), 0, source.read(CHUNK)
    target.write(MAGIC + salt)
    while True:
        after = source.read(CHUNK)
        sealed = key.encrypt(struct.pack(">QI", n, not after), piece, MAGIC)
        target.write(struct.pack(">I", len(sealed)) + sealed)
        if not after:
            return
        n, piece = n + 1, after


def unlock(source: BinaryIO, target: BinaryIO, password: str) -> None:
    if source.read(len(MAGIC)) != MAGIC:
        raise BackupError("this isn't a locked backup")
    key, n = _key(password, source.read(16)), 0
    head = source.read(4)
    while head:
        size = struct.unpack(">I", head)[0] if len(head) == 4 else 0
        sealed = source.read(size) if 0 < size <= CHUNK + 16 else b""
        head = source.read(4)
        try:
            target.write(key.decrypt(struct.pack(">QI", n, not head), sealed, MAGIC))
        except (InvalidTag, ValueError):
            raise BackupError("the password is wrong, or the file is damaged") from None
        n += 1
    if not n:
        raise BackupError("the file is damaged")


def is_locked(path: Path) -> bool:
    with path.open("rb") as f:
        return f.read(len(MAGIC)) == MAGIC


# ---- putting one back -----------------------------------------------------------------------------


@dataclass(frozen=True)
class Inside:
    version: int
    people: int
    clubs: int
    tournaments: int
    games: int
    last: str                                                        # when somebody was here for the last time


def unpack(path: Path, password: str = "") -> Path:
    """The database that's in a backup, as a file beside the one that's used. Backups that aren't compressed can be used as well."""
    target = Path(settings.db).with_name(f"{Path(settings.db).name}.restoring")
    opened = target.with_name(target.name + ".gz")
    try:
        if is_locked(path):
            with path.open("rb") as source, _new(opened) as out:
                unlock(source, out, password)
            path = opened
        with path.open("rb") as f:
            packed = f.read(2) == b"\x1f\x8b"
        with (gzip.open(path) if packed else path.open("rb")) as source, _new(target) as out:
            shutil.copyfileobj(source, out, CHUNK)
    except (OSError, EOFError, zlib.error) as e:
        target.unlink(missing_ok=True)
        raise BackupError(f"the file can't be read: {e}") from e
    finally:
        opened.unlink(missing_ok=True)
    return target


def look(path: Path) -> Inside:
    """What's in an unpacked backup. Refuses what isn't one."""
    try:
        with closing(sqlite3.connect(path)) as conn:
            if conn.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                raise BackupError("the database in it is damaged")
            version = conn.execute("PRAGMA user_version").fetchone()[0]
            tables = {name for name, in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
            if not version or not {"users", "clubs", "tournaments"} <= tables:
                raise BackupError("it isn't a database of MahjongNet")
            if version > database.SCHEMA_VERSION:
                raise BackupError("it's from a newer version of MahjongNet. Upgrade first")
            count = lambda table: conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0] if table in tables else 0
            seen = {name for _, name, *_ in conn.execute("PRAGMA table_info(users)")}
            last = conn.execute("SELECT max(seen_at) FROM users").fetchone()[0] if "seen_at" in seen else None
            return Inside(version, count("users"), count("clubs"), count("tournaments"), count("casual_games"), (last or "")[:16])
    except sqlite3.Error as e:
        raise BackupError(f"it isn't a database: {e}") from e


def restore(new: Path) -> Path | None:
    """Puts an unpacked backup in the place of the database. The server must not be running. The database from before is kept: where, or None if there was none."""
    current = Path(settings.db)
    old = current.with_name(f"{current.name}.before-restore.{datetime.now():%Y-%m-%d-%H%M%S}.bak") if current.exists() else None
    if old:
        try:
            database.copy(current, old)
        except (OSError, sqlite3.Error):                             # it may be damaged, which is why somebody is doing this
            for end in ("", "-wal", "-shm"):
                if (part := Path(f"{current}{end}")).exists():
                    shutil.copy2(part, f"{old}{end}")
        if hasattr(os, "chown"):                                     # root may be doing this, and the server isn't root
            owner = current.stat()
            for path in (new, old):
                os.chown(path, owner.st_uid, owner.st_gid)
        shutil.copymode(current, new)
    for end in ("-wal", "-shm"):
        Path(f"{current}{end}").unlink(missing_ok=True)
    new.replace(current)
    return old

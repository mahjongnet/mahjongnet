"""Time zones: showing when something happened by the clock of whoever reads it.

What's in the database is in UTC. static/site.js tells the server which zone a browser is in, with a cookie, and people can pick another in
their settings. When neither is known, times are shown in UTC and static/site.js changes those that are in a <time> by itself.
The time of an event is something else: it's what the organizers wrote, by the clock of the place where it's held, and never changes.
"""

from __future__ import annotations

import zoneinfo
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import date, datetime, timedelta, timezone
from functools import cache
from zoneinfo import ZoneInfo

from .lang import later, tr

COOKIE = "zone"
INDONESIA = [("Asia/Jakarta", "WIB · Jakarta"), ("Asia/Makassar", "WITA · Makassar"), ("Asia/Jayapura", "WIT · Jayapura")]
REGIONS = {"Asia": later("Asia"), "Africa": later("Africa"), "America": later("America"), "Antarctica": later("Antarctica"), "Atlantic": later("Atlantic Ocean"),
           "Australia": later("Australia"), "Europe": later("Europe"), "Indian": later("Indian Ocean"), "Pacific": later("Pacific Ocean")}

# A list, as pages are made in other threads: they see the same list, but a value that they'd set themselves would be lost.
_now: ContextVar[list[str]] = ContextVar("zone")


@cache
def known() -> frozenset[str]:
    """Empty on a server without the time zone database."""
    return frozenset(zoneinfo.available_timezones() - {"localtime", "posixrules", "Factory"})


@contextmanager
def using(name: str) -> Iterator[None]:
    """`name`: "" if nobody knows."""
    token = _now.set([name if name in known() else ""])
    try:
        yield
    finally:
        _now.reset(token)


def choose(name: str) -> None:
    """Somebody's own choice, which goes before what their browser says."""
    if name in known() and (at := _now.get(None)) is not None:
        at[0] = name


def current() -> str:
    return _now.get([""])[0]


def local(at: datetime | str) -> datetime:
    """A moment from the database, by the reader's clock."""
    at = datetime.fromisoformat(at) if isinstance(at, str) else at
    return at.replace(tzinfo=timezone.utc).astimezone(ZoneInfo(current())).replace(tzinfo=None) if current() else at


def clock(at: datetime | str) -> str:
    return f"{local(at):%H:%M}{'' if current() else ' UTC'}"


def today() -> date:
    """Where the reader is."""
    return datetime.now(ZoneInfo(current())).date() if current() else date.today()


def now() -> datetime:
    """The reader's date and time."""
    return datetime.now(ZoneInfo(current())).replace(tzinfo=None) if current() else datetime.now()


def ahead(name: str, at: datetime) -> int:
    """Minutes that a zone's clock is ahead of UTC at a moment in UTC."""
    return int(at.replace(tzinfo=timezone.utc).astimezone(ZoneInfo(name)).utcoffset() / timedelta(minutes=1))


def _offset(name: str, at: datetime) -> str:
    n = ahead(name, at)
    hours, minutes = divmod(abs(n), 60)
    return "UTC" + (f"{'+' if n > 0 else '−'}{hours}" if n else "") + (f":{minutes:02}" if minutes else "")


def offered() -> list[tuple[str, list[tuple[str, str]]]]:
    """What people can pick, by part of the world."""
    now = datetime.now(timezone.utc)
    found = [("Indonesia", [(name, f"{label} ({_offset(name, now)})") for name, label in INDONESIA if name in known()])]
    for region, title in REGIONS.items():
        names = sorted(name for name in known() if name.startswith(f"{region}/") and name not in dict(INDONESIA))
        found.append((tr(title), [(name, f"{name.partition('/')[2].replace('_', ' ').replace('/', ' / ')} ({_offset(name, now)})") for name in names]))
    return [(title, names) for title, names in found if names]

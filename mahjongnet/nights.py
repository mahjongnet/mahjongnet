"""A club's calendar: its tournaments, and the game nights that its organizers put there. People say whether they're coming to those.

A game night is at a day and time of the place where it's held, like a tournament. The server doesn't know what time it is there."""

from __future__ import annotations

import calendar
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import clubs, tournaments
from .accounts import clean_line, clean_text
from .config import settings
from .errors import ServiceError
from .lang import tr
from .models import Attendance, Club, GameNight, Tournament, User, utcnow

SOON = 14                                                            # days
HOURS = 3                                                            # that a game night takes in people's own calendars if it doesn't say


@dataclass(frozen=True)
class Item:
    """Something in the calendar."""
    of: Tournament | GameNight
    is_night: bool

    @property
    def date(self) -> str:
        return self.of.date


def _today() -> str:
    """Yesterday counts, as it may still be that day where it's held."""
    return (date.today() - timedelta(days=1)).isoformat()


def is_over(night: GameNight) -> bool:
    return night.date < _today()


def month(text: str) -> date:
    """The first day of the month that an address names, such as 2027-01, or of this one."""
    found = re.fullmatch(r"(\d{4})-(\d\d)", text)
    if found and 1900 <= int(found[1]) <= 2200 and 1 <= int(found[2]) <= 12:
        return date(int(found[1]), int(found[2]), 1)
    return date.today().replace(day=1)


def weeks(first: date) -> list[list[int]]:
    """The days of a month in weeks from Monday on. 0 for those of another month."""
    return calendar.Calendar().monthdayscalendar(first.year, first.month)


def moved(first: date, by: int) -> str:
    """Another month, as in the address."""
    at = first.year * 12 + first.month - 1 + by
    return f"{at // 12}-{at % 12 + 1:02}"


def of_month(db: Session, club: Club, first: date) -> list[Item]:
    like = f"{first:%Y-%m}-%"
    found = [Item(t, False) for t in db.scalars(select(Tournament).where(Tournament.club_id == club.id, Tournament.date.like(like)))]
    found += [Item(n, True) for n in db.scalars(select(GameNight).where(GameNight.club_id == club.id, GameNight.date.like(like)))]
    return sorted(found, key=lambda item: (item.date, item.of.time, item.is_night, item.of.id))


def soon(db: Session, of: Sequence[Club], most: int = 3) -> list[GameNight]:
    """The next game nights of some clubs."""
    until = (date.today() + timedelta(days=SOON)).isoformat()
    return list(db.scalars(select(GameNight).where(GameNight.club_id.in_([club.id for club in of]), GameNight.date >= _today(), GameNight.date <= until, ~GameNight.cancelled)
                           .order_by(GameNight.date, GameNight.time, GameNight.id).limit(most)))


def find(club: Club, number: int) -> GameNight | None:
    return next((night for night in club.nights if night.id == number), None)


def values_of(night: GameNight | None, again: bool = False) -> dict[str, str]:
    """What the form shows. `again`: for another one, a week later."""
    if night is None:
        return dict.fromkeys(("title", "date", "time", "until", "place", "about"), "") | {"title": tr("Game night")}
    on = date.fromisoformat(night.date)
    while again and (on <= date.fromisoformat(night.date) or on < date.today()):
        on += timedelta(days=7)
    return {"title": night.title, "date": on.isoformat(), "time": night.time, "until": night.until, "place": night.place, "about": night.about}


def _read(values: Mapping[str, str]) -> dict[str, str]:
    title = clean_line(values.get("title", ""), 100)
    if not title:
        raise ServiceError(tr("It needs a name."))
    try:
        on = date.fromisoformat(values.get("date", ""))
        if not 1900 <= on.year <= 2200:
            raise ValueError
    except ValueError:
        raise ServiceError(tr("Pick a date.")) from None
    times = [values.get(key, "").strip()[:5] for key in ("time", "until")]
    if any(time and not re.fullmatch(r"([01][0-9]|2[0-3]):[0-5][0-9]", time) for time in times):
        raise ServiceError(tr("Write the time like this: 19:00."))
    if times[1] and not times[0]:
        raise ServiceError(tr("Say when it starts, too."))
    return {"title": title, "date": on.isoformat(), "time": times[0], "until": times[1], "place": clean_line(values.get("place", ""), 120), "about": clean_text(values.get("about", ""))}


def create(db: Session, club: Club, user: User, values: Mapping[str, str]) -> GameNight:
    night = GameNight(club=club, created_by_id=user.id, **_read(values))
    db.add(night)
    db.commit()
    return night


def change(db: Session, night: GameNight, values: Mapping[str, str]) -> None:
    for key, value in _read(values).items():
        setattr(night, key, value)
    db.commit()


def cancel(db: Session, night: GameNight, off: bool) -> None:
    night.cancelled = off
    db.commit()


def delete(db: Session, night: GameNight) -> None:
    db.delete(night)
    db.commit()


def come(db: Session, night: GameNight, user: User, on: bool) -> None:
    known = next((a for a in night.coming if a.user_id == user.id), None)
    if on and (night.cancelled or is_over(night)):
        raise ServiceError(tr("It's cancelled.") if night.cancelled else tr("It's over."))
    if on and not known:
        night.coming.append(Attendance(user=user))
    elif known and not on:
        night.coming.remove(known)
    db.commit()


def sees_who(night: GameNight, user: User | None) -> bool:
    """Everyone sees how many are coming. Where people will be on some evening is only for the club, and for who's coming too."""
    return clubs.belongs(night.club, user) or user is not None and (user.powers or any(a.user_id == user.id for a in night.coming))


# ---- for people's own calendars -------------------------------------------------------------------


def _line(name: str, text: str, escape: bool = True) -> str:
    """With what the format needs: some signs are escaped, and no line has more than 75 bytes."""
    if escape:
        text = text.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")
    lines, now = [], ""
    for sign in f"{name}:{text}":
        if len((now + sign).encode()) > 74:
            lines.append(now)
            now = ""
        now += sign
    return "\r\n ".join([*lines, now])


def ics(of: Tournament | GameNight) -> str:
    """A file that phones and computers put in their own calendar. Its times have no time zone, so they're those of the phone."""
    is_night = isinstance(of, GameNight)
    path, name = of.path, of.title if is_night else of.name
    start = datetime.fromisoformat(f"{of.date}T{of.time or '00:00'}")
    if is_night and of.until:
        end = datetime.fromisoformat(f"{of.date}T{of.until}")
        end += timedelta(days=end <= start)                          # after midnight
    elif is_night:
        end = start + timedelta(hours=HOURS)
    else:
        from . import timetable
        table = timetable.of(of)
        minutes = table.ends - timetable.minute(of.time) if table else of.rounds_planned * (of.minutes or of.hands * 8)
        end = start + timedelta(minutes=minutes)
    if of.time:
        when = [_line("DTSTART", f"{start:%Y%m%dT%H%M%S}"), _line("DTEND", f"{end:%Y%m%dT%H%M%S}")]
    else:
        when = [_line("DTSTART;VALUE=DATE", f"{start:%Y%m%d}"), _line("DTEND;VALUE=DATE", f"{start + timedelta(days=1):%Y%m%d}")]
    link = f"{settings.base_url}{path}"
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//MahjongNet//EN", "BEGIN:VEVENT", _line("UID", f"{'night' if is_night else 'tournament'}-{of.id}@{settings.domain}"),
             f"DTSTAMP:{utcnow():%Y%m%dT%H%M%SZ}", *when, _line("SUMMARY", f"{name} · {of.club.title}"), *([_line("LOCATION", of.place)] if of.place else []),
             _line("DESCRIPTION", "\n\n".join(filter(None, [of.about, link]))), _line("URL", link, escape=False),
             *(["STATUS:CANCELLED"] if is_night and of.cancelled else []), "END:VEVENT", "END:VCALENDAR"]
    return "\r\n".join(lines) + "\r\n"


def signed_up(t: Tournament) -> int:
    return sum(e.kind == "player" for e in t.entries)


def open_to_sign_up(item: Item) -> bool:
    return not item.is_night and tournaments.signup_open(item.of)

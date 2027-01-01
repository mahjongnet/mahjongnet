"""A club's calendar: its tournaments, and the game nights that its organizers put there. People say whether they're coming to those.

A club can invite others to a game night. It's in their calendars once one of their organizers has accepted. The one that invited them
stays in charge of it, and the casual games that are opened from its page are that club's.

A game night is at a day and time of the place where it's held, like a tournament. The server doesn't know what time it is there."""

from __future__ import annotations

import calendar
import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from itertools import islice

from sqlalchemy import false, func, select, true
from sqlalchemy.orm import Session

from . import clubs, push, tournaments, venues, zones
from .accounts import clean_line, clean_text
from .config import settings
from .errors import ServiceError
from .lang import day, later, tr
from .models import Attendance, Club, Entry, GameNight, NightGuest, NightSeries, Round, SignUp, Tournament, User, Venue, utcnow

SOON = 14                                                            # days
AHEAD = 70                                                           # days for which one that repeats is in the calendar
EVERY = {"week": later("Every week"), "two-weeks": later("Every two weeks"), "month": later("Every month, on the same weekday")}
HOURS = 4                                                            # that a game night takes if it doesn't say


@dataclass(frozen=True)
class Item:
    """Something in the calendar."""
    of: Tournament | GameNight | SignUp
    is_night: bool
    away: bool = False                                               # a tournament on another server

    @property
    def date(self) -> str:
        return self.of.date


def _today() -> str:
    """Yesterday counts, as it may still be that day where it's held."""
    return (date.today() - timedelta(days=1)).isoformat()


def is_over(night: GameNight) -> bool:
    """For sure, wherever it's held."""
    return night.date < _today()


def ends(night: GameNight) -> datetime:
    """Without a time it's all day long."""
    if not night.time:
        return datetime.fromisoformat(night.date) + timedelta(days=1)
    start = datetime.fromisoformat(f"{night.date}T{night.time}")
    if not night.until:
        return start + timedelta(hours=HOURS)
    end = datetime.fromisoformat(f"{night.date}T{night.until}")
    return end + timedelta(days=end <= start)                        # after midnight


def has_ended(night: GameNight) -> bool:
    """By the reader's clock. From then on it isn't among those to come."""
    return ends(night) <= zones.now()


def _coming(db: Session, most: int, *which) -> list[GameNight]:
    """The next game nights that haven't ended. One from yesterday may still be going on."""
    found = db.scalars(select(GameNight).where(GameNight.date >= (zones.today() - timedelta(days=1)).isoformat(), ~GameNight.cancelled, *which).order_by(GameNight.date, GameNight.time, GameNight.id))
    return list(islice((night for night in found if not has_ended(night)), most))


def _of(ids: Iterable[int]):
    """Those of some clubs, and those that they're invited to and have accepted."""
    ids = list(ids)
    return GameNight.club_id.in_(ids) | GameNight.guests.any(NightGuest.club_id.in_(ids) & NightGuest.accepted)


def month(text: str) -> date:
    """The first day of the month that an address names, such as 2027-01, or of this one."""
    found = re.fullmatch(r"(\d{4})-(\d\d)", text)
    if found and 1900 <= int(found[1]) <= 2200 and 1 <= int(found[2]) <= 12:
        return date(int(found[1]), int(found[2]), 1)
    return zones.today().replace(day=1)


def weeks(first: date) -> list[list[int]]:
    """The days of a month in weeks from Monday on. 0 for those of another month."""
    return calendar.Calendar().monthdayscalendar(first.year, first.month)


def moved(first: date, by: int) -> str:
    """Another month, as in the address."""
    at = first.year * 12 + first.month - 1 + by
    return f"{at // 12}-{at % 12 + 1:02}"


def _in_order(tournaments: Iterable[Tournament], nights: Iterable[GameNight]) -> list[Item]:
    return sorted([*(Item(t, False) for t in tournaments), *(Item(n, True) for n in nights)], key=lambda item: (item.date, item.of.time, item.is_night, item.of.id))


def _entered(user: User | None):
    return Tournament.entries.any(Entry.user_id == user.id) if user else false()


def of_month(db: Session, first: date, of: Sequence[Club] | None, user: User | None = None) -> list[Item]:
    """What there is in some clubs, or in all of them. `user`: also the tournaments that they signed up for."""
    like, ids = f"{first:%Y-%m}-%", [club.id for club in of or ()]
    return _in_order(db.scalars(select(Tournament).where(Tournament.date.like(like), true() if of is None else Tournament.club_id.in_(ids) | _entered(user))),
                     db.scalars(select(GameNight).where(GameNight.date.like(like), true() if of is None else _of(ids))))


def upcoming(db: Session, user: User, of: Sequence[Club], but: Sequence[int], most: int = 2) -> list[Item]:
    """What's next for somebody: in their clubs, and the tournaments that they signed up for. Or any tournament here, if they have no club. `but`: those that are shown already."""
    ids, today = [club.id for club in of], zones.today().isoformat()
    lately = Tournament.rounds.any(Round.started_at.is_not(None)) & (Tournament.date >= (zones.today() - timedelta(days=2)).isoformat())                    # it goes on tomorrow
    theirs = Tournament.club_id.in_(ids) | _entered(user) if of else true()
    return _in_order(db.scalars(select(Tournament).where(theirs, Tournament.finished_at.is_(None), (Tournament.date >= today) | lately, Tournament.id.not_in(but))
                                .order_by(Tournament.date, Tournament.time, Tournament.id).limit(most)),
                     _coming(db, most, _of(ids)))[:most]


def with_away(items: Sequence[Item], away: Sequence[SignUp], most: int = 2) -> list[Item]:
    return sorted([*items, *(Item(s, False, True) for s in away)], key=lambda item: (item.date, item.of.time))[:most]


def soon(db: Session, of: Sequence[Club], most: int = 3) -> list[GameNight]:
    """The next game nights of some clubs."""
    until = (date.today() + timedelta(days=SOON)).isoformat()
    return _coming(db, most, _of(club.id for club in of), GameNight.date <= until)


def at(db: Session, venue: Venue, most: int = 10) -> list[Item]:
    """What's still to come at a venue."""
    return _in_order(db.scalars(select(Tournament).where(Tournament.venue_id == venue.id, Tournament.finished_at.is_(None), Tournament.date >= _today()).order_by(Tournament.date, Tournament.time, Tournament.id).limit(most)),
                     _coming(db, most, GameNight.venue_id == venue.id))[:most]


def find(club: Club, number: int) -> GameNight | None:
    return next((night for night in club.nights if night.id == number), None)


def values_of(night: GameNight | None, again: bool = False) -> dict[str, str]:
    """What the form shows. `again`: for another one, a week later."""
    if night is None:
        return dict.fromkeys(("title", "date", "time", "until", "venue", "place", "about", "every", "ends"), "") | {"title": tr("Game night")}
    on = date.fromisoformat(night.date)
    while again and (on <= date.fromisoformat(night.date) or on < zones.today()):
        on += timedelta(days=7)
    return {"title": night.title, "date": on.isoformat(), "time": night.time, "until": night.until, "venue": str(night.venue_id or ""), "place": "" if night.venue_id else night.place, "about": night.about, "every": "", "ends": ""}


def _day(text: str) -> date:
    try:
        on = date.fromisoformat(text)
        if not 1900 <= on.year <= 2200:
            raise ValueError
        return on
    except ValueError:
        raise ServiceError(tr("Pick a date.")) from None


def _read(db: Session, values: Mapping[str, str]) -> dict:
    title = clean_line(values.get("title", ""), 100)
    if not title:
        raise ServiceError(tr("It needs a name."))
    on = _day(values.get("date", ""))
    times = [values.get(key, "").strip()[:5] for key in ("time", "until")]
    if any(time and not re.fullmatch(r"([01][0-9]|2[0-3]):[0-5][0-9]", time) for time in times):
        raise ServiceError(tr("Write the time like this: 19:00."))
    if times[1] and not times[0]:
        raise ServiceError(tr("Say when it starts, too."))
    return {"title": title, "date": on.isoformat(), "time": times[0], "until": times[1], **venues.chosen(db, values), "about": clean_text(values.get("about", ""))}


def create(db: Session, club: Club, user: User, values: Mapping[str, str], invited: Sequence[str] = ()) -> GameNight:
    """`invited`: the names of other clubs."""
    found, every = _read(db, values), values.get("every", "")
    night = GameNight(club=club, created_by_id=user.id, **found)
    db.add(night)
    guests = _invited(db, club, user, invited)
    asked = _invite([night], guests)
    if every in EVERY:
        first, ends = _day(found["date"]), values.get("ends", "")
        if ends and _day(ends) <= first:
            raise ServiceError(tr("The last day has to be after the first one."))
        if first < date.today() - timedelta(days=1):
            raise ServiceError(tr("One that repeats can't start in the past."))
        night.series = NightSeries(club=club, every=every, nth=(first.day - 1) // 7 + 1, last_date=found.pop("date"), ends=ends, details=found, guests={str(c.id): yes for c, yes in guests.items()})
        db.flush()
        extend(db, night.series)
    db.commit()
    _tell_invited(db, night, asked, user.id)
    return night


def change(db: Session, night: GameNight, values: Mapping[str, str], those_after: bool = False, by: User | None = None, invited: Sequence[str] | None = None) -> None:
    """`those_after`: also all that come after it, if it repeats, except for their dates. `by`: who did it. They get no notification, as below.
    `invited`: the names of all the other clubs that are. None: as before."""
    found = _read(db, values)
    before = {n.id: (n.date, n.time, n.place) for n in [night, *(_after(night) if those_after else [])]}
    also = _after(night) if those_after else []
    night.date = found.pop("date")
    for one in [night, *also]:
        for key, value in found.items():
            setattr(one, key, value)
    if those_after and night.series:
        night.series.details = found
    asked = []
    if invited is not None and by:
        guests = _invited(db, night.club, by, invited)
        asked = _invite([night, *also], guests)
        if those_after and night.series:
            known = night.series.guests
            night.series.guests = {str(c.id): yes or known.get(str(c.id), False) for c, yes in guests.items()}
    moved = [n for n in [night, *also] if before[n.id] != (n.date, n.time, n.place)]
    for n in moved:
        for a in n.coming:
            a.reminded_at = None
    db.commit()
    _tell_invited(db, night, asked, by and by.id)
    told = set()
    for n in moved:                                                  # everyone once, about the first that they're coming to
        if not n.cancelled and not is_over(n):
            _tell(db, n, {a.user_id for a in n.coming} - told, lambda: " · ".join(filter(None, [tr("The time or the place has changed"), day(n.date), n.time, n.place])), by and by.id)
            told |= {a.user_id for a in n.coming}


def _tell(db: Session, night: GameNight, people: Iterable[int], say: Callable[[], str], by: int | None) -> None:
    title = night.title
    push.tell(db, people, "event", lambda: (title, say()), night.path, but=by)


def _tell_gone(db: Session, title: str, on: str, club: Club, people: Iterable[int], by: int | None) -> None:
    push.tell(db, people, "event", lambda: (title, f'{tr("This is cancelled.")} {day(on)}'), f"{club.path}/calendar?month={on[:7]}", but=by, tag=f"{club.path}/{on}")


# ---- those that repeat ----------------------------------------------------------------------------


def _next(series: NightSeries, on: date) -> date:
    if series.every != "month":
        return on + timedelta(days=14 if series.every == "two-weeks" else 7)
    month = date.fromisoformat(moved(on.replace(day=1), 1) + "-01")
    same = month + timedelta(days=(on.weekday() - month.weekday()) % 7 + 7 * (series.nth - 1))
    return same if same.month == month.month else same - timedelta(days=7)                               # there's no fifth one


def extend(db: Session, series: NightSeries) -> None:
    """Puts the next ones into the calendar. One that was deleted isn't made again. The caller commits."""
    until = date.today() + timedelta(days=AHEAD)
    while (on := _next(series, date.fromisoformat(series.last_date))) <= until and (not series.ends or on.isoformat() <= series.ends):
        series.last_date = on.isoformat()
        if series.last_date >= _today():                             # the server may have been off for long
            guests = [NightGuest(club_id=club.id, accepted=series.guests[str(club.id)]) for club in db.scalars(select(Club).where(Club.id.in_([int(n) for n in series.guests])))]
            db.add(GameNight(club_id=series.club_id, series=series, date=series.last_date, guests=guests, **series.details))


def extend_all(db: Session) -> None:
    """Now and then: see chores.py."""
    for series in db.scalars(select(NightSeries)).all():
        extend(db, series)
        if series.ends and _next(series, date.fromisoformat(series.last_date)).isoformat() > series.ends and not any(n.date >= _today() for n in series.nights):
            _forget(db, series)
    db.commit()


def _forget(db: Session, series: NightSeries) -> None:
    for night in list(series.nights):
        night.series = None
    db.delete(series)


def _after(night: GameNight) -> list[GameNight]:
    return [n for n in night.series.nights if (n.date, n.id) > (night.date, night.id)] if night.series else []


def stop(db: Session, night: GameNight, by: int | None = None) -> int:
    """It's the last one, and those after it are gone. How many people had said that they're coming to one of those."""
    if night.series is None:
        return 0
    those, series = _after(night), night.series
    first = {a.user_id: (n.title, n.date) for n in reversed(those) if not n.cancelled for a in n.coming}
    people, club = {a.user_id for n in those for a in n.coming}, night.club
    for n in those:
        db.delete(n)
    db.flush()
    db.refresh(series)
    _forget(db, series)
    db.commit()
    for who, (title, on) in first.items():
        _tell_gone(db, title, on, club, [who], by)
    return len(people)


def cancel(db: Session, night: GameNight, off: bool, by: int | None = None) -> None:
    changed, night.cancelled = night.cancelled != off, off
    db.commit()
    if changed and not is_over(night):
        _tell(db, night, [a.user_id for a in night.coming], lambda: f'{tr("This is cancelled.") if off else tr("It\'s on after all")} · {day(night.date)}', by)


def delete(db: Session, night: GameNight, by: int | None = None) -> None:
    title, on, club, people = night.title, night.date, night.club, [] if night.cancelled or is_over(night) else [a.user_id for a in night.coming]
    db.delete(night)
    db.commit()
    _tell_gone(db, title, on, club, people, by)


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
    """Everyone sees how many are coming. Where people will be on some evening is only for the clubs, and for who's coming too."""
    return any(clubs.belongs(club, user) for club in [night.club, *guests_of(night)]) or user is not None and (user.powers or any(a.user_id == user.id for a in night.coming))


# ---- clubs that are invited ------------------------------------------------------------------------


def guests_of(night: GameNight) -> list[Club]:
    """The clubs that have accepted. Everyone sees them."""
    return sorted((g.club for g in night.guests if g.accepted), key=lambda club: club.title.casefold())


def hosts(night: GameNight) -> str:
    """Whose it is, and who's invited."""
    return tr("{club} with {others}", club=night.club.title, others=", ".join(club.title for club in others)) if (others := guests_of(night)) else night.club.title


def others(db: Session, club: Club) -> Sequence[Club]:
    """Those that it can invite."""
    return db.scalars(select(Club).where(Club.local, Club.id != club.id).order_by(func.lower(Club.title))).all()


def _invited(db: Session, club: Club, user: User, names: Sequence[str]) -> dict[Club, bool]:
    """Whether they've accepted already: whoever invites them runs them, too."""
    found = {c: clubs.own_role(c, user) == "organizer" for c in others(db, club) if c.name in names}
    if len(found) < len(set(names)):
        raise ServiceError(tr("Choose one of the clubs on this server."))
    return found


def _invite(those: Sequence[GameNight], guests: Mapping[Club, bool]) -> list[Club]:
    """Just these clubs from now on. Those that were asked now and have to answer."""
    asked = []
    for night in those:
        known = {g.club_id: g for g in night.guests}
        for guest in known.values():
            if guest.club not in guests:
                night.guests.remove(guest)
        for club, yes in guests.items():
            if club.id not in known:
                night.guests.append(NightGuest(club=club, accepted=yes))
                if not yes and club not in asked:
                    asked.append(club)
    return asked


def _organizers(club: Club) -> list[int]:
    return [r.user_id for r in club.roles if r.role == "organizer"]


def _tell_invited(db: Session, night: GameNight, asked: Sequence[Club], by: int | None) -> None:
    for club in asked if not is_over(night) else []:
        push.tell(db, _organizers(club), "club", lambda: (club.title, tr("{club} invites your club: {title}", club=night.club.title, title=night.title)), club.path, but=by, tag=f"{club.path}{night.path}")


def invitations(db: Session, club: Club) -> list[GameNight]:
    """What it's invited to and hasn't answered. Of one that repeats only the next."""
    found: dict[object, GameNight] = {}
    for night in db.scalars(select(GameNight).where(GameNight.guests.any((NightGuest.club_id == club.id) & ~NightGuest.accepted), GameNight.date >= _today(), ~GameNight.cancelled).order_by(GameNight.date, GameNight.time, GameNight.id)):
        found.setdefault(night.series_id or -night.id, night)
    return list(found.values())


def answer(db: Session, night: GameNight, club: Club, yes: bool, by: int | None = None) -> None:
    """Accept, decline, or take the club out again. If it repeats, that's for all that are still to come."""
    series, before = night.series, next((g.accepted for g in night.guests if g.club_id == club.id), None)
    if before is None:
        raise ServiceError(tr("Your club isn't invited to this any more."), 409)
    for one in {night, *(n for n in (series.nights if series else []) if n.date >= _today())}:
        for guest in [g for g in one.guests if g.club_id == club.id]:
            if yes:
                guest.accepted = True
            else:
                one.guests.remove(guest)
    if series and str(club.id) in series.guests:
        series.guests = {**series.guests, str(club.id): True} if yes else {key: value for key, value in series.guests.items() if key != str(club.id)}
    db.commit()
    if yes != before or not yes:
        push.tell(db, _organizers(night.club), "club", lambda: (night.title, tr("{club} has accepted the invitation.", club=club.title) if yes else tr("{club} isn't taking part.", club=club.title)), night.path, but=by, tag=f"{night.path}{club.path}")


# ---- tables --------------------------------------------------------------------------------------


def can_play(night: GameNight) -> bool:
    """Whether tables can be opened for it: from its day on, and until the day after, for those who forgot."""
    return not night.cancelled and night.date <= zones.today().isoformat() and not is_over(night)


def to_play_at(db: Session, number: int) -> GameNight:
    night = db.get(GameNight, number)
    if night is None or not can_play(night):
        raise ServiceError(tr("No tables can be opened for this game night now."))
    return night


def going_on(db: Session, user: User) -> list[GameNight]:
    """Today's, in their clubs or where they said they're coming."""
    theirs = _of(role.club_id for role in clubs.of_user(db, user)) | GameNight.coming.any(Attendance.user_id == user.id)
    return [night for night in _coming(db, 5, theirs) if can_play(night)]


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
    if is_night:
        end = ends(of)
    else:
        from . import timetable
        table = timetable.of(of)
        minutes = table.ends - timetable.minute(of.time) if table else of.all_rounds * (of.minutes or of.hands * 8)
        end = start + timedelta(minutes=minutes)
    if of.time:
        when = [_line("DTSTART", f"{start:%Y%m%dT%H%M%S}"), _line("DTEND", f"{end:%Y%m%dT%H%M%S}")]
    else:
        when = [_line("DTSTART;VALUE=DATE", f"{start:%Y%m%d}"), _line("DTEND;VALUE=DATE", f"{start + timedelta(days=1):%Y%m%d}")]
    link = f"{settings.base_url}{path}"
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//MahjongNet//EN", "BEGIN:VEVENT", _line("UID", f"{'night' if is_night else 'tournament'}-{of.id}@{settings.domain}"),
             f"DTSTAMP:{utcnow():%Y%m%dT%H%M%SZ}", *when, _line("SUMMARY", f"{name} · {of.club.title}"), *([_line("LOCATION", ", ".join(filter(None, [of.venue.name, of.venue.address, of.venue.town])) if of.venue else of.place)] if of.place else []), *([f"GEO:{of.venue.lat};{of.venue.lon}"] if of.venue and of.venue.lat is not None else []),
             _line("DESCRIPTION", "\n\n".join(filter(None, [of.about, link]))), _line("URL", link, escape=False),
             *(["STATUS:CANCELLED"] if is_night and of.cancelled else []), "END:VEVENT", "END:VCALENDAR"]
    return "\r\n".join(lines) + "\r\n"


def signed_up(t: Tournament) -> int:
    return sum(e.kind == "player" for e in t.entries)


def open_to_sign_up(item: Item) -> bool:
    return not item.is_night and tournaments.signup_open(item.of)

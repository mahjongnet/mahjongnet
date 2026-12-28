"""The day of a tournament: who has arrived, and who has paid. The site doesn't handle any money, it only keeps the list."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from .errors import ServiceError
from .lang import tr
from .models import Entry, Tournament, User, utcnow
from .play import new_code
from .tournaments import check_not_finished


def expected(t: Tournament) -> list[Entry]:
    """Everyone who may come, by name. People on the waiting list too, as they may get a place."""
    return sorted((e for e in t.entries if e.kind != "withdrawn"), key=lambda e: (e.name.casefold(), e.number))


def open_(db: Session, t: Tournament, on: bool) -> None:
    """People can check in themselves, or no longer. The code stays the same, as it may be on a poster."""
    if on:
        check_not_finished(t)
        t.check_in = t.check_in or new_code()
    t.checking_in = on
    db.commit()


def by_code(db: Session, code: str) -> Tournament | None:
    return db.scalar(select(Tournament).where(Tournament.check_in == code.strip().lower())) if code.strip() else None


def can_check_in(t: Tournament) -> bool:
    return t.checking_in and not t.finished_at


def find(t: Tournament, entry_id: int) -> Entry:
    entry = next((e for e in t.entries if e.id == entry_id and e.kind != "withdrawn"), None)
    if entry is None:
        raise ServiceError(tr("They aren't on the list any more. Tell the organizers."), 409)
    return entry


def arrive(db: Session, entry: Entry, here: bool, official: bool = False) -> None:
    """Somebody is there, or was ticked by mistake. Referees and organizers can say so at any time."""
    check_not_finished(entry.tournament)
    if not official and not can_check_in(entry.tournament):
        raise ServiceError(tr("Check-in isn't open now. Tell the organizers that you're here."), 409)
    entry.came_at = (entry.came_at or utcnow()) if here else None
    db.commit()


def pay(db: Session, entry: Entry, user: User, paid: bool) -> None:
    if not paid:
        entry.paid_at, entry.paid_to = None, ""
    elif not entry.paid_at:
        entry.paid_at, entry.paid_to = utcnow(), user.label
    db.commit()

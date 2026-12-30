"""The timetable of a tournament's day. When a round starts or ends late, everything after it moves.

Times are minutes after midnight, where it's played. The server only knows when things happened in UTC, so the organizer's phone says how
far apart the two are when it saves the timetable ("offset", as JavaScript has it). Without that the timetable stays as it was planned."""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy.orm import Session

from . import pace
from .errors import ServiceError
from .lang import tr
from .models import Tournament, utcnow

NUMBERS = {"minutes": (5, 600), "pause": (0, 240), "after": (0, 50), "lunch": (0, 600), "closing": (0, 240)}
DAY, FAR = 24 * 60, 12 * 60                                          # what happened further from the plan than this was on another day, or a try-out
LATE = 5                                                             # minutes that nobody minds


@dataclass
class Row:
    kind: str                                                        # "round", "lunch" or "closing"
    number: int                                                      # of the round
    planned: int
    start: int
    end: int
    stage: str = ""                                                  # if that's the "semifinal" or the "final"
    state: str = ""                                                  # "done", "now" or nothing yet


@dataclass
class Timetable:
    rows: list[Row]
    late: int                                                        # minutes, for what comes next
    over: int                                                        # minutes past when everybody has to be out

    @property
    def ends(self) -> int:
        return self.rows[-1].end

    @property
    def next(self) -> Row | None:
        """The next round, for between two of them."""
        return next((row for row in self.rows if row.kind == "round" and not row.state), None)


def minute(text: str) -> int | None:
    return int(text[:2]) * 60 + int(text[3:]) if re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", text or "") else None


def shown(at: int) -> str:
    return f"{at // 60 % 24:02}:{at % 60:02}"


def defaults(t: Tournament) -> dict[str, str]:
    """What the form shows."""
    usual = {"minutes": t.minutes or t.hands * 8, "pause": 10, "after": t.all_rounds // 2, "lunch": 60, "closing": 15, "until": "", "offset": ""}
    return {"start": t.time or "09:00"} | {key: "" if value is None else str(value) for key, value in {**usual, **(t.plan or {})}.items()}


def save(db: Session, t: Tournament, values: Mapping[str, str]) -> None:
    labels = {"minutes": tr("Minutes for each round"), "pause": tr("Minutes between rounds"), "after": tr("Long break after round"),
              "lunch": tr("Minutes for the long break"), "closing": tr("Minutes for the award ceremony")}
    plan: dict = {}
    for key, (least, most) in NUMBERS.items():
        text = (values.get(key) or "0").strip()
        if not text.isascii() or not text.isdigit() or not least <= int(text) <= most:
            raise ServiceError(tr("{field}: a number from {least} to {most}.", field=labels[key], least=least, most=most))
        plan[key] = int(text)
    start, until, offset = values.get("start", "").strip(), values.get("until", "").strip(), values.get("offset", "").strip()
    if minute(start) is None or until and minute(until) is None:
        raise ServiceError(tr("Write the time like this: 19:00."))
    plan["until"] = until
    plan["offset"] = int(offset) if re.fullmatch(r"-?\d{1,3}", offset) and abs(int(offset)) <= 14 * 60 else None
    t.time, t.plan = start, plan
    db.commit()


def remove(db: Session, t: Tournament) -> None:
    t.plan = None
    db.commit()


def length(plan: dict, rounds: int, minutes: int | None = None) -> int:
    """Of the whole day."""
    gaps = sum(_gap(plan, n) for n in range(1, rounds))
    return rounds * (minutes or plan["minutes"]) + gaps + plan["closing"]


def _gap(plan: dict, n: int) -> int:
    """After a round that isn't the last."""
    return plan["lunch"] if n == plan["after"] and plan["lunch"] else plan["pause"]


def _longer(t: Tournament, minutes: int) -> int:
    """How much longer the rounds after the cut are, together, than if each took so many minutes."""
    return sum(_minutes(t, stage, minutes) - minutes for stage in t.last_stages)


def _minutes(t: Tournament, stage: str, usual: int) -> int:
    """For a round. Those after the cut can have a length of their own."""
    if not stage or t.knockout or t.final_hands is None and t.final_minutes is None:
        return usual
    hands, minutes = t.length_at(stage)
    return minutes or hands * 8


def fits(t: Tournament) -> tuple[int, int]:
    """With how many rounds, or with how many minutes for each, it would be over in time. 0 if there's no way."""
    plan, start, until = t.plan, minute(t.time), minute(t.plan["until"])
    room = until - start + (DAY if until <= start else 0)
    rounds = 0 if t.knockout else next((n for n in range(t.all_rounds - 1, 0, -1) if length(plan, n) + _longer(t, plan["minutes"]) <= room), 0)
    minutes = next((n for n in range(plan["minutes"] // 5 * 5, 9, -5) if length(plan, t.all_rounds, n) + _longer(t, n) <= room), 0)
    return rounds, minutes


def of(t: Tournament, now: datetime | None = None) -> Timetable | None:
    plan, begins, now = t.plan, minute(t.time), now or utcnow()
    if not plan or begins is None:
        return None
    midnight = datetime.fromisoformat(t.date)

    def here(at: datetime | None, planned: int) -> int | None:
        if at is None or plan["offset"] is None:
            return None
        found = int((at - midnight).total_seconds() // 60) - plan["offset"]
        return found if abs(found - planned) <= FAR else None

    rounds, rows, late = {r.number: r for r in t.rounds}, [], 0
    last = max([t.all_rounds, *(r.number for r in t.started)])
    if t.finished_at and t.started:
        last = len(t.started)
    planned = cursor = begins                                        # when the next thing should begin, and when it can
    for n in range(1, last + 1):
        r, stage = rounds.get(n), t.stage_at(n)
        minutes = _minutes(t, stage, plan["minutes"])
        row = Row("round", n, planned, planned, planned + minutes, stage)
        if r and r.started_at:
            row.state = "done" if r.closed_at else "now"
            row.start = here(r.started_at, planned)
            if row.start is None:
                row.start = max(planned, cursor)
                row.end = row.start + minutes
            elif r.closed_at:
                row.end = here(r.closed_at, planned + minutes) or row.start + minutes
            else:
                likely = r.clock_ends or pace.of(r, now).ends_at
                row.end = max(filter(None, [here(likely, planned) or row.start + minutes, here(now, planned)]))
        else:
            waiting = here(now, planned) if not t.finished_at and all(x.closed_at for x in t.started) and n == len(t.started) + 1 else None
            row.start = max(planned, cursor, waiting or 0)           # never earlier than people were told
            row.end = row.start + minutes
            if not late:
                late = row.start - planned
        rows.append(row)
        planned, cursor = planned + minutes, row.end
        if n < last:
            gap = _gap(plan, n)
            if n == plan["after"] and plan["lunch"]:
                over = rounds.get(n + 1)
                rows.append(Row("lunch", n, planned, cursor, max(cursor, planned) + gap, state="done" if over and over.started_at else ""))
            planned, cursor = planned + gap, cursor + gap
    if plan["closing"]:
        start = max(planned, cursor)
        rows.append(Row("closing", last, planned, start, start + plan["closing"], state="done" if t.finished_at else ""))
        late = late or start - planned
    until = minute(plan["until"])
    if until is not None and until <= begins:
        until += DAY
    return Timetable(rows, late if late >= LATE and not t.finished_at else 0, max(0, rows[-1].end - until) if until is not None else 0)

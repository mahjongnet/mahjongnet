"""How fast the tables of a round play: when it will probably be over, and which tables are falling behind."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from statistics import median

from .lang import many
from .models import Round, utcnow

QUIET = timedelta(minutes=12)                                        # without a new hand, that's long for any table
BEHIND = 2                                                           # hands


@dataclass
class Pace:
    ends_at: datetime | None = None                                  # when the last table will probably finish
    late: dict[int, list[str]] = field(default_factory=dict)         # by the number of the table, what's wrong


def of(r: Round | None, now: datetime | None = None) -> Pace:
    """Nothing is known before the first hand, while the clock is paused, or once every table has finished."""
    found, now = Pace(), now or utcnow()
    if r is None or not r.started_at or r.closed_at:
        return found
    if r.clock_ends is None and r.clock_left is not None and r.clock_left < (r.tournament.minutes or 0) * 60:                  # one that nobody ever started doesn't count
        return found
    hands, tables = r.tournament.hands, r.game_tables
    playing = [table for table in tables if not table.done]
    last = {table.number: max((h.created_at for h in table.hands), default=r.started_at) for table in tables}
    speeds = {table.number: (last[table.number] - r.started_at) / table.played for table in tables if table.played}
    if not playing or not speeds:
        return found
    typical = median(speeds.values())
    middle = median(hands if table.done else table.played for table in tables)
    ends = []
    for table in playing:
        n, left, why = table.number, hands - table.played, []
        speed = speeds[n] if table.played >= 3 else typical          # one long hand doesn't say much
        ends.append(max(last[n] + speed, now) + speed * (left - 1))
        if middle - table.played >= BEHIND:
            behind = int(middle - table.played)
            why.append(many("{n} hand behind the others", "{n} hands behind the others", behind))
        quiet = now - last[n]
        if quiet > max(QUIET, typical * 2.5):
            why.append(many("no new hand for {n} minute", "no new hand for {n} minutes", int(quiet.total_seconds() // 60)))
        if r.clock_ends and speed and now < r.clock_ends:
            missed = left - int((r.clock_ends - max(last[n], r.started_at)) / speed) - 1        # the hand that's being played when the time is up still counts
            if missed > 0:
                why.append(many("probably no time for the last hand", "probably no time for the last {n} hands", min(missed, left)))
        if why:
            found.late[n] = why
    found.ends_at = max(ends) if r.clock_ends is None else min(max(ends), max(r.clock_ends, now) + typical)
    return found


def about(at: datetime) -> datetime:
    """To five minutes, as nobody knows it better than that."""
    minutes = round((at.minute + at.second / 60) / 5) * 5
    return at.replace(minute=0, second=0, microsecond=0) + timedelta(minutes=minutes)

"""Seasons of a club: from one day to another everyone starts from zero again, and whoever is first at the end is its champion.

Nothing is kept but the days. The places are worked out from the games, so that a correction counts in a season that's over, too.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, timedelta

from sqlalchemy.orm import Session

from . import rankings, zones
from .accounts import clean_line
from .errors import ServiceError
from .lang import later, tr
from .models import Club, Season
from .nights import moved

COUNTS = {"total": later("Tournaments and casual games"), "tournament": later("Only tournaments"), "casual": later("Only casual games")}
MOST, MOST_LEAST = 100, 100


@dataclass(frozen=True)
class Champion:
    season: Season
    ruleset: str
    lines: list[rankings.Line]                                       # several if they have the same points
    average: bool = False                                            # whether that was the average of a hand


def find(club: Club, number: int) -> Season | None:
    return next((season for season in club.seasons if season.id == number), None)


def is_over(season: Season) -> bool:
    return season.ends < zones.today().isoformat()


def current(club: Club) -> Season | None:
    """The one that's being played. If there are several, the one that ends first."""
    today = zones.today().isoformat()
    return min((s for s in club.seasons if s.starts <= today <= s.ends), key=lambda s: s.ends, default=None)


def values_of(club: Club, season: Season | None) -> dict[str, str]:
    """What the form shows. A new one starts after the last, and is as long."""
    if season:
        return {"name": season.name, "starts": season.starts, "ends": season.ends, "counts": season.counts, "least": str(season.least or "")}
    if club.seasons:
        last = club.seasons[0]
        old, end = date.fromisoformat(last.starts), date.fromisoformat(last.ends)
        start, after = end + timedelta(days=1), end + timedelta(days=1)
        months = (after.year - old.year) * 12 + after.month - old.month
        until = date.fromisoformat(moved(start.replace(day=1), months) + "-01") if start.day == old.day == 1 else start + (after - old)                   # whole months stay whole ones
        return {"name": "", "starts": start.isoformat(), "ends": (until - timedelta(days=1)).isoformat(), "counts": last.counts, "least": str(last.least or "")}
    start = zones.today().replace(day=1)
    return {"name": "", "starts": start.isoformat(), "ends": (date.fromisoformat(moved(start, 3) + "-01") - timedelta(days=1)).isoformat(), "counts": "total", "least": ""}


def _read(values: Mapping[str, str]) -> dict:
    name = clean_line(values.get("name", ""), 60)
    if not name:
        raise ServiceError(tr("It needs a name."))
    try:
        starts, ends = (date.fromisoformat(values.get(key, "")) for key in ("starts", "ends"))
        if not 1900 <= starts.year <= ends.year <= 2200:
            raise ValueError
    except ValueError:
        raise ServiceError(tr("Say on which day it starts, and on which it ends.")) from None
    if ends < starts:
        raise ServiceError(tr("It can't end before it starts."))
    least = values.get("least", "").strip() or "0"
    if not (least.isascii() and least.isdigit()) or int(least) > MOST_LEAST:
        raise ServiceError(tr("The fewest games for a place are a number up to {n}.", n=MOST_LEAST))
    if values.get("counts") not in COUNTS:
        raise ServiceError(tr("Choose what counts."))
    return {"name": name, "starts": starts.isoformat(), "ends": ends.isoformat(), "counts": values["counts"], "least": int(least)}


def save(db: Session, club: Club, season: Season | None, values: Mapping[str, str]) -> Season:
    found = _read(values)
    if season is None:
        if len(club.seasons) >= MOST:
            raise ServiceError(tr("A club can have {n} seasons at most.", n=MOST))
        season = Season(club=club, **found)
        db.add(season)
    for key, value in found.items():
        setattr(season, key, value)
    db.commit()
    return season


def delete(db: Session, season: Season) -> None:
    db.delete(season)
    db.commit()


def top(db: Session, season: Season, most: int = 3) -> rankings.Board:
    """Of the ruleset that was played the most."""
    board = rankings.board(db, season.club, by=season.counts, season=season)
    return rankings.Board(board.ruleset, board.rulesets, [line for line in board.lines if line.rank and line.rank <= most][:most], False, board.average, board.enough)


def champions(db: Session, club: Club) -> list[Champion]:
    """Of the seasons that are over, the latest first."""
    found = []
    for season in club.seasons:
        if is_over(season):
            for ruleset in rankings.board(db, club, by=season.counts, season=season).rulesets:
                board = rankings.board(db, club, ruleset=ruleset, by=season.counts, season=season)
                if lines := [line for line in board.lines if line.rank == 1]:
                    found.append(Champion(season, ruleset, lines, board.average))
    return found

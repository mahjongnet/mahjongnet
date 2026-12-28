"""Tournaments: their rules, their players, and the seating of each round."""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Mapping
from dataclasses import asdict
from datetime import date

from sqlalchemy.orm import Session

from . import seating
from .accounts import clean_line
from .errors import ServiceError
from .lang import later, tr
from .models import Club, Entry, GameTable, Round, Seat, Tournament, User, utcnow
from .scoring import standings, zung_jung

RULESETS = {"zung-jung": "Zung Jung"}
KINDS = {"player": later("Playing"), "substitute": later("Substitute"), "withdrawn": later("Withdrawn")}
SEATINGS = {"random": later("Random"), "score": later("By score")}

# What organizers choose between, the default first.
CHOICES = {
    "seating": SEATINGS,
    "score_entry": {"table": later("One player at each table"), "officials": later("Only referees and organizers")},
    "ranking": {"square-root": later("Square-root match points"), "raw": later("Raw points")},
    "ties": {"raw-total": later("Total raw points, then a shared rank"), "shared": later("A shared rank straight away")},
    "penalties": {"raw": later("Raw points"), "match": later("Match points")},
    "minimum": {"0": later("None"), "5": later("5 points")},
    "listed_limit": {"full": later("Pay their full value"), "capped": later("Cap at 320")},
}
SCORING = ("ranking", "ties", "penalties", "minimum", "listed_limit")    # these can't change once a round has started
NUMBERS = {"rounds_planned": (1, 50), "hands": (1, 64), "minutes": (5, 600)}
DEFAULTS = {"rounds_planned": "4", "hands": "8", "minutes": "60"} | {key: next(iter(options)) for key, options in CHOICES.items()}
MOST_PLAYERS = 400


# ---- the rules ------------------------------------------------------------------------------------


def values_of(t: Tournament) -> dict[str, str]:
    """What a tournament's form shows."""
    return {"name": t.name, "date": t.date, "place": t.place, "rounds_planned": str(t.rounds_planned), "hands": str(t.hands),
            "minutes": str(t.minutes or ""), "seating": t.seating, "score_entry": t.score_entry,
            **{key: str(value) for key, value in {**t.ranking, **t.scoring}.items()}}


def new_values(club: Club) -> dict[str, str]:
    known = {key: value for key, value in (club.preset or {}).items() if key in DEFAULTS and (key not in CHOICES or value in CHOICES[key])}
    return {"name": "", "date": date.today().isoformat(), "place": "", **DEFAULTS, **known}


def _read(values: Mapping[str, str]) -> dict:
    """A form's values as they're kept."""
    name = clean_line(values.get("name", ""), 100)
    if not name:
        raise ServiceError(tr("The tournament needs a name."))
    try:
        day = date.fromisoformat(values.get("date", "")).isoformat()
    except ValueError:
        raise ServiceError(tr("Pick a date for the tournament.")) from None
    labels = {"rounds_planned": tr("Rounds"), "hands": tr("Hands in each round"), "minutes": tr("Minutes for each round")}
    numbers = {}
    for key, (least, most) in NUMBERS.items():
        text = values.get(key, "").strip()
        if key == "minutes" and not text:
            numbers[key] = None
            continue
        if not re.fullmatch(r"[0-9]{1,4}", text) or not least <= int(text) <= most:
            raise ServiceError(tr("{what}: from {least} to {most}.", what=labels[key], least=least, most=most))
        numbers[key] = int(text)
    chosen = {}
    for key, options in CHOICES.items():
        chosen[key] = values.get(key, DEFAULTS[key])
        if chosen[key] not in options:
            raise ServiceError(tr("That can't be done."))
    return {
        "name": name, "date": day, "place": clean_line(values.get("place", ""), 120), **numbers,
        "seating": chosen["seating"], "score_entry": chosen["score_entry"],
        "ranking": asdict(standings.Options(chosen["ranking"], chosen["ties"], chosen["penalties"])),
        "scoring": asdict(zung_jung.Options(int(chosen["minimum"]), chosen["listed_limit"])),
    }


def create(db: Session, club: Club, user: User, values: Mapping[str, str], keep: bool = False) -> Tournament:
    """`keep`: the club's next tournaments start with these rules."""
    t = Tournament(club=club, created_by_id=user.id, **_read(values))
    db.add(t)
    db.flush()
    if keep:
        _keep(t)
    db.commit()
    return t


def change(db: Session, t: Tournament, values: Mapping[str, str], keep: bool = False) -> None:
    if t.started:
        values = {**values, **{key: value for key, value in values_of(t).items() if key in SCORING}}
    new = _read(values)
    if new["rounds_planned"] < len(t.rounds):
        raise ServiceError(tr("Round {n} has been drawn already, so there can't be fewer rounds than that.", n=len(t.rounds)))
    for key, value in new.items():
        setattr(t, key, value)
    if keep:
        _keep(t)
    db.commit()


def _keep(t: Tournament) -> None:
    t.club.preset = {key: value for key, value in values_of(t).items() if key in DEFAULTS}


def delete(db: Session, t: Tournament) -> None:
    if t.started:
        raise ServiceError(tr("A tournament can't be deleted once a round has started."))
    t.rounds.clear()
    db.flush()
    db.delete(t)
    db.commit()


# ---- players --------------------------------------------------------------------------------------


def _players_changed(t: Tournament) -> bool:
    """A round that's being prepared has to be drawn again. Whether there was one."""
    if t.draft is None:
        return False
    t.rounds.remove(t.draft)
    return True


def add_players(db: Session, t: Tournament, text: str) -> tuple[int, list[str], bool]:
    """One on each line, numbered or not. How many there were, which names are now there twice, and whether a draft was lost."""
    names = [clean_line(re.sub(r"^\s*(?:\d+\s*[.)]|[-*•])\s*", "", line), 60) for line in text[:100_000].splitlines()]
    names = [name for name in names if name]
    if not names:
        raise ServiceError(tr("Write at least one name."))
    if len(t.entries) + len(names) > MOST_PLAYERS:
        raise ServiceError(tr("A tournament can have {n} players at most.", n=MOST_PLAYERS))
    number = max((e.number for e in t.entries), default=0)
    for name in names:
        number += 1
        t.entries.append(Entry(number=number, name=name))
    lost = _players_changed(t)
    db.commit()
    counts = Counter(e.name.casefold() for e in t.entries)
    twice = {name.casefold(): name for name in names if counts[name.casefold()] > 1}
    return len(names), list(twice.values()), lost


def rename(db: Session, entry: Entry, name: str) -> None:
    name = clean_line(name, 60)
    if not name:
        raise ServiceError(tr("Write at least one name."))
    entry.name = name
    db.commit()


def set_kind(db: Session, entry: Entry, kind: str) -> bool:
    """Whether a draft was lost."""
    if kind not in KINDS:
        raise ServiceError(tr("That can't be done."))
    lost = kind != entry.kind and _players_changed(entry.tournament)
    entry.kind = kind
    db.commit()
    return lost


def remove(db: Session, entry: Entry) -> bool:
    """Whether a draft was lost."""
    t = entry.tournament
    if any(seat.round.started_at for seat in entry.seats) or any(p.entry_id == entry.id for r in t.rounds for p in r.penalties):
        raise ServiceError(tr("{name} has been seated already. Mark them as withdrawn instead.", name=entry.name))
    lost = _players_changed(t)
    db.flush()
    db.expire(entry, ["seats"])
    t.entries.remove(entry)
    db.commit()
    return lost


# ---- rounds ---------------------------------------------------------------------------------------


def _seating(r: Round) -> seating.Seating:
    return seating.Seating([tuple(seat.entry_id for seat in table) for table in r.tables], [seat.entry_id for seat in r.sitting_out])


def leaderboard(t: Tournament) -> list[standings.Standing]:
    """Everyone's place so far, with entries as players. Substitutes aren't ranked. While a round is open it's provisional."""
    entries = {e.id: e for e in t.entries if e.kind != "substitute"}
    scores = [{entries[seat.entry_id]: seat.points for seat in r.seats if seat.points is not None and seat.entry_id in entries}
              for r in t.started]
    penalties = [standings.Penalty(entries[p.entry_id], n, p.points, p.off) for n, r in enumerate(t.started) for p in r.penalties
                 if not p.removed_by and p.entry_id in entries]
    return standings.standings(entries.values(), scores, penalties, standings.Options(**t.ranking))


def check_not_finished(t: Tournament) -> None:
    if t.finished_at:
        raise ServiceError(tr("This tournament is finished. An organizer can open it again."), 403)


def _expect(t: Tournament, number: int, here: Round | None) -> None:
    """Refuse what was asked on a page that somebody else has made out of date."""
    if (here.number if here else len(t.rounds) + 1) != number:
        raise ServiceError(tr("Somebody else has changed this round. Look at it again first."), 409)


def draw(db: Session, t: Tournament, number: int, how: str) -> Round:
    """Prepare the next round, or prepare it again."""
    if how not in SEATINGS:
        raise ServiceError(tr("That can't be done."))
    draft = t.draft
    _expect(t, number, draft)
    check_not_finished(t)
    if t.open_round:
        raise ServiceError(tr("Close round {n} first.", n=t.open_round.number))
    if draft is None and number > t.rounds_planned:
        raise ServiceError(tr("All {n} rounds have been drawn. To play more, change the number of rounds.", n=t.rounds_planned))
    players = [e.id for e in t.entries if e.kind == "player"]
    substitutes = [e.id for e in t.entries if e.kind == "substitute"]
    if len(players) + min(len(substitutes), 3) < 4 or not players:
        raise ServiceError(tr("A round needs at least four players."))
    found = seating.draw(players, substitutes, [_seating(r) for r in t.started], {s.player.id: s.rank for s in leaderboard(t)} if how == "score" else None)
    if draft is None:
        draft = Round(number=number, seating=how)
        t.rounds.append(draft)
    else:
        draft.seating = how
        draft.seats.clear()
        db.flush()
    draft.seats += [Seat(entry_id=player, table=n, seat=seat) for n, table in enumerate(found.tables, 1) for seat, player in enumerate(table)]
    draft.seats += [Seat(entry_id=player, table=0, seat=seat) for seat, player in enumerate(found.sitting_out)]
    db.commit()
    db.refresh(draft)
    return draft


def _draft(t: Tournament, number: int) -> Round:
    if t.draft is None:
        raise ServiceError(tr("This round has started, so its seats can't change."), 409)
    _expect(t, number, t.draft)
    return t.draft


def swap(db: Session, t: Tournament, number: int, one: int, other: int) -> None:
    """Two people in the round that's being prepared take each other's seats."""
    r = _draft(t, number)
    a, b = (next((seat for seat in r.seats if seat.id == n), None) for n in (one, other))
    if a is None or b is None or a is b:
        raise ServiceError(tr("Pick two different players."))
    (a.table, a.seat), (b.table, b.seat) = (b.table, b.seat), (a.table, a.seat)
    db.commit()
    db.refresh(r)


def start(db: Session, t: Tournament, number: int) -> Round:
    """Everyone can see it from now on, and the scoring rules are fixed."""
    r = _draft(t, number)
    check_not_finished(t)
    r.started_at = utcnow()
    r.game_tables = [GameTable(number=n) for n in range(1, len(r.tables) + 1)]
    db.commit()
    return r


def meeting_again(t: Tournament, r: Round) -> int:
    return len(seating.meeting_again(_seating(r), [_seating(x) for x in t.started if x.number < r.number]))


def close(db: Session, t: Tournament, number: int, sure: bool = False) -> None:
    """From now on only officials can change the round's scores."""
    r = t.open_round
    if r is None or r.number != number:
        raise ServiceError(tr("Somebody else has changed this round. Look at it again first."), 409)
    if not sure and not all(table.done for table in r.game_tables):
        raise ServiceError(tr("Some tables haven't finished. Tick the box to close the round anyway."))
    r.closed_at = utcnow()
    db.commit()


def reopen(db: Session, t: Tournament, number: int) -> None:
    check_not_finished(t)
    r = t.rounds[-1] if t.rounds else None
    if r is None or r.number != number or not r.closed_at:
        raise ServiceError(tr("Only the latest round can be opened again, before the next one is drawn."), 409)
    r.closed_at = None
    db.commit()


def finish(db: Session, t: Tournament) -> None:
    if not t.started or t.open_round:
        raise ServiceError(tr("Close the round that's being played first."))
    if t.draft:
        t.rounds.remove(t.draft)
    t.finished_at = t.finished_at or utcnow()
    db.commit()


def unfinish(db: Session, t: Tournament) -> None:
    t.finished_at = None
    db.commit()

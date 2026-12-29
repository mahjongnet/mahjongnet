"""What was changed in a game after the fact, for everyone to see: corrected and removed hands, other players, reopened rounds.

Corrections of hands are kept with the hand, and penalties by themselves. Everything else is an Edit.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime

from .models import CasualGame, CasualHand, Edit, GameTable, Hand, Tournament, User

PAGE = 100


@dataclass(frozen=True)
class Entry:
    """One line. `what`: an Edit's, or "corrected", "removed" or "restored" (a hand) or "penalty". `before` and `after` have a hand's result, value and changes."""
    at: datetime
    who: str
    what: str
    data: dict = field(default_factory=dict)
    round: int | None = None
    table: int | None = None
    path: str = ""                                                   # of the table
    hand: int | None = None                                          # its number, unless it was removed
    names: Sequence[str] = ()
    before: dict | None = None
    after: dict | None = None
    stage: str = ""                                                  # of the round, if that's the semifinal or the final


def _kept(hand: Hand | CasualHand) -> dict:
    return {"result": hand.result, "value": hand.value, "changes": hand.changes}


def _sorted(found: list[Entry], t: Tournament | None = None) -> list[Entry]:
    if t:
        found = [replace(e, stage=t.stage_at(e.round)) if e.round else e for e in found]
    return sorted(found, key=lambda e: e.at, reverse=True)


def of_casual(game: CasualGame) -> list[Entry]:
    """The latest first."""
    labels, numbers = {p.id: p.label for p in game.players}, {hand.id: n for n, hand in enumerate(game.hands, 1)}
    found = [Entry(e.at, e.who or game.owner.label, e.what, e.data, hand=numbers.get(e.data.get("hand"))) for e in game.edits]
    for hand in game.all_hands:
        names = [labels[n] for n in hand.seats]
        for n, change in enumerate(hand.history):
            last = n == len(hand.history) - 1
            after = None if change.get("gone") or last and hand.removed else _kept(hand) if last else hand.history[n + 1]
            back = bool(change.get("restored"))
            found.append(Entry(datetime.fromisoformat(change["at"]), change.get("by") or game.owner.label, "restored" if back else "corrected" if after else "removed",
                               hand=numbers.get(hand.id), names=names, before=None if back else change, after=after))
    return _sorted(found)


def _hands(table: GameTable) -> list[Entry]:
    names, numbers = [seat.entry.name for seat in table.seats], {hand.id: n for n, hand in enumerate(table.hands, 1)}
    back = [c for hand in table.all_hands for c in hand.history if c.after and "restored" in c.after]
    return [Entry(c.at, c.who, "restored" if c in back else "corrected" if c.after else "removed", round=table.round.number, table=table.number, path=table.path,
                  hand=numbers.get(hand.id), names=names, before=None if c in back else c.before, after=c.after) for hand in table.all_hands for c in hand.history]


def _edits(t: Tournament) -> list[Entry]:
    paths = {(r.number, table.number): table.path for r in t.started for table in r.game_tables}
    return [Entry(e.at, e.who, e.what, e.data, e.round, e.table, paths.get((e.round, e.table), "")) for e in t.edits]


def of_table(table: GameTable) -> list[Entry]:
    """With what happened to its round."""
    here = table.round.number
    return _sorted(_hands(table) + [e for e in _edits(table.round.tournament) if e.round == here and e.table in (None, table.number)], table.round.tournament)


def of_tournament(t: Tournament) -> list[Entry]:
    found = _edits(t)
    for r in t.started:
        found += [entry for table in r.game_tables for entry in _hands(table)]
        found += [Entry(p.at, p.who, "penalty", {"name": p.entry.name, "points": p.points, "reason": p.reason, "off": p.off}, r.number) for p in r.penalties]
    return _sorted(found, t)


def note(game: Tournament | CasualGame, who: str, what: str, round: int | None = None, table: int | None = None, **data) -> None:
    """The caller commits."""
    game.edits.append(Edit(who=who, what=what, round=round, table=table, data=data))


def forget(game: Tournament | CasualGame, user: User) -> str:
    """Somebody took their account out, so the log doesn't say any more that a guest is them. The guest's name, if it did. The caller commits."""
    theirs = [e for e in game.edits if e.what in ("linked", "unlinked") and e.data["user"] == user.id]
    for edit in theirs:
        game.edits.remove(edit)
    return theirs[-1].data["name"] if theirs and theirs[-1].what == "linked" else ""

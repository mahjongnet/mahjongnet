"""What's printed for a tournament: the rounds that are drawn, those that are planned, and empty forms for the others."""

from __future__ import annotations

from dataclasses import dataclass, field

from . import tournaments
from .models import Entry, Round, Tournament


@dataclass(frozen=True)
class Place:
    """Like a models.Seat. Without an entry somebody writes the name in."""
    table: int
    seat: int
    entry: Entry | None = None


@dataclass(frozen=True)
class Ahead:
    """Like a models.Round that isn't drawn yet. `known`: whether it's planned who sits where."""
    number: int
    stage: str
    hands: int
    known: bool
    tables: list[list[Place]]
    sitting_out: list[Place] = field(default_factory=list)
    main_tables: int = 0
    started_at: None = None

    @property
    def seats(self) -> list[Place]:
        return [place for table in self.tables for place in table] + self.sitting_out


def _tables(t: Tournament, number: int) -> int:
    """How many a round will have, as far as that's known."""
    kinds, stage = [e.kind for e in t.entries], t.stage_at(number)
    players = kinds.count("player")
    everyone = (players + min(-players % 4, kinds.count("substitute"))) // 4
    if t.knockout and t.second_chance != "yes":
        bracket = t.bracket
        return bracket[number - 1] // 4 if number <= len(bracket) else 0
    return tournaments.STAGE_SIZE[stage] // 4 if stage and not t.knockout else everyone


def ahead(t: Tournament) -> list[Ahead]:
    """The rounds that haven't been drawn."""
    if t.finished_at:
        return []
    entries, found = {e.id: e for e in t.entries}, []
    for number, planned in enumerate(tournaments.planned_ahead(t), len(t.rounds) + 1):
        tables = [[Place(n, seat, entries[player]) for seat, player in enumerate(table)] for n, table in enumerate(planned.tables, 1)]
        found.append(Ahead(number, "", t.hands, True, tables, [Place(0, seat, entries[player]) for seat, player in enumerate(planned.sitting_out)]))
    for number in range(len(t.rounds) + len(found) + 1, t.all_rounds + 1):
        stage = t.stage_at(number)
        found.append(Ahead(number, stage, t.length_at(stage)[0], False, [[Place(n, seat) for seat in range(4)] for n in range(1, _tables(t, number) + 1)]))
    return found


def by_name(places: list) -> list:
    return sorted((place for place in places if place.entry), key=lambda place: (place.entry.name.casefold(), place.entry.number))


def expected(t: Tournament) -> list[Entry]:
    """For the sign-in sheet, by name."""
    return sorted((e for e in t.entries if e.kind != "withdrawn"), key=lambda e: (e.name.casefold(), e.number))


def rounds(t: Tournament) -> list[Round | Ahead]:
    return [*t.rounds, *ahead(t)]

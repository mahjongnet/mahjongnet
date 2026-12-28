"""How somebody plays, from the hands of the tournaments and casual games that are over: how often they win, with what, and against whom.

Anyone can see it, like the games it's made from. Each ruleset is by itself, as in rankings.py, which explains how people without an account are told apart.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Hashable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import casual, tournaments, watching
from .models import CasualGame, Tournament, User
from .scoring import deals, orama, riichi

MOST_PATTERNS = 10
MOST_OTHERS = 20
# These come with luck or say how a hand was held, and aren't something that people aim for.
LEFT_OUT = {"riichi": {*riichi.BONUS, "open-hand"}, "mcr": {"flower"}, "zung-jung": set(),
            "orama-108": {key for key in orama.PATTERNS if "joker" in key or "flower" in key}}


@dataclass(frozen=True)
class Deal:
    """A win, or a hand that nobody won. `again`: another win on the same tile as the one before, so it isn't another hand."""
    seats: tuple[Hashable, ...]
    winner: int | None
    discarder: int | None
    value: int
    changes: Sequence[int]
    patterns: tuple[str, ...]
    declared: Sequence[int]                                          # riichi
    again: bool
    at: datetime


@dataclass(frozen=True)
class Table:
    """Four people, or in casual play maybe more, who played together. `places` only if the same four played all of it."""
    path: str
    names: Mapping[Hashable, str]                                    # accounts are known by their ids
    deals: Sequence[Deal]
    places: Mapping[Hashable, int]


@dataclass
class Other:
    """Somebody else at the same tables."""
    name: str
    user: User | None = None
    games: int = 0
    ahead: int = 0                                                   # games in which the person had more points from their hands together
    behind: int = 0
    hands: int = 0
    won: int = 0                                                     # wins on tiles that the other discarded
    lost: int = 0


@dataclass(frozen=True)
class Best:
    value: int
    patterns: Sequence[str]
    path: str
    at: datetime


@dataclass
class Statistics:
    ruleset: str
    rulesets: Sequence[str]                                          # that they've played
    games: int = 0
    hands: int = 0
    wins: int = 0
    drawn: int = 0                                                   # wins with a tile they drew
    given: int = 0                                                   # hands that somebody won on their discard
    worth: int = 0                                                   # all their wins
    points: int = 0                                                  # won and lost in hands
    declared: int = 0                                                # riichi
    declared_won: int = 0
    known: int = 0                                                   # wins of which the patterns are known
    best: Best | None = None
    places: list[int] = field(default_factory=lambda: [0] * 4)
    patterns: list[tuple[str, int]] = field(default_factory=list)
    others: list[Other] = field(default_factory=list)


# Finished games don't change, except if they're opened again or corrected, which gives them another stamp. There's only one server process.
_known: dict[tuple[bool, int], tuple[str, list[Table]]] = {}
MOST_KNOWN = 5000


def _deals(ruleset: str, hands: Sequence, seats: Sequence[tuple[Hashable, ...]]) -> list[Deal]:
    found, declared = [], []
    for hand, who, state in zip(hands, seats, deals.states(ruleset, [h.result for h in hands])):
        result, again = hand.result, bool(state.get("same"))
        if "chombo" in result:                                       # the hand is played again
            continue
        if not again:
            declared = result.get("riichi", [])
        found.append(Deal(who, result["winner"], result.get("discarder"), hand.value, hand.changes, tuple(result.get("patterns", ())), declared, again, hand.created_at))
    return found


def _of_game(game: CasualGame) -> list[Table]:
    keys = {p.id: p.user_id or (game.club_id, game.owner_id if game.club_id is None else None, p.name.casefold()) for p in game.players}
    hands = game.hands
    if len(set(keys.values())) < len(keys):                          # two guests with the same name
        keys = {p.id: p.user_id or (keys[p.id], p.id) for p in game.players}
    board = [s for s in casual.totals(game) if s.hands]
    return [Table(game.path, {keys[p.id]: p.name for p in game.players}, _deals(game.ruleset, hands, [tuple(keys[n] for n in h.seats) for h in hands]),
                  {keys[s.player.id]: s.rank for s in board} if len(board) == 4 else {})]


def _of_tournament(t: Tournament) -> list[Table]:
    names = Counter(e.name.casefold() for e in t.entries if e.user_id is None)
    keys = {e.id: e.user_id or (t.club_id, None, e.name.casefold(), *([e.id] if names[e.name.casefold()] > 1 else [])) for e in t.entries}
    found = []
    for r in t.started:
        for table in r.game_tables:
            seats, hands = sorted(table.seats, key=lambda s: s.seat), table.hands
            if hands and len(seats) == 4:
                points = tournaments.table_points(table)
                who = tuple(keys[s.entry_id] for s in seats)
                found.append(Table(table.path, {keys[s.entry_id]: s.entry.name for s in seats}, _deals(t.ruleset, hands, [who] * len(hands)),
                                   {keys[n]: 1 + sum(other > own for other in points.values()) for n, own in points.items()}))
    return found


def _tables(db: Session, user: User) -> dict[str, list[Table]]:
    """Of each ruleset, what they played."""
    found: dict[str, list[Table]] = {}
    numbers = {True: [], False: []}
    for row in db.execute(watching.played_by(user)):
        numbers[row.casual].append(row.id)
    for model, is_casual, read in ((Tournament, False, _of_tournament), (CasualGame, True, _of_game)):
        for number, stamp, ruleset in db.execute(select(model.id, model.stamp, model.ruleset).where(model.id.in_(numbers[is_casual]))).all():
            known = _known.get((is_casual, number))
            if known is None or known[0] != stamp:
                if len(_known) >= MOST_KNOWN:
                    _known.clear()
                known = _known[is_casual, number] = stamp, read(db.get_one(model, number))
            mine = [table for table in known[1] if any(user.id in deal.seats for deal in table.deals)]
            if mine:
                found.setdefault(ruleset, []).extend(mine)
    return found


def of(db: Session, user: User, ruleset: str = "") -> Statistics:
    """`ruleset`: the one they've played the most hands of if it's empty, or if they never played it."""
    tables = _tables(db, user)
    rulesets = [key for key in tournaments.RULESETS if key in tables]
    if ruleset not in rulesets:
        ruleset = max(rulesets, key=lambda key: sum(len(table.deals) for table in tables[key]), default=next(iter(tournaments.RULESETS)))
    found, patterns, others = Statistics(ruleset, rulesets), Counter(), {}
    for table in tables.get(ruleset, ()):
        found.games += 1
        if user.id in table.places:
            found.places[table.places[user.id] - 1] += 1
        together: dict[Hashable, int] = {}                           # by how much they were ahead of each of the others
        for deal in table.deals:
            if user.id not in deal.seats:
                continue
            me, own = deal.seats.index(user.id), deal.changes[deal.seats.index(user.id)]
            declared, won = me in deal.declared, deal.winner == me
            found.points += own
            if not deal.again:
                found.hands += 1
                found.declared += declared
                found.given += deal.winner is not None and deal.discarder == me
            if won:
                found.wins += 1
                found.drawn += deal.discarder is None
                found.worth += deal.value
                found.declared_won += declared
                kept = [key for key in deal.patterns if key not in LEFT_OUT[ruleset]]
                found.known += bool(deal.patterns)
                patterns.update(kept)
                if found.best is None or deal.value > found.best.value:
                    found.best = Best(deal.value, kept, table.path, deal.at)
            for seat, key in enumerate(deal.seats):
                if seat == me:
                    continue
                other = others.setdefault(key, Other(table.names[key]))
                other.hands += not deal.again
                other.won += won and deal.discarder == seat
                other.lost += deal.winner == seat and deal.discarder == me
                together[key] = together.get(key, 0) + own - deal.changes[seat]
        for key, ahead in together.items():
            others[key].games += 1
            others[key].ahead += ahead > 0
            others[key].behind += ahead < 0
    found.patterns = sorted(patterns.items(), key=lambda item: -item[1])[:MOST_PATTERNS]
    best = sorted(others.items(), key=lambda item: (-item[1].hands, item[1].name.casefold()))[:MOST_OTHERS]
    users = {u.id: u for u in db.scalars(select(User).where(User.id.in_([key for key, _ in best if isinstance(key, int)])))}
    for key, other in best:
        if isinstance(key, int) and key in users:
            other.user, other.name = users[key], users[key].label
    found.others = [other for _, other in best]
    return found

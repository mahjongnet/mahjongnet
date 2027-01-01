"""How somebody plays, from the hands of the tournaments and casual games that are over: how often they win, with what, and against whom.

Anyone can see it, like the games it's made from. Each ruleset is by itself, as in rankings.py, which explains how people without an account are told apart.
"""

from __future__ import annotations

import hashlib
from collections import Counter
from collections.abc import Hashable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import accounts, casual, grand, tournaments, watching
from .models import CasualGame, Club, Tournament, User
from .scoring import deals, orama, riichi, variants

MOST_PATTERNS = 10
MOST_OTHERS = 20
MOST_LAST = 10                                                       # games against one person
# These come with luck or say how a hand was held, and aren't something that people aim for.
LEFT_OUT = {"riichi": {*riichi.BONUS, "open-hand"}, "mcr": {"flower"}, "zung-jung": set(),
            "orama-108": {key for key in orama.PATTERNS if "joker" in key or "flower" in key}}
LEFT_OUT |= {key: {p.key for p in game.PATTERNS.values() if p.auto or p.key in ("own-flower", "no-flowers", "no-joker")} for key, game in variants.GAMES.items()}


@dataclass(frozen=True)
class Deal:
    """A win, or a hand that nobody won. `again`: another win in the same hand as the one before, so it isn't another hand."""
    seats: tuple[Hashable, ...]
    winner: int | None
    discarder: int | None
    value: int
    changes: Sequence[int]
    patterns: tuple[str, ...]
    declared: Sequence[int]                                          # riichi
    again: bool
    big: bool                                                        # see grand.py
    at: datetime


@dataclass(frozen=True)
class Table:
    """Four people, or in casual play maybe more, who played together. `places` only if the same four played all of it."""
    path: str
    names: Mapping[Hashable, str]                                    # accounts are known by their ids
    deals: Sequence[Deal]
    places: Mapping[Hashable, int]
    event: str = ""                                                  # the tournament it was in
    champions: frozenset[Hashable] = frozenset()                     # who won that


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
    token: str = ""                                                  # for the address of the page about the two


@dataclass(frozen=True)
class Best:
    value: int
    patterns: Sequence[str]
    path: str
    at: datetime


@dataclass
class Side:
    """One of two people, in the hands they played together."""
    ahead: int = 0
    wins: int = 0
    drawn: int = 0
    worth: int = 0
    took: int = 0                                                    # wins on tiles that the other discarded
    points: int = 0
    best: Best | None = None


@dataclass
class Pair:
    ruleset: str
    rulesets: Sequence[str]
    name: str = ""
    user: User | None = None
    games: int = 0
    hands: int = 0
    me: Side = field(default_factory=Side)
    other: Side = field(default_factory=Side)
    last: list[tuple[str, datetime, int]] = field(default_factory=list)                  # the latest games, the oldest of them first: by how much the first of the two was ahead


@dataclass(frozen=True)
class Found:
    """A pattern that somebody has won with."""
    count: int
    path: str                                                        # where it was the first time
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
        result, again = hand.result, bool(state.get("same") or state.get("out"))                          # in Sichuan the others play on after a win
        if "chombo" in result or state.get("out") and result["winner"] is None:                            # the hand is played again, or had a winner before
            continue
        if not again:
            declared = result.get("riichi", [])
        found.append(Deal(who, result["winner"], result.get("discarder"), hand.value, hand.changes, tuple(result.get("patterns", ())), declared, again,
                          grand.big(ruleset, result, hand.value) is not None, hand.created_at))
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
    found, champions = [], frozenset(keys[s.player.id] for s in tournaments.leaderboard(t) if s.rank == 1)
    for r in t.started:
        for table in r.game_tables:
            seats, hands = sorted(table.seats, key=lambda s: s.seat), table.hands
            if hands and len(seats) == 4:
                points = tournaments.table_points(table)
                who = tuple(keys[s.entry_id] for s in seats)
                found.append(Table(table.path, {keys[s.entry_id]: s.entry.name for s in seats}, _deals(t.ruleset, hands, [who] * len(hands)),
                                   {keys[n]: 1 + sum(other > own for other in points.values()) for n, own in points.items()}, t.path, champions))
    return found


def played(db: Session, user: User) -> dict[str, list[Table]]:
    """Of each ruleset, what they played."""
    every = _tables(db, watching.played_by(user)).items()
    return {ruleset: mine for ruleset, found in every if (mine := [table for table in found if any(user.id in deal.seats for deal in table.deals)])}


def every(db: Session, club: Club | None = None) -> dict[str, list[Table]]:
    """What everybody played, on the whole server or in a club."""
    return _tables(db, watching.held_by(club) if club else select(watching.over()))


def _tables(db: Session, rows) -> dict[str, list[Table]]:
    """`rows`: as in watching.over. Without tables where nobody played a hand to its end."""
    found: dict[str, list[Table]] = {}
    numbers = {True: [], False: []}
    for row in db.execute(rows):
        numbers[row.casual].append(row.id)
    for model, is_casual, read in ((Tournament, False, _of_tournament), (CasualGame, True, _of_game)):
        for number, stamp, ruleset in db.execute(select(model.id, model.stamp, model.ruleset).where(model.id.in_(numbers[is_casual]))).all():
            known = _known.get((is_casual, number))
            if known is None or known[0] != stamp:
                if len(_known) >= MOST_KNOWN:
                    _known.clear()
                known = _known[is_casual, number] = stamp, read(db.get_one(model, number))
            if tables := [table for table in known[1] if table.deals]:
                found.setdefault(ruleset, []).extend(tables)
    return found


def choose(tables: Mapping[str, list[Table]], ruleset: str) -> tuple[str, list[str]]:
    """The ruleset to show, the most played one if there's nothing of `ruleset`, and all that there are."""
    rulesets = [key for key in tournaments.RULESETS if key in tables]
    if ruleset not in rulesets:
        ruleset = max(rulesets, key=lambda key: sum(len(table.deals) for table in tables[key]), default=next(iter(tournaments.RULESETS)))
    return ruleset, rulesets


def _token(key: Hashable, user: User | None = None) -> str:
    """How an address names somebody: accounts by their username, guests by something that says nothing about them."""
    return user.username if user and user.local else "~" + hashlib.sha256(repr(key).encode()).hexdigest()[:12]


def collection(db: Session, user: User, ruleset: str = "") -> tuple[str, list[str], dict[str, Found]]:
    """The patterns somebody has won with, as far as they were entered. `ruleset` as below."""
    tables = played(db, user)
    ruleset, rulesets = choose(tables, ruleset)
    found: dict[str, Found] = {}
    wins = [(deal.at, table.path, deal.patterns) for table in tables.get(ruleset, ()) for deal in table.deals if deal.winner is not None and deal.seats[deal.winner] == user.id]
    for at, path, patterns in sorted(wins, key=lambda win: win[0]):
        for key in patterns:
            if key not in LEFT_OUT[ruleset]:
                known = found.get(key)
                found[key] = Found(known.count + 1, known.path, known.at) if known else Found(1, path, at)
    return ruleset, rulesets, found


def _together(tables: Sequence[Table], me: int, key: Hashable) -> Iterator[tuple[Table, list[Deal]]]:
    for table in tables:
        if both := [deal for deal in table.deals if me in deal.seats and key in deal.seats]:
            yield table, both


def have_met(db: Session, user: User, other: User) -> bool:
    return any(other.id in table.names for found in played(db, user).values() for table in found)


def against(db: Session, user: User, token: str, ruleset: str = "") -> Pair | None:
    """Two people compared. `token`: see _token. None if there's nobody like that."""
    tables, other = played(db, user), None if token.startswith("~") else accounts.find(db, token)
    if token.startswith("~"):
        key = next((key for found in tables.values() for table in found for key in table.names if _token(key) == token), None)
    else:
        key = other and other.id
    if key is None or key == user.id:
        return None
    shared = {name: found for name, all_of in tables.items() if (found := [table for table, _ in _together(all_of, user.id, key)])}
    pair = Pair(*choose(shared, ruleset), name=other.label if other else "", user=other)
    for table, deals in sorted(_together(shared.get(pair.ruleset, ()), user.id, key), key=lambda one: one[1][0].at):
        pair.name = other.label if other else table.names[key]
        points = [0, 0]
        for deal in deals:
            pair.hands += not deal.again
            seats = [deal.seats.index(user.id), deal.seats.index(key)]
            for n, side in enumerate((pair.me, pair.other)):
                points[n] += deal.changes[seats[n]]
                if deal.winner == seats[n]:
                    side.wins += 1
                    side.drawn += deal.discarder is None
                    side.worth += deal.value
                    side.took += deal.discarder == seats[1 - n]
                    if side.best is None or deal.value > side.best.value:
                        side.best = Best(deal.value, [p for p in deal.patterns if p not in LEFT_OUT[pair.ruleset]], table.path, deal.at)
        pair.games += 1
        pair.me.ahead += points[0] > points[1]
        pair.other.ahead += points[0] < points[1]
        pair.me.points += points[0]
        pair.other.points += points[1]
        pair.last.append((table.path, deals[-1].at, points[0] - points[1]))
    pair.last = pair.last[-MOST_LAST:]
    return pair


def of(db: Session, user: User, ruleset: str = "") -> Statistics:
    """`ruleset`: the one they've played the most hands of if it's empty, or if they never played it."""
    tables = played(db, user)
    ruleset, rulesets = choose(tables, ruleset)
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
        other.token = _token(key, other.user)
    found.others = [other for _, other in best]
    return found

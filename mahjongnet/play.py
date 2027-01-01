"""What happens at the tables: codes, scorers, hands, corrections, flags and penalties."""

from __future__ import annotations

import hmac
import re
import secrets
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from . import changelog
from .accounts import clean_line
from .errors import ScoreError, ServiceError
from .lang import tr
from .models import CasualGame, CasualHand, Flag, GameTable, Hand, HandChange, Penalty, TableCode, Tournament, utcnow
from .scoring import mcr, orama, riichi, tiles, variants, zung_jung
from .tournaments import check_not_finished, others

LETTERS = "abcdefghjkmnpqrstuvwxyz23456789"                          # none that look like another
MOST_HANDS = 200                                                     # at one table, with those that are repeated
UNDO = timedelta(minutes=10)                                         # for how long the page offers to put a hand back
MOST_FLAGS = 10                                                      # open at one table


@dataclass(frozen=True)
class Who:
    """Somebody who's looking at a table."""
    label: str = ""                                                  # what the history says
    official: bool = False
    key: str = ""                                                    # what a scorer's phone was given
    at_table: bool = False                                           # they've scanned its code
    seated: bool = False                                             # they're logged in, and play there
    admin: bool = False                                              # who uses their powers: also once the tournament is finished


# ---- codes and scorers ----------------------------------------------------------------------------


def new_code() -> str:
    return "".join(secrets.choice(LETTERS) for _ in range(10))


def codes(db: Session, t: Tournament) -> list[TableCode]:
    """One for each table that the tournament may need."""
    playing = sum(e.kind == "player" for e in t.entries)
    needed = max([-(-playing // 4), *(len(r.tables) for r in t.rounds)])
    have = {c.number for c in t.codes}
    for number in range(1, needed + 1):
        if number not in have:
            t.codes.append(TableCode(number=number, code=new_code()))
    db.commit()
    return sorted(t.codes, key=lambda c: c.number)


def by_code(db: Session, code: str) -> TableCode | None:
    return db.scalar(select(TableCode).where(TableCode.code == code.strip().lower()))


def find(t: Tournament, round_number: int, number: int) -> GameTable | None:
    return next((table for r in t.started if r.number == round_number for table in r.game_tables if table.number == number), None)


def _lock(db: Session, table: GameTable) -> None:
    """Changes at one table happen one after another. What was read before may be out of date, so it's read again."""
    db.execute(update(GameTable).where(GameTable.id == table.id).values(version=GameTable.version + 1))
    db.expire_all()


def is_scorer(table: GameTable, who: Who) -> bool:
    return bool(who.key and table.scorer_key) and hmac.compare_digest(who.key.encode(), table.scorer_key.encode())


def why_not(table: GameTable, who: Who) -> str:
    """Why they can't change the table's scores, or "" if they can."""
    if table.round.tournament.finished_at and not who.admin:
        return tr("This tournament is finished. An organizer can open it again.")
    if who.official:
        return ""
    if table.round.tournament.score_entry != "table":
        return tr("Only referees and organizers enter scores in this tournament.")
    if table.round.closed_at:
        return tr("This round is closed. Only referees and organizers can change its scores now.")
    if not is_scorer(table, who):
        return tr("Somebody else enters the scores at this table.")
    return ""


def _note(table: GameTable, who: Who, what: str, **data) -> None:
    changelog.note(table.round.tournament, who.label, what, table.round.number, table.number, **data)


def _check(table: GameTable, who: Who) -> None:
    if reason := why_not(table, who):
        raise ServiceError(reason, 403)


def can_claim(table: GameTable, who: Who) -> bool:
    t = table.round.tournament
    return who.at_table and not table.scorer_id and t.score_entry == "table" and not table.round.closed_at and not t.finished_at


def claim(db: Session, table: GameTable, who: Who, entry_id: int) -> str:
    """Become the table's scorer. The key that their phone needs."""
    _lock(db, table)
    if table.scorer_id:
        raise ServiceError(tr("{name} enters the scores here. A referee can hand the role to somebody else.", name=table.scorer.name), 409)
    if not can_claim(table, who):
        raise ServiceError(tr("Scan the code on the table to enter its scores."), 403)
    if entry_id not in [seat.entry_id for seat in table.seats]:
        raise ServiceError(tr("Pick your name."))
    table.scorer_id, table.scorer_key = entry_id, secrets.token_urlsafe(12)
    db.commit()
    return table.scorer_key


def release(db: Session, table: GameTable, who: Who) -> None:
    """The next person who scans the code can become the scorer."""
    _lock(db, table)
    if not who.official and not is_scorer(table, who):
        raise ServiceError(tr("Somebody else enters the scores at this table."), 403)
    if table.scorer_id:
        _note(table, who, "released", name=table.scorer.name)
    table.scorer_id = table.scorer_key = None
    db.commit()


# ---- hands ----------------------------------------------------------------------------------------


def read(t: Tournament | CasualGame, data: Mapping) -> dict:
    return READ[t.ruleset](data)


def _read(data: Mapping) -> dict:
    """A Zung Jung result as it's kept: {"winner": None} if nobody won. Otherwise with the discarder (None: the winner drew the tile),
    who's responsible (a seat, "discarder" or "nobody"), and either the patterns or the points.

    With tiles, there's also a list of lucky patterns, and `score` adds the patterns."""
    wrong = ScoreError(tr("That can't be done."))

    def seat(key: str) -> int | None:
        value = data.get(key)
        if value is not None and (type(value) is not int or value not in range(4)):
            raise wrong
        return value
    winner, discarder = seat("winner"), seat("discarder")
    if winner is None:
        return {"winner": None}
    responsible = data.get("responsible", "discarder")
    if responsible not in ("discarder", "nobody"):
        responsible = seat("responsible")
        if responsible is None:
            raise wrong
        if responsible == discarder:
            responsible = "discarder"
    result = {"winner": winner, "discarder": discarder, "responsible": responsible}
    patterns, points = data.get("patterns"), data.get("points")
    if data.get("tiles") is not None:
        lucky = data.get("lucky", [])
        if patterns is not None or points is not None or not isinstance(lucky, list) or not all(key in tiles.LUCKY for key in lucky):
            raise wrong
        return result | {"tiles": tiles.read(data["tiles"]), "lucky": [key for key in tiles.LUCKY if key in lucky]}
    if isinstance(patterns, dict) and points is None:
        if len(patterns) > 44 or not all(isinstance(k, str) and type(n) is int for k, n in patterns.items()):
            raise wrong
        return result | {"patterns": dict(patterns)}
    if type(points) is int and patterns is None:
        return result | {"points": points}
    raise wrong


READ = {"zung-jung": _read, "orama-108": orama.read, "mcr": mcr.read, "riichi": riichi.read} | {key: game.read for key, game in variants.GAMES.items()}


def score(t: Tournament | CasualGame, result: dict, state: Mapping) -> tuple[int, list[int]]:
    """What a table's hand is worth, and what each seat gains or loses. `state`: from scoring/deals.py.

    If the result has tiles, their patterns are put into it."""
    number = state["deals"]
    if t.ruleset == "riichi":
        return riichi.score(result, riichi.Options(**t.scoring), state)
    if game := variants.GAMES.get(t.ruleset):
        return game.score(result, game.Options(**t.scoring), state)
    if t.ruleset in ("orama-108", "mcr"):
        rules = orama if t.ruleset == "orama-108" else mcr
        return rules.score(result, rules.Options(**t.scoring), number)
    options = zung_jung.Options(**t.scoring)
    if result["winner"] is None:
        return 0, list(zung_jung.settle(zung_jung.Draw(), options))
    if "tiles" in result:
        wind = (result["winner"] - zung_jung.east_in(number)) % 4
        result["patterns"] = tiles.patterns(result["tiles"], wind, result["discarder"] is None, result["lucky"])
    win = zung_jung.Win(result["winner"], result["patterns"] if "patterns" in result else result["points"], result["discarder"],
                        result["responsible"], zung_jung.east_in(number))
    return zung_jung.value_of(win, options).points, list(zung_jung.settle(win, options))


def _add_up(table: GameTable) -> None:
    hands = table.hands
    for seat in table.seats:
        seat.points = sum(hand.changes[seat.seat] for hand in hands) if hands else None


def check_client_id(client_id) -> None:
    if not isinstance(client_id, str) or not re.fullmatch(r"[A-Za-z0-9-]{8,64}", client_id):
        raise ServiceError(tr("That can't be done."))


def add(db: Session, table: GameTable, who: Who, client_id: str, data: Mapping) -> Hand:
    check_client_id(client_id)
    _lock(db, table)
    if known := next((hand for hand in table.all_hands if hand.client_id == client_id), None):
        db.rollback()
        return known                                                 # it was sent before, but the phone didn't hear back
    _check(table, who)
    state, t = table.states[-1], table.round.tournament
    if state["deals"] >= table.round.hands or len(table.hands) >= MOST_HANDS:
        raise ServiceError(tr("All {n} hands have been played at this table.", n=table.round.hands))
    if table.done_at:
        raise ServiceError(tr("This table has finished. Open it again to add a hand."))
    result = read(t, data)
    value, changes = score(t, result, state)
    hand = Hand(client_id=client_id, result=result, value=value, changes=changes, created_by=who.label)
    table.all_hands.append(hand)
    _add_up(table)
    db.commit()
    return hand


def _hand(table: GameTable, hand_id: int, revision: int) -> tuple[Hand, int]:
    for number, hand in enumerate(table.hands):
        if hand.id == hand_id:
            if hand.revision != revision:
                raise ServiceError(tr("Somebody else has corrected this hand. Look at it again first."), 409)
            return hand, number
    raise ServiceError(tr("This hand has been removed."), 409)


def _as_kept(hand: Hand) -> dict:
    return {"result": hand.result, "value": hand.value, "changes": hand.changes}


def rescore(ruleset: str, hands: Sequence[Hand] | Sequence[CasualHand], states: Sequence[Mapping], change: Callable) -> None:
    """After a hand was corrected or removed, those that follow may have other winds, or other counters and bets on the table.
    `change` is called for each of them, with its state."""
    for hand, state in zip(hands, states):
        if ruleset == "riichi" or ruleset in variants.GAMES or "tiles" in hand.result:
            try:
                change(hand, state)
            except riichi.OrderError as e:
                raise ScoreError(tr("A later hand doesn't fit any more: {why}", why=e.message)) from None
            except ScoreError:
                pass                                                 # such as a blessing. Somebody has to look at it


def _change(table: GameTable, hand: Hand, who: Who, result: dict, state: Mapping) -> None:
    before = _as_kept(hand)
    value, changes = score(table.round.tournament, result, state)
    after = {"result": result, "value": value, "changes": changes}
    if after != before:
        hand.result, hand.value, hand.changes = result, value, changes
        hand.revision += 1
        hand.history.append(HandChange(who=who.label, before=before, after=after))


def _rescore(table: GameTable, who: Who, start: int) -> None:
    rescore(table.round.tournament.ruleset, table.hands[start:], table.states[start:], lambda hand, state: _change(table, hand, who, dict(hand.result), state))


def correct(db: Session, table: GameTable, who: Who, hand_id: int, revision: int, data: Mapping) -> Hand:
    _lock(db, table)
    _check(table, who)
    hand, number = _hand(table, hand_id, revision)
    _change(table, hand, who, read(table.round.tournament, data), table.states[number])
    _rescore(table, who, number + 1)
    _add_up(table)
    db.commit()
    return hand


def check_last(hands: Sequence[Hand] | Sequence[CasualHand], hand: Hand | CasualHand) -> None:
    """Undoing is only for the last hand, which another phone may have added to by now."""
    if hands[-1] is not hand:
        raise ServiceError(tr("Another hand has been entered since then. Look at it again first."), 409)


def undone(hands: Sequence[Hand] | Sequence[CasualHand]) -> Hand | CasualHand | None:
    """Of all hands, the one that can be put back: the last that was removed, if no hand after it counts."""
    last = max((n for n, hand in enumerate(hands) if not hand.removed), default=-1)
    found = max(hands[last + 1:], key=lambda hand: hand.removed_at or hand.created_at, default=None)
    return found if found and found.removed_at and utcnow() - found.removed_at < UNDO else None


def to_restore(hands: Sequence[Hand] | Sequence[CasualHand], hand_id: int, revision: int) -> Hand | CasualHand:
    hand = undone(hands)
    if hand is None or (hand.id, hand.revision) != (hand_id, revision):
        raise ServiceError(tr("This hand can't be put back any more. Enter it again."), 409)
    return hand


def restore(db: Session, table: GameTable, who: Who, hand_id: int, revision: int) -> Hand:
    """After it was removed by mistake."""
    _lock(db, table)
    _check(table, who)
    hand = to_restore(table.all_hands, hand_id, revision)
    before, result = _as_kept(hand), dict(hand.result)
    hand.value, hand.changes = score(table.round.tournament, result, table.states[-1])
    hand.result, hand.removed = result, False
    hand.revision += 1
    hand.history.append(HandChange(who=who.label, before=before, after=_as_kept(hand) | {"restored": True}))
    _add_up(table)
    db.commit()
    return hand


def remove(db: Session, table: GameTable, who: Who, hand_id: int, revision: int, last: bool = False) -> None:
    """It stays in the history. `last`: only if no other came after it."""
    _lock(db, table)
    _check(table, who)
    hand, number = _hand(table, hand_id, revision)
    if last:
        check_last(table.hands, hand)
    hand.removed = True
    hand.revision += 1
    hand.history.append(HandChange(who=who.label, before=_as_kept(hand), after=None))
    _rescore(table, who, number)
    _add_up(table)
    db.commit()


def set_done(db: Session, table: GameTable, who: Who, done: bool) -> None:
    _lock(db, table)
    _check(table, who)
    if done != bool(table.done_at):
        _note(table, who, "table-done" if done else "table-open")
    table.done_at = utcnow() if done else None
    db.commit()


# ---- flags and penalties --------------------------------------------------------------------------


def flag(db: Session, table: GameTable, who: Who, hand_id: int | None, note: str) -> None:
    if not who.at_table and not who.official:
        raise ServiceError(tr("Scan the code on the table to point out a mistake."), 403)
    check_not_finished(table.round.tournament)
    if len(table.open_flags) >= MOST_FLAGS:
        raise ServiceError(tr("A referee already knows that something is wrong here."))
    note = clean_line(note, 200)
    if hand_id is not None and hand_id not in [hand.id for hand in table.hands]:
        raise ServiceError(tr("This hand has been removed."), 409)
    if hand_id is None and not note:
        raise ServiceError(tr("Say what's wrong."))
    table.flags.append(Flag(hand_id=hand_id, note=note))
    db.commit()


def resolve(db: Session, table: GameTable, who: Who, flag_id: int) -> None:
    if not who.official:
        raise ServiceError(tr("Only referees and organizers can do that."), 403)
    for f in table.open_flags:
        if f.id == flag_id:
            f.resolved_by = who.label
    db.commit()


def may_call(table: GameTable, who: Who) -> bool:
    return (who.at_table or who.seated or is_scorer(table, who)) and not table.round.closed_at and not table.round.tournament.finished_at


def call(db: Session, table: GameTable, who: Who) -> None:
    """The table needs a referee. Calling twice does nothing."""
    _lock(db, table)
    if not may_call(table, who):
        raise ServiceError(tr("Scan the code on the table to call a referee."), 403)
    if not table.open_call:
        table.flags.append(Flag(note="", call=True))
    db.commit()


def calls(t: Tournament) -> list[Flag]:
    """The tables that are waiting for a referee, the longest first."""
    return sorted((table.open_call for table in t.open_round.game_tables if table.open_call), key=lambda f: f.id) if t.open_round else []


def answer(db: Session, table: GameTable, who: Who, name: str, done: bool) -> None:
    """A referee is on the way, or has been there. Whoever called can also say that it's no longer needed."""
    _lock(db, table)
    if not who.official and not (done and may_call(table, who)):
        raise ServiceError(tr("Only referees and organizers can do that."), 403)
    if found := table.open_call:
        if done:
            found.resolved_by = who.label or "-"
        elif not found.coming:
            found.coming = name
    db.commit()


def most_penalty(t: Tournament) -> int:
    return 100_000 if t.ruleset == "riichi" else 1000


def penalize(db: Session, t: Tournament, who: str, round_number: int, entry_id: int, points: str, off: str, reason: str, admin: bool = False) -> None:
    check_not_finished(t, admin)
    r = next((r for r in t.started if r.number == round_number), None)
    entry = next((e for e in t.entries if e.id == entry_id), None)
    if t.ruleset == "orama-108":                                     # nobody loses points there: the others get some
        points, off = str(orama.FOUL), "others"
        if r is not None and entry is not None and not others(r, entry.id):
            raise ServiceError(tr("{name} wasn't at a table in that round.", name=entry.name))
    if r is None or entry is None or off not in ("raw", "match", "others"):
        raise ServiceError(tr("Pick a player and a round that has started."))
    most = most_penalty(t)
    if not re.fullmatch(r"[0-9]{1,6}", points.strip()) or not 1 <= int(points) <= most:
        raise ServiceError(tr("A penalty is from 1 to {n} points.", n=most))
    reason = clean_line(reason, 200)
    if not reason:
        raise ServiceError(tr("Say what the penalty is for. Everyone can see it."))
    r.penalties.append(Penalty(entry=entry, points=int(points), off=off, reason=reason, who=who))
    db.commit()


def lift(db: Session, t: Tournament, who: str, penalty_id: int, admin: bool = False) -> None:
    check_not_finished(t, admin)
    for r in t.started:
        for p in r.penalties:
            if p.id == penalty_id and not p.removed_by:
                p.removed_by = who
                changelog.note(t, who, "lifted", r.number, name=p.entry.name, points=p.points, reason=p.reason)
    db.commit()

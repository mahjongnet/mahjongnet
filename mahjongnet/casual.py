"""Casual play: one table without a tournament. Whoever opened it enters the scores and can change who plays between hands."""

from __future__ import annotations

import secrets
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from . import accounts, play, ratelimit
from .accounts import clean_line
from .errors import ServiceError
from .lang import tr
from .models import CasualGame, CasualHand, CasualPlayer, User, utcnow
from .scoring import riichi, standings
from .tournaments import read_choices, scoring_of

MOST_HANDS = 200
MOST_PLAYERS = 40


@dataclass(frozen=True)
class Total:
    rank: int
    player: CasualPlayer
    points: int
    hands: int


def find(db: Session, code: str) -> CasualGame | None:
    return db.scalar(select(CasualGame).where(CasualGame.code == code.strip().lower()))


def games_of(db: Session, user: User, most: int = 50, only_open: bool = False) -> Sequence[CasualGame]:
    """Those they opened or play in, the latest first."""
    query = select(CasualGame).where((CasualGame.owner_id == user.id) | CasualGame.players.any(CasualPlayer.user_id == user.id))
    if only_open:
        query = query.where(CasualGame.ended_at.is_(None))
    return db.scalars(query.order_by(CasualGame.id.desc()).limit(most)).all()


def known_names(db: Session, user: User) -> list[str]:
    """People from the games that they opened before, as they're written in forms."""
    games = db.scalars(select(CasualGame).where(CasualGame.owner_id == user.id).order_by(CasualGame.id.desc()).limit(10))
    return list(dict.fromkeys(p.written for game in games for p in game.players))[:40]


def totals(game: CasualGame) -> list[Total]:
    """Everyone who has played or is at the table, the most points first."""
    points, hands = {p.id: 0 for p in game.players}, {p.id: 0 for p in game.players}
    for hand in game.hands:
        for player, change in zip(hand.seats, hand.changes):
            points[player] += change
            hands[player] += 1
    if bonus := end_bonus(game):
        for player, n in bonus.items():
            points[player] += n
    order = sorted((p for p in game.players if hands[p.id] or p.seat is not None), key=lambda p: -points[p.id])
    ranks: dict[int, int] = {}
    for n, p in enumerate(order, 1):
        ranks.setdefault(points[p.id], n)
    return [Total(ranks[points[p.id]], p, points[p.id], hands[p.id]) for p in order]


def end_bonus(game: CasualGame) -> dict[int, int]:
    """What players get at the end of a Riichi game: the bets that are left, uma and oka. Only if the same four played all of it."""
    who = {n for hand in game.hands for n in hand.seats}
    if game.ruleset != "riichi" or not game.ended_at or len(who) != 4:
        return {}
    points = {n: sum(change for hand in game.hands for player, change in zip(hand.seats, hand.changes) if player == n) for n in who}
    whole = riichi.collect(points, game.states[-1])
    places = standings.places(whole, riichi.Options(**game.scoring).bonus)
    return {n: round(whole[n] - points[n] + places[n]) for n in who}


# ---- who may do what ------------------------------------------------------------------------------


def why_not(game: CasualGame, user: User | None) -> str:
    """Why they can't change the game, or "" if they can."""
    if user is None or user.id != game.owner_id:
        return tr("Only {name}, who opened this table, can do that.", name=game.owner.label)
    return tr("This game has ended.") if game.ended_at else ""


def _start(db: Session, game: CasualGame, user: User, even_if_ended: bool = False) -> None:
    """Changes to a game happen one after another. What was read before may be out of date, so it's read again."""
    db.execute(update(CasualGame).where(CasualGame.id == game.id).values(version=CasualGame.version + 1))
    db.expire_all()
    if (reason := why_not(game, user)) and not (even_if_ended and user.id == game.owner_id):
        raise ServiceError(reason, 403)


def _save(db: Session, game: CasualGame) -> None:
    game.stamp = secrets.token_hex(4)
    db.commit()


# ---- players --------------------------------------------------------------------------------------


def _person(db: Session, text: str) -> tuple[User | None, str]:
    """@name is somebody with an account here, and anything else is a guest's name."""
    text = clean_line(text, 60)
    if not text.startswith("@"):
        return None, text
    user = accounts.find(db, text)
    if user is None:
        raise ServiceError(tr("There's no account called {name} on this server. For a guest, leave out the @.", name=text))
    return user, user.label


def _same(player: CasualPlayer, user: User | None, name: str) -> bool:
    return player.user_id == user.id if user else player.user_id is None and player.name.casefold() == name.casefold()


def _seat(db: Session, game: CasualGame, names: Sequence[str]) -> None:
    people = [_person(db, text) for text in names]
    if len(people) != 4 or not all(name for _, name in people):
        raise ServiceError(tr("Write a name for each of the four seats."))
    if len({("@", user.id) if user else ("", name.casefold()) for user, name in people}) < 4:
        raise ServiceError(tr("Each player can only have one seat. Add an initial if two guests have the same name."))
    before = list(game.players)
    for player in before:
        player.seat = None
    for seat, (user, name) in enumerate(people):
        player = next((p for p in before if _same(p, user, name)), None)                         # who comes back keeps their points
        if player is None:
            player = CasualPlayer(user=user, name=name)
            game.players.append(player)
        player.seat = seat
    played = {n for hand in game.all_hands for n in hand.seats}
    for player in before:
        if player.seat is None and player.id not in played:
            game.players.remove(player)
    if len(game.players) > MOST_PLAYERS:
        raise ServiceError(tr("A game can have {n} players at most.", n=MOST_PLAYERS))


def create(db: Session, user: User, names: Sequence[str], values: Mapping[str, str]) -> CasualGame:
    if wait := ratelimit.casual_games.wait(user.id):
        raise ServiceError(tr("That's many new tables in a short time. Try again in {time}.", time=ratelimit.minutes(wait)), 429)
    chosen = read_choices(values)
    game = CasualGame(code=play.new_code(), owner_id=user.id, ruleset=chosen["ruleset"], scoring=scoring_of(chosen, casual=True))
    with db.no_autoflush:
        _seat(db, game, names)
    db.add(game)
    _save(db, game)
    ratelimit.casual_games.count(user.id)
    return game


def change_seats(db: Session, game: CasualGame, user: User, names: Sequence[str]) -> None:
    """Who plays from the next hand on."""
    _start(db, game, user)
    _seat(db, game, names)
    _save(db, game)


def rename(db: Session, game: CasualGame, user: User, player_id: int, text: str) -> None:
    """The same person under another name, or with an account after all. They keep their points."""
    _start(db, game, user)
    player = next((p for p in game.players if p.id == player_id), None)
    account, name = _person(db, text)
    if player is None or not name:
        raise ServiceError(tr("Pick a player and write their name."))
    if any(_same(p, account, name) for p in game.players if p is not player):
        raise ServiceError(tr("{name} is in this game already.", name=name))
    player.user, player.name = account, name
    _save(db, game)


def leave(db: Session, game: CasualGame, user: User) -> None:
    """Somebody takes their account out of a game that they were put into. Their name stays, as a guest's."""
    for player in game.players:
        if player.user_id == user.id:
            player.name, player.user = _free_name(game, player), None
    _save(db, game)


def _free_name(game: CasualGame, player: CasualPlayer) -> str:
    taken = {p.name.casefold() for p in game.players if p is not player and p.user_id is None}
    name, n = player.label[:60], 2
    while name.casefold() in taken:
        name, n = f"{player.label[:55]} ({n})", n + 1
    return name


# ---- hands ----------------------------------------------------------------------------------------


def add(db: Session, game: CasualGame, user: User, client_id: str, data: Mapping) -> CasualHand:
    play.check_client_id(client_id)
    if known := next((hand for hand in game.all_hands if hand.client_id == client_id and user.id == game.owner_id), None):
        return known                                                 # it was sent before, but the phone didn't hear back
    _start(db, game, user)
    if known := next((hand for hand in game.all_hands if hand.client_id == client_id), None):
        db.rollback()
        return known
    if len(game.hands) >= MOST_HANDS:
        raise ServiceError(tr("A game can have {n} hands at most. Open another table to play on.", n=MOST_HANDS))
    seats = data.get("seats")                                        # who it was when the hand was played, as it may be sent later
    if not isinstance(seats, list) or len(seats) != 4 or not all(type(n) is int for n in seats) or len(set(seats) & {p.id for p in game.players}) != 4:
        raise ServiceError(tr("The players have changed. Reload the page and enter the hand again."), 409)
    result = play.read(game, data)
    value, changes = play.score(game, result, game.states[-1])
    hand = CasualHand(client_id=client_id, seats=seats, result=result, value=value, changes=changes)
    game.all_hands.append(hand)
    _save(db, game)
    return hand


def _hand(game: CasualGame, hand_id: int, revision: int) -> tuple[CasualHand, int]:
    for number, hand in enumerate(game.hands):
        if hand.id == hand_id:
            if hand.revision != revision:
                raise ServiceError(tr("Somebody else has corrected this hand. Look at it again first."), 409)
            return hand, number
    raise ServiceError(tr("This hand has been removed."), 409)


def _remember(hand: CasualHand) -> None:
    hand.history = [*hand.history, {"at": utcnow().isoformat(), "result": hand.result, "value": hand.value, "changes": hand.changes}]
    hand.revision += 1


def _change(game: CasualGame, hand: CasualHand, result: dict, state: Mapping) -> None:
    value, changes = play.score(game, result, state)
    if (result, value, changes) != (hand.result, hand.value, hand.changes):
        _remember(hand)
        hand.result, hand.value, hand.changes = result, value, changes


def _rescore(game: CasualGame, start: int) -> None:
    play.rescore(game.ruleset, game.hands[start:], game.states[start:], lambda hand, state: _change(game, hand, dict(hand.result), state))


def correct(db: Session, game: CasualGame, user: User, hand_id: int, revision: int, data: Mapping) -> CasualHand:
    """What happened in the hand. Who played stays as it was."""
    _start(db, game, user)
    hand, number = _hand(game, hand_id, revision)
    _change(game, hand, play.read(game, data), game.states[number])
    _rescore(game, number + 1)
    _save(db, game)
    return hand


def remove(db: Session, game: CasualGame, user: User, hand_id: int, revision: int) -> None:
    _start(db, game, user)
    hand, number = _hand(game, hand_id, revision)
    _remember(hand)
    hand.removed = True
    _rescore(game, number)
    _save(db, game)


# ---- the end --------------------------------------------------------------------------------------


def end(db: Session, game: CasualGame, user: User, ended: bool) -> None:
    """The owner can also go on after all."""
    _start(db, game, user, even_if_ended=True)
    game.ended_at = (game.ended_at or utcnow()) if ended else None
    _save(db, game)


def delete(db: Session, game: CasualGame, user: User) -> None:
    _start(db, game, user, even_if_ended=True)
    db.delete(game)
    db.commit()

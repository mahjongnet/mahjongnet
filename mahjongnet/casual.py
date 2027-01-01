"""Casual play: one table without a tournament. Whoever opened it enters the scores and can change who plays between hands.
They can hand it over to somebody else, who then is the game's `owner`."""

from __future__ import annotations

import secrets
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from . import accounts, changelog, clubs, nights, play, push, ratelimit, venues
from .accounts import clean_line
from .errors import NotAllowed, ServiceError
from .lang import tr
from .models import AdminNote, CasualGame, CasualHand, CasualPlayer, Club, Role, User, utcnow
from .scoring import riichi, standings
from .tournaments import CHOICES, read_choices, scoring_of

MOST_HANDS = 200
LENGTHS = {"free": None, "east": 4, "south": 8}                    # of a Riichi game, in hands. The first is the default
ENDINGS = ("sudden", "stop", "below")                                # of a Riichi game with a length: sudden death, the dealer may stop, and somebody below 0. See finish
DRAWS = ("no", "east", "all")                                        # who sits where: as written, only East by lot, or all seats
MOST_PLAYERS = 40


@dataclass(frozen=True)
class Total:
    rank: int
    player: CasualPlayer
    points: int
    hands: int
    table: int = 0                                                   # the points without uma and oka, which come once in a game however long it is


@dataclass(frozen=True)
class Finish:
    """Why a game is over, or can be. "played": all hands. "target": somebody has enough in sudden death. "below": somebody has less than 0.
    "stop": East has won the last hand and is first, so they may end it, or play on."""
    why: str
    player: CasualPlayer | None = None
    points: int = 0                                                  # what the player has on the table


def find(db: Session, code: str) -> CasualGame | None:
    return db.scalar(select(CasualGame).where(CasualGame.code == code.strip().lower()))


def games_of(db: Session, user: User, most: int = 50) -> Sequence[CasualGame]:
    """Those they opened or play in, the latest first."""
    query = select(CasualGame).where((CasualGame.owner_id == user.id) | CasualGame.players.any(CasualPlayer.user_id == user.id))
    return db.scalars(query.order_by(CasualGame.id.desc()).limit(most)).all()


def last_of(db: Session, user: User) -> CasualGame | None:
    """The table that they opened last, without bots. A new one starts with its rules."""
    return db.scalar(select(CasualGame).where(CasualGame.owner_id == user.id, ~CasualGame.players.any(CasualPlayer.bot)).order_by(CasualGame.id.desc()).limit(1))


def values_of(game: CasualGame) -> dict[str, str]:
    """Its rules, as a form shows them."""
    kept = {key: str(value) for key, value in game.scoring.items() if key in CHOICES}
    return {"ruleset": game.ruleset} | {key: value for key, value in kept.items() if value in CHOICES[key]}


def length_of(game: CasualGame) -> str:
    return next((name for name, hands in LENGTHS.items() if hands == game.length), "free")


def known_names(db: Session, user: User) -> list[str]:
    """People from the games that they opened before, as they're written in forms."""
    games = db.scalars(select(CasualGame).where(CasualGame.owner_id == user.id).order_by(CasualGame.id.desc()).limit(10))
    return list(dict.fromkeys(p.written for game in games for p in game.players if not p.bot))[:40]


def totals(game: CasualGame) -> list[Total]:
    """Everyone who has played or is at the table, the most points first."""
    points, hands = {p.id: 0 for p in game.players}, {p.id: 0 for p in game.players}
    for hand in game.hands:
        for player, change in zip(hand.seats, hand.changes):
            points[player] += change
            hands[player] += 1
    left, places = _at_the_end(game)
    table = {player: n + left.get(player, 0) for player, n in points.items()}
    points = {player: n + places.get(player, 0) for player, n in table.items()}
    order = sorted((p for p in game.players if hands[p.id] or p.seat is not None), key=lambda p: -points[p.id])
    ranks: dict[int, int] = {}
    for n, p in enumerate(order, 1):
        ranks.setdefault(points[p.id], n)
    return [Total(ranks[points[p.id]], p, points[p.id], hands[p.id], table[p.id]) for p in order]


def most_hands(game: CasualGame) -> int:
    """How often the deal can pass. Sudden death is one round more."""
    return game.length + 4 * ("sudden" in game.endings) if game.length else MOST_HANDS


def finish(game: CasualGame) -> Finish | None:
    """What the hands so far say about the end. It's only shown: whoever runs the table ends the game, as the last hand could be wrong."""
    state = game.states[-1]
    if game.ended_at or not game.length or not game.hands or state.get("same"):             # somebody else has won on the same tile
        return None
    points = {s.player.id: riichi.START_POINTS + s.points for s in totals(game)}
    seated = sorted(game.seated, key=lambda p: -points[p.id])
    first, last, east = seated[0], seated[-1], game.seated[state["deals"] % 4]
    if "below" in game.endings and points[last.id] < 0:
        return Finish("below", last, points[last.id])
    if state["deals"] >= game.length:
        if "sudden" in game.endings and points[first.id] >= riichi.TARGET:
            return Finish("target", first, points[first.id])
        return Finish("played") if state["deals"] >= most_hands(game) else None
    repeated = game.hands[-1].result["winner"] is not None and state["counters"]           # after a win there are only counters if East won
    if "stop" in game.endings and repeated and state["deals"] == game.length - 1 and east is first and points[first.id] > points[seated[1].id]:
        if "sudden" not in game.endings or points[first.id] >= riichi.TARGET:
            return Finish("stop", first, points[first.id])
    return None


def end_bonus(game: CasualGame) -> dict[int, int]:
    """What players get at the end of a Riichi game: the bets that are left, uma and oka. Only if the same four played all of it."""
    left, places = _at_the_end(game)
    return {n: left[n] + places[n] for n in left}


def _at_the_end(game: CasualGame) -> tuple[dict[int, int], dict[int, int]]:
    """See end_bonus: the bets, and uma and oka together."""
    who = {n for hand in game.hands for n in hand.seats}
    if game.ruleset != "riichi" or not game.ended_at or len(who) != 4:
        return {}, {}
    points = {n: sum(change for hand in game.hands for player, change in zip(hand.seats, hand.changes) if player == n) for n in who}
    whole = riichi.collect(points, game.states[-1])
    places = standings.places(whole, riichi.Options(**game.scoring).bonus)
    return {n: whole[n] - points[n] for n in who}, {n: round(places[n]) for n in who}


# ---- who may do what ------------------------------------------------------------------------------


def runs(game: CasualGame, user: User | None) -> bool:
    """Whoever opened it or was handed it, and an admin who uses their powers."""
    return user is not None and (user.id == game.owner_id or bool(user.powers))


def why_not(game: CasualGame, user: User | None) -> str:
    """Why they can't change the game, or "" if they can. Admins also can once it has ended, without opening it again."""
    if not runs(game, user):
        return tr("Only {name}, who runs this table, can do that.", name=game.owner.label)
    return tr("This game has ended.") if game.ended_at and not user.powers else ""


def can_end(game: CasualGame, user: User | None) -> bool:
    """See runs, and those who run its club: the opener may have forgotten the table."""
    return runs(game, user) or game.club is not None and bool(clubs.role(game.club, user))


def can_hand_over(game: CasualGame, user: User | None) -> bool:
    """See runs, and the organizers of its club."""
    return runs(game, user) or game.club is not None and clubs.role(game.club, user) == "organizer"


def open_in(db: Session, club: Club) -> Sequence[CasualGame]:
    """The club's tables that nobody has ended, the oldest first."""
    return db.scalars(select(CasualGame).where(CasualGame.ended_at.is_(None), CasualGame.club_id == club.id)
                      .order_by(CasualGame.id).limit(50)).all()


def clubs_of(db: Session, user: User) -> Sequence[Club]:
    """The clubs that somebody belongs to. A table can be for any other, too: see other_clubs."""
    return db.scalars(select(Club).where(Club.roles.any(Role.user_id == user.id)).order_by(func.lower(Club.title))).all()


def other_clubs(db: Session, user: User) -> Sequence[Club]:
    """The rest of this server's clubs."""
    return db.scalars(select(Club).where(Club.local, ~Club.roles.any(Role.user_id == user.id)).order_by(func.lower(Club.title))).all()


def usual_club(db: Session, user: User, asked: str = "") -> str | None:
    """What a new table starts with: the club whose page they came from, their only one, or the last table's. "": none. None: they have to say."""
    ours = [club.name for club in clubs_of(db, user)]
    if asked and (club := clubs.find(db, asked)):
        return club.name
    if len(ours) < 2:
        return "".join(ours)
    last = last_of(db, user)
    return None if last is None else "" if last.club is None else last.club.name if last.club.name in ours else None


def _club(db: Session, name: str) -> Club | None:
    """Any club here, also for somebody who isn't in it: its organizers can take the game out again."""
    club = clubs.find(db, name) if name else None
    if name and club is None:
        raise ServiceError(tr("Choose one of the clubs on this server."))
    return club


def _by(game: CasualGame, user: User) -> str:
    """Who the change log names. "": whoever opened the game."""
    return "" if user.id == game.owner_id else clubs.signature(user, not user.powers or game.club is not None and clubs.own_role(game.club, user))


def set_club(db: Session, game: CasualGame, user: User, name: str) -> None:
    """Also once the game has ended."""
    _start(db, game, user, even_if_ended=True)
    if name and _has_bots(game):
        raise ServiceError(tr("Games with bots don't belong to clubs."))
    if game.club is None or game.club.name != name:
        before, game.club = game.club, _club(db, name)
        if game.night and game.club not in [game.night.club, *nights.guests_of(game.night)]:
            game.night = None
        if before is not game.club:
            changelog.note(game, _by(game, user), "club", before=before.title if before else "", after=game.club.title if game.club else "")
    _save(db, game)


def take_out(db: Session, game: CasualGame, user: User, club: str) -> None:
    """Its club's organizers don't want it there, in the leaderboard for example. The game stays. `club`: which one they saw."""
    _start(db, game, game.owner, even_if_ended=True)
    if game.club is None or game.club.name != club:
        raise ServiceError(tr("This game isn't in that club any more."), 409)
    if clubs.role(game.club, user) != "organizer":
        raise NotAllowed(tr("Only the club's organizers can do that."))
    changelog.note(game, _by(game, user), "club", before=game.club.title, after="")
    game.club = game.night = None
    _save(db, game)


def set_venue(db: Session, game: CasualGame, user: User, venue: str) -> None:
    """Also once the game has ended. `venue`: its number, or "" for none."""
    _start(db, game, user, even_if_ended=True)
    game.venue = venues.one(db, venue) if venue else None
    _save(db, game)


def _start(db: Session, game: CasualGame, user: User, even_if_ended: bool = False) -> None:
    """Changes to a game happen one after another. What was read before may be out of date, so it's read again."""
    db.execute(update(CasualGame).where(CasualGame.id == game.id).values(version=CasualGame.version + 1))
    db.expire_all()
    if not runs(game, user):
        raise NotAllowed(why_not(game, user))
    if game.ended_at and not even_if_ended and not user.powers:
        raise ServiceError(why_not(game, user), 403)


def new_stamp() -> str:
    return secrets.token_hex(4)


def _save(db: Session, game: CasualGame) -> None:
    game.stamp = new_stamp()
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


def _has_bots(game: CasualGame) -> bool:
    return any(p.bot for p in game.players)


def _bots_come(game: CasualGame) -> None:
    """Games with bots belong to no club. Those that people began without one have to stay as they are: otherwise whoever loses could call in a bot, and nothing would count."""
    if game.all_hands:
        raise ServiceError(tr("A bot can't join a game that people started without one. Open a new table for it."))
    game.club = game.night = None


def _seat(db: Session, game: CasualGame, names: Sequence[str], bots: Collection[str] = ()) -> None:
    """`bots`: those of the names for which a computer plays. Accounts that are bots always are. Who was at the table before stays what they were."""
    people = [_person(db, text) for text in names]
    if len(people) != 4 or not all(name for _, name in people):
        raise ServiceError(tr("Write a name for each of the four seats."))
    if len({("@", user.id) if user else ("", name.casefold()) for user, name in people}) < 4:
        raise ServiceError(tr("Each player can only have one seat. Add an initial if two guests have the same name."))
    if any(user and not user.bot and text in bots for text, (user, _) in zip(names, people)):
        raise ServiceError(tr("A bot can't play for somebody's account."))
    before, with_bots = list(game.players), _has_bots(game)
    for player in before:
        player.seat = None
    for seat, (user, name) in enumerate(people):
        player = next((p for p in before if _same(p, user, name)), None)                         # who comes back keeps their points
        if player is None:
            player = CasualPlayer(user=user, name=name, bot=names[seat] in bots or bool(user and user.bot))
            game.players.append(player)
        player.seat = seat
    if _has_bots(game) and not with_bots:
        _bots_come(game)
    played = {n for hand in game.all_hands for n in hand.seats}
    for player in before:
        if player.seat is None and player.id not in played:
            game.players.remove(player)
    if len(game.players) > MOST_PLAYERS:
        raise ServiceError(tr("A game can have {n} players at most.", n=MOST_PLAYERS))


def drawn(names: Sequence[str], draw: str) -> list[str]:
    """The names from East to North, after drawing lots if that's wanted."""
    names, chance = list(names), secrets.SystemRandom()
    if draw == "all":
        chance.shuffle(names)
    elif draw == "east":                                             # the others stay in the same order around the table
        first = chance.randrange(len(names))
        names = names[first:] + names[:first]
    return names


def create(db: Session, user: User, names: Sequence[str], values: Mapping[str, str], club: str | None = None, length: str = "free", draw: str = "no", venue: str = "", endings: Sequence[str] = (), night: int | None = None, bots: Collection[int] = (), key: int | None = None) -> CasualGame:
    """`club`: a name, or "" for none. None if they weren't asked. `length`: one of LENGTHS, only for Riichi.
    `draw`: one of DRAWS. `venue`: its number, if they said where. `endings`: some of ENDINGS, only with a length.
    `night`: the number of the game night that it's for, if any. That one says whose it is and where. `bots`: the places in `names` for which a computer plays.
    With one, the game belongs to no club, whatever was chosen. The same if a bot opens it. `key`: the number of the API key that it's opened with."""
    if wait := ratelimit.casual_games.wait(user.id):
        raise ServiceError(tr("That's many new tables in a short time. Try again in {time}.", time=ratelimit.minutes(wait)), 429)
    chosen, held = read_choices(values, casual=True), nights.to_play_at(db, night) if night else None
    if held:
        club, venue = held.club.name, str(held.venue_id or "")
    if club is None and (club := usual_club(db, user)) is None:
        raise ServiceError(tr("Choose which club this game belongs to, if any."))
    game = CasualGame(code=play.new_code(), owner_id=user.id, key_id=key, ruleset=chosen["ruleset"], scoring=scoring_of(chosen, casual=True))
    game.length = LENGTHS.get(length) if game.ruleset == "riichi" else None
    game.endings = [key for key in ENDINGS if key in endings] if game.length else []
    with db.no_autoflush:
        game.club, game.night = _club(db, club), held
        game.venue = venues.one(db, venue) if venue else None
        _seat(db, game, drawn(names, draw), {names[n] for n in bots})
        if user.bot:
            game.club = game.night = None
        if draw in ("east", "all"):                                  # for everyone to see, and the next table starts with the same choice
            changelog.note(game, _by(game, user), "lots", draw=draw, after=[p.label for p in game.seated])
    db.add(game)
    _save(db, game)
    ratelimit.casual_games.count(user.id)
    return game


def change_seats(db: Session, game: CasualGame, user: User, names: Sequence[str], bots: Collection[int] = ()) -> None:
    """Who plays from the next hand on. `bots`: the places in `names` for which a computer plays."""
    _start(db, game, user)
    if game.ended_at:
        raise ServiceError(tr("This game has ended."), 403)
    before, who = [p.id for p in game.seated], [p.label for p in game.seated]
    _seat(db, game, names, {names[n] for n in bots})
    db.flush()                                                       # new players get their ids
    after = [p.id for p in game.seated]
    if after != before and game.all_hands:
        game.swaps = [*game.swaps, {"at": utcnow().isoformat(), "hand": game.all_hands[-1].id, "seats": after}]
    if after != before and (game.all_hands or game.lots):            # nobody can undo the lots in secret
        changelog.note(game, _by(game, user), "seats", before=who, after=[p.label for p in game.seated])
    _save(db, game)


@dataclass(frozen=True)
class Swap:
    """What changed at the table between two hands."""
    replaced: list[tuple[str, str]]                                  # who came, and for whom
    moved: list[str]                                                 # who stayed, in another seat
    at: datetime | None                                              # None: it wasn't kept yet


def swaps(game: CasualGame) -> dict[int, Swap]:
    """After which hand the players changed, by its number. It's worked out from who played each hand, so that a change that was
    taken back before anybody played doesn't count, and names that were corrected later are right."""
    labels, hands, found = {p.id: p.label for p in game.players}, game.hands, {}
    seatings = [(hand.seats, hand.id) for hand in hands] + [([p.id for p in game.seated], None)]
    for n, ((before, _), (after, until)) in enumerate(zip(seatings, seatings[1:]), 1):
        if before == after:
            continue
        came, left = [p for p in after if p not in before], [p for p in before if p not in after]
        pairs = [(new, old) for new, old in zip(after, before) if new in came and old in left]              # in the same seat
        pairs += zip([p for p in came if p not in dict(pairs)], [p for p in left if p not in [old for _, old in pairs]])
        times = [s["at"] for s in game.swaps if s["seats"] == after and (until is None or s["hand"] < until)]
        found[n] = Swap([(labels[new], labels[old]) for new, old in pairs], [labels[p] for i, p in enumerate(after) if p in before and before[i] != p],
                        datetime.fromisoformat(times[-1]) if times else None)
    return found


def rename(db: Session, game: CasualGame, user: User, player_id: int, text: str) -> None:
    """The same person under another name, or with an account after all. They keep their points."""
    _start(db, game, user)
    player = next((p for p in game.players if p.id == player_id), None)
    account, name = _person(db, text)
    if player is None or not name:
        raise ServiceError(tr("Pick a player and write their name."))
    if any(_same(p, account, name) for p in game.players if p is not player):
        raise ServiceError(tr("{name} is in this game already.", name=name))
    if player.bot and account and not account.bot:
        raise ServiceError(tr("A bot can't play for somebody's account."))
    if account and account.bot and not player.bot:
        if not _has_bots(game):
            _bots_come(game)
        player.bot = True
    before, player.user, player.name = player.label, account, name
    if before != player.label:
        changelog.note(game, _by(game, user), "renamed", before=before, after=player.label)
    _save(db, game)


def leave(db: Session, game: CasualGame, user: User) -> None:
    """Somebody takes their account out of a game that they were put into. Their name stays, as a guest's."""
    for player in game.players:
        if player.user_id == user.id:
            player.name, player.user = free_name(game, player, changelog.forget(game, user) or player.label), None
    _save(db, game)


def free_name(game: CasualGame, player: CasualPlayer, wanted: str) -> str:
    """For a guest, such as "Joko (2)" if there's another one called that."""
    taken = {p.name.casefold() for p in game.players if p is not player and p.user_id is None}
    name, n = wanted[:60], 2
    while name.casefold() in taken:
        name, n = f"{wanted[:55]} ({n})", n + 1
    return name


# ---- hands ----------------------------------------------------------------------------------------


def add(db: Session, game: CasualGame, user: User, client_id: str, data: Mapping) -> CasualHand:
    play.check_client_id(client_id)
    if known := next((hand for hand in game.all_hands if hand.client_id == client_id and runs(game, user)), None):
        return known                                                 # it was sent before, but the phone didn't hear back
    _start(db, game, user)
    if known := next((hand for hand in game.all_hands if hand.client_id == client_id), None):
        db.rollback()
        return known
    if game.ended_at:
        raise ServiceError(tr("This game has ended."), 403)
    if len(game.hands) >= MOST_HANDS:
        raise ServiceError(tr("A game can have {n} hands at most. Open another table to play on.", n=MOST_HANDS))
    if game.length and game.states[-1]["deals"] >= most_hands(game):  # a phone without a connection can't know of an earlier end, so what they played counts
        raise ServiceError(tr("All the hands of this game have been played."))
    seats = data.get("seats")                                        # who it was when the hand was played, as it may be sent later
    if not isinstance(seats, list) or len(seats) != 4 or not all(type(n) is int for n in seats) or len(set(seats) & {p.id for p in game.players}) != 4:
        raise ServiceError(tr("The players have changed. Reload the page and enter the hand again."), 409)
    result = play.read(game, data)
    value, changes = play.score(game, result, game.states[-1])
    hand = CasualHand(client_id=client_id, seats=seats, result=result, value=value, changes=changes)
    game.all_hands.append(hand)
    if user.id != game.owner_id:
        db.flush()                                                   # it gets its id
        changelog.note(game, _by(game, user), "added", hand=hand.id)
    _save(db, game)
    return hand


def _hand(game: CasualGame, hand_id: int, revision: int) -> tuple[CasualHand, int]:
    for number, hand in enumerate(game.hands):
        if hand.id == hand_id:
            if hand.revision != revision:
                raise ServiceError(tr("Somebody else has corrected this hand. Look at it again first."), 409)
            return hand, number
    raise ServiceError(tr("This hand has been removed."), 409)


def _remember(game: CasualGame, hand: CasualHand, user: User, **more) -> None:
    """`by`: only if it wasn't whoever opened the game."""
    by = {} if user.id == game.owner_id else {"by": _by(game, user)}
    hand.history = [*hand.history, {"at": utcnow().isoformat(), "result": hand.result, "value": hand.value, "changes": hand.changes, **by, **more}]
    hand.revision += 1


def _change(game: CasualGame, hand: CasualHand, user: User, result: dict, state: Mapping) -> None:
    value, changes = play.score(game, result, state)
    if (result, value, changes) != (hand.result, hand.value, hand.changes):
        _remember(game, hand, user)
        hand.result, hand.value, hand.changes = result, value, changes


def _rescore(game: CasualGame, user: User, start: int) -> None:
    play.rescore(game.ruleset, game.hands[start:], game.states[start:], lambda hand, state: _change(game, hand, user, dict(hand.result), state))


def correct(db: Session, game: CasualGame, user: User, hand_id: int, revision: int, data: Mapping) -> CasualHand:
    """What happened in the hand. Who played stays as it was."""
    _start(db, game, user)
    hand, number = _hand(game, hand_id, revision)
    _change(game, hand, user, play.read(game, data), game.states[number])
    _rescore(game, user, number + 1)
    _save(db, game)
    return hand


def restore(db: Session, game: CasualGame, user: User, hand_id: int, revision: int) -> CasualHand:
    """After it was removed by mistake."""
    _start(db, game, user)
    hand = play.to_restore(game.all_hands, hand_id, revision)
    result = dict(hand.result)
    value, changes = play.score(game, result, game.states[-1])
    hand.history = [*hand.history[:-1], hand.history[-1] | {"gone": True}]                               # those from before this was kept don't say it
    _remember(game, hand, user, restored=True)
    hand.result, hand.value, hand.changes, hand.removed = result, value, changes, False
    _save(db, game)
    return hand


def remove(db: Session, game: CasualGame, user: User, hand_id: int, revision: int, last: bool = False) -> None:
    """It stays in the history. `last`: only if no other came after it."""
    _start(db, game, user)
    hand, number = _hand(game, hand_id, revision)
    if last:
        play.check_last(game.hands, hand)
    _remember(game, hand, user, gone=True)
    hand.removed = True
    _rescore(game, user, number)
    _save(db, game)


# ---- the end --------------------------------------------------------------------------------------


def end(db: Session, game: CasualGame, user: User, ended: bool) -> None:
    """See can_end. Only those who run it can go on after all."""
    _start(db, game, game.owner if ended and can_end(game, user) else user, even_if_ended=True)
    if ended != bool(game.ended_at):
        changelog.note(game, _by(game, user), "ended" if ended else "reopened")
    game.ended_at = (game.ended_at or utcnow()) if ended else None
    _save(db, game)


def hand_over(db: Session, game: CasualGame, user: User, name: str) -> User:
    """Somebody else runs it from now on, also if it has ended. Whoever did so far no longer can."""
    _start(db, game, game.owner, even_if_ended=True)
    if not can_hand_over(game, user):
        raise NotAllowed(why_not(game, user))
    person, before = accounts.find(db, name) if name.strip() else None, game.owner
    if person is None or person.suspended:
        raise ServiceError(tr("There's no account called {name} on this server.", name=name.strip()[:60] or "@"))
    if person.id == before.id:
        raise ServiceError(tr("{name} runs this table already.", name=person.label))
    # What doesn't say who did it was done by whoever ran the table then, so from now on it has to say so.
    who, theirs = _by(game, user), clubs.signature(before, True)
    for edit in game.edits:
        edit.who = edit.who or theirs
    for hand in game.all_hands:
        hand.history = [change if change.get("by") else {**change, "by": theirs} for change in hand.history]
    changelog.note(game, who or theirs, "handed", before=before.label, after=person.label)
    game.owner = person
    _save(db, game)
    push.tell(db, [person.id], "message", lambda: (tr("Casual play"), tr("{name} handed you a table. You enter its scores now.", name=user.label)), game.path, but=user.id)
    return person


def delete(db: Session, game: CasualGame, user: User) -> None:
    _start(db, game, user, even_if_ended=True)
    if user.id != game.owner_id:
        db.add(AdminNote(who=f"@{user.username}", what="deleted-game", about=", ".join(p.label for p in game.seated), data={"owner": game.owner.username}))
    db.delete(game)
    db.commit()

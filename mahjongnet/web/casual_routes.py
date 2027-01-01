"""The pages of casual play."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from .. import casual, changelog, comments, grand, nights, play, tournaments, urls, venues
from ..db import get_db
from ..errors import ServiceError
from ..lang import tr
from ..models import CasualGame, GameNight, User
from ..scoring import riichi
from .deps import FORM, WINDS, current_user, flash, qr, render, require_user, unchanged
from . import sharing
from .play_routes import SCRIPT, for_script, revision_in, sent
from .routes import go, nothing

router = APIRouter()


def a_game(code: str, db: Session = Depends(get_db)) -> CasualGame:
    game = casual.find(db, code)
    if game is None:
        raise nothing()
    return game


def four(seat0: str = Form(""), seat1: str = Form(""), seat2: str = Form(""), seat3: str = Form("")) -> list[str]:
    return [seat0, seat1, seat2, seat3]


def chosen_club(value: str, other: str = "") -> str | None:
    """"-" is no club, because an empty field looks the same as one that wasn't sent. That's None here. "+" is the one in the list of `other`
    clubs. If none is chosen there it stays "+", which no club is called."""
    return other or value if value == "+" else {"": None, "-": ""}.get(value, value)


@router.get("/play")
def games_page(request: Request, user: User = Depends(require_user), db: Session = Depends(get_db)):
    return render(request, "casual_games.html", user, games=casual.games_of(db, user))


def _new(request: Request, user: User, db: Session, seats: list[str], values: dict[str, str], club: str | None, length: str = "free", draw: str = "no", venue: str = "", endings: list[str] = [], night: GameNight | None = None, **ctx):
    """`night`: the game night that the table is for."""
    values = {**tournaments.DEFAULTS, **values}
    return render(request, "casual_new.html", user, last=casual.last_of(db, user), seats=seats, clubs=casual.clubs_of(db, user), others=casual.other_clubs(db, user), chosen=club, length=length, draw=draw if draw in casual.DRAWS else "no", values=values, known=casual.known_names(db, user), groups=venues.nearest(db, user), venue=venue, endings=endings, night=night, going_on=[] if night else nights.going_on(db, user), **ctx)


@router.get("/play/new")
def new_page(request: Request, club: str = "", venue: str = "", night: int = 0, again: bool = False, user: User = Depends(require_user), db: Session = Depends(get_db)):
    """With the rules of their last table, and lots for the seats if it had them. `again`: with its players, too."""
    last = casual.last_of(db, user)
    seats = [p.written for p in last.seated] if again and last else [f"@{user.username}", "", "", ""]
    return _new(request, user, db, seats, casual.values_of(last) if last else {}, casual.usual_club(db, user, club), casual.length_of(last) if last else "free", last.lots["draw"] if last and last.lots else "no", venue=venue, endings=last.endings if last else [], night=nights.to_play_at(db, night) if night else None, again=again)


def _still_on(db: Session, number: int) -> GameNight | None:
    night = db.get(GameNight, number) if number else None
    return night if night and nights.can_play(night) else None


@router.post("/play/new", dependencies=FORM)
def new(request: Request, seats: list[str] = Depends(four), ruleset: str = Form("zung-jung"), minimum: str = Form("0"), listed_limit: str = Form("full"), uma: str = Form("15-5"), oka: str = Form("none"), red_fives: str = Form("no"), flowers: str = Form("no"),
        length: str = Form("free"), draw: str = Form("no"), club: str = Form(""), other: str = Form(""), venue: str = Form(""), ending: list[str] = Form([]), night: int = Form(0), user: User = Depends(require_user), db: Session = Depends(get_db)):
    club = chosen_club(club, other)
    values = {"ruleset": ruleset, "minimum": minimum, "listed_limit": listed_limit, "uma": uma, "oka": oka, "red_fives": red_fives, "flowers": flowers}
    values = {key: value for key, value in values.items() if value in (tournaments.RULESETS if key == "ruleset" else tournaments.CHOICES[key])}
    try:
        game = casual.create(db, user, seats, values, club, length, draw, venue, ending, night)
    except ServiceError as e:
        db.rollback()
        return _new(request, user, db, [name[:60] for name in seats], values, club, length, draw, venue, ending, _still_on(db, night), status=e.status, error=e.message)
    if draw in ("east", "all"):
        flash(request, tr("The lots are drawn: {seats}", seats=", ".join(f"{tr(wind)} {p.label}" for wind, p in zip(WINDS, game.seated))))
    return go(game.path)


@router.get("/play/{code}")
def game_page(request: Request, game: CasualGame = Depends(a_game), user: User | None = Depends(current_user), db: Session = Depends(get_db)):
    if same := unchanged(request, game):
        return same
    board = casual.totals(game)
    owner, bonus = casual.runs(game, user), casual.end_bonus(game)
    labels = {p.id: p.label for p in game.players}
    known = [p.written for p in game.players] + (casual.known_names(db, user) if owner else [])
    graph = grand.graph(labels, [(hand.seats, hand.changes) for hand in game.hands])
    response = render(request, "casual.html", user, t=game, finish=casual.finish(game), TARGET=riichi.TARGET, talk=comments.of(db, game, user), board=board, graph=graph, swaps=casual.swaps(game), changes=changelog.of_casual(game), can_end=casual.can_end(game, user), can_hand_over=casual.can_hand_over(game, user), clubs=casual.clubs_of(db, user) if owner else [], others=casual.other_clubs(db, user) if owner else [], groups=venues.nearest(db, user, game.club) if owner else [], points={s.player.id: s.points for s in board}, owner=owner,
                      playing=user is not None and any(p.user_id == user.id for p in game.players), names_in=lambda hand: [labels[n] for n in hand.seats],
                      why_not=casual.why_not(game, user), undone=play.undone(game.all_hands), bonus=bonus if any(bonus.values()) else {}, picture=sharing.of_game(game), post=sharing.game_text(game), known=list(dict.fromkeys(known)), qr=qr(urls.casual(game.code)),
                      data=for_script(game, game.path, casual.most_hands(game), [p.label for p in game.seated]) | {"seats": [p.id for p in game.seated]})
    response.headers["X-Robots-Tag"] = "noindex"                     # only for those who were given the address
    return response


@router.post("/play/{code}/seats", dependencies=FORM)
def change_seats(request: Request, seats: list[str] = Depends(four), game: CasualGame = Depends(a_game), user: User = Depends(require_user),
                 db: Session = Depends(get_db)):
    casual.change_seats(db, game, user, seats)
    flash(request, tr("The players are changed, from the next hand on."))
    return go(game.path)


@router.post("/play/{code}/name", dependencies=FORM)
def rename(request: Request, player: int = Form(0), name: str = Form(""), game: CasualGame = Depends(a_game), user: User = Depends(require_user),
           db: Session = Depends(get_db)):
    casual.rename(db, game, user, player, name)
    flash(request, tr("Saved."))
    return go(game.path)


@router.post("/play/{code}/club", dependencies=FORM)
def set_club(request: Request, club: str = Form(""), other: str = Form(""), game: CasualGame = Depends(a_game), user: User = Depends(require_user), db: Session = Depends(get_db)):
    casual.set_club(db, game, user, chosen_club(club, other) or "")
    flash(request, tr("Saved."))
    return go(game.path)


@router.post("/play/{code}/club/take-out", dependencies=FORM)
def take_out(request: Request, club: str = Form(""), game: CasualGame = Depends(a_game), user: User = Depends(require_user), db: Session = Depends(get_db)):
    casual.take_out(db, game, user, club)
    flash(request, tr("The game no longer belongs to the club."))
    return go(game.path)


@router.post("/play/{code}/venue", dependencies=FORM)
def set_venue(request: Request, venue: str = Form(""), game: CasualGame = Depends(a_game), user: User = Depends(require_user), db: Session = Depends(get_db)):
    casual.set_venue(db, game, user, venue)
    flash(request, tr("Saved."))
    return go(game.path)


@router.post("/play/{code}/leave", dependencies=FORM)
def leave(game: CasualGame = Depends(a_game), user: User = Depends(require_user), db: Session = Depends(get_db)):
    casual.leave(db, game, user)
    return go(game.path)


@router.post("/play/{code}/end", dependencies=FORM)
def end(request: Request, ended: str = Form(""), game: CasualGame = Depends(a_game), user: User = Depends(require_user), db: Session = Depends(get_db)):
    casual.end(db, game, user, bool(ended))
    if ended and user.id != game.owner_id:
        flash(request, tr("The game is ended. {name} can still play on.", name=game.owner.label))
    return go(game.path)


@router.post("/play/{code}/hand-over", dependencies=FORM)
def hand_over(request: Request, username: str = Form(""), game: CasualGame = Depends(a_game), user: User = Depends(require_user), db: Session = Depends(get_db)):
    person = casual.hand_over(db, game, user, username)
    flash(request, tr("{name} runs this table now.", name=person.label))
    return go(game.path)


@router.post("/play/{code}/delete", dependencies=FORM)
def delete(request: Request, sure: str = Form(""), game: CasualGame = Depends(a_game), user: User = Depends(require_user), db: Session = Depends(get_db)):
    if not sure:
        raise ServiceError(tr("Tick the box to delete it."))
    casual.delete(db, game, user)
    flash(request, tr("The game is deleted."))
    return go("/play")


# ---- hands, sent by static/score.js ---------------------------------------------------------------


def scorer(user: User | None = Depends(current_user)) -> User:
    """A script can't follow the way to the login page."""
    if user is None:
        raise ServiceError(tr("You've been logged out. Log in again to send this hand."), 403)
    return user


@router.post("/play/{code}/hands", dependencies=SCRIPT)
def add_hand(game: CasualGame = Depends(a_game), user: User = Depends(scorer), data: dict = Depends(sent), db: Session = Depends(get_db)):
    hand = casual.add(db, game, user, data.get("id"), data)
    return JSONResponse({"value": hand.value, "changes": hand.changes})


@router.post("/play/{code}/hands/{hid}", dependencies=SCRIPT)
def correct_hand(hid: int, game: CasualGame = Depends(a_game), user: User = Depends(scorer), data: dict = Depends(sent), db: Session = Depends(get_db)):
    hand = casual.correct(db, game, user, hid, revision_in(data), data)
    return JSONResponse({"value": hand.value, "changes": hand.changes})


@router.post("/play/{code}/hands/{hid}/remove", dependencies=SCRIPT)
def remove_hand(hid: int, game: CasualGame = Depends(a_game), user: User = Depends(scorer), data: dict = Depends(sent), db: Session = Depends(get_db)):
    casual.remove(db, game, user, hid, revision_in(data), bool(data.get("last")))
    return JSONResponse({})


@router.post("/play/{code}/hands/{hid}/restore", dependencies=SCRIPT)
def restore_hand(hid: int, game: CasualGame = Depends(a_game), user: User = Depends(scorer), data: dict = Depends(sent), db: Session = Depends(get_db)):
    casual.restore(db, game, user, hid, revision_in(data))
    return JSONResponse({})

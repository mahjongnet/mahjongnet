"""The API for apps and other programs. docs/api.md describes it; keep both alike.

It follows the same rules as the pages, as it calls the same functions. It never looks at cookies, only at the key in the Authorization
header, so another site can't use the login of somebody who visits it, and any site may call it. What's here can be added to, but what
exists has to stay as it is: a change that breaks programs needs a /api/v2.
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Path, Query, Request, Response
from fastapi.openapi.utils import get_openapi
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import __version__, accounts, apikeys, casual, clubs, lang, play, rankings, ratelimit, statistics, tournaments, urls, venues, watching
from ..config import HOME, settings
from ..db import get_db
from ..errors import ServiceError
from ..lang import tr
from ..models import ApiKey, CasualGame, CasualHand, Club, GameTable, Hand, Round, Tournament, User, Venue
from ..scoring import riichi, tiles
from .casual_routes import a_game
from .deps import address
from .play_routes import a_table, revision_in, sent
from .routes import a_club, a_tournament, nothing

PER_PAGE = 50
FEATURES = ["bots", "bot-accounts", "sign-in", "games-keys", "sign-in-link", "language", "more-rulesets"]                         # what was added since the first version, for programs that also talk with older servers
OPTIONS = ("minimum", "listed_limit", "uma", "oka", "red_fives", "flowers")                            # of tournaments.CHOICES, those that casual games have


# ---- who's asking ---------------------------------------------------------------------------------


def caller(request: Request, authorization: str = Header("", description="Bearer and an API key"), db: Session = Depends(get_db)) -> ApiKey | None:
    """None without a key, which is enough for whatever everyone can see."""
    kind, _, text = authorization.partition(" ")
    key = apikeys.find(db, text.strip()) if kind.lower() == "bearer" else None
    limit, who = (ratelimit.api_key, key.id) if key else (ratelimit.api_address, address(request))
    if wait := limit.wait(who):
        raise HTTPException(429, tr("Too many requests. Try again in {n} seconds.", n=wait), {"Retry-After": str(wait)})
    limit.count(who)
    if authorization and key is None:
        raise HTTPException(401, tr("This key doesn't work. It may have been deleted, or the password was changed."), {"WWW-Authenticate": "Bearer"})
    return key


def viewer(key: ApiKey | None = Depends(caller)) -> User | None:
    return key.user if key else None


def person(user: User | None = Depends(viewer)) -> User:
    if user is None:
        raise HTTPException(401, tr("This needs an API key."), {"WWW-Authenticate": "Bearer"})
    return user


def writer(user: User = Depends(person), key: ApiKey = Depends(caller)) -> User:
    if not key.may_write:
        raise ServiceError(tr("This key can only read."), 403)
    if key.games_only:
        raise ServiceError(tr("This key is only for casual games that were opened with it."), 403)
    return user


def opener(user: User = Depends(person), key: ApiKey = Depends(caller)) -> User:
    """For opening casual games, which a key for games can do, too."""
    if not key.may_write:
        raise ServiceError(tr("This key can only read."), 403)
    return user


def scorer(user: User = Depends(opener), key: ApiKey = Depends(caller), game: CasualGame = Depends(a_game)) -> User:
    """For casual games. A key for games only reaches those that were opened with it."""
    if key.games_only and game.key_id != key.id:
        raise ServiceError(tr("This key is only for casual games that were opened with it."), 403)
    return user


router = APIRouter(prefix="/api/v1", dependencies=[Depends(caller)])


# ---- what the answers look like -------------------------------------------------------------------


def _at(at: datetime | None) -> str | None:
    return f"{at.isoformat(timespec='seconds')}Z" if at else None


def _user(user: User | None) -> dict | None:
    return user and {"username": user.username if user.local else f"{user.username}@{user.domain}", "name": user.label, "bot": user.bot, "url": f"{settings.base_url}{user.path}" if user.local else user.ap_id}


def _club(club: Club | None) -> dict | None:
    return club and {"name": club.name, "title": club.title, "url": f"{settings.base_url}{club.path}"}


def _account(user: User | None) -> str | None:
    return _user(user)["username"] if user else None


def _hands(hands: list[Hand] | list[CasualHand], states: list[dict]) -> list[dict]:
    return [{"id": h.id, "number": n, "client_id": h.client_id, "seats": getattr(h, "seats", None), "state": state, "result": h.result, "value": h.value, "changes": h.changes, "revision": h.revision,
             "created_at": _at(h.created_at)} for n, (h, state) in enumerate(zip(hands, states), 1)]


def _game(game: CasualGame, user: User | None, full: bool = True) -> dict:
    found = {
        "code": game.code, "url": urls.casual(game.code), "ruleset": game.ruleset, "options": game.scoring, "length": casual.length_of(game), "endings": game.endings,
        "club": _club(game.club), "venue": _venue(game.venue), "event": {"title": game.night.title, "url": f"{settings.base_url}{game.night.path}"} if game.night else None, "owner": _user(game.owner), "created_at": _at(game.created_at), "ended_at": _at(game.ended_at), "start_points": riichi.START_POINTS if game.ruleset == "riichi" else 0,
        "players": [{"id": p.id, "name": p.label, "username": _account(p.user), "seat": p.seat, "bot": p.bot} for p in game.players],
        "scores": [{"player": s.player.id, "rank": s.rank, "points": s.points, "hands": s.hands} for s in casual.totals(game)], "hands_played": len(game.hands),
    }
    if full:
        states = game.states
        found |= {"hands": _hands(game.hands, states), "next": states[-1], "over": over.why if (over := casual.finish(game)) else None, "can_edit": not casual.why_not(game, user)}
    return found


def _tournament(t: Tournament) -> dict:
    return {"id": t.id, "url": urls.tournament(t.id), "name": t.name, "date": t.date, "time": t.time, "place": t.place, "venue": _venue(t.venue), "club": _club(t.club), "ruleset": t.ruleset, "rounds_planned": t.all_rounds, "finals": t.finals, "second_chance": t.knockout and t.second_chance == "yes",
            "rounds_started": len(t.started), "round_open": t.open_round.number if t.open_round else None, "players": sum(e.kind == "player" for e in t.entries), "finished_at": _at(t.finished_at)}


def _seats(table: GameTable) -> list[dict]:
    return [{"seat": s.seat, "entry": s.entry_id, "name": s.entry.name, "points": s.points} for s in table.seats]


def _round(r: Round) -> dict:
    clock = None if r.seconds_left is None else {"running": r.clock_ends is not None, "ends_at": _at(r.clock_ends), "seconds_left": r.seconds_left}
    return {"number": r.number, "stage": r.stage, "hands": r.hands, "minutes": r.minutes, "knockout_tables": r.main_tables, "started_at": _at(r.started_at), "closed_at": _at(r.closed_at), "clock": clock, "sitting_out": [s.entry_id for s in r.sitting_out],
            "tables": [{"number": table.number, "seats": _seats(table), "hands_played": len(table.hands), "done": table.done} for table in r.game_tables]}


def _table(table: GameTable, who: play.Who) -> dict:
    t, states = table.round.tournament, table.states
    return {"tournament": _tournament(t), "round": table.round.number, "number": table.number, "url": f"{settings.base_url}{table.path}", "ruleset": t.ruleset, "options": t.scoring, "hands_planned": table.round.hands,
            "start_points": riichi.START_POINTS if t.ruleset == "riichi" else 0, "seats": _seats(table), "scorer": table.scorer_id, "done": table.done, "hands": _hands(table.hands, states), "next": states[-1],
            "can_edit": not play.why_not(table, who)}


def _venue(venue: Venue | None) -> dict | None:
    return venue and {"id": venue.id, "url": f"{settings.base_url}{venue.path}", "name": venue.name, "country": venue.country, "province": venue.province, "city": venue.city, "address": venue.address, "latitude": venue.lat, "longitude": venue.lon}


def _saved(hand: Hand | CasualHand) -> dict:
    return {"id": hand.id, "result": hand.result, "value": hand.value, "changes": hand.changes, "revision": hand.revision}


def _fresh(request: Request, stamp: str, user: User | None, more: str = "") -> tuple[dict[str, str], bool]:
    """Headers, and whether the program has this version already."""
    tag = f'"{stamp}.{user.id if user else 0}{more}"'
    known = [each.strip().removeprefix("W/") for each in request.headers.get("if-none-match", "").split(",")]
    return {"ETag": tag, "Cache-Control": "private, no-cache", "Vary": "Authorization"}, tag in known


# ---- the server -----------------------------------------------------------------------------------


@router.get("", summary="About the server")
def about():
    return {"name": settings.name, "software": "mahjongnet", "version": __version__, "api": 1, "url": settings.base_url, "rulesets": list(tournaments.RULESETS), "tournament_rulesets": list(tournaments.MAIN), "features": FEATURES, "languages": list(lang.catalogs()),
            "documentation": f"{HOME}/blob/main/docs/api.md", "openapi": f"{settings.base_url}/api/v1/openapi.json"}


@router.get("/openapi.json", include_in_schema=False)
def schema():
    return get_openapi(title="MahjongNet", version="1", summary="Games, tournaments and leaderboards of a MahjongNet server", routes=router.routes, servers=[{"url": settings.base_url}])


@router.get("/rulesets/{ruleset}", summary="A ruleset's options, patterns and tiles, for scoring forms")
def ruleset(ruleset: str):
    if ruleset not in tournaments.RULESETS:
        raise nothing()
    rules, offered = tournaments.RULES[ruleset], tournaments.OFFERED[ruleset]
    page = rules.for_page(rules.Options())
    names = {key: tr(p.name) for key, p in rules.PATTERNS.items()}
    return {"ruleset": ruleset, "name": tr(tournaments.RULESETS[ruleset]), "options": {key: list(offered[key]) for key in OPTIONS if offered[key]}, "lengths": list(casual.LENGTHS) if ruleset == "riichi" else ["free"], "endings": list(casual.ENDINGS) if ruleset == "riichi" else [],
            "names": names, "rules": page, "tiles": tiles.TILES if ruleset in tournaments.MAIN else [], "flowers": tiles.FLOWERS if ruleset in ("orama-108", "mcr") else []}


@router.get("/now", summary="What's being played now")
def now(user: User | None = Depends(viewer), db: Session = Depends(get_db)):
    found = watching.now(db)
    return {"tournaments": [_tournament(t) for t in found.tournaments], "games": [_game(g, user, False) for g in found.games]}


@router.get("/log", summary="Finished tournaments and casual games, the latest first")
def log(page: int = Query(1, ge=1, le=100_000), db: Session = Depends(get_db)):
    records, more = watching.log(db, page)
    return {"page": page, "more": more, "records": [{"at": _at(r.at), "kind": "game" if r.casual else "tournament", "id": r.of.code if r.casual else r.of.id, "ruleset": r.of.ruleset, "name": "" if r.casual else r.of.name,
                                                     "best": [{"rank": rank, "name": name, "points": points} for rank, name, points in r.best]} for r in records]}


@router.get("/leaderboard", summary="Everyone's points from finished games")
def leaderboard(ruleset: str = "", club: str = "", by: Literal["total", "tournament", "casual"] = "total", show: Literal["total", "average"] = "total", page: int = Query(1, ge=1, le=100_000), db: Session = Depends(get_db)):
    found = rankings.board(db, a_club(club, db) if club else None, ruleset=ruleset, by=by, page=page, average=show == "average")
    return {"ruleset": found.ruleset, "rulesets": found.rulesets, "show": show, "page": page, "more": found.more, "lines": [
        {"rank": line.rank, "name": line.name, "username": _account(line.user), "tournament": line.tournament, "casual": line.casual, "total": line.total, "tournaments": line.tournaments, "games": line.games,
         "hands": line.hands("total"), "average": line.value("total", True)} for line in found.lines]}


# ---- people and clubs -----------------------------------------------------------------------------


def someone(name: str = Path(description="A username"), db: Session = Depends(get_db)) -> User:
    found = accounts.find(db, name)
    if found is None:
        raise nothing()
    return found


def _profile(user: User) -> dict:
    return {**_user(user), "about": user.about, "link": user.link, "avatar": f"{settings.base_url}{user.avatar_path}" if user.avatar else None, "created_at": _at(user.created_at)}


@router.get("/me", summary="Whose key it is, and what it can do")
def me(user: User = Depends(person), key: ApiKey = Depends(caller), db: Session = Depends(get_db)):
    return {**_profile(user), "language": user.language or None, "key": {"name": key.name, "may_write": key.may_write, "access": apikeys.access_of(key)}, "clubs": [{**_club(r.club), "role": r.role} for r in clubs.of_user(db, user)]}


@router.delete("/me/key", status_code=204, summary="Sign out: delete the key that this is sent with")
def sign_out(user: User = Depends(person), key: ApiKey = Depends(caller), db: Session = Depends(get_db)):
    apikeys.delete(db, user, key.id)


class App(BaseModel):
    model_config = ConfigDict(extra="forbid")
    app: str = Field(max_length=200, description="What the app is called. People see it when they're asked, and in the list of their keys")
    access: Literal["read", "games"] = Field("games", description="`games`: also open casual games, and enter scores in those")
    back: str = Field("", max_length=300, description="The app's own web address, without a #. Then there's also a `link`, which leads back there")


class Secret(BaseModel):
    model_config = ConfigDict(extra="forbid")
    secret: str = Field(max_length=200)
    proof: str = Field("", max_length=200, description="What came after `#allowed=`, if they used the `link`")


@router.post("/sign-in", status_code=201, summary="Get a code with which somebody can sign in to an app")
def sign_in(new: App, request: Request):
    secret, code, link = apikeys.ask(new.app, new.access, address(request), new.back)
    return {"secret": secret, "code": code, "page": f"{settings.base_url}/app", "expires_in": apikeys.MINUTES * 60, "interval": apikeys.INTERVAL,
            **({"link": f"{settings.base_url}/app/{link}"} if link else {})}


@router.post("/sign-in/key", summary="Whether they allowed it. If so, the key, once")
def signed_in(sent: Secret, db: Session = Depends(get_db)):
    status, key = apikeys.collect(db, sent.secret, sent.proof)
    return {"status": status, **({"key": key} if key else {})}


@router.get("/me/games", summary="The latest casual games that they opened or play in")
def my_games(user: User = Depends(person), db: Session = Depends(get_db)):
    return {"games": [_game(g, user, False) for g in casual.games_of(db, user)]}


@router.get("/people/{name}", summary="A profile")
def profile(found: User = Depends(someone)):
    return _profile(found)


@router.get("/people/{name}/games", summary="What somebody played that's over, the latest first")
def played(found: User = Depends(someone), page: int = Query(1, ge=1, le=100_000), db: Session = Depends(get_db)):
    records, more = watching.history(db, found, page)
    return {"page": page, "more": more, "records": [{"at": _at(r.at), "kind": "game" if r.casual else "tournament", "id": r.of.code if r.casual else r.of.id, "ruleset": r.of.ruleset, "name": "" if r.casual else r.of.name,
                                                     "rank": r.rank, "places": r.all, "points": r.points, "others": r.others} for r in records]}


@router.get("/people/{name}/statistics", summary="How somebody plays")
def numbers(found: User = Depends(someone), ruleset: str = "", db: Session = Depends(get_db)):
    s = statistics.of(db, found, ruleset)
    return {"ruleset": s.ruleset, "rulesets": s.rulesets, "games": s.games, "hands": s.hands, "wins": s.wins, "self_drawn": s.drawn, "discarded_winning_tile": s.given, "winning_points": s.worth, "points": s.points,
            "riichi": s.declared, "riichi_won": s.declared_won, "places": s.places, "patterns": dict(s.patterns), "wins_with_patterns": s.known,
            "best": s.best and {"value": s.best.value, "patterns": s.best.patterns, "url": f"{settings.base_url}{s.best.path}", "at": _at(s.best.at)},
            "others": [{"name": o.name, "username": _account(o.user), "games": o.games, "ahead": o.ahead, "behind": o.behind, "hands": o.hands, "won": o.won, "lost": o.lost} for o in s.others]}


@router.get("/clubs", summary="The server's clubs")
def all_clubs(page: int = Query(1, ge=1, le=100_000), db: Session = Depends(get_db)):
    found = db.scalars(select(Club).where(Club.local).order_by(func.lower(Club.title), Club.id).offset((page - 1) * PER_PAGE).limit(PER_PAGE + 1)).all()
    return {"page": page, "more": len(found) > PER_PAGE, "clubs": [_club(c) for c in found[:PER_PAGE]]}


@router.get("/clubs/{name}", summary="A club, its people and its tournaments")
def one_club(club: Club = Depends(a_club), user: User | None = Depends(viewer)):
    """Members are only there if the club shows them, or to other members."""
    return {**_club(club), "description": club.description, "logo": f"{settings.base_url}{club.logo_path}" if club.logo else None,
            "people": [{**_user(r.user), "role": r.role} for r in club.roles if clubs.shows(club, r, user)], "tournaments": [_tournament(t) for t in club.tournaments]}


@router.get("/venues", summary="Where people play. With a key, those nearest to its owner's city and clubs come first")
def all_venues(q: str = "", user: User | None = Depends(viewer), db: Session = Depends(get_db)):
    return {"venues": [_venue(v) for group in venues.nearest(db, user, text=q) for v in group.venues]}


@router.get("/venues/{number}", summary="A venue")
def one_venue(number: int, db: Session = Depends(get_db)):
    venue = venues.find(db, number)
    if venue is None:
        raise ServiceError(tr("This venue isn't in the list any more."), 404)
    return _venue(venue) | {"hours": venue.hours, "fee_per_hour": venue.fee, "fee_per": venue.fee_per, "about": venue.about, "link": venue.link, "club": _club(venue.club), "owner": _user(venue.owner) if venue.owner else None}


# ---- casual games ---------------------------------------------------------------------------------


class NewGame(BaseModel):
    model_config = ConfigDict(extra="forbid")
    players: list[str] = Field(min_length=4, max_length=4, description="East first. @ and a username for somebody with an account, or else a guest's name")
    ruleset: str
    options: dict[str, str] = Field({}, description="See /rulesets/{ruleset}")
    club: str = Field("", description="The name of any club on the server, or empty")
    venue: int | None = Field(None, description="The `id` of one of /venues")
    length: Literal["free", "east", "south"] = Field("free", description="Only for Riichi")
    endings: list[Literal["sudden", "stop", "below"]] = Field([], description="Only for Riichi with a length. See docs/api.md")
    draw: Literal["no", "east", "all"] = Field("no", description="Whether the server draws who's East, or all the seats")
    bots: set[Annotated[int, Field(ge=0, le=3)]] = Field(set(), description="Which of the `players`, from 0, a computer plays for. Such a game belongs to no club, and doesn't count in leaderboards and statistics")


class Players(BaseModel):
    model_config = ConfigDict(extra="forbid")
    players: list[str] = Field(min_length=4, max_length=4)
    bots: set[Annotated[int, Field(ge=0, le=3)]] = Field(set(), description="Which of the `players`, from 0, a computer plays for. Who was in the game before stays what they were")


HAND = {"requestBody": {"required": True, "content": {"application/json": {"schema": {"type": "object", "description": "See docs/api.md. A correction also has the hand's `revision`."}}}}}


@router.post("/games", status_code=201, summary="Open a table")
def open_table(new: NewGame, user: User = Depends(opener), key: ApiKey = Depends(caller), db: Session = Depends(get_db)):
    offered = tournaments.OFFERED.get(new.ruleset)
    if offered is None or any(key not in OPTIONS or value not in offered[key] for key, value in new.options.items()):
        raise ServiceError(tr("This ruleset or one of its options doesn't exist."))
    game = casual.create(db, user, new.players, {"ruleset": new.ruleset, **new.options}, new.club, new.length, new.draw, str(new.venue or ""), new.endings, bots=new.bots, key=key.id)
    return _game(game, user)


@router.get("/games/{code}", summary="A casual game with all its hands")
def one_game(request: Request, game: CasualGame = Depends(a_game), user: User | None = Depends(viewer)):
    headers, known = _fresh(request, game.stamp, user)
    return Response(status_code=304, headers=headers) if known else JSONResponse(_game(game, user), headers=headers)


@router.post("/games/{code}/hands", summary="Enter a hand", openapi_extra=HAND)
def add_hand(game: CasualGame = Depends(a_game), user: User = Depends(scorer), data: dict = Depends(sent), db: Session = Depends(get_db)):
    return _saved(casual.add(db, game, user, data.get("id"), data))


@router.put("/games/{code}/hands/{hid}", summary="Correct a hand", openapi_extra=HAND)
def correct_hand(hid: int, game: CasualGame = Depends(a_game), user: User = Depends(scorer), data: dict = Depends(sent), db: Session = Depends(get_db)):
    return _saved(casual.correct(db, game, user, hid, revision_in(data), data))


@router.delete("/games/{code}/hands/{hid}", status_code=204, summary="Remove a hand. It stays in the history")
def remove_hand(hid: int, revision: int, game: CasualGame = Depends(a_game), user: User = Depends(scorer), db: Session = Depends(get_db)):
    casual.remove(db, game, user, hid, revision)


@router.post("/games/{code}/hands/{hid}/restore", summary="Put back the last hand, which was removed a moment ago")
def restore_hand(hid: int, revision: int, game: CasualGame = Depends(a_game), user: User = Depends(scorer), db: Session = Depends(get_db)):
    return _saved(casual.restore(db, game, user, hid, revision))


@router.post("/games/{code}/seats", summary="Change who plays from the next hand on")
def change_seats(seats: Players, game: CasualGame = Depends(a_game), user: User = Depends(scorer), db: Session = Depends(get_db)):
    casual.change_seats(db, game, user, seats.players, seats.bots)
    return _game(game, user)


@router.post("/games/{code}/end", summary="End the game")
def end(game: CasualGame = Depends(a_game), user: User = Depends(scorer), db: Session = Depends(get_db)):
    casual.end(db, game, user, True)
    return _game(game, user)


@router.post("/games/{code}/reopen", summary="Play on after all")
def reopen(game: CasualGame = Depends(a_game), user: User = Depends(scorer), db: Session = Depends(get_db)):
    casual.end(db, game, user, False)
    return _game(game, user)


# ---- tournaments ----------------------------------------------------------------------------------


@router.get("/tournaments", summary="Tournaments, the latest first")
def all_tournaments(page: int = Query(1, ge=1, le=100_000), finished: bool | None = None, db: Session = Depends(get_db)):
    query = select(Tournament).order_by(Tournament.date.desc(), Tournament.id.desc())
    if finished is not None:
        query = query.where(Tournament.finished_at.is_not(None) if finished else Tournament.finished_at.is_(None))
    found = db.scalars(query.offset((page - 1) * PER_PAGE).limit(PER_PAGE + 1)).all()
    return {"page": page, "more": len(found) > PER_PAGE, "tournaments": [_tournament(t) for t in found[:PER_PAGE]]}


@router.get("/tournaments/{tid}", summary="A tournament with its players, rounds and leaderboard")
def one_tournament(request: Request, t: Tournament = Depends(a_tournament), user: User | None = Depends(viewer)):
    headers, known = _fresh(request, t.stamp, user)
    if known:
        return Response(status_code=304, headers=headers)
    return JSONResponse({**_tournament(t), "about": t.about, "options": t.scoring, "ranking": t.ranking, "hands": t.hands, "minutes": t.minutes, "signup_open": tournaments.signup_open(t), "role": clubs.role(t.club, user) or None,
                         "entries": [{"id": e.id, "number": e.number, "name": e.name, "username": _account(e.user), "kind": e.kind} for e in t.entries], "rounds": [_round(r) for r in t.started],
                         "leaderboard": [{"rank": s.rank, "entry": s.player.id, "name": s.player.name, "points": s.points, "raw": s.raw, "rounds": s.rounds} for s in tournaments.leaderboard(t)],
                         "second_chance_leaderboard": [{"rank": s.rank, "entry": s.player.id, "name": s.player.name, "points": s.points, "raw": s.raw, "rounds": s.rounds} for s in tournaments.second_board(t)]}, headers=headers)


def who(table: GameTable = Depends(a_table), user: User | None = Depends(viewer), x_scorer_key: str = Header("", description="From /tables/{code}/claim")) -> play.Who:
    t = table.round.tournament
    if clubs.role(t.club, user):
        return play.Who(clubs.signature(user, True), True, x_scorer_key)
    return play.Who(table.scorer.name if play.is_scorer(table, play.Who(key=x_scorer_key)) else "", False, x_scorer_key)


AT = "/tournaments/{tid}/rounds/{n}/tables/{m}"


@router.get(AT, summary="A table with all its hands")
def one_table(request: Request, table: GameTable = Depends(a_table), who: play.Who = Depends(who), user: User | None = Depends(viewer)):
    headers, known = _fresh(request, table.round.tournament.stamp, user, "." + ("" if play.why_not(table, who) else "e"))
    return Response(status_code=304, headers=headers) if known else JSONResponse(_table(table, who), headers=headers)


@router.post(AT + "/hands", summary="Enter a hand", openapi_extra=HAND, dependencies=[Depends(writer)])
def add_at_table(table: GameTable = Depends(a_table), who: play.Who = Depends(who), data: dict = Depends(sent), db: Session = Depends(get_db)):
    return _saved(play.add(db, table, who, data.get("id"), data))


@router.put(AT + "/hands/{hid}", summary="Correct a hand", openapi_extra=HAND, dependencies=[Depends(writer)])
def correct_at_table(hid: int, table: GameTable = Depends(a_table), who: play.Who = Depends(who), data: dict = Depends(sent), db: Session = Depends(get_db)):
    return _saved(play.correct(db, table, who, hid, revision_in(data), data))


@router.delete(AT + "/hands/{hid}", status_code=204, summary="Remove a hand. It stays in the history", dependencies=[Depends(writer)])
def remove_at_table(hid: int, revision: int, table: GameTable = Depends(a_table), who: play.Who = Depends(who), db: Session = Depends(get_db)):
    play.remove(db, table, who, hid, revision)


@router.post(AT + "/hands/{hid}/restore", summary="Put back the last hand, which was removed a moment ago", dependencies=[Depends(writer)])
def restore_at_table(hid: int, revision: int, table: GameTable = Depends(a_table), who: play.Who = Depends(who), db: Session = Depends(get_db)):
    return _saved(play.restore(db, table, who, hid, revision))


@router.post(AT + "/done", summary="Finish the table before all its hands are played", dependencies=[Depends(writer)])
def done(table: GameTable = Depends(a_table), who: play.Who = Depends(who), db: Session = Depends(get_db)):
    play.set_done(db, table, who, True)
    return _table(table, who)


class Claim(BaseModel):
    model_config = ConfigDict(extra="forbid")
    entry: int = Field(description="Who enters the scores: one of the table's entries")


def scanned(code: str = Path(description="From a table's QR code: what's after /t/"), db: Session = Depends(get_db)) -> GameTable:
    found = play.by_code(db, code)
    if found is None:
        raise nothing()
    t = found.tournament
    table = play.find(t, t.open_round.number, found.number) if t.open_round else None
    if table is None:
        raise ServiceError(tr("No round is being played at this table now."), 409)
    return table


@router.get("/tables/{code}", summary="The table that a QR code leads to in the round being played")
def scanned_table(table: GameTable = Depends(scanned), user: User | None = Depends(viewer), x_scorer_key: str = Header("")):
    return _table(table, who(table, user, x_scorer_key))


@router.post("/tables/{code}/claim", summary="Become the table's scorer", dependencies=[Depends(writer)])
def claim(claimed: Claim, table: GameTable = Depends(scanned), db: Session = Depends(get_db)):
    """The `scorer_key` in the answer goes into the X-Scorer-Key header of what's sent for this table."""
    key = play.claim(db, table, play.Who(at_table=True), claimed.entry)
    return {"scorer_key": key, "tournament": table.round.tournament_id, "round": table.round.number, "table": table.number}

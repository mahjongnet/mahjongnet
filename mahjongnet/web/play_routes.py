"""The pages where scores are entered, and the codes that lead to them."""

from __future__ import annotations

import json

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from sqlalchemy.orm import Session

from .. import changelog, clubs, grand, lang, play, timetable, tournaments, urls
from ..config import settings
from ..db import get_db
from ..errors import NotAllowed, ServiceError
from ..lang import tr
from ..models import CasualGame, GameTable, Tournament, User
from ..scoring import impossible
from .deps import FORM, HERE, WINDS, current_user, flash, qr, render, require_user, static_url, unchanged
from .routes import a_tournament, go, nothing, our_tournament, signed_by

router = APIRouter()
KEEP = 8                                                             # tables that a phone remembers; cookies are small


def official(t: Tournament = Depends(a_tournament), user: User = Depends(require_user)) -> Tournament:
    if not clubs.role(t.club, user):
        raise NotAllowed(tr("Only referees and organizers can do that."))
    return t


def a_table(n: int, m: int, t: Tournament = Depends(a_tournament)) -> GameTable:
    table = play.find(t, n, m)
    if table is None:
        raise nothing()
    return table


def who(request: Request, table: GameTable = Depends(a_table), user: User | None = Depends(current_user)) -> play.Who:
    t = table.round.tournament
    key = request.session.get("scorer", {}).get(str(table.id), "")
    at_table = f"{t.id}:{table.number}" in request.session.get("codes", [])
    if clubs.role(t.club, user):
        return play.Who(clubs.signature(user, clubs.own_role(t.club, user)), True, key, at_table, admin=bool(user.powers))
    scorer = play.is_scorer(table, play.Who(key=key))
    seated = user is not None and any(seat.entry.user_id == user.id for seat in table.seats)
    return play.Who(table.scorer.name if scorer else "", False, key, at_table, seated)


def from_script(request: Request) -> None:
    """Other sites can't send this header, so these need no token from a form, which may be old by the time a phone has a connection."""
    if request.headers.get("x-mahjongnet") != "1":
        raise HTTPException(403, tr("That can't be done."))


async def sent(request: Request) -> dict:
    body = await request.body()
    try:
        data = json.loads(body) if len(body) < 10_000 else None
    except ValueError:
        data = None
    if not isinstance(data, dict):
        raise ServiceError(tr("That can't be done."))
    return data


SCRIPT = [Depends(from_script)]


@router.get("/sw.js")
def service_worker():
    """At the top, because it only works for addresses below its own."""
    return FileResponse(HERE / "static" / "sw.js", media_type="text/javascript", headers={"Cache-Control": "no-cache"})


@router.get("/manifest.webmanifest")
def manifest():
    """What phones and computers need to install the site as an app."""
    icons = [("icon-192.png", "192x192", "any"), ("icon-512.png", "512x512", "any"), ("icon-maskable.png", "512x512", "maskable")]
    return JSONResponse({
        "id": "/", "start_url": "/", "scope": "/", "display": "standalone", "name": settings.name, "short_name": settings.name, "lang": lang.current(),
        "description": tr("Mahjong tournaments, run from your phone"), "theme_color": "#0b6b4f", "background_color": "#f3f5f1",
        "icons": [{"src": static_url(name), "sizes": sizes, "type": "image/png", "purpose": purpose} for name, sizes, purpose in icons],
        "shortcuts": [{"name": tr("Open a table"), "url": "/play/new"}, {"name": tr("Your casual games"), "url": "/play"}],
    }, media_type="application/manifest+json", headers={"Cache-Control": "no-cache"})


@router.get("/install")
def install_page(request: Request, user: User | None = Depends(current_user)):
    return render(request, "install.html", user)


@router.get("/offline")
def offline_page(request: Request):
    """What's shown instead of a page that can't be reached. static/site.js keeps it on the phone."""
    return render(request, "offline.html", None)


# ---- codes ----------------------------------------------------------------------------------------


@router.get("/tournament/{tid}/codes")
def codes_page(request: Request, t: Tournament = Depends(official), user: User = Depends(require_user), db: Session = Depends(get_db)):
    found = [(c.number, urls.table_code(c.code), qr(urls.table_code(c.code))) for c in play.codes(db, t)]
    return render(request, "codes.html", user, t=t, codes=found)


@router.get("/tournament/{tid}/screen")
def screen_page(request: Request, t: Tournament = Depends(a_tournament), user: User | None = Depends(current_user)):
    """For a TV or a projector: the clock, and in turn who sits where and the leaderboard."""
    if same := unchanged(request, t):
        return same
    board = tournaments.leaderboard(t) if t.started else []
    return render(request, "screen.html", user, t=t, board=board, podium=tournaments.podium(t, board), qr=qr(urls.check_in(t.check_in) if t.checking_in and not t.started else f"{settings.base_url}{t.path}{'/live' if t.started and not t.finished_at else ''}"))


@router.get("/tournament/{tid}/live")
def live_page(request: Request, t: Tournament = Depends(a_tournament), user: User | None = Depends(current_user)):
    """The same on a phone: the clock, the tables, who sits where, and the leaderboard."""
    if same := unchanged(request, t):
        return same
    return render(request, "live.html", user, t=t, board=tournaments.leaderboard(t) if t.started else [], me=tournaments.entry_of(t, user), table=timetable.of(t))


@router.get("/tournament/{tid}/live/{m}")
def live_table(request: Request, m: int, t: Tournament = Depends(a_tournament), user: User | None = Depends(current_user)):
    """One table by its number, whichever round is being played. Between rounds, how the last one ended there."""
    last = max([len(r.tables) for r in t.started], default=0)
    if not 1 <= m <= last:
        raise nothing()
    if same := unchanged(request, t):
        return same
    r = t.open_round or t.started[-1]
    return render(request, "live_table.html", user, t=t, r=r, number=m, last=last, table=play.find(t, r.number, m))


@router.get("/t/{code}")
def scanned(request: Request, code: str, user: User | None = Depends(current_user), db: Session = Depends(get_db)):
    found = play.by_code(db, code)
    if found is None:
        raise nothing()
    t, mark = found.tournament, f"{found.tournament_id}:{found.number}"
    known = request.session.get("codes", [])
    if mark not in known:
        request.session["codes"] = [*known, mark][-KEEP:]
    table = play.find(t, t.open_round.number, found.number) if t.open_round else None
    return go(table.path) if table else render(request, "wait.html", user, t=t, number=found.number)


# ---- a table --------------------------------------------------------------------------------------


def for_script(t: Tournament | CasualGame, path: str, most: int, names: list[str]) -> dict:
    """What static/score.js needs."""
    rules = tournaments.RULES[t.ruleset]
    return {
        "path": path, "ruleset": t.ruleset, "most": most, "players": names, "rules": rules.for_page(rules.Options(**t.scoring)), "winds": [tr(w) for w in WINDS],
        "names": {key: tr(p.name) for key, p in rules.PATTERNS.items()} | {key: tr(fact) for key, fact in impossible.FACTS.items()},
        "texts": {
            "hand": tr("Hand {n}"), "correcting": tr("Edit hand {n}"), "value": tr("Hand value: {n}"),
            "limit": tr("Hand value: {n} (the limit)"), "draw": tr("Nobody pays anything.") if t.ruleset == "zung-jung" else tr("Nobody won"),
            "foul": tr("Whoever makes a foul can't win that hand."), "kongs": tr("Nobody can have more than four KANG."),
            "low": tr("A hand needs at least {n} points to win here."), "wrong": tr("A hand can't be worth {n} points."),
            "waiting": tr("Hand {n}: waiting to be sent"), "refused": tr("Hand {n} wasn't taken: {why}"),
            "remove": tr("Remove this hand? It stays in the history."), "drop": tr("Throw this hand away? It was never sent."),
            "left": tr("Tiles still to add: {n}"), "no": tr("These tiles aren't a winning hand."),
            "looking": tr("Looking for the tiles…"), "read": tr("Tiles found: {n}. Check them against the photo before you save."),
            "unsure": tr("The marked ones are the least certain."), "unread": tr("Couldn't be read or didn't fit: {n}."),
            "bonus": tr("Jokers and flowers: {n} points"),
            "which": tr("Say which tile was the joker."), "jokerIs": {"r": tr("The red flowers"), "b": tr("The black flowers"), "none": tr("The winner had no jokers")}, "joker": tr("Joker"),
            "nothing": tr("No tiles were found. Try again from closer, with more light."), "photo": tr("This photo couldn't be opened."),
            "plain": tr("Choose the hand's patterns, or say that it had none."), "ownWind": tr("Own wind: {wind}"),
            "units": tr("Hand value: {count} tai, {n} points") if t.ruleset == "taiwan" else tr("Hand value: {count} fan, {n} points"), "lowFan": tr("A hand needs at least {n} fan to win."), "card": tr("Choose which hand of the card it was."),
            "goesOn": tr("Hand {n}: the others play on"), "nobody": tr("Nobody: the wall ran out"), "nobodyElse": tr("Nobody else: the wall ran out"),
            "chicken": tr("No patterns: a chicken hand."), "kong": tr("{name} needs a kong.", name=tr(rules.PATTERNS[{"mcr": "replacement-tile", "riichi": "after-a-quad"}.get(t.ruleset, "win-on-kong")].name)) if t.ruleset in ("zung-jung", "mcr", "riichi") else "",
            "han": tr("{han} han, {fu} fu: {n}"), "soFar": tr("{han} han so far"), "points": tr("So far: {n}"), "won": tr("{name} won"),
            "from": tr("HU from {name}") if t.ruleset == "orama-108" else tr("from {name}"), "drew": "ZI-MO" if t.ruleset == "orama-108" else tr("self-drawn"),
            "unfinished": tr("Hand {n} isn't finished yet."), "yaku": tr("A hand needs at least one yaku to win. Dora aren't one."),
            "openRiichi": tr("Whoever declared riichi can't have open sets."), "clash": tr("{a} and {b} can't be counted together."),
            "never": tr("No hand can have all of these: {names}."),
            "chombo": tr("Chombo: the hand is played again."), "again": tr("Hand {n}: another win on the same tile"),
            "fu": tr("A hand can't have {han} han and {fu} fu."), "openSet": tr("There's an open triplet or kong, but the hand is entered as concealed. Change one of the two."),
            "settled": {"han": tr("With this many han, the fu make no difference."), "pinfu": tr("No need to count: a pinfu has 30 fu, or 20 if it's self-drawn."),
                        "pairs": tr("No need to count: seven pairs always have 25 fu.")},
            "fuIs": tr("{fu} fu"), "rounded": tr("{sum}, which counts as {fu} fu"),
            "fuParts": {"base": tr("Every hand"), "drawn": tr("Self-drawn"), "concealed": tr("Concealed hand, won on a discard"), "wait": tr("The wait"), "pair": tr("The pair"),
                        "set": tr("Triplet or kong")},
            "dead": tr("Whoever has a dead hand can't win."), "noted": tr("Noted: {what}"), "gained": tr("Points from this: {what}"),
            "unnoted": tr("Were there any KANG, penalties or dead hands? None are noted."), "differ": tr("KANG noted for the winner: {n}. In their tiles: {m}. Only those in the tiles count."),
            "extras": {"closed": tr("Concealed KANG"), "open": tr("Other KANG"), "fouls": tr("Penalties"), "dead": tr("Dead hand")},
            "offline": tr("Correcting a hand needs a connection. Try again in a moment."),
        },
    }


@router.get("/tournament/{tid}/round/{n}/table/{m}")
def table_page(request: Request, table: GameTable = Depends(a_table), who: play.Who = Depends(who),
               user: User | None = Depends(current_user), db: Session = Depends(get_db)):
    t = table.round.tournament
    if same := unchanged(request, t):
        return same
    code = next((c for c in play.codes(db, t) if c.number == table.number), None) if who.official else None
    return render(request, "table.html", user, t=t, table=table, graph=grand.graph({s.entry_id: s.entry.name for s in table.seats}, [([s.entry_id for s in table.seats], h.changes) for h in table.hands]), who=who, why_not=play.why_not(table, who), undone=play.undone(table.all_hands), changes=changelog.of_table(table),
                  can_claim=play.can_claim(table, who), may_call=play.may_call(table, who), waiting=play.calls(t), is_scorer=play.is_scorer(table, who), qr=qr(urls.table_code(code.code)) if code else "",
                  data=for_script(t, table.path, table.round.hands, [seat.entry.name for seat in table.seats]))


@router.post("/tournament/{tid}/round/{n}/table/{m}/claim", dependencies=FORM)
def claim(request: Request, entry: int = Form(0), table: GameTable = Depends(a_table), who: play.Who = Depends(who), db: Session = Depends(get_db)):
    key = play.claim(db, table, who, entry)
    known = {k: v for k, v in request.session.get("scorer", {}).items() if k != str(table.id)}
    request.session["scorer"] = dict([*known.items(), (str(table.id), key)][-KEEP:])
    return go(table.path)


@router.post("/tournament/{tid}/round/{n}/table/{m}/release", dependencies=FORM)
def release(request: Request, table: GameTable = Depends(a_table), who: play.Who = Depends(who), db: Session = Depends(get_db)):
    play.release(db, table, who)
    flash(request, tr("The next person who scans the table's code can enter the scores."))
    return go(table.path)


@router.post("/tournament/{tid}/round/{n}/table/{m}/done", dependencies=FORM)
def done(done: str = Form(""), table: GameTable = Depends(a_table), who: play.Who = Depends(who), db: Session = Depends(get_db)):
    play.set_done(db, table, who, bool(done))
    return go(table.path)


@router.post("/tournament/{tid}/round/{n}/table/{m}/flag", dependencies=FORM)
def flag(request: Request, hand: str = Form(""), note: str = Form(""), table: GameTable = Depends(a_table), who: play.Who = Depends(who),
         db: Session = Depends(get_db)):
    play.flag(db, table, who, int(hand) if hand.isascii() and hand.isdigit() else None, note)
    flash(request, tr("The referees can see it now."))
    return go(table.path)


@router.post("/tournament/{tid}/round/{n}/table/{m}/resolve/{fid}", dependencies=FORM)
def resolve(fid: int, table: GameTable = Depends(a_table), who: play.Who = Depends(who), db: Session = Depends(get_db)):
    play.resolve(db, table, who, fid)
    return go(table.path)


@router.post("/tournament/{tid}/round/{n}/table/{m}/hands", dependencies=SCRIPT)
def add_hand(table: GameTable = Depends(a_table), who: play.Who = Depends(who), data: dict = Depends(sent), db: Session = Depends(get_db)):
    hand = play.add(db, table, who, data.get("id"), data)
    return JSONResponse({"value": hand.value, "changes": hand.changes})


def revision_in(data: dict) -> int:
    return data["revision"] if type(data.get("revision")) is int else 0


@router.post("/tournament/{tid}/round/{n}/table/{m}/hands/{hid}", dependencies=SCRIPT)
def correct_hand(hid: int, table: GameTable = Depends(a_table), who: play.Who = Depends(who), data: dict = Depends(sent), db: Session = Depends(get_db)):
    hand = play.correct(db, table, who, hid, revision_in(data), data)
    return JSONResponse({"value": hand.value, "changes": hand.changes})


@router.post("/tournament/{tid}/round/{n}/table/{m}/hands/{hid}/remove", dependencies=SCRIPT)
def remove_hand(hid: int, table: GameTable = Depends(a_table), who: play.Who = Depends(who), data: dict = Depends(sent), db: Session = Depends(get_db)):
    play.remove(db, table, who, hid, revision_in(data), bool(data.get("last")))
    return JSONResponse({})


@router.post("/tournament/{tid}/round/{n}/table/{m}/hands/{hid}/restore", dependencies=SCRIPT)
def restore_hand(hid: int, table: GameTable = Depends(a_table), who: play.Who = Depends(who), data: dict = Depends(sent), db: Session = Depends(get_db)):
    play.restore(db, table, who, hid, revision_in(data))
    return JSONResponse({})


# ---- penalties, and the end of rounds and tournaments ---------------------------------------------


@router.get("/tournament/{tid}/penalties")
def penalties_page(request: Request, t: Tournament = Depends(a_tournament), user: User | None = Depends(current_user)):
    return render(request, "penalties.html", user, t=t, most=play.most_penalty(t), others=tournaments.others, role=clubs.role(t.club, user))


@router.post("/tournament/{tid}/penalties", dependencies=FORM)
def penalize(request: Request, round: int = Form(0), entry: int = Form(0), points: str = Form(""), off: str = Form(""), reason: str = Form(""),
             t: Tournament = Depends(official), user: User = Depends(require_user), db: Session = Depends(get_db)):
    play.penalize(db, t, clubs.signature(user, clubs.own_role(t.club, user)), round, entry, points, off, reason, bool(user.powers))
    flash(request, tr("Saved."))
    return go(f"{t.path}/penalties")


@router.post("/tournament/{tid}/penalties/{pid}/remove", dependencies=FORM)
def lift(pid: int, t: Tournament = Depends(official), user: User = Depends(require_user), db: Session = Depends(get_db)):
    play.lift(db, t, clubs.signature(user, clubs.own_role(t.club, user)), pid, bool(user.powers))
    return go(f"{t.path}/penalties")


@router.post("/tournament/{tid}/round/{n}/clock", dependencies=FORM)
def change_clock(n: int, action: str = Form(""), minutes: str = Form(""), t: Tournament = Depends(official), db: Session = Depends(get_db)):
    tournaments.set_clock(db, t, n, action, minutes)
    return go(f"{t.path}/round/{n}")


@router.post("/tournament/{tid}/round/{n}/close", dependencies=FORM)
def close_round(request: Request, n: int, sure: str = Form(""), t: Tournament = Depends(our_tournament), who: str = Depends(signed_by), db: Session = Depends(get_db)):
    tournaments.close(db, t, who, n, bool(sure))
    flash(request, tr("{what} is closed.", what=tournaments.round_name(n, t.stage_at(n))))
    return go(t.path)


@router.post("/tournament/{tid}/round/{n}/reopen", dependencies=FORM)
def reopen_round(n: int, t: Tournament = Depends(our_tournament), who: str = Depends(signed_by), db: Session = Depends(get_db)):
    tournaments.reopen(db, t, who, n)
    return go(f"{t.path}/round/{n}")


@router.post("/tournament/{tid}/finish", dependencies=FORM)
def finish(done: str = Form(""), t: Tournament = Depends(our_tournament), who: str = Depends(signed_by), db: Session = Depends(get_db)):
    tournaments.finish(db, t, who) if done else tournaments.unfinish(db, t, who)
    return go(t.path)

"""The pages."""

from __future__ import annotations

import re
from datetime import date, timedelta
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, Response, UploadFile
from fastapi.responses import JSONResponse, RedirectResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session, object_session

from .. import admin as admins
from .. import accounts, achievements, apikeys, casual, changelog, clubs, comments, elsewhere, following, invites, logos, nights, pace, partners, play, rankings, ratelimit, seasons, statistics, theme, timetable, tournaments, urls, venues, watching, zones
from ..ap import serialize, wants_activitypub
from ..ap.routes import ap
from ..config import settings
from ..db import get_db
from ..errors import NotAllowed, ServiceError
from ..lang import catalogs, many, tr
from ..models import CasualGame, Club, Entry, Invite, Role, Round, Season, Tournament, User, utcnow
from . import cheatsheet, sharing
from .deps import FORM, address, current_user, flash, forget_device, known_device, qr, render, require_user, safe_path, start_powers, start_session, unchanged

router = APIRouter()


A_GAME = re.compile(r"/(tournament/\d+(/round/\d+/table/\d+)?|play/[a-z0-9]{10})")


def go(path: str) -> RedirectResponse:
    return RedirectResponse(path, status_code=303)


def admin(user: User = Depends(require_user)) -> User:
    if not user.powers:
        raise NotAllowed(tr("Only the server's admins can do that."))
    return user


def nothing() -> HTTPException:
    return HTTPException(404, "Not Found")


@router.get("/patterns")
@router.get("/patterns/{ruleset}")
def patterns_page(request: Request, ruleset: str = "", back: str = "", user: User | None = Depends(current_user)):
    """What counts in a ruleset. `back`: the game that somebody came from."""
    ruleset = ruleset or next(iter(tournaments.RULESETS))
    if ruleset not in tournaments.RULESETS:
        raise nothing()
    return render(request, "patterns.html", user, ruleset=ruleset, groups=cheatsheet.groups(ruleset), about=cheatsheet.intro(ruleset), back=back if A_GAME.fullmatch(back) else "")


@router.get("/tour")
def tour_page(request: Request, user: User | None = Depends(current_user)):
    """What the software can do, with pictures."""
    return render(request, "tour.html", user)


def for_software(request: Request) -> bool:
    return wants_activitypub(request.headers.get("accept"))


# ---- the front page and accounts ------------------------------------------------------------------


@router.get("/")
def front(request: Request, user: User | None = Depends(current_user), db: Session = Depends(get_db)):
    now = watching.now(db)
    if same := unchanged(request, now):
        return same
    everyone = db.scalars(select(Club).where(Club.local).order_by(func.lower(Club.title)).limit(200)).all()
    mine = [club for club in everyone if user and any(r.user_id == user.id for r in club.roles)]
    recent, playing = (date.today() - timedelta(days=2)).isoformat(), [t.id for t in now.tournaments]
    coming = [] if user else db.scalars(select(Tournament).where(Tournament.date >= recent, Tournament.finished_at.is_(None), Tournament.id.not_in(playing)).order_by(Tournament.date, Tournament.time, Tournament.id).limit(30)).all()
    past = [] if user else db.scalars(select(Tournament).where((Tournament.date < recent) | Tournament.finished_at.is_not(None), Tournament.id.not_in(playing)).order_by(Tournament.date.desc(), Tournament.id.desc()).limit(3)).all()
    waiting = [(club, len(asking)) for club in mine if clubs.among(club, user, club.approving) and (asking := clubs.waiting(club))]
    invited = [(club, len(asked)) for club in mine if clubs.own_role(club, user) == "organizer" and (asked := nights.invitations(db, club))]
    seats, games = watching.playing(db, user) if user else ([], [])
    return render(request, "front.html", user, now=now, waiting=waiting, invited=invited, seats=seats, games=games, events=nights.with_away(nights.upcoming(db, user, mine, playing), elsewhere.coming(db, user, 2)) if user else [], points=_points, coming=coming, past=past, mine=mine, others=[club for club in everyone if club not in mine], new=accounts.nobody_yet(db))


@router.get("/more")
def more_page(request: Request, user: User | None = Depends(current_user)):
    return render(request, "more.html", user)


@router.get("/clubs")
def clubs_page(request: Request, user: User | None = Depends(current_user), db: Session = Depends(get_db)):
    everyone, mine = db.scalars(select(Club).where(Club.local).order_by(func.lower(Club.title)).limit(1000)).all(), casual.clubs_of(db, user) if user else []
    return render(request, "clubs.html", user, mine=mine, others=[club for club in everyone if club not in mine])


def _points(game: CasualGame) -> dict[int, int]:
    return {s.player.id: s.points for s in casual.totals(game)}


NO_CLUB = "-"                                                        # in an address, in place of a club's name


@router.get("/log")
def log_page(request: Request, page: int = Query(1, ge=1, le=100_000), club: list[str] = Query([]), user: User | None = Depends(current_user), db: Session = Depends(get_db)):
    """`club`: the names of those whose games to show, and NO_CLUB for games without one. Everything if there are none."""
    held, clubless = watching.holders(db)
    names = [c.name for c in held] + [NO_CLUB] * clubless
    chosen = [name for name in names if name in club]
    records, more = watching.log(db, page, [c for c in held if c.name in chosen], NO_CLUB in chosen)

    def address(names: list[str], page: int = 1) -> str:
        query = [("club", name) for name in names] + [("page", page)] * (page > 1)
        return "/log" + ("?" + urlencode(query) if query else "")

    def toggled(name: str) -> str:
        """The first page with one more club chosen, or one less."""
        return address([n for n in names if (n in chosen) != (n == name)])
    return render(request, "log.html", user, records=records, page=page, more=more, held=held, choices=names, chosen=chosen, address=address, toggled=toggled)


def _rankings(request: Request, user: User | None, db: Session, club: Club | None, players: str, rules: str, by: str, order: str, page: int, season: Season | None = None, show: str = "", **more):
    by, up = by if by in rankings.COLUMNS else season.counts if season else "total", order == "up"
    average = {"average": True, "total": False}.get(show)            # or what's usual for the ruleset
    found = partners.board(db, rules, by, up, page, average) if players == "together" else rankings.board(db, club, players == "local", rules, by, up, page, season, average)
    now = ({"season": season.id} if season else {} if club else {"players": players}) | {"rules": found.ruleset, "by": by, "order": "up" if up else "down"} | ({} if average is None else {"show": show})

    def address(**changes) -> str:
        """The same page with something else chosen, from its first part on."""
        return f"{request.url.path}?{urlencode({key: value for key, value in (now | changes).items() if value is not None})}"
    return render(request, "rankings.html", user, club=club, players=players, board=found, by=by, order=now["order"], page=page, address=address, season=season, BY_AVERAGE=rankings.BY_AVERAGE, season_over=season is not None and seasons.is_over(season), **more)


@router.get("/leaderboard")
def leaderboard_page(request: Request, players: str = "all", rules: str = "", show: str = "", by: str = "", order: str = "", page: int = Query(1, ge=1, le=100_000),
                     user: User | None = Depends(current_user), db: Session = Depends(get_db)):
    everyone = db.scalars(select(Club).where(Club.local).order_by(func.lower(Club.title)).limit(200)).all()
    servers = [p for p in partners.every(db) if p.data is not None]
    return _rankings(request, user, db, None, players if players == "local" or players == "together" and servers else "all", rules, by, order, page, show=show, clubs=everyone, servers=servers)


@router.get("/register")
def register_page(request: Request, next: str = "/", user: User | None = Depends(current_user), db: Session = Depends(get_db)):
    if user:
        return go(safe_path(next))
    return render(request, "register.html", None, next=safe_path(next), closed=not settings.open_signups and not accounts.nobody_yet(db))


async def form_values(request: Request) -> dict[str, str]:
    return {key: value[:2000] for key, value in (await request.form()).items() if isinstance(value, str)}


@router.post("/register", dependencies=FORM)
def register(request: Request, username: str = Form(""), password: str = Form(""), display_name: str = Form(""),
             next: str = Form("/"), invitation: str = Form(""), values: dict = Depends(form_values), db: Session = Depends(get_db)):
    """`values["repeated"]`: the password a second time, unless they could see what they typed."""
    invite = invites.find(db, invitation) if invitation else None

    def again(message: str, status: int = 400):
        return render(request, "register.html", None, status=status, error=message, username=username[:100],
                      display_name=display_name[:100], next=safe_path(next), invite=invite)
    # Invitations have a limit of their own, and a whole club may be on the same Wi-Fi.
    if not invite and (wait := ratelimit.signups.wait(address(request))):
        return again(tr("That's many new accounts in a short time. Try again in {time}.", time=ratelimit.minutes(wait)), 429)
    if values.get("repeated", password[:2000]) != password[:2000]:                 # an empty one is wrong too
        return again(tr("The two passwords aren't the same."))
    try:
        user = accounts.register(db, username, password, display_name, invite)
        user.mode, user.color = request.session.pop("mode", ""), request.session.pop("color", "")       # what they chose as a visitor
        db.commit()
    except ServiceError as e:
        return again(e.message, e.status)
    if not invite:
        ratelimit.signups.count(address(request))
    forget_device(request, db)
    start_session(request, user)
    flash(request, tr("Welcome, {name}!", name=user.label))
    return go(_after(invite) if invite else safe_path(next))


def _after(invite: Invite) -> str:
    return invite.club.path if invite.club else "/new-club" if invite.kind == invites.FOUNDER else "/"


@router.get("/join/{code}")
def invited(request: Request, code: str, user: User | None = Depends(current_user), db: Session = Depends(get_db)):
    invite = invites.find(db, code)
    if user is None:
        return render(request, "register.html", None, invite=invite)
    return render(request, "join.html", user, invite=invite, news=invites.news(invite, user), after=_after(invite))


@router.post("/join/{code}", dependencies=FORM)
def accept(request: Request, code: str, user: User = Depends(require_user), db: Session = Depends(get_db)):
    invite = invites.find(db, code)
    invites.accept(db, invite, user)
    flash(request, tr("Welcome, {name}!", name=user.label))
    return go(_after(invite))


@router.get("/login")
def login_page(request: Request, next: str = "/", user: User | None = Depends(current_user)):
    return go(safe_path(next)) if user else render(request, "login.html", None, next=safe_path(next))


@router.post("/login", dependencies=FORM)
def login(request: Request, username: str = Form(""), password: str = Form(""), next: str = Form("/"), db: Session = Depends(get_db)):
    one, everyone = (username.strip().lower()[:100], address(request)), address(request)

    def again(message: str, status: int):
        return render(request, "login.html", None, status=status, error=message, username=username[:100], next=safe_path(next))
    if wait := max(ratelimit.wrong_passwords_account.wait(one), ratelimit.wrong_passwords_address.wait(everyone)):
        return again(tr("Too many wrong passwords. Try again in {time}.", time=ratelimit.minutes(wait)), 429)
    user = accounts.log_in(db, username, password)
    if user is None:
        ratelimit.wrong_passwords_account.count(one)
        ratelimit.wrong_passwords_address.count(everyone)
        return again(tr("That username and password don't match."), 403)
    ratelimit.wrong_passwords_account.clear(one)
    if user.suspended:
        return again(tr("This account is suspended.") + (" " + tr("Questions: {contact}", contact=settings.contact) if settings.contact else ""), 403)
    forget_device(request, db)
    start_session(request, user)
    return go(safe_path(next))


def _reset(request: Request, person: User | None, code: str, status: int = 200, **ctx):
    """Without a person, the link doesn't work any more."""
    response = render(request, "reset.html", None, status=status if person else 404, person=person, code=code, **ctx)
    response.headers["Cache-Control"], response.headers["X-Robots-Tag"] = "no-store", "noindex"
    return response


@router.get("/reset/{code}")
def reset_page(request: Request, code: str, db: Session = Depends(get_db)):
    """Where somebody chooses a new password after an admin reset theirs. Opening it uses nothing up: apps do that to show a preview."""
    return _reset(request, accounts.of_reset(db, code), code)


@router.post("/reset/{code}", dependencies=FORM)
def reset(request: Request, code: str, password: str = Form(""), db: Session = Depends(get_db)):
    person = accounts.of_reset(db, code)
    if person is None:
        return _reset(request, None, code)
    try:
        accounts.set_password(db, person, password)
    except ServiceError as e:
        return _reset(request, person, code, e.status, error=e.message)
    forget_device(request, db)
    start_session(request, person)
    flash(request, tr("Your new password is saved, and you're logged in."))
    return go("/")


@router.post("/logout", dependencies=FORM)
def logout(request: Request, db: Session = Depends(get_db)):
    forget_device(request, db)
    request.session.pop("uid", None)
    request.session.pop("powers", None)
    return go("/")


@router.get("/admin")
def powers_page(request: Request, next: str = "/admin/overview", user: User = Depends(require_user)):
    """Where an admin confirms that they want to use their powers."""
    if not user.is_admin:
        raise NotAllowed(tr("Only the server's admins can do that."))
    return go(safe_path(next)) if user.powers else render(request, "admin.html", user, next=safe_path(next))


@router.post("/admin", dependencies=FORM)
def use_powers(request: Request, next: str = Form("/admin/overview"), user: User = Depends(require_user), db: Session = Depends(get_db)):
    if not user.is_admin:
        raise NotAllowed(tr("Only the server's admins can do that."))
    start_powers(request, user)
    admins.note(db, user, "powers")
    db.commit()
    return go(safe_path(next))


@router.post("/admin/off", dependencies=FORM)
def stop_powers(request: Request, back: str = Form("/")):
    request.session.pop("powers", None)
    return go(safe_path(back))


@router.post("/language", dependencies=FORM)
def language(request: Request, code: str = Form(""), back: str = Form("/"), user: User | None = Depends(current_user), db: Session = Depends(get_db)):
    if code in catalogs():
        request.session["language"] = code
        if user:
            user.language = code
            if device := known_device(request, user, db):
                device.language = code
            db.commit()
    return go(safe_path(back))


@router.post("/look", dependencies=FORM)
def look(request: Request, mode: str | None = Form(None), color: str | None = Form(None), preset: str | None = Form(None), back: str = Form("/"),
         user: User | None = Depends(current_user), db: Session = Depends(get_db)):
    """Day or night, and the colour. Only what was sent changes. `mode`: "auto" is as the device is set. `preset`: a button that counts more than the free choice next to it."""
    found = {}
    if mode is not None:
        found["mode"] = theme.clean_mode(mode)
    if preset or color is not None:
        found["color"] = theme.clean_color(preset or color)
    if user:
        for name, value in found.items():
            setattr(user, name, value)
        db.commit()
    else:
        request.session.update(found)
    return Response(status_code=204) if "x-quiet" in request.headers else go(safe_path(back))


# ---- settings -------------------------------------------------------------------------------------


def _settings(request: Request, user: User, **ctx):
    return render(request, "settings.html", user, zones=zones.offered(), towns=venues.towns(object_session(user)), **ctx)


@router.get("/settings")
def settings_page(request: Request, user: User = Depends(require_user)):
    return _settings(request, user)


@router.post("/settings/timezone", dependencies=FORM)
def change_zone(request: Request, zone: str = Form(""), user: User = Depends(require_user), db: Session = Depends(get_db)):
    accounts.set_zone(db, user, zone)
    flash(request, tr("Saved."))
    return go("/settings")


@router.post("/settings/profile", dependencies=FORM)
def change_profile(request: Request, display_name: str = Form(""), about: str = Form(""), link: str = Form(""),
                   user: User = Depends(require_user), db: Session = Depends(get_db)):
    try:
        accounts.change_profile(db, user, display_name, about, link)
    except ServiceError as e:
        return _settings(request, user, status=e.status, error=e.message,
                         written={"display_name": display_name[:80], "about": about[:500], "link": link[:300]})
    flash(request, tr("Saved."))
    return go(user.path)


@router.post("/settings/avatar", dependencies=FORM)
def change_avatar(request: Request, logo: UploadFile = File(), user: User = Depends(require_user), db: Session = Depends(get_db)):
    logos.save_avatar(db, user, logo.file.read(logos.BYTES + 1))
    flash(request, tr("Your picture is saved."))
    return go(user.path)


@router.post("/settings/avatar/remove", dependencies=FORM)
def remove_avatar(request: Request, user: User = Depends(require_user), db: Session = Depends(get_db)):
    logos.remove_avatar(db, user)
    flash(request, tr("Your picture is removed."))
    return go("/settings")


@router.post("/settings/password", dependencies=FORM)
def change_password(request: Request, old: str = Form(""), new: str = Form(""), user: User = Depends(require_user), db: Session = Depends(get_db)):
    key = (user.username, address(request))
    if wait := ratelimit.wrong_passwords_account.wait(key):
        raise ServiceError(tr("Too many wrong passwords. Try again in {time}.", time=ratelimit.minutes(wait)), 429)
    if accounts.log_in(db, user.username, old) is None:
        ratelimit.wrong_passwords_account.count(key)
        raise ServiceError(tr("That isn't your password now."), 403)
    device = known_device(request, user, db)
    accounts.set_password(db, user, new)
    if device:
        device.session_version = user.session_version
        db.commit()
    start_session(request, user)
    if device:
        request.session["device"] = device.id
    flash(request, tr("Your password is changed, and you're logged out everywhere else."))
    return go("/settings")


def _keys(request: Request, user: User, db: Session, status: int = 200, **ctx):
    response = render(request, "keys.html", user, status=status, **{"keys": apikeys.of(db, user), "made": None, "name": "", "access": "write", "access_of": apikeys.access_of, **ctx})
    response.headers["Cache-Control"] = "no-store"
    return response


@router.get("/settings/keys")
def keys_page(request: Request, user: User = Depends(require_user), db: Session = Depends(get_db)):
    return _keys(request, user, db)


@router.post("/settings/keys", dependencies=FORM)
def make_key(request: Request, name: str = Form(""), access: str = Form(""), user: User = Depends(require_user), db: Session = Depends(get_db)):
    """The answer is the only page that ever shows the key."""
    try:
        key = apikeys.create(db, user, name, access if access in apikeys.ACCESS else "read")
    except ServiceError as e:
        return _keys(request, user, db, e.status, error=e.message, name=name[:60], access=access)
    return _keys(request, user, db, made={"name": name.strip()[:60], "key": key, "link": apikeys.link(key)}, qr=qr(apikeys.link(key)))


@router.post("/settings/keys/{number}/delete", dependencies=FORM)
def delete_key(request: Request, number: int, user: User = Depends(require_user), db: Session = Depends(get_db)):
    apikeys.delete(db, user, number)
    flash(request, tr("The key is deleted."))
    return go("/settings/keys")


def _app(request: Request, user: User, status: int = 200, **ctx):
    response = render(request, "app.html", user, status=status, **{"asking": None, "done": None, "code": "", **ctx})
    response.headers["Cache-Control"] = "no-store"
    return response


@router.get("/app")
def app_page(request: Request, user: User = Depends(require_user)):
    """Where people sign in to an app with the code that it shows. A code in the address is ignored: a link from somebody else can't bring one."""
    return _app(request, user)


@router.post("/app", dependencies=FORM)
def app_answer(request: Request, code: str = Form("", max_length=100), answer: str = Form(""), user: User = Depends(require_user), db: Session = Depends(get_db)):
    """First with the code, then also with the answer."""
    try:
        if answer in ("allow", "refuse"):
            return _app(request, user, done=apikeys.answer(db, user, code, answer == "allow"))
        return _app(request, user, asking=apikeys.asking_with(user, code), code=code)
    except ServiceError as e:
        return _app(request, user, e.status, error=e.message, code=code[:20])


def _allow(request: Request, user: User, status: int = 200, **ctx):
    response = render(request, "allow.html", user, status=status, **{"asking": None, "back": "", **ctx})
    response.headers["Cache-Control"] = "no-store"
    return response


@router.get("/app/{link}")
def allow_page(request: Request, link: str, user: User = Depends(require_user)):
    """Where an app sends people to sign in. Unlike with a code, the answer only reaches the address that the page shows: see apikeys.py."""
    try:
        return _allow(request, user, asking=apikeys.asking_at(link))
    except ServiceError as e:
        return _allow(request, user, e.status, error=e.message)


@router.post("/app/{link}", dependencies=FORM)
def allow_answer(request: Request, link: str, answer: str = Form(""), user: User = Depends(require_user), db: Session = Depends(get_db)):
    """The page that follows leads on by itself. A redirect would be stopped by our own form-action."""
    asking = None
    try:
        asking = apikeys.asking_at(link)
        return _allow(request, user, asking=asking, back=apikeys.answer_at(db, user, link, answer == "allow"))
    except ServiceError as e:
        return _allow(request, user, e.status, error=e.message, asking=asking)


@router.post("/settings/bot", dependencies=FORM)
def mark_bot(request: Request, user: User = Depends(require_user), db: Session = Depends(get_db)):
    clubs.mark_bot(db, user)
    db.commit()
    flash(request, tr("This account is marked as a bot now."))
    return go("/settings/keys")


@router.get("/people")
def people(q: str = "", user: User | None = Depends(current_user), db: Session = Depends(get_db)):
    """What static/people.js suggests. Only for people with an account."""
    if user is None:
        return JSONResponse([], status_code=403)
    return JSONResponse([{"username": u.username, "name": u.label} for u in accounts.suggest(db, user, q)], headers={"Cache-Control": "no-store"})


@router.get("/u/{name}")
def person(request: Request, name: str, page: int = Query(1, ge=1, le=100_000), user: User | None = Depends(current_user), db: Session = Depends(get_db)):
    found = accounts.find(db, name)
    if found is None:
        raise nothing()
    if for_software(request):
        return ap(serialize.user_actor(found))
    theirs = [r.club for r in db.scalars(select(Role).join(Club).where(Role.user_id == found.id).order_by(func.lower(Club.title))) if clubs.shows(r.club, r, user)]
    current = db.scalars(select(Tournament).where(Tournament.finished_at.is_(None), Tournament.entries.any((Entry.user_id == found.id) & (Entry.kind != "waiting")))
                         .order_by(Tournament.date.desc(), Tournament.id.desc()).limit(50)).all()
    played, more = watching.history(db, found, page)
    return render(request, "user.html", user, person=found, clubs=theirs, current=current, played=played, page=page, more=more,
                  badges=[a for a in achievements.of(db, found) if a.level] if played else [], met=user is not None and user.id != found.id and statistics.have_met(db, user, found),
                  numbers=following.numbers(db, found, user), games=watching.count_played(db, found), follow=following.find(db, user, found))


@router.get("/u/{name}/statistics")
def statistics_page(request: Request, name: str, ruleset: str = "", user: User | None = Depends(current_user), db: Session = Depends(get_db)):
    found = accounts.find(db, name)
    if found is None:
        raise nothing()
    numbers = statistics.of(db, found, ruleset)
    return render(request, "statistics.html", user, person=found, s=numbers, patterns=tournaments.RULES[numbers.ruleset].PATTERNS)


@router.get("/u/{name}/collection")
def collection_page(request: Request, name: str, ruleset: str = "", user: User | None = Depends(current_user), db: Session = Depends(get_db)):
    """Every pattern, and which of them somebody has won with."""
    person = accounts.find(db, name)
    if person is None:
        raise nothing()
    ruleset, rulesets, found = statistics.collection(db, person, ruleset)
    groups = [(title, rows) for title, every in cheatsheet.groups(ruleset) if (rows := [row for row in every if row.key not in statistics.LEFT_OUT[ruleset]])]
    return render(request, "collection.html", user, person=person, ruleset=ruleset, rulesets=rulesets, found=found, groups=groups, all=sum(len(rows) for _, rows in groups),
                  got=sum(row.key in found for _, rows in groups for row in rows), new=utcnow() - timedelta(days=7))


@router.get("/u/{name}/achievements")
def achievements_page(request: Request, name: str, user: User | None = Depends(current_user), db: Session = Depends(get_db)):
    person = accounts.find(db, name)
    if person is None:
        raise nothing()
    return render(request, "achievements.html", user, person=person, all=achievements.of(db, person))


@router.get("/u/{name}/against/{other}")
def rivals_page(request: Request, name: str, other: str, ruleset: str = "", user: User | None = Depends(current_user), db: Session = Depends(get_db)):
    person = accounts.find(db, name)
    pair = person and statistics.against(db, person, other, ruleset)
    if not pair:
        raise nothing()
    return render(request, "rivals.html", user, person=person, other=other, p=pair, patterns=tournaments.RULES[pair.ruleset].PATTERNS)


@router.get("/u/{name}/avatar")
def avatar(name: str, v: str = "", db: Session = Depends(get_db)):
    found = accounts.find(db, name)
    if found is None or not found.picture:
        raise nothing()
    return _picture(found.picture.data, v == found.avatar)


@router.post("/u/{name}/profile", dependencies=FORM)
def change_their_profile(request: Request, name: str, display_name: str = Form(""), about: str = Form(""), link: str = Form(""),
                         user: User = Depends(require_user), db: Session = Depends(get_db)):
    admin(user)
    found = accounts.find(db, name)
    if found is None:
        raise nothing()
    admins.note(db, user, "profile", found.username)
    accounts.change_profile(db, found, display_name, about, link)
    flash(request, tr("Saved."))
    return go(found.path)


@router.post("/u/{name}/empty", dependencies=FORM)
def empty_profile(request: Request, name: str, user: User = Depends(require_user), db: Session = Depends(get_db)):
    admin(user)
    found = accounts.find(db, name)
    if found is None:
        raise nothing()
    admins.note(db, user, "emptied", found.username)
    found.about = found.link = ""
    logos.remove_avatar(db, found)
    flash(request, tr("Saved."))
    return go(found.path)


@router.post("/u/{name}/clubs", dependencies=FORM)
def allow_clubs(request: Request, name: str, allow: str = Form(""), user: User = Depends(require_user), db: Session = Depends(get_db)):
    admin(user)
    found = accounts.find(db, name)
    if found is None:
        raise nothing()
    admins.set_founder(db, user, found, bool(allow))
    flash(request, tr("Saved."))
    return go(found.path)


# ---- clubs ----------------------------------------------------------------------------------------


@router.get("/new-club")
def new_club_page(request: Request, user: User = Depends(require_user)):
    clubs.check_may_start(user)
    return render(request, "new_club.html", user)


@router.post("/new-club", dependencies=FORM)
def new_club(request: Request, title: str = Form(""), name: str = Form(""), description: str = Form(""),
             user: User = Depends(require_user), db: Session = Depends(get_db)):
    try:
        club = clubs.create(db, user, name, title, description)
    except ServiceError as e:
        return render(request, "new_club.html", user, status=e.status, error=e.message, title=title[:100], name=name[:100],
                      description=description[:2000])
    return go(club.path)


def a_club(name: str, db: Session = Depends(get_db)) -> Club:
    club = clubs.find(db, name)
    if club is None:
        raise nothing()
    return club


def our_club(club: Club = Depends(a_club), user: User = Depends(require_user)) -> Club:
    if clubs.role(club, user) != "organizer":
        raise NotAllowed(tr("Only the club's organizers can do that."))
    return club


@router.get("/c/{name}")
def club_page(request: Request, club: Club = Depends(a_club), user: User | None = Depends(current_user), db: Session = Depends(get_db)):
    if for_software(request):
        return ap(serialize.club_actor(club))
    role = clubs.role(club, user)
    recent = (date.today() - timedelta(days=2)).isoformat()
    current = [t for t in club.tournaments if not t.finished_at and (t.date >= recent or any(r.started_at and not r.closed_at for r in t.rounds))]
    now = seasons.current(club)
    return render(request, "club.html", user, season=now, top=seasons.top(db, now) if now else None, club=club, role=role, current=current[::-1], past=[t for t in club.tournaments if t not in current],
                  members=[r for r in club.roles if r.role not in clubs.OFFICIALS and clubs.shows(club, r, user)], open_games=casual.open_in(db, club) if role else [],
                  nights=nights.soon(db, [club]), invitations=nights.invitations(db, club) if role == "organizer" else [], asked=clubs.application(club, user), waiting=clubs.waiting(club) if clubs.may_approve(club, user) else [], followers=following.count(db, club), follow=following.find(db, user, club))


@router.get("/c/{name}/leaderboard")
def club_leaderboard(request: Request, season: int = 0, rules: str = "", show: str = "", by: str = "", order: str = "", page: int = Query(1, ge=1, le=100_000), club: Club = Depends(a_club),
                     user: User | None = Depends(current_user), db: Session = Depends(get_db)):
    if season and seasons.find(club, season) is None:
        raise nothing()
    return _rankings(request, user, db, club, "all", rules, by, order, page, seasons.find(club, season), show, runs_it=clubs.role(club, user) == "organizer")


@router.get("/c/{name}/settings")
def club_settings(request: Request, club: Club = Depends(our_club), user: User = Depends(require_user), db: Session = Depends(get_db)):
    return render(request, "club_settings.html", user, club=club, WHO=clubs.WHO, JOINING=clubs.JOINING, towns=venues.towns(db))


@router.post("/c/{name}/settings", dependencies=FORM)
def change_club(request: Request, title: str = Form(""), description: str = Form(""), members: str = Form(""), talk: str = Form(""), club: Club = Depends(our_club), db: Session = Depends(get_db)):
    clubs.change(db, club, title, description, members, talk)
    flash(request, tr("Saved."))
    return go(club.path)


def _picture(data: bytes, lasting: bool) -> Response:
    """`lasting`: a new picture gets a new address."""
    return Response(data, media_type="image/png", headers={"Cache-Control": "public, max-age=31536000, immutable" if lasting else "no-cache"})


@router.get("/c/{name}/logo")
def club_logo(v: str = "", club: Club = Depends(a_club)):
    if not club.picture:
        raise nothing()
    return _picture(club.picture.data, v == club.logo)


@router.post("/c/{name}/logo", dependencies=FORM)
def change_logo(request: Request, logo: UploadFile = File(), club: Club = Depends(our_club), db: Session = Depends(get_db)):
    logos.save(db, club, logo.file.read(logos.BYTES + 1))
    flash(request, tr("The logo is saved."))
    return go(club.path)


@router.post("/c/{name}/logo/remove", dependencies=FORM)
def remove_logo(request: Request, club: Club = Depends(our_club), db: Session = Depends(get_db)):
    logos.remove(db, club)
    flash(request, tr("The logo is removed."))
    return go(f"{club.path}/settings")


@router.post("/c/{name}/delete", dependencies=FORM)
def delete_club(request: Request, sure: str = Form(""), club: Club = Depends(our_club), user: User = Depends(require_user), db: Session = Depends(get_db)):
    if not sure:
        raise ServiceError(tr("Tick the box to delete the club."))
    if user.powers:
        admins.note(db, user, "deleted-club", club.title)
    clubs.delete(db, club)
    flash(request, tr("The club is deleted."))
    return go("/")


@router.post("/c/{name}/people", dependencies=FORM)
def club_people(request: Request, username: str = Form(""), role: str = Form(""), club: Club = Depends(our_club),
                user: User = Depends(require_user), db: Session = Depends(get_db)):
    if clubs.own_role(club, user) == "organizer":
        clubs.set_role(db, club, username, role)
    else:                                                            # with an admin's powers
        admins.set_club_role(db, user, club, username, role)
    flash(request, tr("Saved."))
    return go(f"{club.path}/settings" if clubs.role(club, user) == "organizer" else club.path)


def adding_to(club: Club = Depends(a_club), user: User = Depends(require_user)) -> Club:
    if not clubs.may_add_to(club, user):
        raise NotAllowed(tr("You can't add people to this club. Its organizers choose who can."))
    return club


@router.post("/c/{name}/add", dependencies=FORM)
def add_member(request: Request, username: str = Form(""), club: Club = Depends(adding_to), db: Session = Depends(get_db)):
    """For somebody who has an account."""
    flash(request, tr("{name} is a member of the club now.", name=clubs.add_member(db, club, username).label))
    return go(f"{club.path}/invitations")


@router.post("/c/{name}/joining", dependencies=FORM)
def change_joining(request: Request, adding: str = Form(""), joining: str = Form(""), approving: str = Form(""), club: Club = Depends(our_club), db: Session = Depends(get_db)):
    clubs.change_joining(db, club, adding, joining, approving)
    flash(request, tr("Saved."))
    return go(f"{club.path}/settings")


@router.post("/c/{name}/join", dependencies=FORM)
def join_club(request: Request, text: str = Form(""), club: Club = Depends(a_club), user: User = Depends(require_user), db: Session = Depends(get_db)):
    flash(request, tr("You're a member of the club now.") if clubs.join(db, club, user, text) else tr("The club knows that you'd like to join."))
    return go(club.path)


@router.post("/c/{name}/join/withdraw", dependencies=FORM)
def withdraw_application(club: Club = Depends(a_club), user: User = Depends(require_user), db: Session = Depends(get_db)):
    clubs.forget(club, user)
    db.commit()
    return go(club.path)


@router.post("/c/{name}/applications", dependencies=FORM)
def answer_application(request: Request, username: str = Form(""), yes: str = Form(""), club: Club = Depends(a_club), user: User = Depends(require_user), db: Session = Depends(get_db)):
    if not clubs.may_approve(club, user):
        raise NotAllowed(tr("You can't decide who joins this club. Its organizers choose who can."))
    asked = next((a for a in clubs.waiting(club) if a.user.username == username), None)
    if asked is None:                                                # somebody else was faster, or they changed their mind
        flash(request, tr("Somebody has answered that already."))
    elif not yes:
        clubs.forget(club, asked.user)
        db.commit()
        flash(request, tr("Saved."))
    else:
        if clubs.among(club, user, club.approving):
            clubs.set_role(db, club, username, "member")
        else:                                                        # with an admin's powers
            admins.set_club_role(db, user, club, username, "member")
        flash(request, tr("{name} is a member of the club now.", name=asked.user.label))
    return go(club.path)


@router.post("/c/{name}/leave", dependencies=FORM)
def leave_club(request: Request, sure: str = Form(""), club: Club = Depends(a_club), user: User = Depends(require_user), db: Session = Depends(get_db)):
    if sure and clubs.belongs(club, user):
        clubs.set_role(db, club, user.username, "")
        flash(request, tr("You've left the club."))
    return go(club.path)


# ---- invitations ----------------------------------------------------------------------------------


def _invitations(request: Request, db: Session, user: User, club: Club | None):
    runs = clubs.role(club, user) == "organizer" if club else True
    found = [(i, urls.invitation(i.code), qr(urls.invitation(i.code))) for i in invites.working(db, club, None if runs else user)]
    return render(request, "invitations.html", user, club=club, runs=runs, found=found)


@router.get("/invitations")
def server_invitations(request: Request, user: User = Depends(admin), db: Session = Depends(get_db)):
    return _invitations(request, db, user, None)


@router.post("/invitations", dependencies=FORM)
def invite_founder(days: str = Form("7"), user: User = Depends(admin), db: Session = Depends(get_db)):
    invites.create(db, user, None, invites.FOUNDER, days=days)
    return go("/invitations")


@router.post("/invitations/{number}/withdraw", dependencies=FORM)
def withdraw_founder(number: int, user: User = Depends(admin), db: Session = Depends(get_db)):
    invites.withdraw(db, None, number)
    return go("/invitations")


def inviting(user: User = Depends(require_user)) -> User:
    if not invites.may_invite_friends(user):
        raise ServiceError(tr("Only the server's admins can do that."), 403)
    return user


@router.get("/invite")
def friends_page(request: Request, user: User = Depends(inviting), db: Session = Depends(get_db)):
    found = [(i, urls.invitation(i.code), qr(urls.invitation(i.code))) for i in invites.working(db, None, user)]
    ours = [c for c in db.scalars(select(Club).where(Club.roles.any(user_id=user.id)).order_by(func.lower(Club.title))) if invites.may_invite_to(c, user)]
    return render(request, "invitations.html", user, club=None, friends=True, ours=ours, found=found)


@router.post("/invite", dependencies=FORM)
def invite_friends(uses: str = Form("1"), days: str = Form("7"), user: User = Depends(inviting), db: Session = Depends(get_db)):
    invites.create(db, user, None, invites.FRIEND, uses, days)
    return go("/invite")


@router.post("/invite/{number}/withdraw", dependencies=FORM)
def withdraw_from_friends(number: int, user: User = Depends(require_user), db: Session = Depends(get_db)):
    invites.withdraw(db, None, number, user)
    return go("/invite")


def inviting_to(club: Club = Depends(a_club), user: User = Depends(require_user)) -> Club:
    if not invites.may_invite_to(club, user):
        raise NotAllowed(tr("Only the club's members can do that.") if settings.open_invites else tr("Only the club's organizers can do that."))
    return club


@router.get("/c/{name}/invitations")
def club_invitations(request: Request, club: Club = Depends(adding_to), user: User = Depends(require_user), db: Session = Depends(get_db)):
    return _invitations(request, db, user, club)


@router.post("/c/{name}/invitations", dependencies=FORM)
def invite_to_club(kind: str = Form("player"), uses: str = Form("1"), days: str = Form("7"), club: Club = Depends(inviting_to),
                   user: User = Depends(require_user), db: Session = Depends(get_db)):
    invites.create(db, user, club, kind, uses, days)
    return go(f"{club.path}/invitations")


@router.post("/c/{name}/invitations/{number}/withdraw", dependencies=FORM)
def withdraw_from_club(number: int, club: Club = Depends(inviting_to), user: User = Depends(require_user), db: Session = Depends(get_db)):
    invites.withdraw(db, club, number, None if clubs.role(club, user) == "organizer" else user)
    return go(f"{club.path}/invitations")


# ---- tournaments ----------------------------------------------------------------------------------


def copied(club: Club, tid: str) -> Tournament | None:
    """The club's tournament that a new one is like."""
    return next((t for t in club.tournaments if str(t.id) == tid), None)


@router.get("/c/{name}/new")
def new_tournament_page(request: Request, copy: str = "", venue: str = "", club: Club = Depends(our_club), user: User = Depends(require_user), db: Session = Depends(get_db)):
    other = copied(club, copy)
    values = tournaments.copied_values(other) if other else tournaments.new_values(club)
    return render(request, "tournament_form.html", user, club=club, t=None, other=other, groups=venues.nearest(db, user, club), values=values | ({"venue": venue} if venue else {}))


@router.post("/c/{name}/new", dependencies=FORM)
def new_tournament(request: Request, club: Club = Depends(our_club), user: User = Depends(require_user),
                   values: dict = Depends(form_values), db: Session = Depends(get_db)):
    other = copied(club, values.get("copy", ""))
    try:
        t = tournaments.create(db, club, user, values, bool(values.get("keep")), other if values.get("players") else None)
    except ServiceError as e:
        return render(request, "tournament_form.html", user, status=e.status, error=e.message, club=club, t=None, other=other, groups=venues.nearest(db, user, club),
                      values={**tournaments.new_values(club), **values})
    return go(f"{t.path}/players")


def a_tournament(tid: int, db: Session = Depends(get_db)) -> Tournament:
    t = db.get(Tournament, tid) if tid < 2**63 else None
    if t is None:
        raise nothing()
    return t


def our_tournament(t: Tournament = Depends(a_tournament), user: User = Depends(require_user)) -> Tournament:
    our_club(t.club, user)
    return t


def signed_by(t: Tournament = Depends(a_tournament), user: User = Depends(require_user)) -> str:
    """What the change log says about who's asking."""
    return clubs.signature(user, clubs.own_role(t.club, user))


@router.get("/tournament/{tid}/changes")
def changes_page(request: Request, page: int = Query(1, ge=1, le=100_000), t: Tournament = Depends(a_tournament), user: User | None = Depends(current_user)):
    found, start = changelog.of_tournament(t), (page - 1) * changelog.PAGE
    return render(request, "changes.html", user, t=t, changes=found[start:start + changelog.PAGE], page=page, more=len(found) > start + changelog.PAGE)


@router.get("/tournament/{tid}")
def tournament_page(request: Request, t: Tournament = Depends(a_tournament), user: User | None = Depends(current_user), db: Session = Depends(get_db)):
    if for_software(request):
        return ap(serialize.tournament(t))
    if same := unchanged(request, t):
        return same
    board = tournaments.leaderboard(t)
    return render(request, "tournament.html", user, t=t, talk=comments.of(db, t, user), role=clubs.role(t.club, user), values=tournaments.values_of(t), board=board, today=zones.today().isoformat(), me=tournaments.entry_of(t, user),
                  picture=sharing.of_tournament(t, board), post=sharing.tournament_text(t, board), table=timetable.of(t), waiting=play.calls(t), absent=tournaments.absent(t))


@router.get("/tournament/{tid}/timetable")
def timetable_page(request: Request, t: Tournament = Depends(our_tournament), user: User = Depends(require_user)):
    if same := unchanged(request, t):
        return same
    table = timetable.of(t)
    return render(request, "timetable.html", user, t=t, table=table, values=timetable.defaults(t), fits=timetable.fits(t) if table and table.over else (0, 0))


@router.post("/tournament/{tid}/timetable", dependencies=FORM)
def save_timetable(request: Request, remove: str = Form(""), start: str = Form(""), until: str = Form(""), minutes: str = Form(""), pause: str = Form(""),
                   after: str = Form(""), lunch: str = Form(""), closing: str = Form(""), offset: str = Form(""), t: Tournament = Depends(our_tournament), db: Session = Depends(get_db)):
    if remove:
        timetable.remove(db, t)
        return go(t.path)
    timetable.save(db, t, {"start": start, "until": until, "minutes": minutes, "pause": pause, "after": after, "lunch": lunch, "closing": closing, "offset": offset})
    flash(request, tr("Saved."))
    return go(f"{t.path}/timetable")


@router.get("/tournament/{tid}/settings")
def tournament_settings(request: Request, venue: str = "", t: Tournament = Depends(our_tournament), user: User = Depends(require_user), db: Session = Depends(get_db)):
    return render(request, "tournament_form.html", user, club=t.club, t=t, groups=venues.nearest(db, user, t.club), values=tournaments.values_of(t) | ({"venue": venue} if venue else {}))


@router.post("/tournament/{tid}/settings", dependencies=FORM)
def change_tournament(request: Request, t: Tournament = Depends(our_tournament), user: User = Depends(require_user),
                      values: dict = Depends(form_values), who: str = Depends(signed_by), db: Session = Depends(get_db)):
    try:
        lost = tournaments.change(db, t, who, values, bool(values.get("keep")))
    except ServiceError as e:
        return render(request, "tournament_form.html", user, status=e.status, error=e.message, club=t.club, t=t, groups=venues.nearest(db, user, t.club),
                      values={**tournaments.values_of(t), **values})
    flash(request, tr("Saved."))
    _lost(request, lost)
    return go(t.path)


@router.get("/tournament/{tid}/delete")
def delete_page(request: Request, t: Tournament = Depends(our_tournament), user: User = Depends(require_user)):
    return render(request, "delete_tournament.html", user, t=t, hands=sum(len(table.hands) for r in t.started for table in r.game_tables))


@router.post("/tournament/{tid}/delete", dependencies=FORM)
def delete_tournament(request: Request, sure: str = Form(""), name: str = Form(""), t: Tournament = Depends(our_tournament), user: User = Depends(require_user),
                      db: Session = Depends(get_db)):
    club = t.club.path
    tournaments.delete(db, t, user, bool(sure), name)
    flash(request, tr("The tournament is deleted."))
    return go(club)


@router.post("/tournament/{tid}/sign-up", dependencies=FORM)
def sign_up(request: Request, name: str = Form(""), t: Tournament = Depends(a_tournament), user: User | None = Depends(current_user),
            db: Session = Depends(get_db)):
    limiter, key = (ratelimit.joining_account, user.id) if user else (ratelimit.joining_address, address(request))
    if wait := limiter.wait(key):
        raise ServiceError(tr("That's many sign-ups in a short time. Try again in {time}.", time=ratelimit.minutes(wait)), 429)
    entry = tournaments.sign_up(db, t, user, name)
    limiter.count(key)
    if entry.kind == "waiting":
        flash(request, tr("All places are taken, so {name} is on the waiting list.", name=entry.name), "warn")
    else:
        flash(request, tr("{name} is on the list.", name=entry.name))
    return go(t.path)


@router.post("/tournament/{tid}/cancel", dependencies=FORM)
def cancel_sign_up(request: Request, t: Tournament = Depends(a_tournament), user: User = Depends(require_user), db: Session = Depends(get_db)):
    tournaments.cancel(db, t, user)
    flash(request, tr("You aren't on the list any more."))
    return go(t.path)


@router.post("/tournament/{tid}/leave", dependencies=FORM)
def take_account_out(request: Request, t: Tournament = Depends(a_tournament), user: User = Depends(require_user), db: Session = Depends(get_db)):
    tournaments.leave(db, t, user)
    flash(request, tr("Your account is no longer in this tournament."))
    return go(t.path)


@router.get("/tournament/{tid}/players")
def players_page(request: Request, t: Tournament = Depends(our_tournament), user: User = Depends(require_user)):
    return render(request, "players.html", user, t=t, names="")


def _lost(request: Request, lost: bool) -> None:
    if lost:
        flash(request, tr("The round you were preparing has to be drawn again."), "warn")


@router.post("/tournament/{tid}/players", dependencies=FORM)
def add_players(request: Request, names: str = Form(""), t: Tournament = Depends(our_tournament), user: User = Depends(require_user), who: str = Depends(signed_by),
                db: Session = Depends(get_db)):
    try:
        n, twice, lost = tournaments.add_players(db, t, who, names)
    except ServiceError as e:
        return render(request, "players.html", user, status=e.status, t=t, names=names[:100_000], error=e.message)
    flash(request, many("{n} player added.", "{n} players added.", n))
    if twice:
        flash(request, tr("More than one player has this name: {names}. Their numbers tell them apart, or rename them.",
                          names=", ".join(twice[:10])), "warn")
    _lost(request, lost)
    return go(f"{t.path}/players")


@router.post("/tournament/{tid}/players/{eid}", dependencies=FORM)
def change_player(request: Request, eid: int, action: str = Form(""), name: str = Form(""), kind: str = Form(""),
                  t: Tournament = Depends(our_tournament), who: str = Depends(signed_by), db: Session = Depends(get_db)):
    entry = next((e for e in t.entries if e.id == eid), None)
    if entry is None:
        raise nothing()
    if action == "remove":
        _lost(request, tournaments.remove(db, entry, who))
    else:
        tournaments.rename(db, entry, who, name)
        _lost(request, tournaments.set_kind(db, entry, who, kind))
    flash(request, tr("Saved."))
    return go(f"{t.path}/players")


@router.get("/tournament/{tid}/round/{n}")
def round_page(request: Request, n: int, t: Tournament = Depends(a_tournament), user: User | None = Depends(current_user)):
    r: Round | None = next((r for r in t.rounds if r.number == n), None)
    role = clubs.role(t.club, user)
    if r is None or not r.started_at and not role:
        raise nothing()
    if same := unchanged(request, t):
        return same
    everyone: list[Entry] = sorted((seat.entry for seat in r.seats), key=lambda e: e.number)
    return render(request, "round.html", user, t=t, r=r, post=sharing.round_text(r), pace=pace.of(r), role=role, everyone=everyone, waiting=play.calls(t), again=tournaments.meeting_again(t, r), repeats=tournaments.plan_repeats(t) if r is t.draft else None, by_lot=tournaments.by_lot(t))


@router.post("/tournament/{tid}/round/{n}/draw", dependencies=FORM)
def draw_round(n: int, seating: str = Form(""), t: Tournament = Depends(our_tournament), db: Session = Depends(get_db)):
    tournaments.draw(db, t, n, seating)
    return go(f"{t.path}/round/{n}")


@router.post("/tournament/{tid}/round/{n}/swap", dependencies=FORM)
def swap_seats(request: Request, n: int, one: int = Form(0), other: int = Form(0), t: Tournament = Depends(our_tournament),
               db: Session = Depends(get_db)):
    tournaments.swap(db, t, n, one, other)
    flash(request, tr("They've changed seats."))
    return go(f"{t.path}/round/{n}")


@router.post("/tournament/{tid}/round/{n}/start", dependencies=FORM)
def start_round(request: Request, n: int, t: Tournament = Depends(our_tournament), db: Session = Depends(get_db)):
    tournaments.start(db, t, n)
    flash(request, tr("{what} has started. Everyone can see the tables now.", what=tournaments.round_name(n, t.stage_at(n))))
    return go(f"{t.path}/round/{n}")

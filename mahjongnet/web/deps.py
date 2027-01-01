"""Logging in, form checks, and drawing pages."""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import re
import secrets
import time
from datetime import date, timedelta
from functools import cache
from pathlib import Path
from urllib.parse import unquote, urlencode

import segno
from fastapi import Depends, HTTPException, Request, Response
from fastapi.templating import Jinja2Templates
from markupsafe import Markup
from sqlalchemy.orm import Session, object_session

from .. import __version__, casual, clubs, comments, grand, invites, lang, messages, nights, pace, push, ratelimit, records, seating, theme, timetable, tournaments, zones
from ..config import HOME, settings
from ..db import get_db
from ..lang import MONTHS, day, later, tr
from ..links import linked
from ..models import CasualGame, Device, Tournament, User, utcnow
from ..watching import Now
from ..scoring import examples, mcr, mcr_examples, orama, orama_examples, riichi, riichi_examples, tiles, variants, zung_jung

log = logging.getLogger("uvicorn.error")
HERE = Path(__file__).resolve().parent.parent
WEEKDAYS = (later("Monday"), later("Tuesday"), later("Wednesday"), later("Thursday"), later("Friday"), later("Saturday"), later("Sunday"))
WINDS = (later("East"), later("South"), later("West"), later("North"))


class LoginRequired(Exception):
    pass


class Language:
    """What's shown is in the language the person chose, or else the one their browser asks for. And by their clock: see zones.py."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        chosen = scope.get("session", {}).get("language")
        if chosen not in lang.catalogs():
            chosen = lang.preferred(next((v.decode("latin-1") for k, v in scope["headers"] if k == b"accept-language"), ""))
        with lang.using(chosen), zones.using(unquote(Request(scope).cookies.get(zones.COOKIE, ""))):
            await self.app(scope, receive, send)


def current_user(request: Request, db: Session = Depends(get_db)) -> User | None:
    uid = request.session.get("uid")
    user = db.get(User, uid) if uid else None
    if user is None or request.session.get("sv") != user.session_version:
        request.session.pop("uid", None)
        return None
    if user.seen_at is None or not user.language or utcnow() - user.seen_at > timedelta(hours=1):
        user.seen_at, user.language = utcnow(), lang.current()
        db.commit()
    user.powers = _powers(request, user)
    zones.choose(user.zone)
    if user.powers and request.method != "GET" and not hasattr(request.state, "logged"):
        request.state.logged = True
        log.info("With admin powers, @%s: %s %s", user.username, request.method, request.url.path)
    return user


POWERS_LAST = 3600                                                   # seconds


def _powers(request: Request, user: User) -> int:
    """For how long an admin still uses their powers. Without them they can do what everyone else can."""
    until = request.session.get("powers")
    return max(0, min(POWERS_LAST, until - int(time.time()))) if user.is_admin and type(until) is int else 0


def start_powers(request: Request, user: User) -> None:
    request.session["powers"] = int(time.time()) + POWERS_LAST
    log.info("@%s turned on their admin powers", user.username)


def require_user(user: User | None = Depends(current_user)) -> User:
    if user is None:
        raise LoginRequired()
    return user


def start_session(request: Request, user: User) -> None:
    kept = {key: request.session[key] for key in ("language", "codes", "scorer", "here", "mode", "color", "offered") if key in request.session}
    # `offer`: see device_offer. With a new password it stays as it was.
    offer = request.session.get("offer", False) if request.session.get("uid") == user.id else user.id not in kept.get("offered", [])
    request.session.clear()
    request.session.update(uid=user.id, sv=user.session_version, offer=offer, **kept)


def device_offer(request: Request, user: User | None, db: Session | None) -> dict | None:
    """What a page needs to offer notifications and the app, after somebody's first login in this browser and until they answer. See static/notify.js."""
    if not user or not db or not request.session.get("offer") or request.url.path in ("/install", "/settings/notifications"):
        return None
    return {"key": push.public_key(db), "known": known_device(request, user, db)}


def offer_answered(request: Request, user: User) -> None:
    """They aren't asked again in this browser, also when they log in another time."""
    request.session["offer"] = False
    request.session["offered"] = [*(n for n in request.session.get("offered", []) if n != user.id), user.id][-10:]


def forget_device(request: Request, db: Session) -> None:
    """It stops showing notifications when somebody logs out, or somebody else logs in."""
    if device := db.get(Device, request.session.pop("device", 0)):
        db.delete(device)
        db.commit()


def known_device(request: Request, user: User, db: Session) -> Device | None:
    device = db.get(Device, request.session.get("device", 0))
    return device if device and device.user_id == user.id and device.session_version == user.session_version else None


def csrf_token(request: Request) -> str:
    if not request.session.get("csrf"):
        request.session["csrf"] = secrets.token_urlsafe(24)
    return request.session["csrf"]


async def verify_csrf(request: Request) -> None:
    sent = str((await request.form()).get("csrf") or "")
    expected = request.session.get("csrf") or ""
    if not expected or not hmac.compare_digest(sent.encode(), expected.encode()):
        raise HTTPException(403, tr("This form has expired. Go back, reload the page and try again."))


FORM = [Depends(verify_csrf)]


def flash(request: Request, message: str, kind: str = "info") -> None:
    request.session["flash"] = [*request.session.get("flash", []), [kind, message]]


def address(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def safe_path(path: str | None) -> str:
    """Somewhere on this site to go back to."""
    path = path or "/"
    return path if path.startswith("/") and not path.startswith(("//", "/\\")) and path.isprintable() else "/"


@cache
def static_url(name: str) -> str:
    return f"/static/{name}?v={hashlib.sha256((HERE / 'static' / name).read_bytes()).hexdigest()[:10]}"


def tour_picture(name: str) -> str:
    """A screenshot for the tour, in the reader's language if there's one."""
    own = f"tour/{name}-{lang.current()}.webp"
    return static_url(own if (HERE / "static" / own).is_file() else f"tour/{name}.webp")


def weekday(text: str) -> str:
    return tr(WEEKDAYS[date.fromisoformat(text).weekday()])


def grouped(n: int) -> str:
    """The thousands are set apart from 10,000 on, as people here write them."""
    if abs(n) < 10_000:
        return str(n)
    return f"{n:,}".replace(",", "." if "," in lang.decimal(.5) else ",")


def signed(n: float | None) -> str:
    """A gain or loss, such as +210 or −17.32."""
    if n is None:
        return "–"
    text = grouped(abs(n)) if isinstance(n, int) else lang.decimal(abs(n))
    return ("+" if n > 0 else "−" if n < 0 else "") + text


def worth(n: int) -> str:
    """What a hand is worth."""
    return tr("{n} point", n=n) if n == 1 else tr("{n} points", n=grouped(n))


def average(n: float | None) -> str:
    """Points of a hand, on average."""
    return "–" if n is None else ("+" if n > 0 else "−" if n < 0 else "") + lang.decimal(abs(n), 1)


def standing(n: int | None, t: Tournament | CasualGame) -> str:
    """Somebody's points in a game. In Riichi that's what they have on the table, until uma and oka are counted."""
    if t.ruleset != "riichi" or isinstance(t, CasualGame) and any(casual.end_bonus(t).values()):
        return signed(n)
    return grouped(riichi.START_POINTS + (n or 0))


# The categories of the rulebook, whose numbers patterns start with.
CATEGORIES = {"1": later("Basics"), "2": later("One suit"), "3": later("Honors"), "4": later("Triplets and kong"), "5": later("Identical sequences"),
              "6": later("Three suits alike"), "7": later("Runs"), "8": later("Terminals"), "9": later("Lucky wins"), "10": later("Special hands")}


def ruleset_name(ruleset: str) -> Markup:
    """With a globe, or the flag of the country that it's from."""
    return Markup('<svg class="flag{}" aria-hidden="true"><use href="{}#{}"/></svg>{}').format(
        " round" if ruleset == "zung-jung" else "", static_url("flags.svg"), ruleset, tr(tournaments.RULESETS[ruleset]))


def pattern_groups(ruleset: str) -> list[tuple[str, list]]:
    if ruleset == "orama-108":
        return [(name, [p for p in orama.PATTERNS.values() if p.number in numbers and not p.auto and not p.old]) for name, numbers in orama.GROUPS.items()]
    if ruleset == "mcr":
        return list(mcr.GROUPS.items())
    if ruleset in variants.GAMES:
        return list(variants.GAMES[ruleset].groups.items())
    if ruleset == "riichi":                                          # see riichi.SORTS
        return []
    return [(name, [p for p in zung_jung.PATTERNS.values() if p.number.split(".")[0] == number]) for number, name in CATEGORIES.items()]


def pattern_points(ruleset: str, patterns: dict[str, int]) -> list[tuple[str, int]]:
    """The names of a hand's patterns, and what each counted for."""
    if ruleset == "zung-jung":
        points = {key: zung_jung.PATTERNS[key].points * n for key, n in patterns.items()}
    else:
        points = tournaments.RULES[ruleset].points_of(patterns)
    if ruleset == "riichi":                                          # there's nothing to add to a yakuman
        points = {key: 0 if key in riichi.YAKUMAN else n for key, n in points.items()}
    return [(tournaments.RULES[ruleset].PATTERNS[key].name, n) for key, n in points.items()]


def pattern_label(ruleset: str, p) -> str:
    """What's beside its name on a button. Two numbers: with jokers and without, or in a concealed hand and in an open one."""
    if ruleset == "orama-108":
        return f"{p.points}/{p.clean}" if p.clean else str(p.points)
    if ruleset == "riichi":
        return "" if p.han in (0, riichi.MOST_HAN) else f"{p.han}/{p.opened}" if p.opened not in (0, p.han) else str(p.han)
    return "×2" if p.key == "no-joker" else str(p.points)


TIMEZONES = {"id": "Asia/Jakarta Asia/Pontianak Asia/Makassar Asia/Ujung_Pandang Asia/Jayapura"}


def other_language(request: Request) -> dict | None:
    """For somebody who hasn't chosen a language: another one to offer if their clock is set to where it's spoken, in that language.
    Many phones there are set to English, so what a browser asks for doesn't always tell. static/site.js looks at the clock."""
    if request.session.get("language"):
        return None
    for code, zones in TIMEZONES.items():
        if code != lang.current():
            with lang.using(code):
                return {"code": code, "zones": zones, "question": tr("Would you rather read this in English?"), "yes": tr("Yes, in English")}
    return None


def usual(key: str) -> Markup:
    """What a number in a form usually is with each ruleset: static/site.js fills it in when another one is chosen."""
    return Markup(' data-usual="{}"').format(json.dumps({ruleset: values[key] for ruleset, values in tournaments.USUAL.items()}))


def ranked(n: float | None, ranking: str) -> str:
    """Points in a leaderboard. For places at a table they are few, and never lost: 4, 2, 1 and 0, or 1.5 after a tie."""
    if n is None or ranking == "square-root":
        return signed(n)
    if ranking != "table-points":
        return signed(round(n))
    return ("−" if n < 0 else "") + (str(abs(int(n))) if n == int(n) else lang.decimal(abs(n)))


WIND_TILES = [later("East wind"), later("South wind"), later("West wind"), later("North wind"),
              later("White dragon"), later("Green dragon"), later("Red dragon")]


def only(rulesets: list[str], chosen: str) -> Markup:
    """Attributes for a part of a form that only some rulesets have. static/site.js shows it when one of them is chosen."""
    return Markup(' data-only="{}"').format(" ".join(rulesets)) + Markup("" if chosen in rulesets else " hidden")


def suggests(taken: str = "", accounts: bool = False) -> Markup:
    """Attributes for a field that suggests people: see static/people.js. `taken`: usernames that aren't suggested, `accounts`: guests can't be named there."""
    return Markup(' data-people="{}" data-guest="{}" data-taken="{}"{} autocapitalize="none" autocomplete="off" spellcheck="false"').format(
        tr("Nobody like that has an account here."), tr("guest"), taken, Markup(" data-accounts") if accounts else "")


def tile_name(tile: str) -> str:
    n, suit = int(tile[0]), tile[1]
    return {"m": lambda: tr("{n} of characters", n=n), "p": lambda: tr("{n} of dots", n=n), "s": lambda: tr("{n} of bamboo", n=n),
            "j": lambda: tr("Joker"), "r": lambda: tr("Red flower {n}", n=n), "b": lambda: tr("Black flower {n}", n=n),
            "z": lambda: tr(WIND_TILES[n - 1])}[suit]()


def qr(address: str) -> str:
    """An SVG picture."""
    return segno.make(address, error="m").svg_inline(border=3, light="#fff", omitsize=True)


def stamp(t: Tournament | CasualGame | Now | messages.Thread) -> str:
    timed = isinstance(t, Tournament) and not t.finished_at and (t.plan or t.open_round)
    return f"{t.stamp}.{lang.current()}{f'.{utcnow():%d%H%M}' if timed else ''}"      # how late it is changes by itself


def unchanged(request: Request, t: Tournament | CasualGame | Now | messages.Thread) -> Response | None:
    """The answer to a page that asks whether it's out of date, if it isn't."""
    return Response(status_code=304) if request.headers.get("x-live") == stamp(t) else None


COLORS = [("#0b6b4f", later("Green")), ("#1c5fb8", later("Blue")), ("#6b46c1", later("Purple")), ("#b83280", later("Pink")),
          ("#b3261e", later("Red")), ("#c05c00", later("Orange")), ("#5a6268", later("Gray"))]

templates = Jinja2Templates(directory=str(HERE / "templates"))
templates.env.trim_blocks = templates.env.lstrip_blocks = True
templates.env.filters.update(day=day, tint=grand.tint, weekday=weekday, linked=linked, signed=signed, average=average, grouped=grouped, worth=worth, standing=standing, on=lambda at: day(zones.local(at).date().isoformat()), clock=zones.clock, countdown=lambda n: f"{n // 60}:{n % 60:02}")
templates.env.globals.update(
    tr=tr, many=lang.many, on_top=riichi.on_top, MONTHS=MONTHS, WEEKDAYS=WEEKDAYS, breaks=records.breaks, language=lang.current, LANGUAGES=lang.catalogs, static_url=static_url, tour_picture=tour_picture, settings=settings, version=__version__,
    HOME=HOME, USUAL_COLOR=theme.USUAL, COLORS=COLORS, color_css=theme.address, ROLES=clubs.ROLES, KINDS=tournaments.KINDS, DRAWS=tournaments.DRAWS, REACTIONS=comments.REACTIONS, round_name=tournaments.round_name, cut_of=tournaments.cut, second_board=tournaments.second_board, goes_on=tournaments.goes_on, who_plays=tournaments.who_plays, best_two=tournaments.best_two, above_the_line=tournaments.above_the_line, STAGE_SIZE=tournaments.STAGE_SIZE, new_opponents=seating.new_opponents, big=grand.big, latest_big=grand.latest, PATTERN_NAMES={key: {p.key: p.name for p in rules.PATTERNS.values()} for key, rules in tournaments.RULES.items()},
    PARTY_TILES={"zung-jung": examples.EXAMPLES, "riichi": riichi_examples.EXAMPLES, "orama-108": orama_examples.EXAMPLES, "mcr": mcr_examples.EXAMPLES} | {key: {p.key: p.example for p in game.PATTERNS.values() if p.example} for key, game in variants.GAMES.items()}, MAIN=tournaments.MAIN, VARIANTS=variants.GAMES, CHOICES=tournaments.CHOICES,
    NUMBERS=tournaments.NUMBERS, CLOCK_STEP=tournaments.CLOCK_STEP, ruleset_name=ruleset_name, RULESETS=tournaments.RULESETS, signup_open=tournaments.signup_open, may_start=clubs.may_start, hosts=nights.hosts, gets_notifications=lambda user: bool(push.of(object_session(user), user)),
    may_invite_friends=invites.may_invite_friends, may_invite_to=invites.may_invite_to, may_add_to=clubs.may_add_to, belongs=clubs.belongs, OFFICIALS=clubs.OFFICIALS, minutes=ratelimit.minutes, MOST_FRIENDS=invites.MOST_FRIENDS,
    INVITED=invites.KINDS, INVITE_DAYS=invites.DAYS, WINDS=WINDS, OFFERED=tournaments.OFFERED, only=only, usual=usual, ranked=ranked, pattern_label=pattern_label, suggests=suggests,
    HAN=[*range(1, 12), riichi.MOST_HAN], FU=riichi.FU, MOST_POINTS=mcr.MOST_POINTS, limit_name=riichi.name_of, pattern_points=pattern_points,
    ABOUT={"zung-jung": examples, "orama-108": orama_examples}, example=examples.example, YAKU=riichi_examples, riichi_patterns=riichi.PATTERNS, SORTS=riichi.SORTS, LUCKY_GROUP=riichi.LUCKY_GROUP, START_POINTS=riichi.START_POINTS, zung_jung_patterns=zung_jung.PATTERNS, TILES=tiles.TILES, FLOWERS=tiles.FLOWERS, tile_name=tile_name, about=pace.about, recent=lambda at: utcnow() - at < timedelta(hours=12), pace_of=pace.of, timetable_of=timetable.of, hour=timetable.shown, pattern_groups=pattern_groups, stamp=stamp)


def look(request: Request, user: User | None) -> dict:
    """The mode and colour of the pages: what's kept in the account, or for visitors in their browser."""
    mode, color = (user.mode, user.color) if user else (request.session.get("mode", ""), request.session.get("color", ""))
    return {"mode": mode, "color": color, "css": theme.address(color) if color else ""}


# The pages that everybody can open and that somebody may want to send to a friend, and which parts of the address after "?" belong to them.
_SHARED = re.compile(r"/tournament/\d+(/timetable|/changes|/live(/\d+)?|/round/\d+(/table/\d+)?)?|/play/(?!new$|guests$)[^/]+|/c/[^/]+(/leaderboard|/calendar|/statistics|/hall-of-fame|/events/\d+)?"
                     r"|/u/[^/]+(/statistics|/collection|/achievements|/against/[^/]+)?|/leaderboard|/hall-of-fame|/log|/patterns(/[^/]+)?|/tour|/venues(/\d+)?|/clubs")
_KEPT = ("ruleset", "rules", "show", "season", "month", "players", "by", "order", "page")


def share_address(request: Request) -> str:
    """The page's address for others, or nothing. The installed app has no address bar to copy it from."""
    path = request.url.path
    if request.method != "GET" or not _SHARED.fullmatch(path):
        return ""
    query = urlencode([(key, value) for key, value in request.query_params.items() if key in _KEPT and value])
    return settings.base_url + path + (f"?{query}" if query else "")


def render(request: Request, name: str, user: User | None, /, status: int = 200, **ctx):
    db = object_session(user) if user else None
    ctx.update(other_language=other_language(request), user=user, look=look(request, user), csrf=csrf_token(request), flashes=request.session.pop("flash") if "flash" in request.session and "x-live" not in request.headers else [],
               share=share_address(request) if status == 200 else "", here=request.url.path if request.method == "GET" else "/",
               unread=messages.unread(db, user) if db else 0, device_offer=device_offer(request, user, db) if status == 200 and not ctx.get("big_screen") and request.url.path.split("/")[1] != "app" else None, clubs_in_menu=[role.club for role in clubs.of_user(db, user)] if db else [])
    response = templates.TemplateResponse(request, name, ctx, status_code=status)
    response.headers["Vary"] = "Accept, Accept-Language, Cookie"
    return response

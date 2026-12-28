"""Logging in, form checks, and drawing pages."""

from __future__ import annotations

import hashlib
import hmac
import secrets
from datetime import date
from functools import cache
from pathlib import Path

from fastapi import Depends, HTTPException, Request
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from .. import __version__, clubs, lang, tournaments
from ..config import settings
from ..db import get_db
from ..lang import later, tr
from ..models import User

HERE = Path(__file__).resolve().parent.parent
MONTHS = (later("January"), later("February"), later("March"), later("April"), later("May"), later("June"), later("July"),
          later("August"), later("September"), later("October"), later("November"), later("December"))
WINDS = (later("East"), later("South"), later("West"), later("North"))


class LoginRequired(Exception):
    pass


class Language:
    """What's shown is in the language the person chose, or else the one their browser asks for."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        chosen = scope.get("session", {}).get("language")
        if chosen not in lang.catalogs():
            chosen = lang.preferred(next((v.decode("latin-1") for k, v in scope["headers"] if k == b"accept-language"), ""))
        with lang.using(chosen):
            await self.app(scope, receive, send)


def current_user(request: Request, db: Session = Depends(get_db)) -> User | None:
    uid = request.session.get("uid")
    user = db.get(User, uid) if uid else None
    if user is None or request.session.get("sv") != user.session_version:
        request.session.pop("uid", None)
        return None
    return user


def require_user(user: User | None = Depends(current_user)) -> User:
    if user is None:
        raise LoginRequired()
    return user


def start_session(request: Request, user: User) -> None:
    language = request.session.get("language")
    request.session.clear()
    request.session.update(uid=user.id, sv=user.session_version, **({"language": language} if language else {}))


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


def day(text: str) -> str:
    d = date.fromisoformat(text)
    return tr("{day} {month} {year}", day=d.day, month=tr(MONTHS[d.month - 1]), year=d.year)


templates = Jinja2Templates(directory=str(HERE / "templates"))
templates.env.trim_blocks = templates.env.lstrip_blocks = True
templates.env.filters["day"] = day
templates.env.globals.update(
    tr=tr, many=lang.many, language=lang.current, LANGUAGES=lang.catalogs, static_url=static_url, settings=settings,
    version=__version__, ROLES=clubs.ROLES, KINDS=tournaments.KINDS, SEATINGS=tournaments.SEATINGS, CHOICES=tournaments.CHOICES,
    NUMBERS=tournaments.NUMBERS, RULESETS=tournaments.RULESETS, WINDS=WINDS)


def render(request: Request, name: str, user: User | None, /, status: int = 200, **ctx):
    ctx.update(user=user, csrf=csrf_token(request), flashes=request.session.pop("flash", []),
               here=request.url.path if request.method == "GET" else "/")
    response = templates.TemplateResponse(request, name, ctx, status_code=status)
    response.headers["Vary"] = "Accept, Accept-Language, Cookie"
    return response

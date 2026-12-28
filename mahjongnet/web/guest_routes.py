"""The pages for giving a guest's results to an account. See guests.py."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Form, Request
from sqlalchemy.orm import Session

from .. import guests, messages
from ..db import get_db
from ..errors import ServiceError
from ..lang import many, tr
from ..models import Club, User
from .deps import FORM, flash, render, require_user
from .routes import go, our_club

router = APIRouter()


def ours(user: User = Depends(require_user)) -> User:
    """Their own games without a club."""
    return user


def _path(where: Club | User) -> str:
    return f"{where.path}/guests" if isinstance(where, Club) else "/play/guests"


def _page(request: Request, db: Session, user: User, where: Club | User, name: str, **ctx):
    everyone = guests.of(db, where)
    guest = next((g for g in everyone if g.name.casefold() == name.strip().casefold()), None) if name else None
    return render(request, "guests.html", user, club=where if isinstance(where, Club) else None, path=_path(where), guests=everyone, guest=guest,
                  joined=[] if guest else guests.joined(db, where), **{"account": "", "picked": None, "tell": True, **ctx})


def _join(request: Request, db: Session, user: User, where: Club | User, name: str, account: str, keys: list[str], tell: bool):
    try:
        found, done, left = guests.join(db, where, user, account, keys)
    except ServiceError as e:
        db.rollback()
        return _page(request, db, user, where, name, status=e.status, error=e.message, account=account[:80], picked=keys, tell=tell)
    if done:
        flash(request, many("{n} game now belongs to {account}.", "{n} games now belong to {account}.", done, account=found.label))
    if left:
        flash(request, many("{n} game was left out, because {account} is in it already.", "{n} games were left out, because {account} is in them already.", left, account=found.label))
    if done and tell and found.id != user.id:
        text = many("I've given {n} game that you played as the guest “{name}” to your account. If one isn't yours, you can take your account out on the game's page.",
                    "I've given {n} games that you played as the guest “{name}” to your account. If one isn't yours, you can take your account out on the game's page.", done, name=name.strip()[:60])
        try:
            messages.send(db, user, found, text)
        except ServiceError:                                         # they may have blocked each other
            db.rollback()
            flash(request, tr("The message couldn't be sent."))
    return go(_path(where))


def _separate(request: Request, db: Session, user: User, where: Club | User, keys: list[str]):
    done = guests.separate(db, where, user, keys)
    flash(request, many("{n} game belongs to a guest again.", "{n} games belong to a guest again.", done))
    return go(_path(where))


@router.get("/c/{name}/guests")
def club_guests(request: Request, guest: str = "", club: Club = Depends(our_club), user: User = Depends(require_user), db: Session = Depends(get_db)):
    return _page(request, db, user, club, guest)


@router.post("/c/{name}/guests", dependencies=FORM)
def join_in_club(request: Request, guest: str = Form(""), account: str = Form(""), key: list[str] = Form([]), tell: str = Form(""),
                 club: Club = Depends(our_club), user: User = Depends(require_user), db: Session = Depends(get_db)):
    return _join(request, db, user, club, guest, account, key, bool(tell))


@router.post("/c/{name}/guests/separate", dependencies=FORM)
def separate_in_club(request: Request, key: list[str] = Form([]), club: Club = Depends(our_club), user: User = Depends(require_user), db: Session = Depends(get_db)):
    return _separate(request, db, user, club, key)


@router.get("/play/guests")
def own_guests(request: Request, guest: str = "", user: User = Depends(ours), db: Session = Depends(get_db)):
    return _page(request, db, user, user, guest)


@router.post("/play/guests", dependencies=FORM)
def join_own(request: Request, guest: str = Form(""), account: str = Form(""), key: list[str] = Form([]), tell: str = Form(""),
             user: User = Depends(ours), db: Session = Depends(get_db)):
    return _join(request, db, user, user, guest, account, key, bool(tell))


@router.post("/play/guests/separate", dependencies=FORM)
def separate_own(request: Request, key: list[str] = Form([]), user: User = Depends(ours), db: Session = Depends(get_db)):
    return _separate(request, db, user, user, key)

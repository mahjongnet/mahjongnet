"""Tournaments on other servers, and the way there for people who come from one."""

from __future__ import annotations

from urllib.parse import urlencode

from fastapi import APIRouter, Depends, Form, Request
from sqlalchemy.orm import Session

from .. import elsewhere, tournaments
from ..ap import remote
from ..config import settings
from ..db import get_db
from ..errors import ServiceError
from ..lang import tr
from ..models import SignUp, Tournament, User
from .deps import FORM, current_user, render, require_user
from .routes import a_tournament, go, nothing

router = APIRouter()


@router.post("/tournament/{tid}/elsewhere", dependencies=FORM)
def way_home(request: Request, address: str = Form(""), t: Tournament = Depends(a_tournament), user: User | None = Depends(current_user), db: Session = Depends(get_db)):
    """A page with a link to their own server. A form here can't lead to another site."""
    if not settings.federates or t.elsewhere != "yes" or not tournaments.signup_open(t):
        raise ServiceError(tr("Sign-up for this tournament is closed. Ask the organizers."), 403)
    to = elsewhere.join_address(address)
    if not to:
        raise ServiceError(tr("Write your address on the other server like this: @budi@mahjong.example."))
    if remote.is_here(to):
        return go(f"/login?{urlencode({'next': t.path})}")
    if remote.blocked(db, remote.host_of(to)):
        raise ServiceError(tr("This server is blocked here."), 403)
    return render(request, "way_home.html", user, t=t, to=f"{to}?{urlencode({'url': t.ap_id})}", domain=remote.host_of(to))


@router.get("/elsewhere")
def elsewhere_page(request: Request, url: str = "", user: User = Depends(require_user), db: Session = Depends(get_db)):
    if not url.strip():
        return render(request, "elsewhere.html", user, rows=elsewhere.of(db, user), STATES=elsewhere.STATES)
    if elsewhere.is_ours(url.strip()):
        return go(url.strip().removeprefix(settings.base_url))
    event, club = elsewhere.look_up(db, user, url)
    if (row := elsewhere.known(db, user, event.ap_id)) and row.state in elsewhere.COMING:
        return go(row.path)
    return render(request, "elsewhere_join.html", user, event=event, club=club)


@router.post("/elsewhere", dependencies=FORM)
def sign_up(url: str = Form(""), user: User = Depends(require_user), db: Session = Depends(get_db)):
    return go(elsewhere.sign_up(db, user, url).path)


def my_sign_up(number: int, user: User = Depends(require_user), db: Session = Depends(get_db)) -> SignUp:
    row = db.get(SignUp, number) if number < 2**63 else None
    if row is None or row.user_id != user.id:
        raise nothing()
    return row


@router.get("/elsewhere/{number}")
def sign_up_page(request: Request, row: SignUp = Depends(my_sign_up), user: User = Depends(require_user), db: Session = Depends(get_db)):
    elsewhere.seen(db, row)
    return render(request, "sign_up.html", user, row=row, STATES=elsewhere.STATES, COMING=elsewhere.COMING)


@router.post("/elsewhere/{number}/leave", dependencies=FORM)
def leave(row: SignUp = Depends(my_sign_up), user: User = Depends(require_user), db: Session = Depends(get_db)):
    elsewhere.leave(db, user, row)
    return go("/elsewhere")

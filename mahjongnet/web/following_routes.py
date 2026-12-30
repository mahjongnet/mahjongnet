"""Following people and clubs, and pages about those on other servers."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Form, Query, Request
from sqlalchemy.orm import Session

from .. import accounts, clubs, following, ratelimit
from ..config import settings
from ..db import get_db
from ..errors import ServiceError
from ..lang import tr
from ..models import Club, RemoteActor, User
from .deps import FORM, flash, render, require_user
from .routes import a_club, go, nothing

router = APIRouter()


@router.get("/following")
def following_page(request: Request, page: int = Query(1, ge=1, le=20), user: User = Depends(require_user), db: Session = Depends(get_db)):
    found, more = following.feed(db, user, page)
    return render(request, "following.html", user, found=found, more=more and page < 20, page=page, follows=following.of(db, user))


@router.get("/following/list")
def following_list(request: Request, user: User = Depends(require_user), db: Session = Depends(get_db)):
    """Whom somebody follows. Like the next page, everyone only gets their own."""
    return render(request, "followers.html", user, tab="following", follows=following.of(db, user), numbers=following.numbers(db, user, user))


@router.get("/followers")
def followers_list(request: Request, user: User = Depends(require_user), db: Session = Depends(get_db)):
    return render(request, "followers.html", user, tab="followers", people=following.followers(db, user), numbers=following.numbers(db, user, user))


@router.post("/followers", dependencies=FORM)
def remove_follower(request: Request, person: int = Form(0, ge=0, lt=2**63), actor: int = Form(0, ge=0, lt=2**63), user: User = Depends(require_user), db: Session = Depends(get_db)):
    """`person`: somebody here. `actor`: somebody on another server."""
    who = db.get(User, person) if person else db.get(RemoteActor, actor)
    if who is None or who not in following.followers(db, user):      # or anybody could find out who has which number
        raise nothing()
    following.remove_follower(db, user, who)
    flash(request, tr("{name} doesn't follow you any more.", name=who.label if isinstance(who, User) else who.title))
    return go("/followers")


@router.post("/following", dependencies=FORM)
def look_up(address: str = Form(""), user: User = Depends(require_user), db: Session = Depends(get_db)):
    """Somebody's address, here or elsewhere. Their page has the button to follow them."""
    text = address.strip()[:1000]
    name, _, domain = text.lstrip("@!").partition("@")
    if text.startswith(f"{settings.base_url}/"):
        name, domain = text.rsplit("/", 1)[-1], ""
    if "/" not in name and domain.lower() in ("", settings.domain):
        found = (None if text.startswith("!") else accounts.find(db, name)) or clubs.find(db, name.lower())
        if found is None:
            raise ServiceError(tr("There's nobody called {name} on this server.", name=name[:80] or "?"), 404)
        return go(found.path)
    if wait := ratelimit.look_ups.wait(user.id):
        raise ServiceError(tr("Too many searches. Try again in {time}.", time=ratelimit.minutes(wait)), 429)
    ratelimit.look_ups.count(user.id)
    return go(following.look_up(db, text).path)


def a_remote(number: int, db: Session = Depends(get_db)) -> RemoteActor:
    found = db.get(RemoteActor, number) if number < 2**63 else None
    if found is None:
        raise nothing()
    return found


@router.get("/remote/{number}")
def remote_page(request: Request, actor: RemoteActor = Depends(a_remote), user: User = Depends(require_user), db: Session = Depends(get_db)):
    return render(request, "remote.html", user, actor=actor, follow=following.find(db, user, actor), found=following.shared_by(db, actor))


def _change(request: Request, db: Session, user: User, whom: following.Followee, on: str):
    if on:
        following.follow(db, user, whom)
    else:
        following.unfollow(db, user, whom)
        flash(request, tr("You don't follow {name} any more.", name=whom.title if isinstance(whom, (Club, RemoteActor)) else whom.label))
    return go(whom.path)


@router.post("/remote/{number}/follow", dependencies=FORM)
def follow_remote(request: Request, on: str = Form(""), actor: RemoteActor = Depends(a_remote), user: User = Depends(require_user), db: Session = Depends(get_db)):
    return _change(request, db, user, actor, on)


@router.post("/c/{name}/follow", dependencies=FORM)
def follow_club(request: Request, on: str = Form(""), club: Club = Depends(a_club), user: User = Depends(require_user), db: Session = Depends(get_db)):
    return _change(request, db, user, club, on)


@router.post("/u/{name}/follow", dependencies=FORM)
def follow_person(request: Request, name: str, on: str = Form(""), user: User = Depends(require_user), db: Session = Depends(get_db)):
    found = accounts.find(db, name)
    if found is None:
        raise nothing()
    return _change(request, db, user, found, on)


@router.post("/settings/following", dependencies=FORM)
def change_followable(request: Request, followable: str = Form(""), hide_following: str = Form(""), hide_followers: str = Form(""), user: User = Depends(require_user), db: Session = Depends(get_db)):
    following.set_followable(db, user, bool(followable))
    following.hide_numbers(db, user, bool(hide_following), bool(hide_followers))
    flash(request, tr("Saved."))
    return go("/settings")
